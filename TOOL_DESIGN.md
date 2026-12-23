# Tool Design

**The tool catalog, how arguments are validated, how scope is injected, how SQL is rendered and results are checked, the Unity Catalog functions, and the gap between the two tool implementations**

> **Evidence boundary.** The Python tool layer is **specified** in [agent/runtime/tools/](agent/runtime/tools/execute.py) and covered by 15 tool tests **run** on 29 November 2026. Rendered SQL below was **reproduced** here against the evaluation fixture. The four Unity Catalog functions and their grants are **defined** in [sql/security/](sql/security/functions.sql) and have never run. No tool has ever reached a warehouse.

---

## 1. The catalog

[catalog.yaml](agent/tools/catalog.yaml) specifies 13 model-visible tools. Six are implemented:

| Tool | Implemented as | Reads | Scope injected | Status |
| --- | --- | --- | --- | --- |
| `sales_trend` | Python, renders SQL | `sales` | Store, department, region by role | Specified |
| `forecast_for` | Python, renders SQL, computes the forecast | `sales` | Same | Specified |
| `reorder_list` | Python, renders SQL | `inventory_position` | Same | Specified |
| `review_topics` | Python, renders SQL | `review_insights` | **None** | Specified |
| `review_search` | Adapter around a search callable | AI Search index | **None** | Specified. Unusable as wired (F7) |
| `genie_agent` | Adapter around a Genie callable | Genie Agent | **None** | Specified. Unconfigured in the app |
| `semantic_query`, `lookup_inventory`, `lookup_price_promo`, `lookup_store`, `search_catalog`, `search_knowledge`, `propose_action` | — | — | — | Not built |

All seven unbuilt tools are marked `model_visible: true`. A model given this catalog would try to call them and get `disallowed_request` from the allow-list.

## 2. Arguments

Every call to one of the four Python tools passes the same pipeline:

```mermaid
flowchart LR
  A[Planner arguments] --> V[Validate<br/>closed keys, types,<br/>ranges, PII keys]
  V --> M[Metric class<br/>for the role]
  M --> SC[Bind scope<br/>from claims]
  SC --> R[Render one<br/>grouped SELECT]
  R --> GR[GuardedReader<br/>single read only]
  GR --> W[(Warehouse<br/>not connected)]
  W --> SR[Scan rows<br/>columns, PII, size]
  SR --> E[Envelope<br/>status, scope, as_of]
```


Arguments are a closed set per tool, checked in [arguments.py](agent/runtime/tools/arguments.py) and [validate.py](agent/runtime/tools/validate.py):

| Rule | Example | Result |
| --- | --- | --- |
| Unknown key | `{"stores": [...]}` | `invalid`, `unknown_parameter` |
| PII key anywhere | `{"customer_id": 55}` | `denied`, `disallowed_request` |
| Wrong type | `"horizon": "4"` | `invalid`, `type_mismatch` |
| Out of range | `horizon` outside 1–12, `limit` outside 1–50 | `invalid`, `out_of_range` or `row_limit` |
| Unknown enum | `grain: "day"` | `invalid` |
| Unknown metric | `metric: "profit"` | `invalid`, `unknown_metric` |
| Ratio metric to a sum tool | `metric: "gross_margin_rate"` | `invalid`, `not_aggregate` |
| Restricted metric for the role | Associate asks `gross_margin_amount` | `denied`, `restricted_data` |
| Identifier format | Store id must match `[A-Za-z0-9_-]+`, no `@` | `invalid` |

`invalid` and `denied` stay distinct from `ok_empty`, so evaluation can tell a refused call from an honest empty result. That separation is one of the best decisions in the repository.

## 3. Scope injection

`bind_scope` in [scope.py](agent/runtime/tools/scope.py) reads `scope_injection` from [access.yaml](sql/semantic/access.yaml):

| Role | Injected from claims | Requested filter outside claims |
| --- | --- | --- |
| `store_associate`, `store_manager` | `store_ids` | `out_of_scope` |
| `merchant` | `department_ids` | `out_of_scope` |
| `planner` | `department_ids`, `region_ids` | `out_of_scope` |
| `analyst` | Nothing (banner is skipped) | — |
| Unknown or empty role | — | `out_of_role` |

If the claim is empty, the call is `out_of_role`. If the question names a store outside the claim, the refusal is the scope template and doesn't echo the store id, which a test checks.

