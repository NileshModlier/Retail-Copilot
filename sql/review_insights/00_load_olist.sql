-- Load the public Olist CSV files into bronze.
-- Place these files in the volume before running:
--   olist_customers_dataset.csv
--   olist_orders_dataset.csv
--   olist_order_items_dataset.csv
--   olist_products_dataset.csv
--   olist_order_reviews_dataset.csv
--   product_category_name_translation.csv

CREATE CATALOG IF NOT EXISTS retail;
CREATE SCHEMA IF NOT EXISTS retail.bronze;
CREATE SCHEMA IF NOT EXISTS retail.ai;
CREATE VOLUME IF NOT EXISTS retail.bronze.olist;

CREATE OR REPLACE TABLE retail.bronze.olist_customers AS
SELECT
  CAST(customer_id AS STRING) AS customer_id,
  CAST(customer_unique_id AS STRING) AS customer_unique_id,
  CAST(customer_zip_code_prefix AS STRING) AS customer_zip_code_prefix,
  CAST(customer_city AS STRING) AS customer_city,
  upper(trim(CAST(customer_state AS STRING))) AS customer_state
FROM read_files(
  '/Volumes/retail/bronze/olist/olist_customers_dataset.csv',
  format => 'csv',
  header => true
);

CREATE OR REPLACE TABLE retail.bronze.olist_orders AS
SELECT
  CAST(order_id AS STRING) AS order_id,
  CAST(customer_id AS STRING) AS customer_id,
  CAST(order_status AS STRING) AS order_status
FROM read_files(
  '/Volumes/retail/bronze/olist/olist_orders_dataset.csv',
  format => 'csv',
  header => true
);

CREATE OR REPLACE TABLE retail.bronze.olist_order_items AS
SELECT
  CAST(order_id AS STRING) AS order_id,
  CAST(order_item_id AS INT) AS order_item_id,
  CAST(product_id AS STRING) AS product_id,
  CAST(price AS DECIMAL(12, 2)) AS price
FROM read_files(
  '/Volumes/retail/bronze/olist/olist_order_items_dataset.csv',
  format => 'csv',
  header => true
);

CREATE OR REPLACE TABLE retail.bronze.olist_products AS
SELECT
  CAST(product_id AS STRING) AS product_id,
  trim(CAST(product_category_name AS STRING)) AS product_category_name
FROM read_files(
  '/Volumes/retail/bronze/olist/olist_products_dataset.csv',
  format => 'csv',
  header => true
);

CREATE OR REPLACE TABLE retail.bronze.olist_order_reviews AS
SELECT
  CAST(review_id AS STRING) AS review_id,
  CAST(order_id AS STRING) AS order_id,
  CAST(review_score AS INT) AS review_score,
  CAST(review_comment_title AS STRING) AS review_comment_title,
  CAST(review_comment_message AS STRING) AS review_comment_message,
  CAST(review_creation_date AS TIMESTAMP) AS review_creation_date,
  CAST(review_answer_timestamp AS TIMESTAMP) AS review_answer_timestamp
FROM read_files(
  '/Volumes/retail/bronze/olist/olist_order_reviews_dataset.csv',
  format => 'csv',
  header => true
);

CREATE OR REPLACE TABLE retail.bronze.olist_category_translation AS
SELECT
  trim(CAST(product_category_name AS STRING)) AS product_category_name,
  lower(trim(CAST(product_category_name_english AS STRING))) AS category_en
FROM read_files(
  '/Volumes/retail/bronze/olist/product_category_name_translation.csv',
  format => 'csv',
  header => true
);
