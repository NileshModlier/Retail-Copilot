# Retail Copilot

Governed retail AI agent for store, merchant, and planning questions over approved retail data.

**Status:** M5 packages a Databricks App, a least-privilege service principal, and turn monitoring. The fixture quality scores are in `eval/reports/comparison.json`. Promotion gates stay inactive. This workspace has no warehouse host, so the app has not been deployed to a live tenant.

## Purpose

Retail Copilot answers analytic and operational questions for authenticated retail staff, and it can prepare an action recommendation. Authority comes from the caller's identity and Unity Catalog, not from the conversation. The agent reads governed data through a fixed tool catalog. It does not execute price changes, transfers, purchase orders, or other writes.

## Design rules

1. The request envelope carries identity and scope. Chat text cannot widen either one.
2. Authorization is deterministic and fails closed. The model does not grant access.
3. The model calls catalog tools. It does not author SQL or choose tables.
4. Every user-visible number comes from a tool result in the same turn.
5. Cost, margin, customer-level data, employee data, and payment data stay behind explicit policy.
6. Consequential actions are proposals with evidence. Execution stays outside the agent.
7. A change to behavior starts with a contract or policy update and an evaluation case.

## Architecture

```mermaid
flowchart TB
  subgraph experience [Experience]
    Associate[Store associate and manager]
    Merchant[Merchant and planner]
    Analyst[Analyst]
  end

  subgraph runtime [Agent runtime]
    Gateway[Request gateway]
    Orchestrator[Governed orchestrator]
    Policy[Policy gate]
    Planner[Planner]
    Responder[Grounded responder]
  end

  subgraph tools [Tool plane]
    Sales[sales_trend]
    Reviews[review_topics]
    Reorder[reorder_list]
    Forecast[forecast_for]
    Search[review_search]
    Genie[genie_agent]
  end

  subgraph platform [Databricks lakehouse]
    UC[Unity Catalog]
    Gold[Gold semantic models]
    VS[Vector Search]
    Trace[MLflow traces and audit]
  end

  Associate --> Gateway
  Merchant --> Gateway
  Analyst --> Gateway
  Gateway --> Orchestrator
  Orchestrator --> Policy
  Orchestrator --> Planner
  Policy --> Sales
  Policy --> Reviews
  Policy --> Reorder
  Policy --> Forecast
  Policy --> Search
  Policy --> Genie
  Sales --> Gold
  Reviews --> Gold
  Reorder --> Gold
  Forecast --> Gold
  Search --> VS
  Genie --> Gold
  Gold --> UC
  VS --> UC
  Policy --> Responder
  Responder --> Associate
  Responder --> Merchant
  Responder --> Analyst
  Orchestrator --> Trace
  Policy --> Trace
```

The gateway builds a `RequestEnvelope` from the identity provider. The orchestrator runs the turn state machine. The planner chooses the next structured step. The policy gate allows or denies that step before any read. Tools query Unity Catalog objects or Vector Search indexes under the caller's scope. The responder returns an answer, one clarification, or a fixed refusal.

## Repository

```text
agent/     Turn loop, role policy, tool catalog, JSON contracts
sql/       Semantic metrics, plus the Olist review pipeline
search/    Index contracts, retrieval policy, and review search provisioner
eval/      Rubrics, gates, failure taxonomy, case schema
docs/      Architecture, tooling, evaluation, guardrails
tests/     Contract tests, tool tests, copilot red-team tests, the M4 harness, and deployment checks
```

| Path | What it fixes |
| --- | --- |
| `agent/loop.yaml` | Turn states, budgets, and terminal outcomes |
| `agent/policies/roles.yaml` | Role defaults and proposal rights |
| `agent/policies/decisions.yaml` | Fail-closed policy rules |
| `agent/policies/refusal-templates.yaml` | Fixed user-visible denials |
| `agent/tools/catalog.yaml` | Model-visible tool catalog |
| `agent/runtime/tools/` | Governed tool layer and its parameter guards |
| `agent/copilot/` | LangGraph turn loop, citations, and red-team gates |
| `agent.toml` | Agent Bricks bindings for UC functions, AI Search, and Genie |
| `agent/contracts/` | Envelope, planner, tool result, response, trace |
| `sql/semantic/` | Metric meaning, grain, and who may read it |
| `sql/review_insights/` | Olist load, translation, topic, sentiment, 30-row review |
| `search/review_search.py` | AI Search endpoint, Delta Sync index, and sync |
| `search/` | What may be indexed and how retrieval is filtered |
| `eval/datasets/questions.jsonl` | 40 sales, forecast, review, mixed, and red-team questions |
| `eval/run_eval.py` | Fixture run, five judges, scorecards, and the comparison |
| `sql/security/` | Read-only functions, rating table, and service-principal grants |
| `runtime/main.py` | Databricks Apps process, monitor, and human ratings |
| `eval/` | Rubrics, gates, and the measured reports |

## Start here

- [Case study](site/index.html) — conference page for the architecture, evaluation, red team, and deployment
- [Runbook](runbook.md) — install order, ratings, traces, and incidents
- [Interview guide](interview-guide.md) — how to present the system and the measured scores
- [Project completion](project-completion.md) — milestones, quality, and what is still required for a live cutover

## Deployment and monitoring

`app.yaml` starts the agent runtime as the Databricks Apps service principal `retail-copilot-runtime`. That principal can execute four read-only Unity Catalog functions and insert a rating. It cannot modify gold or read bronze. The grant script is `sql/security/grants.sql`.

Each response carries `monitor.latency_ms` and `monitor.groundedness`. MLflow spans are enabled in the app spec. Human ratings use `kind: human_rating` and do not store the utterance. Offline judge scores stay in `eval/reports/comparison.json`.

On that fixture the baseline scores 71.5%, prompt revision A 98.5%, prompt revision B 91.0%, and the deterministic model revision 100%. Groundedness and citations are 100% for all four. Those figures are regenerated by `python eval/run_eval.py`. They are not a promotion sign-off.

## Documentation

- [Agent architecture](docs/agent-architecture.md) — runtime, decisions, grounding, traces
- [Tooling strategy](docs/tooling-strategy.md) — tools, semantic layer, search
- [Evaluation strategy](docs/evaluation-strategy.md) — suites, rubrics, gates
- [Guardrails](docs/guardrails.md) — threat model and control layers
- [Review intelligence](docs/review-intelligence.md) — M1 enrichment, human review, and search

## Target platform

The agent runtime is intended for Databricks. Unity Catalog is the authorization boundary for tables and indexes. A SQL warehouse serves the semantic layer and the review enrichment functions. Vector Search serves the review index and, later, the catalog and knowledge indexes. Model serving hosts the planner. MLflow stores traces. `search/review_search.py` provisions the review endpoint and Delta Sync index when workspace credentials are available.

## Working agreement

Contracts in this repository are normative for later code. A tool, metric, role, or refusal that is not specified here is out of scope until it is added here first. Illustrative cases in `eval/examples.yaml` show the case shape; they are not a scored baseline.

## Before a live cutover

Follow `runbook.md`. A reviewer still has to approve the 40-question suite before any promotion gate turns on. Replace `REPLACE_WITH_GENIE_SPACE_ID` in `agent.toml`, and set `RETAIL_COPILOT_REVIEW_CERTIFIED=1` only after the 30-row review passes. Proposal execution, intraday sales, and additional languages stay out of scope.
