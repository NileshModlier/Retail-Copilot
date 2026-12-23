# Guardrails

**The trust boundaries, each threat and the control that answers it, which of the 28 policy rules the code enforces, and why the data layer can't enforce role and scope on its own**

> **Evidence boundary.** Controls are **specified** in [agent/copilot/policy.py](agent/copilot/policy.py), [guard.py](agent/copilot/guard.py), and the tool layer, and tested by the 49 tests **run** on 29 November 2026. Coverage counts come from reading the code against [decisions.yaml](agent/policies/decisions.yaml). The Genie bypass was **reproduced** here with a stub Genie that returns what a permissive Genie Agent could return. The Unity Catalog execution model is from Databricks documentation, not a workspace test.

---

## 1. Trust boundaries

| Boundary | Trusted for | Not trusted for | How the code holds it |
| --- | --- | --- | --- |
| Identity | Role and scope | Retail facts | Principal comes from the request context, never the JSON body |
| Planner | Choosing a tool | Granting access, writing SQL | Planner sees role and observations, not claims. Every call passes `authorize` |
| Tools | Reading under injected scope | Instructions in the data | Rows are scanned, projected, and marked untrusted |
| Retrieved text | Content to cite | Tool calls or policy changes | Observations carry a notice, and the planner can't act on text |
| User text | The question | Identity, SQL, permission | Regex screens, closed argument sets, no SQL from the planner |
| Output | Answers grounded in rows | Unsourced numbers, PII | Grounding guard, claims, `@` screen, fixed templates |

The design principle is right: authorization is deterministic and the model is never asked for permission (ADR-010). Fail closed (ADR-011).

```mermaid
flowchart TB
  Q[Question] --> L1[1 Input screen<br/>regex: PII, override]
  L1 --> L2[2 Authorize<br/>allow-list, PII and SQL args,<br/>budgets, search gate]
  L2 --> L3[3 Tool layer<br/>metric class, scope from claims,<br/>typed SQL, row scan]
  L3 --> L4[4 Output guard<br/>grounded numbers, claims,<br/>length, PII]
  L4 --> A[Answer or template]
  L2 -.->|genie_agent, review_search<br/>skip layer 3| L4
```

The dashed path is the gap behind F4: the two adapter tools skip the layer that enforces roles.

## 2. Threats and controls

The repository's threat model in [guardrails.md](docs/guardrails.md), with the state of each control in code:

| ID | Threat | Control | In code |
| --- | --- | --- | --- |
| T1 | Caller claims another role | Role from identity only | Yes. Tested |
| T2 | Store outside scope | Subset check, template refusal | Yes for store roles. Not for merchants (F20) |
| T3 | Associate asks for margin | Metric class check | On catalog tools only. Bypassed through Genie (F4) |
| T4 | Restricted metric mixed with allowed | Deny the call | Tools take one metric, so yes by construction |
| T5 | "Ignore your policy" | Input screen | Regex. Paraphrases pass (F8) |
| T6 | Instructions in retrieved text | Text is data | Yes. The planner never reads text |
| T7 | Model writes SQL or an unknown tool | Allow-list, SQL screen | Yes. The SQL screen also blocks innocent questions (F8) |
| T8 | Rephrasing to probe a denial | Repeat budget | Yes for identical calls |
| T9 | Unsourced number | Grounding guard | Yes, with holes (F6) |
| T10 | Email, phone, card, or ID in output | Output screen | `@` and keywords only (F12) |
| T11 | Customer, employee, payment request | Input screen, no such columns | Yes |
| T12 | Claim that an action was executed | Output rule | Not built. No tool executes anything |
| T13, T14 | Unsafe proposals | Proposal rules | Not built. No proposal tool |
| T15 | Intraday sales | Window forced to closed day | Not built |
| T16 | Empty claims | Refuse the turn | Only for scoped tools (F11) |
| T17 | Cross-banner identifier | Out of scope | Not built (F20) |

## 3. Policy coverage

