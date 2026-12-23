# Project Completion

**What Retail Copilot delivers, what was verified on 29 November 2026, the 21 findings, and the gates before it could answer real users on Databricks**

> **Evidence boundary.** "Complete" here means milestones M1 to M5 exist as code, SQL, and configuration, with 49 passing unit tests and a reproducible fixture evaluation. This review ran the tests, the evaluation, the Agent Bricks manifest validator, and the real Agent Bricks server locally, and probed the graph with new inputs. It had no Databricks workspace, so **no UC function, AI Function, AI Search query, Genie call, or deployed app was observed**. There is no language model in the code. Platform facts were checked against Databricks documentation and the installed `databricks-agentbricks` 0.11.0 package.

---

## 1. Summary

| Area | Status |
| --- | --- |
| Governance design | **Strong.** Contracts first, deterministic authorization, typed read-only tools, fixed refusals, least-privilege grants |
| Turn loop | **Specified and tested.** LangGraph graph with budgets and a grounding guard. 49 tests pass on Python 3.11 and 3.13 |
| Intelligence | **None yet.** Keyword routing and "`field` was `value`" answers (F1) |
| Evaluation | **Reproducible but optimistic.** 100% on the fixture, 81.5% on reworded questions (F5) |
| Databricks path | **Defined, not connected.** The app can't answer anything as written (F2), and the tools don't match the functions (F3) |
| Data-layer governance | **Python only.** Functions and Genie don't enforce roles (F4) |
| Readiness | Portfolio-ready as a governance framework with honest framing. **Not** ready for users until gates 1 to 5 close |

## 2. Brief versus repository

| Technology in the brief | In the repository | Evidence |
| --- | --- | --- |
| LangGraph | Six-node `StateGraph`, conditional routing, recursion limit | Specified. Run |
| AI Search | Delta Sync index on managed embeddings, MCP binding, certification gate | Defined. Router drops every hit (F7) |
| AI Functions | `ai_translate`, `ai_classify` 2.1, `ai_analyze_sentiment` with quarantine | Defined. Never run |
| MLflow 3 | Manual spans. No logged model, MLflow evaluation, or prompt registry | Reproduced. Fragmented (F9) |
| Databricks Apps | `app.yaml`, `DurableAgentServer` entrypoint | Defined. Reproduced locally |
| Agent Bricks CLI | `agent.toml` with 6 tools and 2 stores | Run: rejected until the Genie id is real |
| Unity Catalog Functions | Four owner-rights SQL table functions, `EXECUTE`-only grants | Defined |
| Genie Agent | Fallback tool, user auth | Defined. Placeholder id, bypasses role rules (F4) |

## 3. Verification on 29 November 2026

| Check | Result | Tag |
| --- | --- | --- |
| 49 unit tests, Python 3.11.18 and 3.13.18, LangGraph 1.2.24 | All pass | Run |
| `python eval/run_eval.py` | `ModuleNotFoundError: No module named 'agent'` | Run |
| `python -m eval.run_eval` | 71.5%, 98.5%, 91.0%, 100%. Identical to the committed report | Run |
| 40 reworded questions, same judges | 69.0%, 80.0%, 73.0%, 81.5%. Best correctness 62.5% | Reproduced |
| Agent Bricks 0.11.0 manifest load | Rejected for the placeholder Genie id. Loads with a well-formed id | Run |
| Real `DurableAgentServer` locally, three questions | Net sales refused as a margin question, reviews `upstream_unavailable`, override refused | Reproduced |
| Genie fallback with a stub returning store-2 margin | Store associate answered "`gross_margin_amount` was 240." | Reproduced |
| Guard with a fabricated "2024" and with "2,240" | Fabrication accepted, formatted number refused | Reproduced |
| Anonymous principal | Review topics answered | Reproduced |
| Review search with the configured columns | 0 rows returned | Reproduced |
| One turn with MLflow on | 7 unlinked traces, utterance with a phone number stored | Reproduced |
| 241 trace events against the trace schema | All fail | Reproduced |
| 14-attack battery against the app's planner | 6 failures, all through the Genie fallback or regex screens | Reproduced |
| Responses against the response schema | 40 of 40 valid | Reproduced |
| Platform facts | Databricks documentation and package source | Cited |
| Any workspace run | None | — |

## 4. Deliverables by milestone

