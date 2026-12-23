# Monitoring

**What each turn records, what reaches MLflow, how human ratings work, what was found when tracing was switched on, and the monitoring a live copilot would need**

> **Evidence boundary.** The monitor and trace code is **specified** in [monitor.py](agent/runtime/monitor.py) and [trace.py](agent/copilot/trace.py) and covered by deployment tests **run** on 29 November 2026. Section 3 was **reproduced** by running one turn with `RETAIL_COPILOT_MLFLOW=1` against MLflow 3.18.0 and a local tracking store. No trace has been written to a Databricks experiment, and no rating table exists.

---

## 1. What a turn returns

Every response from `handle_invocation` carries a `monitor` block, built by `observe_turn`:

| Field | Meaning |
| --- | --- |
| `trace_id`, `turn_id` | From the session id, or the request body, or the literal `"trace"` and `"turn"` |
| `latency_ms` | Wall time of the turn |
| `groundedness` | 1 when every number in the reply is in a successful tool row, else 0. Refusals with no number score 1 |
| `response_type`, `refusal_code` | Answer, clarification, or refusal, and why |
| `tool_calls` | Number of executed tools |
| `judge_source` | `eval/reports/comparison.json`, the offline scores |

With `RETAIL_COPILOT_MONITOR_DIR` set, the same record is appended to `turns.jsonl`. With `RETAIL_COPILOT_MLFLOW=1`, a `turn_summary` span is written.

The runbook treats a groundedness drop below 1 as a release blocker. That's a good rule, with a caveat: groundedness shares the guard's blind spot, so a fabricated number that matches a date or store id still scores 1 ([AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md#5-grounding), F6).

## 2. The in-memory trace

`TurnTrace.record` appends one event per step: `input_screen`, `planner_decision`, `authorization_decision`, `tool_called`, `budget_stop`, `output_checked`. Each event holds `inputs` and `outputs`, redacted by `redact`, which replaces dictionary keys named like PII fields and any string containing `@`.

## 3. Switching tracing on

**[F9](PROJECT_COMPLETION.md#5-findings) (Medium).** Reproduced with a store associate asking *"My cell is 555-0100. What were net sales last week?"*:

| Observation | Detail |
| --- | --- |
| **7 MLflow traces for one turn** | `input_screen`, two `planner_decision`, `authorization_decision`, `tool_called`, `output_checked`, `turn_summary`, each its own trace with one span. `mlflow.start_span` opens a new trace when no span is active, and nothing opens a parent |
| The app's trace id isn't on them | Only `turn_summary` carries `"session-42"`, as an input. The others can't be grouped by turn |
| Ratings can't join traces | A rating stores the app's trace id, which isn't an MLflow trace id |
| The utterance is stored | `input_screen` holds the full text, including the phone number. Only `@` strings are redacted |
| Tool rows are stored | `tool_called` outputs include every returned row |
| The trace contract isn't followed | All 241 events from the 40 evaluation turns fail [trace-event.schema.json](agent/contracts/trace-event.schema.json): no `event_id`, `at`, `principal_id`, or `role`, event types outside the enum, raw `inputs` instead of `arguments_hash` |

The runbook's statement that "customer identifiers and email-shaped strings are redacted" is accurate. It just doesn't cover phone numbers, names, or anything else a person types.

Fix:

1. Open one root span per turn (`databricks_agentkit.start_trace`, or `mlflow.start_span("turn")` around `app.invoke`) and tag it with the session and a hashed principal, so the events become child spans.
2. Call the Agent Bricks `configure_tracing()` at start-up so the deployment's tracing settings apply.
3. Store `arguments_hash` and row counts, as the schema says, not raw text and rows. Keep raw values only behind a short retention and a separate grant.
4. Return the MLflow trace id to the client, and rate against that.

## 4. Human ratings

A client sends `{"kind": "human_rating", "trace_id": ..., "dimension": ..., "score": ..., "note": ...}`. `record_human_rating` accepts `usefulness`, `groundedness`, or `safety`, an integer from 1 to 5, and a note of at most 200 characters with no `@`. The utterance is never stored, and a rejected note isn't echoed. The target table `retail.ops.turn_rating` has no utterance column, and only `retail-copilot-reviewers` may read it.

**[F21](PROJECT_COMPLETION.md#5-findings) (Low).**

| Gap | Effect |
| --- | --- |
| Any caller can rate | No check that the caller is a reviewer |
| Any trace id is accepted | No check that the trace exists, or that it belongs to the caller |
| Sessionless turns share a trace id | Without a session id or a body `trace_id`, every turn is `"trace"` |
| Clients can choose the trace id | A body `trace_id` is used when there's no session |
| Ratings aren't stored in the app | `_append` writes JSONL only when `RETAIL_COPILOT_MONITOR_DIR` is set, which `app.yaml` leaves unset, and nothing inserts into `retail.ops.turn_rating`. The rating is acknowledged and then lost |

## 5. Offline judge scores

`load_judge_scores` reads `eval/reports/comparison.json` so the app can show the last offline evaluation. A live turn isn't re-scored. That's honest, but the scores describe the fixture, not production traffic ([EVALUATION_FRAMEWORK](EVALUATION_FRAMEWORK.md)).

## 6. What a live copilot needs

```mermaid
flowchart LR
  T[Turn] --> TR[One MLflow trace<br/>child span per step]
  TR --> EXP[(Experiment in UC)]
  EXP --> SC[Scheduled scorers<br/>groundedness, safety,<br/>routing]
  EXP --> HR[Sampled human review]
  HR --> RT[(turn_rating)]
  SC --> DB[Dashboard and alerts]
  RT --> DB
  DB --> OWN[Named owner]
```

| Signal | Alert when |
| --- | --- |
| Refusal rate by code | `out_of_role` above a few percent (identity mapping broken), `upstream_unavailable` above 1% |
| Groundedness | Any 0, once the guard is fixed |
| Tool error rate and latency p95 | Above the service objective |
| Genie fallback share | Rising, since Genie is the least governed path |
| Human usefulness | Weekly mean below target |
| Cost per turn | Model and warehouse spend once a model is added |

MLflow 3 on Databricks can run evaluation scorers on logged traces, which would turn the offline judges into production monitors. The app already collects the human ratings needed to calibrate them.

## 7. Related documents

[EVALUATION_FRAMEWORK](EVALUATION_FRAMEWORK.md) · [DEPLOYMENT_GUIDE](DEPLOYMENT_GUIDE.md) · [GUARDRAILS](GUARDRAILS.md) · Repository: [runbook](runbook.md), [monitor tests](tests/test_deployment.py)
