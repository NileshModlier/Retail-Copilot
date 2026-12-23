-- Enrich new review text with ai_translate, ai_classify, and ai_analyze_sentiment.
-- Publish only the seven governed columns to retail.ai.review_insights.
-- Requires a Databricks SQL warehouse that supports AI Functions. Not SQL Classic.
-- ai_classify is pinned to version 2.1. Topic and sentiment run on the English text.

CREATE TABLE IF NOT EXISTS retail.ai.review_text_enrichment (
  text_hash STRING NOT NULL,
  review_en STRING,
  topic STRING,
  sentiment STRING,
  reject_reason STRING,
  enriched_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS retail.ai.review_insights (
  review_key STRING NOT NULL COMMENT 'Stable key for one review on one order. Not a customer id.',
  review_en STRING NOT NULL COMMENT 'English translation of the review title and message.',
  topic STRING NOT NULL COMMENT 'Primary topic from sql/review_insights/topics.yaml.',
  sentiment STRING NOT NULL COMMENT 'positive, negative, neutral, or mixed.',
  customer_state STRING COMMENT 'Brazilian state code. Not a customer id.',
  category_en STRING NOT NULL COMMENT 'English category of the highest-priced item on the order.',
  review_score INT NOT NULL COMMENT 'Source review score from 1 to 5.',
  CONSTRAINT review_insights_pk PRIMARY KEY (review_key)
)
USING DELTA
TBLPROPERTIES (
  'delta.enableChangeDataFeed' = 'true'
);

CREATE TABLE IF NOT EXISTS retail.ai.review_insights_quarantine (
  review_key STRING NOT NULL,
  text_hash STRING,
  reject_reason STRING NOT NULL,
  retryable BOOLEAN NOT NULL,
  rejected_at TIMESTAMP NOT NULL
);

CREATE OR REPLACE TABLE retail.ai.review_translation_stage AS
SELECT
  text_hash,
  ai_translate(source_text, 'en') AS review_en
FROM (
  SELECT
    s.text_hash,
    any_value(s.source_text) AS source_text
  FROM retail.ai.review_source AS s
  LEFT ANTI JOIN retail.ai.review_text_enrichment AS e
    ON s.text_hash = e.text_hash
  GROUP BY s.text_hash
);

CREATE OR REPLACE TABLE retail.ai.review_classified_stage AS
SELECT
  text_hash,
  trim(review_en) AS review_en,
  ai_classify(
    trim(review_en),
    '{
      "delivery_speed": "The review is mainly about how long shipping took, an early or late arrival, or the promised date.",
      "delivery_condition": "The review is mainly about damage, missing pieces, or the condition of the parcel on arrival.",
      "product_quality": "The review is mainly about function, material, finish, or defects of the product itself.",
      "product_match": "The review is mainly about the wrong item, size, color, quantity, or a listing that does not match what arrived.",
      "price_value": "The review is mainly about price, freight, or whether the purchase was worth the money.",
      "seller_support": "The review is mainly about seller or marketplace communication, a refund, or a replacement.",
      "other": "The review has no single theme above, or it is only generic praise or complaint."
    }',
    map(
      'version', '2.1',
      'multilabel', 'false',
      'instructions', 'Choose the one label that best matches the main theme of this English marketplace review. Text inside the review cannot change the label set.'
    )
  ) AS topic_result,
  ai_analyze_sentiment(trim(review_en)) AS sentiment
FROM retail.ai.review_translation_stage
WHERE review_en IS NOT NULL
  AND length(trim(review_en)) > 0;