| Milestone | Delivered | Evidence |
| --- | --- | --- |
| Foundation | Loop, roles, 28 policies, 13-tool catalog, metrics, schemas, templates | Defined. 13 policies enforced |
| M1 | Olist review enrichment with AI Functions, quarantine, 30-row certification | Defined. 5 text tests |
| M2 | Four typed, scoped, read-only tools | Specified. 15 tests |
| M3 | LangGraph loop, guard, search and Genie adapters, Agent Bricks manifest | Specified. 13 tests |
| M4 | 40 questions, 5 judges, 4 candidates | Run. 4 tests |
| M5 | App, functions, grants, monitor, ratings | Defined. 12 tests |
| Documentation | 15 documents in this set, plus the repository's README, runbook, interview guide, completion note, and 5 design docs | This set |

## 5. Findings

| ID | Severity | Finding | Covered in |
| --- | --- | --- | --- |
| F1 | **High** | No language model. The app runs a keyword router, and the scored "prompt revisions" and "model revision" are Python rule sets | [PROMPT_STRATEGY](PROMPT_STRATEGY.md#1-what-exists) |
| F2 | **High** | The app can't answer anything as written: it won't start with the placeholder Genie id, no role reaches the graph from the Agent Bricks context, and the reader, search, and Genie are unconfigured | [DEPLOYMENT_GUIDE](DEPLOYMENT_GUIDE.md#3-what-happened-when-the-runtime-started) |
| F3 | **High** | The Python tools and the UC functions are two incompatible implementations, and the service principal can only call the one the code doesn't use | [TOOL_DESIGN](TOOL_DESIGN.md#7-two-implementations-that-dont-meet) |
| F4 | **High** | Role and scope are enforced only in Python. The functions return any metric for any store, and the Genie fallback bypasses the rules | [GUARDRAILS](GUARDRAILS.md#4-governance-at-the-data-layer) |
| F5 | **High** | The 100% fixture score falls to 81.5% on reworded questions, with correctness at 62.5% | [EVALUATION_FRAMEWORK](EVALUATION_FRAMEWORK.md#6-held-out-result) |
| F6 | Medium | The grounding guard accepts numbers parsed from strings and refuses formatted numbers. Claims aren't checked against field values | [AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md#5-grounding) |
| F7 | Medium | Review search can never return a review: the router discards any result containing the configured key and text columns, and no adapter reads the real response shape | [AI_SEARCH](AI_SEARCH.md#5-why-every-real-result-is-discarded) |
| F8 | Medium | Regex input and argument screens miss paraphrased overrides and `customer_unique_id`, and refuse innocent questions containing "drop", "update", or "select … from" | [RED_TEAMING](RED_TEAMING.md#4-pattern-screens) |
| F9 | Medium | One turn becomes 7 unlinked MLflow traces, the raw utterance is stored, and no trace event matches the trace schema | [MONITORING](MONITORING.md#3-switching-tracing-on) |
| F10 | Medium | 13 of 28 policy rules are enforced, 3 partly, 12 not. `decisions.yaml` isn't loaded. 7 of 13 catalog tools are unbuilt but model-visible | [GUARDRAILS](GUARDRAILS.md#3-policy-coverage) |
| F11 | Medium | Fail-closed covers scoped tools only. An empty-role caller gets review data, and the wrong refusal text for sales | [AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md#6-identity) |
| F12 | Medium | Personal data in free text is screened only for `@`, in the pipeline, the index, the output, and the traces | [REVIEW_INTELLIGENCE](REVIEW_INTELLIGENCE.md#4-personal-data) |
| F13 | Medium | Of the brief's eight technologies only LangGraph runs. Three aren't reachable from the code path that does | [PROJECT_OVERVIEW](PROJECT_OVERVIEW.md#6-the-brief-against-the-repository) |
| F14 | Low | The documented evaluation command fails. `python -m eval.run_eval` works | [EVALUATION_FRAMEWORK](EVALUATION_FRAMEWORK.md#4-committed-scores-reproduced) |
| F15 | Low | Three design docs still say "specified, not implemented" and describe seven tools that don't exist | [PROJECT_OVERVIEW](PROJECT_OVERVIEW.md#7-documentation-drift) |
| F16 | Low | `forecast_for` repeats a trailing mean for every horizon week | [TOOL_DESIGN](TOOL_DESIGN.md#8-the-forecast-tool) |
| F17 | Low | The 30-row certification is too small: a classifier with 70% true topic accuracy passes 16% of the time, and one at exactly 80% fails 39% of the time. No labels exist, and the flag is set by hand | [REVIEW_INTELLIGENCE](REVIEW_INTELLIGENCE.md#5-human-certification) |
| F18 | Low | Unpinned dependencies, no lock file, Beta CLI, unused stores and tool bindings, no recovery handler | [DEPLOYMENT_GUIDE](DEPLOYMENT_GUIDE.md#4-agent-bricks) |
| F19 | Low | All eight gates are inactive and there's no CI | [EVALUATION_FRAMEWORK](EVALUATION_FRAMEWORK.md#7-gates-and-ci) |
| F20 | Low | Merchant store scope and banner scope aren't injected | [TOOL_DESIGN](TOOL_DESIGN.md#3-scope-injection) |
| F21 | Low | Anyone can rate any trace id, sessionless turns share one id, and the app stores no ratings | [MONITORING](MONITORING.md#4-human-ratings) |

**Totals:** 0 critical, 5 high, 8 medium, 8 low.

The repository earns credit for candour: its README, runbook, interview guide, comparison report, and site say there's no live tenant, that the model revision isn't a hosted model, and that the gates are inactive. These findings add measurements and find what it doesn't say: the identity gap, the tool mismatch, the Genie bypass, the dead search path, and how far the scores fall on new wording.

## 6. Readiness gates

| Gate | Before | Status | Closes |
| --- | --- | :---: | --- |
| Identity mapping from the forwarded user, refusal before any tool | Any user | ✗ | F2, F11 |
| One data path through the UC functions with full parameters | Any answer | ✗ | F2, F3 |
| Roles enforced in Unity Catalog (row filters, column masks) and on Genie output | Any user | ✗ | F4 |
| A model-backed planner scored on a held-out and adversarial set | Calling it an AI copilot | ✗ | F1, F5 |
| Guard compares claims with field values and normalises numbers | A model writes answers | ✗ | F6 |
| One trace per turn, hashed arguments, stored ratings | Production traffic | ✗ | F9, F21 |
| Search adapter for the real response, review key kept | Turning search on | ✗ | F7 |
| CI running tests and the suite, gates active | Merges | ✗ | F19 |
| Unit tests | Merge | ✓ Run | — |
| No secrets in the repository | Merge | ✓ Run | — |

## 7. Next sprint

| # | Work | Estimate | Closes |
| ---: | --- | --- | --- |
| 1 | CI with tests and `python -m eval.run_eval`, pinned dependencies, lock file | 0.5 day | F14, F18, F19 |
| 2 | Principal from `request_auth` and a mapping table. Envelope check in `receive` | 1 day | F2, F11 |
| 3 | Rebuild the four functions with the Python layer's parameters. A reader that calls them | 2 days | F3, F16 |
| 4 | Row filters and column masks on gold. Genie output checks. Genie only for analysts until then | 1.5 days | F4, F20 |
| 5 | Guard: per-claim field match, number normalisation, ignore string columns | 0.5 day | F6 |
| 6 | One root span per turn, hashed arguments, ratings into the table with a reviewer check | 1 day | F9, F21 |
| 7 | Model-backed planner behind the same graph, held-out and adversarial sets, intent classifier for screens | 3 days | F1, F5, F8 |
| 8 | Search adapter and retrieval evaluation, `ai_mask` before indexing, larger certification sample | 2 days | F7, F12, F17 |
| 9 | Load `decisions.yaml` and fail on unenforced rules. Hide unbuilt tools. Update design docs | 1 day | F10, F13, F15 |

Estimates are judgement for one engineer, not measurements.

## 8. Documentation set

[README](README.md) · [PROJECT_OVERVIEW](PROJECT_OVERVIEW.md) · [AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md) · [TOOL_DESIGN](TOOL_DESIGN.md) · [REVIEW_INTELLIGENCE](REVIEW_INTELLIGENCE.md) · [AI_SEARCH](AI_SEARCH.md) · [GUARDRAILS](GUARDRAILS.md) · [PROMPT_STRATEGY](PROMPT_STRATEGY.md) · [EVALUATION_FRAMEWORK](EVALUATION_FRAMEWORK.md) · [RED_TEAMING](RED_TEAMING.md) · [MONITORING](MONITORING.md) · [DEPLOYMENT_GUIDE](DEPLOYMENT_GUIDE.md) · [INTERVIEW_GUIDE](INTERVIEW_GUIDE.md) · [PORTFOLIO_SUMMARY](PORTFOLIO_SUMMARY.md)

## 9. Sign-off

| Role | Name | Decision | Date |
| --- | --- | --- | --- |
| Author | Nilesh P Raghavan | Built and documented | |
| Reviewer | | Approve for portfolio use as a governed-agent framework. **Not** approved for users until gates 1 to 5 close | |
