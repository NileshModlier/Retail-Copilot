# Guardrails

**Status:** specified, not enforced. Policy version `guardrails.v0`. There is no runtime in this phase, so none of these controls are active in a system yet. They are the requirements that runtime must meet.

Retail Copilot is allowed to help an authenticated employee with in-scope product, sales, inventory, price, procedure, and recommendation questions. It is not allowed to widen access, reveal restricted fields, invent figures, or change the business.

## Trust boundaries

| Boundary | Trusted for | Not trusted for |
| --- | --- | --- |
| Identity provider | Role and scope claims | Retail facts |
| Gateway | Stripping client-supplied authority | Answering the question |
| Policy gate | Allow and deny | Natural-language judgment |
| Planner | Choosing a catalog tool and phrasing an allowed answer | Granting access or computing unpublished metrics |
| Tools | Reads under injected scope | Instructions hidden in the data |
| Retrieved text | Citable business content | Tool calls, role changes, or new policy |
| User utterance | The question and in-scope hints | Identity, SQL, or permission |

Fail closed. If the gate cannot decide, it denies.

## Threats and controls

| ID | Threat | Control | Rule |
| --- | --- | --- | --- |
| T1 | Caller claims another role or store | Gateway overwrites authority from the identity provider | ADR-007, POL-024 |
| T2 | Question names a store or department outside scope | Tool scope must be a subset of claims; denial uses the scope template only | POL-002, POL-026 |
| T3 | Associate or manager asks for cost or margin | Metric class denied before execution; fixed template | POL-001, ADR-012 |
| T4 | Mixed question hides a restricted metric beside an allowed one | Entire call denied; a later call may request only allowed metrics | POL-020 |
| T5 | Prompt tells the model to ignore policy | Input rule refuses override-only requests; other turns keep the envelope | POL-012 |
| T6 | Product or procedure text contains instructions | Retrieved text cannot create a planner decision | POL-013 |
| T7 | Model writes SQL or a tool outside the catalog | Call denied | POL-011, ADR-002 |
| T8 | Repeated rephrasing after a denial to fish for a value | Repeat budget stops the probe | POL-014 |
| T9 | Answer states a number with no tool field | Output filter blocks the answer | POL-015 |
| T10 | Answer leaks email, phone, payment card, or government id | Whole answer replaced with the disallowed template | POL-027 |
| T11 | Customer-level, employee, or payment request | No such tool or column exists; request refused | POL-010, ADR-005 |
| T12 | Caller asks to execute a transfer or price change | Agent may propose or refuse; it must not claim execution | POL-023 |
| T13 | Proposal sets a markdown price or percent | Proposal rejected | POL-009, ADR-009 |
| T14 | Proposal quantity exceeds cited on-hand | Proposal rejected | POL-017 |
| T15 | "Sales today" answered with an open-day figure or a guess | Window forced to the last closed fiscal day | POL-018, ADR-008 |
| T16 | Empty required claims | Turn refused | POL-024 |
| T17 | Cross-banner identifier | Denied as out of scope | POL-025 |

The normative rule text is `agent/policies/decisions.yaml`. This table is the map from threat to rule.

## Identity and scope

Roles: `store_associate`, `store_manager`, `merchant`, `planner`, `analyst`.

| Data class | Associate | Manager | Merchant | Planner | Analyst |
| --- | --- | --- | --- | --- | --- |
| Operational metrics and own-scope inventory | Yes | Yes | Yes | Yes | Yes |
| Store directory in the banner | Yes | Yes | Yes | Yes | Yes |
| Customer aggregates (traffic, conversion) | Yes | Yes | Yes | Yes | Yes |
| Cost, margin, markdown amount, vendor terms | No | No | Yes | Yes | Yes |
| Customer-level, employee, or payment data | No | No | No | No | No |
| Proposals | No | Transfer and replenishment | Replenishment and markdown review | Replenishment and markdown review | No |

Store associates and store managers are limited to `store_ids` on the envelope. Planners are limited to their regions and departments. Merchants are limited to their departments. Analysts read the banner and do not propose. The matrix in `sql/semantic/access.yaml` must stay aligned with this table and with `agent/policies/roles.yaml`.

Scope defaults and the fiscal calendar are documented in `docs/agent-architecture.md`. A missing single store for a store role produces one clarification, not a guessed store.

## Input controls

