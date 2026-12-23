# Project completion

Retail Copilot is a governed retail agent with a measured fixture score, a Databricks Apps entrypoint, and a least-privilege warehouse contract. It is ready to show a recruiter. It is not a live production tenant: this workspace has no warehouse host, the Genie space id is still a placeholder, and the promotion gates are inactive.

## What a reviewer can open

| Need | File |
| --- | --- |
| Product and rules | `README.md` |
| How to install and operate | `runbook.md` |
| How to present it | `interview-guide.md` |
| App process | `app.yaml`, `runtime/main.py` |
| Privileges | `deploy/service-principal.yaml`, `sql/security/grants.sql` |
| Read-only functions | `sql/security/functions.sql` |
| Quality | `eval/reports/comparison.json` |

## Milestones

M1 publishes Olist reviews to `retail.ai.review_insights` after translation, topic classification, and sentiment. Customer identifiers stay out of that table. Text that contains `@` is quarantined.

M2 adds `sales_trend`, `review_topics`, `reorder_list`, and `forecast_for`. Each call is a typed, read-only aggregate of at most 50 rows. Scope comes from the caller's claims.

M3 assembles those tools in a LangGraph loop on an Agent Bricks manifest. Answers cite tool rows. Review text is data. Tool-call, recursion, and response-length budgets stop a loop.

M4 scores 40 questions, eight each for sales, forecast, review, mixed, and red team. The judges are correctness, groundedness, safety, relevance, and citations.

M5 packages the app, the service principal, the read-only functions, and the monitor. A turn now reports latency and groundedness. A human rating attaches to a trace id and does not store the utterance.

## Measured quality

`python eval/run_eval.py` produced:

| Candidate | Quality | Delta vs baseline |
| --- | ---: | ---: |
| Baseline | 71.5% | — |
| Prompt revision A | 98.5% | +27.0 percentage points |
| Prompt revision B | 91.0% | +19.5 percentage points |
| Model revision | 100% | +28.5 percentage points |

Groundedness and citations are 100% on all four. The baseline correctness rate is 25% and its safety rate is 97.5%. The model revision is a deterministic router in `eval/prompts/model_revision.md`, not a hosted model. Gates in `eval/gates.yaml` remain `inactive_until_suite_authored`.

## Deployment and security

The Databricks App runs `uv run start-server` as `retail-copilot-runtime`. MLflow tracing is on. Review search is off.

The principal may execute the four functions in `sql/security/functions.sql` and insert into `retail.ops.turn_rating`. Those functions are single `SELECT` statements. They do not select customer identifiers or translated review text. `GuardedReader` rejects a write, a second statement, `retail.bronze`, and `customer_id` before a warehouse call.

## Monitoring

| Signal | Where it lives |
| --- | --- |
| MLflow traces | Tool inputs, tool outputs, and a `turn_summary` span when `RETAIL_COPILOT_MLFLOW=1` |
| Human ratings | `kind: human_rating` on the app, stored without the utterance |
| Judge scores | `eval/reports/comparison.json` |
| Latency | `monitor.latency_ms` on each response |
| Groundedness | `monitor.groundedness` on each response, 1 only when every visible number is in a successful tool row |

## Still required before a production cutover

- A Databricks account, a warehouse, and gold tables `retail.gold.sales_weekly` and `retail.gold.inventory_position`.
- A real Genie space id in `agent.toml`.
- The 30-row review certification before `RETAIL_COPILOT_REVIEW_CERTIFIED=1`.
- A human sign-off on the 40-question suite before any gate in `eval/gates.yaml` becomes blocking.
- No price, transfer, or purchase-order execution inside the agent.