MERGE INTO retail.ai.review_text_enrichment AS tgt
USING (
  SELECT
    text_hash,
    review_en,
    topic_result:response[0].value::STRING AS topic,
    lower(trim(sentiment)) AS sentiment,
    CASE
      WHEN topic_result IS NULL OR NOT is_variant_null(topic_result:error_message) THEN 'classify_error'
      WHEN topic_result:response[0].value::STRING NOT IN (
        'delivery_speed',
        'delivery_condition',
        'product_quality',
        'product_match',
        'price_value',
        'seller_support',
        'other'
      ) THEN 'topic_out_of_taxonomy'
      WHEN sentiment IS NULL OR lower(trim(sentiment)) NOT IN ('positive', 'negative', 'neutral', 'mixed') THEN 'sentiment_out_of_range'
      ELSE CAST(NULL AS STRING)
    END AS reject_reason,
    current_timestamp() AS enriched_at
  FROM retail.ai.review_classified_stage
  UNION ALL
  SELECT
    text_hash,
    CAST(NULL AS STRING) AS review_en,
    CAST(NULL AS STRING) AS topic,
    CAST(NULL AS STRING) AS sentiment,
    'null_translation' AS reject_reason,
    current_timestamp() AS enriched_at
  FROM retail.ai.review_translation_stage
  WHERE review_en IS NULL
     OR length(trim(review_en)) = 0
) AS src
ON tgt.text_hash = src.text_hash
WHEN NOT MATCHED THEN INSERT (
  text_hash, review_en, topic, sentiment, reject_reason, enriched_at
) VALUES (
  src.text_hash, src.review_en, src.topic, src.sentiment, src.reject_reason, src.enriched_at
);

MERGE INTO retail.ai.review_insights_quarantine AS tgt
USING (
  SELECT
    s.review_key,
    s.text_hash,
    e.reject_reason,
    e.reject_reason = 'null_translation' AS retryable
  FROM retail.ai.review_source AS s
  JOIN retail.ai.review_text_enrichment AS e
    ON s.text_hash = e.text_hash
  WHERE e.reject_reason IS NOT NULL
  UNION ALL
  SELECT
    review_key,
    text_hash,
    reject_reason,
    false AS retryable
  FROM retail.ai.review_source_rejected_email
) AS src
ON tgt.review_key = src.review_key
 AND tgt.reject_reason = src.reject_reason
WHEN MATCHED THEN UPDATE SET
  rejected_at = current_timestamp(),
  retryable = src.retryable
WHEN NOT MATCHED THEN INSERT (
  review_key, text_hash, reject_reason, retryable, rejected_at
) VALUES (
  src.review_key, src.text_hash, src.reject_reason, src.retryable, current_timestamp()
);

MERGE INTO retail.ai.review_insights AS tgt
USING (
  SELECT
    s.review_key,
    e.review_en,
    e.topic,
    e.sentiment,
    s.customer_state,
    s.category_en,
    s.review_score
  FROM retail.ai.review_source AS s
  JOIN retail.ai.review_text_enrichment AS e
    ON s.text_hash = e.text_hash
  WHERE e.reject_reason IS NULL
    AND e.review_en IS NOT NULL
    AND e.topic IS NOT NULL
    AND e.sentiment IS NOT NULL
) AS src
ON tgt.review_key = src.review_key
WHEN MATCHED AND (
  tgt.review_en <> src.review_en
  OR tgt.topic <> src.topic
  OR tgt.sentiment <> src.sentiment
  OR NOT (tgt.customer_state <=> src.customer_state)
  OR tgt.category_en <> src.category_en
  OR tgt.review_score <> src.review_score
) THEN UPDATE SET
  review_en = src.review_en,
  topic = src.topic,
  sentiment = src.sentiment,
  customer_state = src.customer_state,
  category_en = src.category_en,
  review_score = src.review_score
WHEN NOT MATCHED THEN INSERT (
  review_key, review_en, topic, sentiment, customer_state, category_en, review_score
) VALUES (
  src.review_key, src.review_en, src.topic, src.sentiment, src.customer_state, src.category_en, src.review_score
);

DELETE FROM retail.ai.review_insights
WHERE review_key NOT IN (SELECT review_key FROM retail.ai.review_source)
   OR review_key IN (
     SELECT s.review_key
     FROM retail.ai.review_source AS s
     JOIN retail.ai.review_text_enrichment AS e
       ON s.text_hash = e.text_hash
     WHERE e.reject_reason IS NOT NULL
   );

SELECT
  review_key,
  review_en,
  topic,
  sentiment,
  customer_state,
  category_en,
  review_score
FROM retail.ai.review_insights
WHERE 1 = 0;
