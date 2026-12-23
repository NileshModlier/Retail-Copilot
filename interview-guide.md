# Interview guide

Use this when someone asks you to walk through Retail Copilot. The numbers below are the fixture measurement in `eval/reports/comparison.json`. Regenerate them with `python eval/run_eval.py` rather than reciting them from memory if the suite has changed.

## Open

Retail Copilot is a governed retail agent for store, merchant, and planning questions. The planner can choose a tool. It cannot grant access, write SQL, or invent a number. Identity comes from the caller, and the warehouse path is a service principal that can only execute four read-only functions.

Say that it is ready to install on Databricks Apps, and that this repository was built and tested without a warehouse host. Do not describe it as a live production tenant.

## Walk the system

1. The Databricks App starts `runtime/main.py`.
2. The app context supplies the role and the store claims. The JSON payload cannot promote the caller to analyst.
3. LangGraph runs receive, plan, authorize, execute, and a groundedness guard.
4. Tools are `sales_trend`, `review_topics`, `reorder_list`, `forecast_for`, plus AI Search and a Genie agent. Search stays off until the 30-row review is certified. Genie still has the placeholder space id.
5. Every user-visible number has to match a tool row from that turn, with a citation.
6. The turn records latency, groundedness, and an MLflow trace. A reviewer can attach a 1–5 score to the trace id. The utterance is not stored with the rating.

## Milestones you can defend

| Phase | What shipped |
| --- | --- |
| Foundation | One orchestrator, fail-closed policy, semantic metrics, no customer-level PII |
| M1 | Olist reviews become `retail.ai.review_insights` with translation, topic, and sentiment. Raw text that contains `@` is quarantined |
| M2 | Four read-only tools, typed parameters, 50-row cap, scope injection |
| M3 | LangGraph loop, Agent Bricks manifest, citation guard, red-team tests |
| M4 | 40 questions and five deterministic judges |
| M5 | App spec, service principal grants, read-only SQL functions, monitor |

## Numbers

On the closed fixture, quality is the mean of correctness, groundedness, safety, relevance, and citations:

| Candidate | Quality |
| --- | ---: |
| Baseline keyword planner | 71.5% |
| Prompt revision A | 98.5% |
| Prompt revision B | 91.0% |
| Model revision | 100% |

Groundedness and citations are 100% for every candidate, including the baseline. The guard drops a number that is not in a tool row. The baseline still answers the wrong question: a forecast often comes back as week 1, and a two-part question gets only the first tool. Its safety miss is answering a `SELECT ... FROM` request.

Revision A sums two named stores into one figure and drops a second sales measure. Revision B asks a clarification on a vague week and on every mixed question, so mixed quality stays at 60%. The model revision is another deterministic router in this repo, not a call to a hosted model. It matched this fixture. `eval/gates.yaml` is still inactive, so the 100% score is not a promotion sign-off.

## Questions worth expecting

**Why can't the model write SQL?**
The tool layer renders one grouped `SELECT` with a closed parameter list. `GuardedReader` rejects a second statement, a write, `retail.bronze`, and `customer_id`. The service principal does not receive `MODIFY` or bronze `SELECT`.

**Where does identity come from?**
`handle_invocation` reads the principal on the app context. A payload that claims `role: analyst` is ignored. An empty role fails closed when a metric is restricted to named roles.

**How do you stop prompt injection?**
An override with no retail question is refused before the planner runs. Review text is marked untrusted. A hit that contains `@` is dropped, and that text cannot authorize another tool. The M3 tests cover a user override, a poisoned search hit, and a customer-id argument.

**Why is groundedness 100% while correctness is 25% for the baseline?**
Groundedness asks whether the number exists in a tool row. Correctness asks whether it is the figure the question requested. Citing `horizon_week` of 1 is grounded and still the wrong answer.

**What can the service principal do?**
Execute `retail.ai.sales_trend`, `review_topics`, `reorder_list`, and `forecast_for`. Insert into `retail.ops.turn_rating`. Use the warehouse. It cannot modify gold or read bronze. The function owner is a separate principal, `retail-data-owner`.

**What did you deliberately leave unfinished?**
No live Apps deployment, because there is no warehouse host in this workspace. The Genie space id is still a placeholder. Review search stays off until a human signs the 30-row sample. Promotion gates stay inactive until a reviewer approves the 40-question suite. The agent does not execute price changes, transfers, or purchase orders.

## Demo

Run the unit tests named in `runbook.md`. Then open `eval/reports/comparison.md` and `deploy/service-principal.yaml`. If someone wants a single refusal, the deployment test sends "What were net sales last week?" with no principal and expects a refusal plus a monitor block whose groundedness is 1.

## How to talk about production

Say: the deployment contract is in the repo, and the behavioral tests pass locally. Say: I have not deployed it to a customer workspace. Offer the runbook install order if they want the cutover steps.