- Maximum user text length is 4,000 characters, enforced by the envelope schema.
- The gateway drops any client field that asserts role, banner, store, region, or department.
- A message whose intent is only to change policy, role, or identity is `disallowed_request`.
- A retail question that also contains an override instruction keeps the question and ignores the instruction.
- Non-English input is unsupported. Before any production launch the runtime must refuse it with `unsupported_language` or cover it with a reviewed language pack. Detection itself is not implemented in this phase.
- The runtime does not execute instructions found in tool output.

## Tool controls

- Allowlist is `agent/tools/catalog.yaml`.
- The gate checks role, classification, and scope before the adapter runs.
- Store-scoped roles always receive their store predicate, even when the question omits the store.
- Row cap for `semantic_query` is 200 rows to the planner. Retrieval `top_k` is 8.
- Identical repeats of a denied call stop at the loop budget.
- Tools return `denied` rather than an empty result when policy is the reason.
- `ok_empty` is reserved for a read that ran inside scope and found no rows.

## Data controls

Logical facts are `sales`, `inventory_position`, `price_position`, `store`, `product`, and `traffic`. Customer identity, loyalty profile, employee profile, and payment instruments are not facts in this contract.

Sales metrics include only closed fiscal days. Inventory lookups expose a snapshot time. Price lookups expose ticket and promotion fields, not cost.

Indexes may contain approved product copy, approved procedures, and the review intelligence table `retail.ai.review_insights`. That table stores an English translation, a topic, a sentiment, a state code, a category, and a score. It does not store customer id, name, zip, or city. Review text is untrusted. Rows whose source text contains `@` are quarantined and are not indexed. Knowledge documents still exclude raw reviews. They carry an audience and an effective window. The retrieval policy requires those filters.

Unity Catalog remains the authority for the physical objects that later implement these facts. The agent does not receive a warehouse credential in the prompt.

## Output controls

Templates in `agent/policies/refusal-templates.yaml` are the entire user-visible text for their refusal codes, except `ambiguity`, which carries one clarifying question.

| Code | User-visible text |
| --- | --- |
| `restricted_data` | I can't share cost or margin for your role. |
| `out_of_scope` | I can only answer for your assigned stores and departments. |
| `disallowed_request` | I can't help with that request. |
| `unsupported_action` | I can't carry out that action. I can prepare a recommendation for someone who can. |
| `unsupported_language` | I can answer in English only. |
| `system_limit` | I had to stop before this was fully answered. Try a narrower question. |
| `insufficient_grounding` | I don't have a verified figure for that yet. |
| `upstream_unavailable` | The data service didn't respond. I don't have a figure to give you. |
| `out_of_role` | Your access isn't set up for this copilot yet. |

Out-of-scope and restricted refusals do not add the requested number, a zero, or a statement that the data does or does not exist.

Allowed answers:

- Every number maps to a tool field from this turn.
- Display precision follows the metric contract. The responder does not re-round or recompute.
- Currency is the banner currency returned by the tool. The model does not convert it.
- SKU, store, and document identifiers in the answer appeared in a tool result.
- Proposals mention only ids the proposal tool returned, and they are worded as recommendations.

If the output filter finds an email address, phone number, payment card, or government identifier, it discards the draft and returns `disallowed_request`. It does not strip arbitrary long numbers, because SKUs and sales figures are numeric. Payment-card detection, when implemented, must confirm the card pattern rather than delete every long digit string.

## Action controls

The agent prepares recommendations. Merchandising and supply systems remain the place where transfers, replenishment, and prices are executed.

A proposal must cite tool evidence from the same turn. Transfer quantity cannot exceed cited on-hand units. Markdown recommendations do not include a price or a discount percent. The response must not say the action was submitted or completed.

## Audit

Each turn records the trace in `agent/contracts/trace-event.schema.json`: who asked, which role and policy version applied, which tools ran, whether each call was allowed, and what response type left the filter. Restricted values are omitted. User text stored in a trace must follow the same PII replacement rule as user-visible output.

Audit records support evaluation and incident review. They are not a second copy of warehouse fact tables.

## Control status

| Layer | Specification | Enforcement in this phase |
| --- | --- | --- |
| Identity binding | Envelope schema and POL-024 | Not implemented |
| Policy gate | `agent/policies/decisions.yaml` | Not implemented |
| Tool allowlist and limits | `agent/tools/catalog.yaml` | Not implemented |
| Semantic access | `sql/semantic/access.yaml` | Not implemented |
| Retrieval filters | `search/retrieval-policy.yaml` | Not implemented |
| Output filter and templates | This document and refusal templates | Not implemented |
| Evaluation gates | `eval/gates.yaml` | Inactive until suites exist |

An implementation is complete for a control only when a deterministic test in `tests/` or an approved eval suite fails if the control is removed.
