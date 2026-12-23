-- Least privilege for the Databricks Apps service principal.
-- No client secret belongs in this file.
-- retail-data-owner owns the functions and can read gold.
-- retail-copilot-runtime runs the app and cannot modify gold or read bronze.

GRANT USE CATALOG ON CATALOG retail TO `retail-copilot-runtime`;
GRANT USE SCHEMA ON SCHEMA retail.ai TO `retail-copilot-runtime`;
GRANT USE SCHEMA ON SCHEMA retail.ops TO `retail-copilot-runtime`;
GRANT USAGE ON WAREHOUSE `retail-copilot-warehouse` TO `retail-copilot-runtime`;

GRANT EXECUTE ON FUNCTION retail.ai.sales_trend TO `retail-copilot-runtime`;
GRANT EXECUTE ON FUNCTION retail.ai.review_topics TO `retail-copilot-runtime`;
GRANT EXECUTE ON FUNCTION retail.ai.reorder_list TO `retail-copilot-runtime`;
GRANT EXECUTE ON FUNCTION retail.ai.forecast_for TO `retail-copilot-runtime`;

GRANT INSERT ON TABLE retail.ops.turn_rating TO `retail-copilot-runtime`;

GRANT SELECT ON TABLE retail.ops.turn_rating TO `retail-copilot-reviewers`;
GRANT USE SCHEMA ON SCHEMA retail.ops TO `retail-copilot-reviewers`;
GRANT USE CATALOG ON CATALOG retail TO `retail-copilot-reviewers`;
