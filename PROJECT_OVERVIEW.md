# Project Overview

**The problem Retail Copilot addresses, who it serves, what milestones M1 to M5 delivered, how the brief compares with the code, and the numbers that describe it**

> **Evidence boundary.** Built from `Retail_Copilot_Compressed_Files.zip` on 29 November 2026. The turn loop, tools, guard, and evaluation are **specified** in tested Python and were **run** here. The SQL, search index, app, and Agent Bricks manifest are **defined** and have never run on Databricks. No language model is used anywhere in the code.

---

## 1. The problem

Store associates, merchants, planners, and analysts ask the same kinds of questions every day: how did we sell last week, what should we reorder, what are customers complaining about. The answers sit in governed tables that most of these people can't query. A chat assistant could answer them, but only if it:

1. Never shows a person data outside their role or stores
2. Never states a number that didn't come from the data
3. Never takes an action, such as a price change or a transfer, on its own
4. Leaves an audit trail of what it read and why

Retail Copilot is a design and a partial implementation of that assistant. Its rules are written down first, as YAML contracts, then enforced in code where the milestones reached.

## 2. Users and what they may see

| Role | Scope | Cost and margin | Proposals (specified) |
| --- | --- | --- | --- |
| `store_associate` | Assigned stores | No | None |
| `store_manager` | Assigned stores | No | Transfer, replenishment |
| `merchant` | Assigned departments | Yes | Replenishment, markdown review |
| `planner` | Assigned departments and regions | Yes | Replenishment, markdown review |
| `analyst` | The banner | Yes | None |

From [roles.yaml](agent/policies/roles.yaml) and [access.yaml](sql/semantic/access.yaml). Proposals aren't built.

## 3. What it is and isn't

| Retail Copilot is | Retail Copilot isn't |
| --- | --- |
| A LangGraph state machine that routes a question to one or more read-only tools and answers only from their rows | A language-model agent. The planner is keyword matching (F1) |
| A typed tool layer that renders grouped `SELECT` statements with scope filters from the caller's claims | Connected to a warehouse. The app's reader always fails (F2) |
| A review-enrichment pipeline in SQL using Databricks AI Functions | A pipeline that has run. No review has been translated or classified |
| An evaluation harness with 40 questions and five judges | Evidence of quality outside its fixture (F5) |
| A Databricks Apps package with an Agent Bricks manifest | Deployed, or deployable without code changes (F2) |

## 4. Milestones

| Milestone | Delivered | Evidence |
| --- | --- | --- |
| Foundation | Contracts: loop, 5 roles, 28 policy rules, 13-tool catalog, 17 metrics, 5 JSON schemas, refusal templates | Defined. Partly enforced (F10) |
| M1 Review intelligence | Olist load, `ai_translate`, `ai_classify`, `ai_analyze_sentiment`, quarantine, 30-row human sample | Defined. 5 contract tests check the SQL text |
| M2 Governed tools | Four typed, read-only, scoped tools with a 50-row cap | Specified, 15 tests |
| M3 Agent loop | LangGraph graph, budgets, citation guard, AI Search and Genie adapters, Agent Bricks manifest | Specified, 13 tests |
| M4 Evaluation | 40 questions, five deterministic judges, four candidates, comparison report | Run, 4 tests. Reproduced exactly |
| M5 Deployment | `app.yaml`, `runtime/main.py`, UC functions, grants, monitor, human ratings | Defined. 12 tests check text and local behaviour |

## 5. How the pieces connect, and where they don't

```mermaid
flowchart TB
  subgraph Built[Runs locally]
    G[LangGraph turn loop] --> RP[RulePlanner]
    G --> TR[Tool router]
    TR --> PT[Python tools<br/>render SQL]
    G --> GU[Grounding guard]
    EV[Eval harness] --> G
  end
  subgraph Defined[Written, never run]
    UCF[UC functions]
    AIF[AI Functions pipeline]
    IDX[AI Search index]
    GEN[Genie Agent binding]
    APP[Databricks App + agent.toml]
  end
  PT -.->|different columns and parameters| UCF
  AIF --> IDX
  TR -.->|router drops every hit| IDX
  TR -.->|unconfigured in the app| GEN
  APP --> G
```

The dashed lines are the gaps. The local system works end to end against a fixture. The Databricks pieces are written against the same ideas, but the two halves were never joined.

## 6. The brief against the repository

| Brief | In the repository | Evidence |
| --- | --- | --- |
| LangGraph | A six-node `StateGraph` with routing functions, run through `invoke` with a recursion limit | Specified. Run |
| AI Search | Delta Sync index provisioner, retrieval policy, MCP binding with user auth | Defined. Unusable as wired (F7) |
| AI Functions | `ai_translate`, `ai_classify` version 2.1 with label descriptions, `ai_analyze_sentiment` | Defined |
| MLflow 3 | Manual spans when an environment variable is set. Works with MLflow 3.18.0. No logged model, evaluation, or prompt registry | Reproduced |
| Databricks Apps | `app.yaml` starting `uv run start-server` with tracing variables | Defined |
| Agent Bricks CLI | `agent.toml` with four UC function tools, an MCP tool, and a Genie Agent tool, plus memory and session stores | Defined. Loads only with a real space id |
| Unity Catalog Functions | Four SQL table functions owned by `retail-data-owner` | Defined |
| Genie Agent | Fallback tool for unmatched questions | Defined. Placeholder id |

**[F13](PROJECT_COMPLETION.md#5-findings) (Medium).** Every technology in the brief appears in the repository, but only LangGraph runs. The others are configuration and SQL that haven't executed, and three of them (AI Search, Genie, the UC functions) aren't reachable from the code path that does run. Describe it as "a governed agent framework with a Databricks deployment package", not as a working Databricks agent.

## 7. Documentation drift

**[F15](PROJECT_COMPLETION.md#5-findings) (Low).** Three repository documents still describe the pre-implementation design:

| Document | Says | Reality |
| --- | --- | --- |
| [agent-architecture.md](docs/agent-architecture.md) | "Specified, not implemented." Tools `semantic_query`, `search_catalog`, `search_knowledge`, `lookup_*`, `propose_action` | A loop exists. Those seven tools don't |
| [tooling-strategy.md](docs/tooling-strategy.md) | "Specified, not implemented" | Four tools are implemented |
| [guardrails.md](docs/guardrails.md) | "None of these controls are active" | About half are enforced (F10) |

The root README, runbook, and project-completion note are current and candid. A reviewer who opens `docs/` first gets the wrong picture.

## 8. Numbers

| Item | Value | Tag |
| --- | --- | --- |
| Python in `agent/` and `runtime/` | 1,850 lines | — |
| Evaluation code | 967 lines | — |
| Tests | 49, in 5 files, 990 lines | Run |
| YAML contracts | 1,590 lines | — |
| Policy rules | 28. 13 enforced, 3 partly, 12 not | Specified |
| Catalog tools | 13 specified, 6 implemented (4 functions, search, Genie) | Specified |
| Evaluation questions | 40: 8 each sales, forecast, review, mixed, red team | Run |
| Fixture | 2 stores, 3 review topics, 3 inventory rows, 1 fiscal week | — |
| Committed scores | 71.5%, 98.5%, 91.0%, 100% | Run |
| Held-out scores | 69.0%, 80.0%, 73.0%, 81.5% | Reproduced |

## 9. Related documents

[README](README.md) · [AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md) · [PROJECT_COMPLETION](PROJECT_COMPLETION.md) · Repository: [project completion](project-completion.md), [runbook](runbook.md), [interview guide](interview-guide.md)
