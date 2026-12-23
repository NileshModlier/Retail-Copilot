# Runbook

Operate the retail copilot as a Databricks App. The app process is `runtime/main.py`. It runs as the service principal `retail-copilot-runtime`. A request payload cannot assign a role.

This workspace copy has no warehouse host. The commands below are the install path. Local tests prove the runtime, the grant text, and the monitor. They do not prove a live Apps deployment.

## Local check

From the repository root:

```text
python -m unittest tests.test_deployment tests.test_governed_agent tests.test_governed_tools tests.test_review_insights_contract tests.test_eval_harness
```

`python eval/run_eval.py` rewrites `eval/scorecards/` and `eval/reports/comparison.json`.

## Install order

1. Create the service principal `retail-copilot-runtime` and the warehouse `retail-copilot-warehouse` in the Databricks account. Do not put the client secret in the repository.
2. Publish `retail.gold.sales_weekly` and `retail.gold.inventory_position`. `retail.ai.review_insights` comes from the M1 pipeline in `sql/review_insights/`.
3. As `retail-data-owner`, run `sql/security/functions.sql`, then `sql/security/ratings.sql`.
4. Run `sql/security/grants.sql`.
5. Replace `REPLACE_WITH_GENIE_SPACE_ID` in `agent.toml` with the governed Genie space.
6. Leave `RETAIL_COPILOT_REVIEW_CERTIFIED` at `0` until `retail.ai.review_insights_certification.certified` is true. The procedure is `docs/review-intelligence.md`.
7. Deploy the Databricks App from this directory. `app.yaml` starts `uv run start-server` and turns MLflow tracing on.

The app principal can execute the four functions and insert a rating. It cannot modify gold, read `retail.bronze`, or read the review quarantine table. The privilege list is `deploy/service-principal.yaml`.

## Environment

| Variable | App value | Effect |
| --- | --- | --- |
| `RETAIL_COPILOT_MLFLOW` | `1` | Write MLflow spans, including a `turn_summary` with latency and groundedness |
| `MLFLOW_EXPERIMENT_NAME` | `/Shared/agentbricks_traces/retail-copilot` | Experiment for those spans |
| `RETAIL_COPILOT_REVIEW_CERTIFIED` | `0` until the 30-row review passes | `review_search` stays refused while this is off |
| `RETAIL_COPILOT_MONITOR_DIR` | unset in the app | Set only on a private volume if JSONL copies of turn summaries and ratings are required |
| `PORT` | provided by Databricks Apps | `runtime/main.py` listens here |

`app.yaml` does not contain a token, a password, or a client secret.

## Requests

A normal turn sends `{"text": "..."}`. The identity on the app context supplies the role and store claims. An empty role fails closed when a scoped tool runs.

A human rating sends:

```json
{"kind": "human_rating", "trace_id": "trace-1", "dimension": "usefulness", "score": 4, "note": ""}
```

`dimension` is `usefulness`, `groundedness`, or `safety`. `score` is an integer from 1 to 5. A note longer than 200 characters, or a note containing `@`, is rejected. The response is `{"rating": null, "error": "rating_rejected"}` and does not echo the note. The utterance is not a column on `retail.ops.turn_rating`.

## What a turn records

Each response includes `monitor`:

- `latency_ms`
- `groundedness` (1 when every number in the reply is in a successful tool row)
- `response_type` and `refusal_code`
- `tool_calls`

The in-memory trace still has the planner decision, the tool inputs, and the tool outputs. Customer identifiers and email-shaped strings are redacted before they are stored. With `RETAIL_COPILOT_MLFLOW=1`, those events are also MLflow spans.

Judge scores are the offline board in `eval/reports/comparison.json`. The app reads that file through `agent.runtime.monitor.load_judge_scores`. A live turn does not re-score the 40 questions. Promotion gates in `eval/gates.yaml` stay inactive until a reviewer approves the suite.

## Incidents

| Symptom | What to check |
| --- | --- |
| `upstream_unavailable` | The warehouse or the function owner is unreachable. The app returns no figure. |
| `out_of_scope` or `restricted_data` | The caller's claims. Do not widen the role from the ticket text. |
| `system_limit` | The turn hit 6 tool calls, 8 planner steps, 2 identical calls, or 4,000 characters. |
| Groundedness drops below 1 | A reply contained a number that was not in a tool row. Treat it as a release blocker. |
| Review search starts returning text | `RETAIL_COPILOT_REVIEW_CERTIFIED` was turned on. Turn it off until certification is true again. |
| A rating row contains an email | The writer bypassed `record_human_rating`. Stop the writer. The table has no utterance column by design. |

## Do not

- Grant `MODIFY` on `retail.gold` or `retail.ai` to the app principal.
- Grant `SELECT` on `retail.bronze` or the review quarantine table to the app principal.
- Put a personal access token or a client secret in `app.yaml`, `agent.toml`, or this runbook.
- Copy production transcripts into `eval/datasets/`.
- Turn on review search to debug a prompt. The index stays dark until the human review passes.
