# Retail Copilot: Portfolio Summary

**A governed retail agent framework: deterministic authorization around a LangGraph tool loop, typed read-only tools over Unity Catalog, AI Functions review enrichment, an AI Search index, a grounding guard, and a Databricks Apps package built with the Agent Bricks CLI**

> **Evidence boundary.** Built and tested locally in Python: 49 unit tests pass, and the 40-question evaluation reproduces. **The planner is a keyword router, not a language model**, so the 100% fixture score is a rule-set score, and it falls to 81.5% on reworded questions. **Nothing has run on Databricks**: the SQL, search index, Genie binding, and app are defined, not deployed. Measured on 29 November 2026.

---

## The problem

Retail staff need quick answers about sales, stock, forecasts, and customer complaints, from data most of them can't query. A chat assistant can help only if it never shows someone data outside their role or stores, never invents a number, and never acts on its own.

## What I built

| Part | What it does |
| --- | --- |
| Contracts first | Loop states and budgets, five roles, 28 policy rules, a 13-tool catalog, 17 metrics with access classes, JSON schemas, fixed refusal texts |
| LangGraph turn loop | Receive, plan, authorize, execute, guard. Budgets on steps, calls, repeats, and length |
| Governed tools | Four typed, read-only aggregates. Closed arguments, scope from the caller's claims, 50-row cap, results scanned for personal data |
| Grounding guard | An answer passes only if its numbers come from this turn's tool rows and every claim cites a tool call |
| Review intelligence | Olist reviews translated, topic-classified, and scored with Databricks AI Functions, with quarantine and a human certification gate |
| AI Search | A Delta Sync index on the enriched reviews, kept dark until a person certifies the enrichment |
| Evaluation | 40 questions, five judges, four candidate planners, a reproducible comparison report |
| Deployment package | Databricks App, Agent Bricks manifest, four owner-rights UC functions, `EXECUTE`-only grants for the app's service principal |

```mermaid
flowchart LR
  Q[Question] --> S[Input screen]
  S --> P[Planner]
  P --> A[Authorize<br/>deterministic]
  A --> T[Read-only tools<br/>scope from claims]
  T --> P
  P --> G[Grounding guard]
  G --> R[Answer with citations<br/>or fixed refusal]
```

## Design choices worth discussing

1. **The model never holds authority.** Identity comes from the request, authorization is code, and every tool call passes one gate.
2. **No model-written SQL.** Tools take typed parameters and render one grouped `SELECT`.
3. **Denied, invalid, and empty are different results**, so evaluation can tell a refusal from an honest zero.
4. **Retrieved text is data.** A poisoned review can't trigger a tool.
5. **Least privilege on Databricks.** The app can execute four functions and insert a rating, nothing else.

## Evidence

| Claim | Evidence |
| --- | --- |
| Authorization, scope, budgets, guard, refusals | 49 unit tests, **Run** |
| Fixture quality | 71.5% baseline to 100% best rule set, **Run**, reproduced exactly |
| Quality on new wording | 81.5% best, correctness 62.5%, **Reproduced** |
| Works on Databricks | **Not shown.** Defined only |

## What my own review found

| Finding | Why it matters |
| --- | --- |
| **F1** No language model | The "prompt revisions" are Python rules. It's an agent framework waiting for a model |
| **F2** The app couldn't answer anything as written | No role from the request context, no data reader, and it won't start with the placeholder Genie id |
| **F3** Two tool implementations that don't meet | The Python SQL and the UC functions take different parameters and return different columns |
| **F4** Roles live only in Python | The functions and the Genie fallback don't enforce them. A store associate got another store's margin through Genie in a reproduction |
| **F5** The score doesn't generalize | 100% on the fixture, 81.5% on reworded questions |

All 21 findings, with a sprint plan, are in [PROJECT_COMPLETION](PROJECT_COMPLETION.md).

## Skills shown

| Area | Shown by |
| --- | --- |
| Agent design | LangGraph state machine, budgets, structured planner contract, one orchestrator by decision |
| AI safety and governance | Deterministic authorization, fail-closed defaults, refusal templates, injection-inert retrieval, least privilege |
| Databricks | Unity Catalog functions and grants, AI Functions, AI Search Delta Sync, Genie Agent, Apps, Agent Bricks |
| Evaluation | Deterministic judges, failure taxonomy, candidate comparison, a held-out stress test |
| Engineering judgement | Starting the real runtime to find the identity gap, and showing where the evaluation overfits |

## Links

[README](README.md) · [AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md) · [GUARDRAILS](GUARDRAILS.md) · [EVALUATION_FRAMEWORK](EVALUATION_FRAMEWORK.md) · [INTERVIEW_GUIDE](INTERVIEW_GUIDE.md) · [GitHub](https://github.com/NileshModlier)
