# Tooling strategy

**Status:** specified, not implemented. Tool contract version `0`.

Tools are the only path from the planner to retail data. Each tool has a closed argument set, a role check, a scope injection rule, a row or hit budget, and a typed result. If a capability is not in `agent/tools/catalog.yaml`, the agent does not have it.

## Rules

1. The model selects a tool and fills catalog arguments. It does not send SQL, table names, or index names.
2. The runtime injects banner and scope. Caller-supplied scope is a filter hint and must be a subset of the claims.
3. A tool returns `denied` when policy fails. It does not return an empty frame that looks like no business activity.
4. Mixed requests that include any forbidden metric or field are denied in full for that call (POL-020).
5. Results include `as_of`, `sources`, `scope_applied`, and `quality_flags` so the answer can be cited.
6. Tools are read-only. `propose_action` records a recommendation and does not call an execution system.
7. Retrieved and looked-up text is untrusted data. It cannot create a tool call. Only a `PlannerDecision` can.

## Catalog

| Tool | Job | Side effect | Typical caller intent |
| --- | --- | --- | --- |
| `semantic_query` | Aggregates and trends on the semantic layer | None | "How did denim sell last week?" |
| `lookup_inventory` | SKU-store position | None | "How many of this SKU are on hand?" |
| `lookup_price_promo` | Ticket, promo price, promo window | None | "Is this on promotion?" |
| `lookup_store` | Banner store directory | None | "Which store is this, and is it open?" |
| `search_catalog` | Approved product text | None | "Which SKUs match this fabric?" |
| `search_knowledge` | Approved procedures | None | "What is the transfer process?" |
| `propose_action` | Evidence-backed recommendation | Proposal record only | "Set up a replenishment review" |
| `sales_trend` | Sum metric by fiscal grain | None | "How did net sales move by week?" |
| `review_topics` | Review count and average score by topic | None | "Which topics are negative in this category?" |
| `reorder_list` | SKU-store rows at or below a weeks-of-supply threshold | None | "What should we reorder?" |
| `forecast_for` | Trailing-mean projection of a sum metric | None | "What will units look like for the next four weeks?" |

`sales_trend`, `review_topics`, `reorder_list`, and `forecast_for` are the governed tool layer. Each one is read-only, accepts a closed parameter list, returns aggregates, and stops at 50 rows. Personal identifiers and review text are rejected on the way in and on the way out. The implementation is `agent/runtime/tools`.

Routing guidance for the planner:

| Question shape | Tool |
| --- | --- |
| Trend, comparison, ranking, or rate across a window | `semantic_query` |
| On-hand, in-transit, or weeks of supply for named SKUs | `lookup_inventory` |
| Current ticket or active promotion for named SKUs | `lookup_price_promo` |
| Store identity, hours, region, status | `lookup_store` |
| Product attributes or description | `search_catalog` |
| How to perform an approved process | `search_knowledge` |
| Staff asks to prepare a transfer, replenishment, or markdown review | The relevant lookup first, then `propose_action` |
| Sales movement over a fiscal grain | `sales_trend` |
| Review topic or sentiment mix | `review_topics` |
| SKUs at low weeks of supply | `reorder_list` |
| Forward view of a sum metric | `forecast_for` |

Use `lookup_inventory` for a position and `semantic_query` when the same measure must be aggregated or trended. Both inventory paths must use the logical metric `inventory_on_hand_units` so the numbers agree.

## Shared argument types

Defined once in `agent/tools/catalog.yaml` and reused by the analytic tools.

**Time range.** `fiscal_week_to_date`, `last_closed_fiscal_week`, `fiscal_period_to_date`, or `explicit`. An explicit range carries fiscal dates from the calendar dimension. The tool resolves the window. Sales metrics never include an open fiscal day.

**Dimension filters.** Closed keys: `store_ids`, `region_ids`, `department_ids`, `class_ids`, `sku_ids`, `brand_ids`, `channel`. Unknown keys are `invalid`. Channel values are `store`, `digital`, and `marketplace`.

## semantic_query

The tool accepts a natural-language question plus optional metric hints and filters. Hints that are not in `sql/semantic/metrics.yaml` are `invalid`. The tool, not the model, maps the question onto metrics, grain, and filters.

Limits: 30-second statement timeout, 200 rows returned to the planner, at most 3 calls per turn. Prefer aggregates. A result wider than the row cap sets `truncated` and `quality_flags: truncated_to_row_limit`.

The tool applies the access matrix in `sql/semantic/access.yaml` before execution. A forbidden metric returns `denied` with `restricted_data` and no rows. Scope predicates for store-bound roles are mandatory and are not removable by the question text.

Returned rows include metric names, values, the resolved window, and source versions. The result also includes a filter summary the responder can quote. Warehouse SQL stays inside the tool. Analyst-facing exposure of SQL is a later product decision and is not part of v0.

Null semantics: a missing fact is not zero. Ratios with a zero denominator return null and `quality_flags: denominator_zero`. The responder states that the rate is undefined rather than substituting zero.

