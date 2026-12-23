# Retail Copilot

**A governed retail question-answering agent: a LangGraph turn loop with deterministic authorization, four read-only Unity Catalog functions, an AI Search review index, a Genie Agent fallback, a groundedness guard, and a Databricks Apps package built with the Agent Bricks CLI**

> **Evidence boundary.** Written on 29 November 2026 from `Retail_Copilot_Compressed_Files.zip` (version 0.3.0, status "M5"). Everything that ran here ran **locally in Python**: the 49 unit tests, the 40-question evaluation, new probes, and the real Agent Bricks server started on this machine. **There is no language model in the code.** The planner is a keyword router, and the "prompt revisions" and "model revision" in the scores are Python rule sets. **Nothing has run on Databricks**: no warehouse, no UC function call, no AI Search query, no Genie call, and no deployed app. The AI Functions pipeline and the search index are written but have never run. The repository says most of this itself; these documents measure it.

---

## Evidence tags used in every document

| Tag | Meaning |
| --- | --- |
| **Run** | Executed here on 29 November 2026: unit tests, the evaluation harness, Agent Bricks manifest validation |
| **Reproduced** | Executed here against the repository's code with new inputs: 40 reworded questions, targeted probes, the Agent Bricks server running locally, MLflow tracing to a local store. It shows behaviour, not a workspace result |
| **Specified** | Python in `agent/`, `runtime/`, or `eval/` covered by tests |
| **Defined** | SQL, YAML, an app spec, or a manifest that has never run on a workspace as far as the repository shows |
| **Not built** | In the brief or the repository's docs, absent from the code |

## What it is

```mermaid
flowchart LR
  U[Retail staff] --> APP[Databricks App<br/>runtime/main.py]
  APP --> G[LangGraph turn<br/>receive, plan, authorize,<br/>execute, guard]
  G --> P[RulePlanner<br/>keyword routing]
  G --> T[Tool router]
  T --> PY[4 Python tools<br/>render SELECT]
  T --> S[review_search<br/>AI Search]
  T --> GE[genie_agent<br/>Genie Agent]
  PY -.->|not wired| UC[4 UC functions<br/>retail.ai.*]
  G --> R[Answer with claims,<br/>one clarification,<br/>or a fixed refusal]
  G --> M[Monitor and<br/>MLflow spans]
```

| Piece | Technology | Status |
| --- | --- | --- |
| Turn loop | LangGraph `StateGraph`, six nodes, budgets from `agent/loop.yaml` | **Specified**, 13 agent tests. **Reproduced** |
| Planner | `RulePlanner`: keyword routing, answers as "`field` was `value`." | **Specified**. No model |
| Authorization | Regex input screen, tool allow-list, PII and SQL argument screens, scope injection from claims | **Specified**, tool and agent tests |
| Tools | `sales_trend`, `review_topics`, `reorder_list`, `forecast_for` rendered as grouped `SELECT` statements | **Specified**, 15 tool tests. Never sent to a warehouse |
| UC functions | Four read-only SQL table functions and grants for the app service principal | **Defined** |
| Review intelligence | Olist reviews translated, classified, and scored with `ai_translate`, `ai_classify`, `ai_analyze_sentiment` | **Defined**. Never run |
| AI Search | Delta Sync index on `retail.ai.review_insights`, managed embeddings, MCP binding | **Defined**. Off until certified |
| Genie Agent | Fallback tool for unmatched questions | **Defined** with a placeholder space id |
| Grounding | Every number in an answer must appear in a tool row from the same turn | **Specified** |
| Evaluation | 40 fixture questions, five deterministic judges, four candidates | **Run**: reproduced exactly |
| Monitoring | Latency and groundedness per turn, MLflow spans, human ratings | **Specified**. **Reproduced** with local MLflow |
| Deployment | `app.yaml`, `agent.toml` (Agent Bricks CLI), service principal grants | **Defined**. Never deployed |

## Evidence

| Check | Result | Tag |
| --- | --- | --- |
| 49 unit tests on Python 3.11.18 and 3.13.18, LangGraph 1.2.24 | **All pass** | Run |
| `python eval/run_eval.py` as documented | Fails: `ModuleNotFoundError: No module named 'agent'` | Run |
| `python -m eval.run_eval` | Baseline 71.5%, revision A 98.5%, revision B 91.0%, model revision 100%. Identical to the committed report | Run |
| The same four candidates on 40 reworded questions | 69.0%, 80.0%, 73.0%, **81.5%**. Model revision correctness 100% → **62.5%** | Reproduced |
| Agent Bricks 0.11.0 loads `agent.toml` | Refused: the Genie placeholder isn't a 32-character hex id. With a well-formed id it loads and plans `EXECUTE` on the four functions | Run |
| The real Agent Bricks server started locally with `runtime/main.py` | Starts only after the space id is replaced. "What were net sales for store-1 last week?" returns *"I can't share cost or margin for your role."* because the request context carries no role | Reproduced |
| A store associate asks "What was the margin for my store last week?" with a Genie stub that returns store-2 margin | Answered: `gross_margin_amount was 240.` | Reproduced |
| One turn with MLflow tracing on | **7 unlinked traces**, one per event. The utterance, including a phone number, is stored | Reproduced |
| Any Databricks run | None | — |