**[F20](PROJECT_COMPLETION.md#5-findings) (Low).** Two scope rules in the role table aren't injected:

| Rule in `roles.yaml` | In code | Reproduced |
| --- | --- | --- |
| Merchant `store_scope: authorized_stores` | No store check for merchants | A merchant in `dept-10` asking for `store-2` gets `ok` with 960 |
| Banner scope for every role (POL-025) | `banner_id` is skipped, and no SQL has a banner predicate | — |

Harmless with one banner of data. Add the banner predicate to every rendered statement before a second banner exists.

## 4. SQL rendering

`render_select` in [sql.py](agent/runtime/tools/sql.py) builds one grouped statement. Every identifier must match `[a-z_][a-z0-9_]*`, every literal is an integer, a float, or a quoted identifier-shaped string, `ORDER BY`, `HAVING`, and the one extra predicate each match a fixed pattern, and `LIMIT` is 1 to 50. Reproduced output:

```sql
-- sales_trend, store associate on store-1
SELECT fiscal_week, SUM(net_sales_amount) AS net_sales_amount FROM sales
WHERE store_id IN ('store-1') AND fiscal_window = 'last_closed_fiscal_week'
GROUP BY fiscal_week ORDER BY fiscal_week ASC LIMIT 50

-- reorder_list, same caller
SELECT sku_id, store_id, MIN(weeks_of_supply) AS weeks_of_supply,
       SUM(inventory_on_hand_units) AS inventory_on_hand_units FROM inventory_position
WHERE store_id IN ('store-1') GROUP BY sku_id, store_id
HAVING MIN(weeks_of_supply) <= 4 ORDER BY weeks_of_supply ASC, sku_id ASC LIMIT 50
```

The model never writes SQL (ADR-002), and string literals can't contain quotes, so injection through arguments isn't possible. `GuardedReader` then rejects anything that doesn't start with `SELECT` or contains a write keyword, a semicolon, `retail.bronze`, `customer_id`, or `review_comment`.

Note the table names: `sales`, `inventory_position`, `review_insights`. They're semantic-model names, not Unity Catalog three-level names, and nothing maps them to tables.

## 5. Results

Before a result reaches the planner, `scan_rows` rejects the whole result if any column is a PII field or not an expected column, any string contains `@` or is longer than 128 characters, or any value is a nested object. Rows are projected to the declared columns and capped at 50 with `truncated: true`. The envelope ([tool-result.schema.json](agent/contracts/tool-result.schema.json)) carries `tool_call_id`, `status`, `as_of`, `scope_applied`, `sources`, `truncated`, and `quality_flags`.

## 6. The Unity Catalog functions

[functions.sql](sql/security/functions.sql) defines four SQL table functions owned by `retail-data-owner`. The app's service principal gets only `EXECUTE` on them and `INSERT` on the ratings table. Databricks documents that statements in a SQL UDF body run with the function owner's privileges, so the caller needs no `SELECT` on gold. The least-privilege design is sound.

| Function | Parameters | Returns |
| --- | --- | --- |
| `retail.ai.sales_trend` | `metric_name`, `store_filter` | `fiscal_week`, `requested_metric`, `metric_value` |
| `retail.ai.forecast_for` | `metric_name`, `store_filter`, `history_limit` | `requested_metric`, `forecast_value` |
| `retail.ai.review_topics` | `topic_filter` | `topic`, `review_count`, `average_review_score` |
| `retail.ai.reorder_list` | `store_filter`, `max_weeks` | `sku_id`, `store_id`, `weeks_of_supply`, `inventory_on_hand_units` |

## 7. Two implementations that don't meet

**[F3](PROJECT_COMPLETION.md#5-findings) (High).** The Python tools and the UC functions are separate implementations of the same four tools, and neither can serve the other:

| | Python tools (what the graph calls) | UC functions (what the grants allow) |
| --- | --- | --- |
| Reads | `sales`, `inventory_position`, `review_insights` | `retail.gold.sales_weekly`, `retail.gold.inventory_position`, `retail.ai.review_insights` |
| Filters | Store, region, department, class, SKU, brand, channel lists, time windows | One store or all stores |
| Grouping | Any allowed dimension | Fixed |
| Columns returned | e.g. `fiscal_week, net_sales_amount` | e.g. `fiscal_week, requested_metric, metric_value` |
| Forecast | Python averages history rows | SQL averages, no week dimension |
| Who may run it | Needs `SELECT` on the tables, which the service principal doesn't have | `EXECUTE`, which it has |

If a reader sent the Python SQL to a warehouse as the app principal, it would be denied. If it called the UC functions instead, `scan_rows` would reject the result because `requested_metric` and `metric_value` aren't expected columns. And `agent.toml`'s `uc_function` bindings, which Agent Bricks would grant, are never used by the graph.

Fix, either way round: make the UC functions the only data path. Give each the parameters the Python layer validates (metric, grain, window, store, department, and region lists), call them with parameter binding through the SQL Statement Execution API or the Agent Bricks UC function tools, and keep the Python layer as validation and projection only.

## 8. The forecast tool

**[F16](PROJECT_COMPLETION.md#5-findings) (Low).** `forecast_for` averages the trailing closed weeks and repeats that number for every horizon week:

```text
forecast_for(units_sold, horizon=4) for store-1 →
  week 1: 64.0, week 2: 64.0, week 3: 64.0, week 4: 64.0
```

That's a moving-average baseline, fine as a placeholder, but the answer says "forecast" with no seasonality, trend, or interval. On the fixture it equals last week's sales. A real version would read a forecast table produced by a forecasting pipeline and return its interval.

## 9. Related documents

[AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md) · [GUARDRAILS](GUARDRAILS.md) · [AI_SEARCH](AI_SEARCH.md) · Repository: [tooling strategy](docs/tooling-strategy.md), [catalog.yaml](agent/tools/catalog.yaml)