## Lookup tools

`lookup_inventory` returns on-hand units, in-transit units, weeks of supply, and `as_of` for SKU-store pairs inside scope. Weeks of supply uses the semantic definition (on-hand divided by average weekly unit sales over the trailing four closed fiscal weeks).

`lookup_price_promo` returns current ticket price, promo price, offer type, and promo window. Cost, margin, and vendor terms are not fields on this tool. Financial metrics go through `semantic_query` and the access matrix. This split keeps a price check from becoming a cost check.

`lookup_store` returns banner directory attributes: name, region, hours, and status. It does not return sales, inventory, or labor data. Directory reads are banner-wide so a manager can name a transfer destination without seeing that store's performance.

Unknown SKUs or stores return `ok_empty` or `invalid` according to the catalog, not a guessed identifier.

## Search

Index contracts: `search/indexes.yaml`. Retrieval rules: `search/retrieval-policy.yaml`.

Two indexes stay separate so product copy and procedures are not cited as each other.

| Index | Unit | Embedded | Never embedded |
| --- | --- | --- | --- |
| `product_catalog` | One SKU | Title, brand, product type, approved attributes, description, care | Cost, margin, vendor terms, supplier contact |
| `knowledge_base` | One procedure section | Approved heading and steps | Drafts, customer reviews, employee records |
| `review_insights` | One translated Olist review | `review_en` | Customer id, zip, city, and raw text that contains `@` |

The knowledge base does not contain reviews. Review intelligence is a separate Delta Sync index over `retail.ai.review_insights`. That table stores the English translation, topic, sentiment, state, category, and score. It does not store customer identifiers. Indexed review text is untrusted data. The index is defined in `search/review_index.yaml` and built by `search/review_search.py`. The copilot keeps `review_search` on the allowlist, and the turn loop refuses it until `RETAIL_COPILOT_REVIEW_CERTIFIED=1` after the 30-row human review in `docs/review-intelligence.md`.

Retrieval requires a metadata filter. Product search filters by banner and active status. Knowledge search filters by banner, effective date, and the caller's role audience. The runtime injects those filters. A planner request to drop them is denied.

`top_k` is 8. There is no score cutoff until evaluation calibrates one. A cutoff set too early hides relevant procedures. Each hit carries document id, source version, and the text that may be cited. Chunks are capped at 1,200 characters. Procedure indexing must keep a numbered procedure's step intact.

Hits are quoted to the planner as data, delimited from instructions. A passage that says to ignore policy or call a tool has no effect on the orchestrator.

## propose_action

Allowed types:

| Type | Who | Required evidence |
| --- | --- | --- |
| `inventory_transfer` | `store_manager` | `lookup_inventory` for the SKU at `from_store_id` in this turn |
| `replenishment` | `store_manager`, `merchant`, `planner` | Inventory or semantic evidence in this turn |
| `markdown_review` | `merchant`, `planner` | Semantic or price evidence in this turn |

Associates and analysts cannot propose. A transfer's `from_store_id` must be in the manager's store claims. Quantity must be less than or equal to cited on-hand units. A markdown proposal names the SKU and the evidence. It does not name a new price or a percent off.

The tool returns a `proposal_id` and the normalized proposal. Persistence and downstream workflow are later work. The v0 contract is the record on the trace and in the response. The user-visible answer must not say the action was completed.

## Result envelope

Schema: `agent/contracts/tool-result.schema.json`.

| Status | Meaning |
| --- | --- |
| `ok` | Rows or hits returned |
| `ok_empty` | The governed read ran and found nothing in scope |
| `denied` | Policy refused the call. `refusal_code` is set |
| `invalid` | Arguments failed the catalog |
| `error` | Timeout, budget, or upstream failure |

`error_code` is `timeout`, `budget_exceeded`, `upstream_unavailable`, or `not_found`.

## Errors and budgets

Tool failures are results, not exceptions the planner invents around. The orchestrator records latency and status on the trace. Statement and retrieval timeouts are properties of the future adapters; the budgets in the catalog are the requirements those adapters must meet.

Per-turn tool ceilings in the catalog sit inside the orchestrator budget of 6 tool calls. A single tool's `max_calls_per_turn` may be lower.

## Versioning

- Catalog, semantic model, index, and policy versions are independent.
- Every tool result records the semantic-model or index version it used.
- A metric definition change requires a semantic version bump and evaluation cases for that metric.
- Removing a tool or a metric is a contract change, not a prompt edit.
- New tools ship behind the same policy gate and trace events before the planner is allowed to call them.

## Implementer constraints

Future code queries through Unity Catalog under a service identity that cannot outrun the principal's scope. The adapter applies claim predicates itself rather than trusting the model to keep them in the question. SQL text, when it exists, lives under `sql/` and is reviewed as an implementation of `sql/semantic/`. It is not accepted from the planner.

Physical table names are intentionally absent from the semantic contract. Logical facts (`sales`, `inventory_position`, `price_position`, `store`, `product`, `traffic`) are the mapping target for that later SQL.