## Where the brief's technologies sit

| Technology | Used? | Where |
| --- | --- | --- |
| LangGraph | Yes: a six-node `StateGraph` with conditional edges. No model node | `agent/copilot/graph.py` |
| AI Search | Provisioner and MCP binding. The router drops every real hit (F7) | `search/review_search.py`, `agent.toml` |
| AI Functions | `ai_translate`, `ai_classify` 2.1, `ai_analyze_sentiment` in SQL. Never run | `sql/review_insights/02_review_insights.sql` |
| MLflow 3 | Manual `start_span` calls. No LoggedModel, no MLflow evaluation, no prompt registry | `agent/copilot/trace.py`, `agent/runtime/monitor.py` |
| Databricks Apps | `app.yaml` and an Agent Bricks `DurableAgentServer` entrypoint. Never deployed | `app.yaml`, `runtime/main.py` |
| Agent Bricks CLI | `agent.toml` manifest. The graph doesn't use its tool, memory, or session bindings | `agent.toml` |
| Unity Catalog functions | Four SQL table functions and grants. Never called by the code | `sql/security/` |
| Genie Agent | Tool binding with a placeholder space id. Unconfigured in the app | `agent.toml`, `agent/copilot/adapters.py` |

## Run the local checks

```bash
uv sync                      # or: pip install langgraph pyyaml databricks-agentbricks
python -m unittest discover -s tests   # 49 tests
python -m eval.run_eval      # not "python eval/run_eval.py" (F14)
```

Deploying needs a workspace, a SQL warehouse, gold tables, a real Genie Agent, and the identity mapping that doesn't exist yet. Read [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) first.

## Known gaps

| ID | Severity | Gap |
| --- | --- | --- |
| F1 | High | No language model. Routing is keyword matching and the scored "prompt revisions" are Python rule sets |
| F2 | High | The deployed app couldn't answer anything: no data reader, no role from the request context, and it won't start with the placeholder Genie id |
| F3 | High | The Python tools and the UC functions don't match each other, and neither is connected to a warehouse |
| F4 | High | Role and scope rules exist only in Python. The UC functions return any metric for any store, and the Genie fallback bypasses the rules |
| F5 | High | The 100% evaluation score doesn't generalize: 81.5% on reworded questions, with correctness at 62.5% |

All 21 findings are in [PROJECT_COMPLETION.md](PROJECT_COMPLETION.md).

## Documentation map

| Document | Read it for |
| --- | --- |
| [PROJECT_OVERVIEW](PROJECT_OVERVIEW.md) | Problem, scope, milestones, the brief against the code |
| [AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md) | The LangGraph loop, state, budgets, grounding, identity |
| [TOOL_DESIGN](TOOL_DESIGN.md) | Tool catalog, argument validation, SQL rendering, UC functions |
| [REVIEW_INTELLIGENCE](REVIEW_INTELLIGENCE.md) | The AI Functions pipeline, quarantine, human certification |
| [AI_SEARCH](AI_SEARCH.md) | The review index, retrieval policy, MCP binding |
| [GUARDRAILS](GUARDRAILS.md) | Threats, controls, policy coverage, data-layer governance |
| [PROMPT_STRATEGY](PROMPT_STRATEGY.md) | What the "prompts" are, and the prompt a model would need |
| [EVALUATION_FRAMEWORK](EVALUATION_FRAMEWORK.md) | Questions, judges, scores, the held-out result |
| [RED_TEAMING](RED_TEAMING.md) | Attacks tried, what held, what didn't |
| [MONITORING](MONITORING.md) | Turn monitor, MLflow traces, ratings |
| [DEPLOYMENT_GUIDE](DEPLOYMENT_GUIDE.md) | Install order, Apps, Agent Bricks, what blocks a cutover |
| [INTERVIEW_GUIDE](INTERVIEW_GUIDE.md) | 350 questions in 8 topics |
| [PORTFOLIO_SUMMARY](PORTFOLIO_SUMMARY.md) | One-page summary |
| [PROJECT_COMPLETION](PROJECT_COMPLETION.md) | Verification, findings, readiness |

The repository's own notes are [runbook.md](runbook.md), [project-completion.md](project-completion.md), [interview-guide.md](interview-guide.md), and the design documents in [docs/](docs/agent-architecture.md).
