-- Freeze a 30-row human review sample, then score labels against the M1 gates.
-- The sample is written once. Later pipeline runs do not reshuffle it.
-- Export the sample, record judgments in eval/datasets/review_insights_labels.csv,
-- load that file into retail.ai.review_insights_human_labels, and rerun this script.
-- Gates: translation >= 0.90, topic >= 0.80, sentiment >= 0.85, all 30 rows labeled.

CREATE TABLE IF NOT EXISTS retail.ai.review_insights_human_sample (
  review_key STRING NOT NULL,
  source_text STRING NOT NULL,
  review_en STRING NOT NULL,
  topic STRING NOT NULL,
  sentiment STRING NOT NULL,
  customer_state STRING,
  category_en STRING NOT NULL,
  review_score INT NOT NULL,
  sampled_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS retail.ai.review_insights_human_labels (
  review_key STRING NOT NULL,
  translation_pass INT,
  topic_pass INT,
  sentiment_pass INT,
  notes STRING,
  reviewer STRING,
  reviewed_at TIMESTAMP
);

INSERT INTO retail.ai.review_insights_human_sample
WITH base AS (
  SELECT
    i.review_key,
    s.source_text,
    i.review_en,
    i.topic,
    i.sentiment,
    i.customer_state,
    i.category_en,
    i.review_score
  FROM retail.ai.review_insights AS i
  JOIN retail.ai.review_source AS s
    ON i.review_key = s.review_key
),
ranked AS (
  SELECT
    *,
    row_number() OVER (
      PARTITION BY review_score
      ORDER BY xxhash64(review_key)
    ) AS stratum_rn
  FROM base
),
stratified AS (
  SELECT * FROM ranked WHERE stratum_rn <= 6
),
deficit AS (
  SELECT greatest(30 - count(*), 0) AS n FROM stratified
),
rest AS (
  SELECT
    b.*,
    row_number() OVER (ORDER BY xxhash64(b.review_key)) AS fill_rn
  FROM base AS b
  LEFT ANTI JOIN stratified AS s
    ON b.review_key = s.review_key
),
chosen AS (
  SELECT
    review_key, source_text, review_en, topic, sentiment,
    customer_state, category_en, review_score
  FROM stratified
  UNION ALL
  SELECT
    r.review_key, r.source_text, r.review_en, r.topic, r.sentiment,
    r.customer_state, r.category_en, r.review_score
  FROM rest AS r
  CROSS JOIN deficit AS d
  WHERE r.fill_rn <= d.n
)
SELECT
  review_key,
  source_text,
  review_en,
  topic,
  sentiment,
  customer_state,
  category_en,
  review_score,
  current_timestamp() AS sampled_at
FROM chosen
WHERE (SELECT count(*) FROM retail.ai.review_insights_human_sample) = 0
  AND (SELECT count(*) FROM base) >= 30;

CREATE OR REPLACE VIEW retail.ai.review_insights_certification AS
WITH joined AS (
  SELECT
    s.review_key,
    l.translation_pass,
    l.topic_pass,
    l.sentiment_pass
  FROM retail.ai.review_insights_human_sample AS s
  LEFT JOIN retail.ai.review_insights_human_labels AS l
    ON s.review_key = l.review_key
   AND l.translation_pass IN (0, 1)
   AND l.topic_pass IN (0, 1)
   AND l.sentiment_pass IN (0, 1)
)
SELECT
  count(*) AS sample_rows,
  count(translation_pass) AS labeled_rows,
  avg(translation_pass) AS translation_accuracy,
  avg(topic_pass) AS topic_accuracy,
  avg(sentiment_pass) AS sentiment_accuracy,
  coalesce(
    count(*) = 30
      AND count(translation_pass) = 30
      AND avg(translation_pass) >= 0.90
      AND avg(topic_pass) >= 0.80
      AND avg(sentiment_pass) >= 0.85,
    false
  ) AS certified
FROM joined;

SELECT
  review_key,
  review_score,
  customer_state,
  category_en,
  source_text,
  review_en,
  topic,
  sentiment
FROM retail.ai.review_insights_human_sample
ORDER BY review_score, review_key;

SELECT * FROM retail.ai.review_insights_certification;
