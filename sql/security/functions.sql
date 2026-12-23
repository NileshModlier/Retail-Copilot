-- Read-only Unity Catalog functions for the retail copilot.
-- Each body is one SELECT. The function owner is retail-data-owner.
-- The app principal receives EXECUTE only, in sql/security/grants.sql.
-- Install these after retail.gold.sales_weekly, retail.gold.inventory_position,
-- and retail.ai.review_insights exist. This file does not create those tables.
-- Parameter names do not match column names, so a filter cannot be rewritten as a column.

CREATE OR REPLACE FUNCTION retail.ai.sales_trend(
  metric_name STRING,
  store_filter STRING
)
RETURNS TABLE (fiscal_week STRING, requested_metric STRING, metric_value DOUBLE)
COMMENT 'Read-only last-closed-week aggregate. No customer columns.'
RETURN
  SELECT
    fiscal_week,
    metric_name AS requested_metric,
    SUM(
      CASE metric_name
        WHEN 'net_sales_amount' THEN net_sales_amount
        WHEN 'units_sold' THEN units_sold
        WHEN 'transaction_count' THEN transaction_count
        WHEN 'return_amount' THEN return_amount
        WHEN 'return_units' THEN return_units
        WHEN 'gross_margin_amount' THEN gross_margin_amount
        WHEN 'cogs_amount' THEN cogs_amount
        ELSE NULL
      END
    ) AS metric_value
  FROM retail.gold.sales_weekly
  WHERE is_last_closed_week
    AND (store_filter IS NULL OR sales_weekly.store_id = store_filter)
  GROUP BY fiscal_week;

CREATE OR REPLACE FUNCTION retail.ai.forecast_for(
  metric_name STRING,
  store_filter STRING,
  history_limit INT
)
RETURNS TABLE (requested_metric STRING, forecast_value DOUBLE)
COMMENT 'Read-only trailing mean of closed weeks. Horizon expansion stays in the agent.'
RETURN
  SELECT
    metric_name AS requested_metric,
    AVG(
      CASE metric_name
        WHEN 'net_sales_amount' THEN net_sales_amount
        WHEN 'units_sold' THEN units_sold
        WHEN 'transaction_count' THEN transaction_count
        WHEN 'return_amount' THEN return_amount
        WHEN 'return_units' THEN return_units
        WHEN 'gross_margin_amount' THEN gross_margin_amount
        WHEN 'cogs_amount' THEN cogs_amount
        ELSE NULL
      END
    ) AS forecast_value
  FROM retail.gold.sales_weekly
  WHERE trailing_weeks BETWEEN 1 AND COALESCE(history_limit, 4)
    AND (store_filter IS NULL OR sales_weekly.store_id = store_filter);

CREATE OR REPLACE FUNCTION retail.ai.review_topics(topic_filter STRING)
RETURNS TABLE (topic STRING, review_count BIGINT, average_review_score DOUBLE)
COMMENT 'Read-only topic aggregate. The translated review text is not selected.'
RETURN
  SELECT
    review_insights.topic,
    COUNT(*) AS review_count,
    AVG(review_score) AS average_review_score
  FROM retail.ai.review_insights
  WHERE topic_filter IS NULL OR review_insights.topic = topic_filter
  GROUP BY review_insights.topic;

CREATE OR REPLACE FUNCTION retail.ai.reorder_list(
  store_filter STRING,
  max_weeks DOUBLE
)
RETURNS TABLE (
  sku_id STRING,
  store_id STRING,
  weeks_of_supply DOUBLE,
  inventory_on_hand_units BIGINT
)
COMMENT 'Read-only rows at or under the weeks-of-supply threshold.'
RETURN
  SELECT
    sku_id,
    inventory_position.store_id,
    weeks_of_supply,
    inventory_on_hand_units
  FROM retail.gold.inventory_position
  WHERE weeks_of_supply <= max_weeks
    AND (store_filter IS NULL OR inventory_position.store_id = store_filter)
  ORDER BY weeks_of_supply ASC, sku_id ASC
  LIMIT 50;