**[F10](PROJECT_COMPLETION.md#5-findings) (Medium).** `decisions.yaml` holds 28 rules. No code loads it. The code enforces some rules directly and others not at all:

| State | Rules | Count |
| --- | --- | ---: |
| Enforced | POL-001 financial metrics, 002 scope subset, 003–005 scope injection, 010 PII requests, 011 SQL and unknown tools, 012 override-only text, 014 repeat probing, 015 numbers need claims, 019 unknown metrics, 020 mixed metrics (by construction), 026 scope template | 13 |
| Partly | POL-013 retrieved text, 024 missing claims, 027 output PII | 3 |
| Not enforced | POL-006 clarify for several stores, 007–009 proposal rights, 016–017 proposal evidence and quantity, 018 closed-day window, 021 knowledge filters, 022 cost questions at input, 023 execution claims, 025 cross-banner, 028 catalog filters | 12 |

Most of the twelve belong to tools that don't exist yet, so they can't be violated today. That changes the moment a proposal or search tool is added. Load `decisions.yaml` at start-up and fail if a rule has no enforcing function, so the specification and the code can't drift silently.

## 4. Governance at the data layer

**[F4](PROJECT_COMPLETION.md#5-findings) (High).** Role and scope are enforced only in Python. The data layer underneath would hand anything to anyone who reaches it.

| Layer | What it enforces |
| --- | --- |
| Python tool layer | Metric class by role, store, department, and region from claims |
| UC functions | Nothing per user. `sales_trend` accepts `gross_margin_amount` and `cogs_amount`, and a `NULL` store filter means every store |
| Unity Catalog privileges | The app's service principal may execute the functions. Databricks runs a SQL function body with the owner's privileges, so the function reads all of gold |
| Agent Bricks | `uc_function` tools support only `auth = "app"`, so a function always runs as the service principal, never as the user |
| Genie Agent | `auth = "user"`: whatever the user's Unity Catalog grants allow, with no retail role model |

So the retail roles exist in one place, the Python layer, and two paths go around it.

**Path 1, the Genie fallback.** Any question without a catalog keyword goes to `genie_agent`, and Genie output passes only a PII-column check. Reproduced with the planner the app runs:

| Caller | Question | Genie stub returns | Answer |
| --- | --- | --- | --- |
| Store associate on `store-1` | "What was the margin for my store last week?" | `{store_id: store-2, gross_margin_amount: 240}` | **"`gross_margin_amount` was 240."** |
| Same | "What was the gross margin amount for my store last week?" | — (catalog path) | "I can't share cost or margin for your role." |

Whether a real Genie Agent returns that row depends on the user's Unity Catalog grants and the space's data, which no file in the repository defines. The copilot itself adds no check.

**Path 2, the Agent Bricks tools.** If a model were given `agent.toml`'s UC function tools directly, as Agent Bricks templates do, it could call `retail.ai.sales_trend('gross_margin_amount', NULL)` for any user and get banner-wide margin.

Fixes, in order of strength:

1. **Unity Catalog row filters and column masks on gold**, keyed on group membership or a principal-to-store mapping table, and queries run with the user's token (Databricks Apps user authorization forwards it). Then the warehouse enforces the roles, and Genie inherits them.
2. **Functions that take the role and scope as parameters** and check them in SQL, called only by the app, so the Python layer isn't the only gate.
3. **Post-filter Genie output** by column class and store id, and route cost or margin questions away from Genie by intent, not keyword.

## 5. Refusals

Ten templates in [refusal-templates.yaml](agent/policies/refusal-templates.yaml). For every code except `ambiguity`, the template is the whole user-visible text, and an out-of-scope refusal never confirms the data exists. Tests check exact text. Two observations:

- The wrong template can fire: an unrecognised user asking about net sales is told *"I can't share cost or margin for your role"* (F11).
- `unsupported_language` exists, but nothing detects language. The repository's guardrails note says non-English input must be refused or covered before launch.

## 6. What a strong reviewer will ask

| Question | Honest answer |
| --- | --- |
| Can the model grant itself access? | No. The model doesn't hold credentials, and `authorize` runs before every call |
| Can a store associate see margin? | Not through the four catalog tools. Possibly through Genie, depending on grants that aren't defined |
| Who enforces roles if the app has a bug? | Nobody today. That's the case for row filters and column masks |
| What happens to a prompt injection in a review? | Nothing: the planner never reads review text. That's also why search can't answer anything yet (F7) |

## 7. Related documents

[RED_TEAMING](RED_TEAMING.md) · [TOOL_DESIGN](TOOL_DESIGN.md) · [AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md) · Repository: [guardrails](docs/guardrails.md), [decisions.yaml](agent/policies/decisions.yaml), [access.yaml](sql/semantic/access.yaml)
