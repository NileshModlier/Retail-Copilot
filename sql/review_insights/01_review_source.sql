-- One row per Olist review that has text and no email address.
-- Grain: review_id + order_id. Category is the highest-priced item on the order.
-- Customer id, unique id, zip, and city stop here. They are not selected.

CREATE OR REPLACE VIEW retail.ai.review_candidates AS
WITH reviews AS (
  SELECT
    review_id,
    order_id,
    review_score,
    nullif(
      trim(
        concat_ws(
          '. ',
          nullif(trim(review_comment_title), ''),
          nullif(trim(review_comment_message), '')
        )
      ),
      ''
    ) AS source_text,
    review_creation_date,
    review_answer_timestamp
  FROM retail.bronze.olist_order_reviews
  QUALIFY row_number() OVER (
    PARTITION BY review_id, order_id
    ORDER BY review_answer_timestamp DESC, review_creation_date DESC
  ) = 1
),
primary_item AS (
  SELECT
    i.order_id,
    coalesce(t.category_en, 'unknown') AS category_en
  FROM retail.bronze.olist_order_items AS i
  LEFT JOIN retail.bronze.olist_products AS p
    ON i.product_id = p.product_id
  LEFT JOIN retail.bronze.olist_category_translation AS t
    ON p.product_category_name = t.product_category_name
  QUALIFY row_number() OVER (
    PARTITION BY i.order_id
    ORDER BY i.price DESC, i.product_id ASC
  ) = 1
)
SELECT
  sha2(concat_ws('|', r.review_id, r.order_id), 256) AS review_key,
  r.source_text,
  sha2(r.source_text, 256) AS text_hash,
  c.customer_state,
  coalesce(pi.category_en, 'unknown') AS category_en,
  r.review_score
FROM reviews AS r
JOIN retail.bronze.olist_orders AS o
  ON r.order_id = o.order_id
JOIN retail.bronze.olist_customers AS c
  ON o.customer_id = c.customer_id
LEFT JOIN primary_item AS pi
  ON r.order_id = pi.order_id
WHERE r.review_score BETWEEN 1 AND 5
  AND r.source_text IS NOT NULL;

CREATE OR REPLACE VIEW retail.ai.review_source AS
SELECT *
FROM retail.ai.review_candidates
WHERE source_text NOT LIKE '%@%';

CREATE OR REPLACE VIEW retail.ai.review_source_rejected_email AS
SELECT
  review_key,
  text_hash,
  source_text,
  'possible_email' AS reject_reason
FROM retail.ai.review_candidates
WHERE source_text LIKE '%@%';

CREATE OR REPLACE VIEW retail.ai.review_source_excluded_no_text AS
SELECT review_id, order_id, review_score
FROM retail.bronze.olist_order_reviews
WHERE nullif(
  trim(
    concat_ws(
      '. ',
      nullif(trim(review_comment_title), ''),
      nullif(trim(review_comment_message), '')
    )
  ),
  ''
) IS NULL;
