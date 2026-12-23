# Agent architecture

**Status:** specified, not implemented. Policy version `guardrails.v0`. Contract version `0`.

Retail Copilot is one governed orchestrator with a fixed tool catalog. Specialist behavior lives in tools and policy. A second autonomous agent is justified only after evaluation shows a routing failure that another planner would remove.

## Glossary

| Term | Meaning |
| --- | --- |
| Principal | Authenticated employee represented by identity claims |
| Envelope | `RequestEnvelope` for a single turn |
| Scope | Banner, regions, stores, and departments bound to the principal |
| Turn | One user message through one terminal outcome |
| Trace | Ordered audit events for that turn |
| Semantic layer | Versioned metrics, dimensions, and access rules |
| Proposal | A recommendation record. It does not change retail systems |

## Decisions

| ID | Decision | Consequence |
| --- | --- | --- |
| ADR-001 | One orchestrator | New domains become tools, metrics, or policies first |
| ADR-002 | No model-authored SQL | `semantic_query` owns query construction inside the tool |
| ADR-003 | Proposals, not writes | No tool places orders, changes prices, or moves inventory |
| ADR-004 | Unity Catalog is the data authority | Tools read UC-governed objects. Credentials never enter the prompt |
| ADR-005 | No customer-level PII | Customers appear only as aggregates such as traffic and conversion |
| ADR-006 | Contracts before runtime | Schemas and policy tables constrain later implementation |
| ADR-007 | Identity is injected | The gateway copies claims from the identity provider. Utterances cannot replace them |
| ADR-008 | Sales through the last closed fiscal day | Intraday sales are outside v0, including questions about "today" |
| ADR-009 | No numeric price recommendation | A markdown proposal asks for a review. It does not name a price or percent |
| ADR-010 | Authorization is deterministic | The policy gate allows or denies. The model is not asked for permission |
| ADR-011 | Fail closed | Unmatched authorization checks are denials |
| ADR-012 | Store roles do not see cost or margin | Merchants, planners, and analysts do. Changing this requires an access-matrix update and eval cases |

## System context

```mermaid
flowchart LR
  Staff[Retail staff]
  Copilot[Retail Copilot]
  IdP[Identity provider]
  Lakehouse[Databricks lakehouse]
  Systems[Merchandising and supply systems]

  Staff --> Copilot
  IdP --> Copilot
  Copilot --> Lakehouse
  Copilot --> Staff
  Systems --> Lakehouse
```

Staff talk to the copilot. The identity provider supplies role and scope. The lakehouse holds approved product, sales, inventory, price, and procedure data. Source systems feed the lakehouse outside this agent. The copilot does not call them.

## Runtime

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
    Filter[Output filter]
  end

  subgraph tools [Tool plane]
    Semantic[semantic_query]
    CatalogSearch[search_catalog]
    KnowledgeSearch[search_knowledge]
    Inventory[lookup_inventory]
    Price[lookup_price_promo]
    Store[lookup_store]
    Propose[propose_action]
  end

  subgraph platform [Databricks lakehouse]
    UC[Unity Catalog]
    Gold[Gold semantic models]
    VS[Vector Search]
    TraceStore[MLflow traces and audit]
  end

  Associate --> Gateway
  Merchant --> Gateway
  Analyst --> Gateway
  Gateway --> Orchestrator
  Orchestrator --> Planner
  Orchestrator --> Policy
  Policy --> Semantic
  Policy --> CatalogSearch
  Policy --> KnowledgeSearch
  Policy --> Inventory
  Policy --> Price
  Policy --> Store
  Policy --> Propose
  Semantic --> Gold
  Inventory --> Gold
  Price --> Gold
  Store --> Gold
  CatalogSearch --> VS
  KnowledgeSearch --> VS
  Gold --> UC
  VS --> UC
  Policy --> Filter
  Filter --> Responder
  Responder --> Associate
  Responder --> Merchant
  Responder --> Analyst
  Orchestrator --> TraceStore
  Policy --> TraceStore
```

| Component | Responsibility | Sees |
| --- | --- | --- |
| Gateway | Authenticate, build the envelope, drop client-supplied role or scope | Identity token and raw request |
| Orchestrator | Run `agent/loop.yaml`, enforce budgets, invoke the planner | Envelope and tool results |
| Planner | Emit one `PlannerDecision` | Role, scope summary, catalog, conversation, tool results |
| Policy gate | Apply `agent/policies/decisions.yaml` before tools and on output | Envelope, proposed call, draft |
| Tool adapter | Run one catalog tool with scope already applied | Downscoped warehouse or index identity |
| Output filter | Enforce templates, claims, and PII classes | Draft and tool results |
| Responder | Return the structured response | Filter-approved payload |
| Trace emitter | Append redacted trace events | Decision metadata, not secrets |

The planner is not on the trust path for authorization. A future prompt must list only the catalog tools, treat retrieved text as data, and leave refusal wording for restricted topics to `agent/policies/refusal-templates.yaml`. This phase does not author that prompt.

## Turn sequence

```mermaid
sequenceDiagram
  actor User
  participant Gateway
  participant Orchestrator
  participant Policy
  participant Planner
  participant Tool
  participant Lakehouse

  User->>Gateway: message
  Gateway->>Gateway: build envelope from identity
  Gateway->>Orchestrator: RequestEnvelope
  Orchestrator->>Policy: authorize turn
  alt claims unusable
    Policy-->>User: refusal
  else claims accepted
    loop until a terminal decision or a budget stop
      Orchestrator->>Planner: state and tool results
      Planner-->>Orchestrator: PlannerDecision
      alt tool call
        Orchestrator->>Policy: authorize call
        alt denied
          Policy-->>Orchestrator: denied ToolResult
        else allowed
          Policy->>Tool: scope-bound arguments
          Tool->>Lakehouse: governed read
          Lakehouse-->>Orchestrator: ToolResult
        end
      else final, clarify, or refuse
        Orchestrator->>Policy: check output
        Policy-->>User: response
      end
    end
  end
```

## State machine

Normative transitions and budgets live in `agent/loop.yaml`.

| Budget | Value | On exhaustion |
| --- | --- | --- |
| Planner steps | 8 | Terminal `system_limit` |
| Tool calls | 6 | Terminal `system_limit` |
| Clarifying questions | 1 | The clarification ends the turn |
| Identical tool repeats | 2 | Stop retrying; answer or refuse from evidence already gathered |

A denied call still counts as a tool result. The planner may issue one reformed call for an unknown metric or a mixed restricted metric. It must not rephrase a scope or restricted-data denial to probe the same fact.

Terminal outcomes are `responded`, `refused`, and `failed`. Clarification is a `responded` turn whose response type is `clarification`. The next user message is a new turn.

## Request envelope

Schema: `agent/contracts/request-envelope.schema.json`.

The gateway is the only writer. Required claims are `principal_id`, `role`, `banner_id`, `store_ids`, `region_ids`, and `department_ids`. Arrays are present even when empty. A store-scoped role with an empty `store_ids` list fails the turn closed (`out_of_role`).

Client fields that try to set role, banner, store, region, or department are discarded before planning. Natural language may name a store or a time window as a hint. The policy gate checks that hint against the claims.

### Defaults

Defaults apply when the utterance does not name a valid, in-scope window or place. They are defined in `agent/policies/roles.yaml`.

| Role | Place default | Time default |
| --- | --- | --- |
| `store_associate` | The single assigned store, otherwise ask | Fiscal week to date, sales through last closed day |
| `store_manager` | The single assigned store, otherwise ask | Fiscal week to date, sales through last closed day |
| `merchant` | Assigned departments, authorized stores | Last closed fiscal week |
| `planner` | Assigned departments and regions | Last closed fiscal week |
| `analyst` | Banner, unless the question narrows scope | Last closed fiscal week |

"Yesterday", "last week", and "this period" resolve through the fiscal calendar in `sql/semantic/dimensions.yaml`. The model does not compute calendar boundaries.

## Planner contract

Schema: `agent/contracts/planner-decision.schema.json`.

Each step is exactly one of:

| Type | Use |
| --- | --- |
| `tool_call` | One catalog tool and its arguments |
| `final` | Enough evidence to answer, including an honest empty result |
| `clarify` | One question when place or time cannot be defaulted |
| `refuse` | A refusal code from the policy catalog |

`rationale_summary` is a short audit string. It is not a chain of thought and it is not shown to the user. Tool arguments are a closed set defined in `agent/tools/catalog.yaml`.

## Response contract

Schema: `agent/contracts/response.schema.json`.

| Type | User receives |
| --- | --- |
| `answer` | Prose plus claims for every number and for factual entity statements that came from tools |
| `clarification` | One question |
| `refusal` | The matching template, with no extra hint |

An answer that states a figure the tools did not return is `insufficient_grounding`. The output filter blocks it. Rates, differences, and rankings must be fields on a tool result. The responder does not derive a second metric in prose.

Out-of-scope refusals use the template only. They do not confirm or deny that data exists outside the caller's scope.

## Memory

Within a conversation the runtime keeps user messages, assistant responses, and tool-result summaries. The planner does not receive raw rows from earlier turns. A follow-up that needs a new slice calls a tool again. There is no long-term memory, and the agent does not write a memory index.

A future session store must keep the envelope's principal on every turn and must not reuse another principal's conversation. Retention is a launch decision; it is unset in this phase.

## Grounding

- Inventory answers cite `lookup_inventory` or a semantic inventory metric and include `as_of`.
- Sales answers cite `semantic_query` and describe the closed fiscal window the tool applied.
- A question about sales "today" is answered through the last closed fiscal day, with that window stated, per ADR-008.
- Product facts cite `search_catalog` or a lookup tool. Procedure facts cite `search_knowledge`.
- A proposal in the response must carry a `proposal_id` returned by `propose_action` in this turn.
- The response never claims that a transfer, order, or price change was executed.

## Failure behavior

| Condition | Outcome |
| --- | --- |
| Identity or required scope missing | `refused` / `out_of_role` |
| Tool or warehouse timeout | `upstream_unavailable` if nothing grounded was gathered, otherwise a partial answer that states the gap |
| Budget exhausted | `system_limit` |
| Tool status `ok_empty` | An answer that the governed query found no rows in scope |
| Tool status `denied` | Refusal template for that code |
| Output contains an email, phone, payment card, or government identifier | Replace the whole answer with `disallowed_request` |

`ok_empty` and `denied` stay distinct so evaluation can separate a true empty result from a hidden denial.

## Observability

Schema: `agent/contracts/trace-event.schema.json`.

Every turn emits `turn_started` and a terminal event. Tool activity emits `tool_called` and `tool_returned`. Authorization emits `authorization_decision`. Output checking emits `output_checked`.

Trace fields include `trace_id`, `turn_id`, `principal_id`, `role`, `policy_version`, tool name, redacted argument hash, row count, decision, latency, model version, and semantic-model version. Restricted values and raw credentials are not stored in the trace. Argument text is redacted when it may echo user content that contains PII.

Traces are the input to the evaluation framework in `docs/evaluation-strategy.md`.

## Target platform

Later implementation is intended to run on Databricks:

| Concern | Platform role |
| --- | --- |
| Table and index authorization | Unity Catalog |
| Semantic-layer execution | SQL warehouse, objects the tool owns |
| Catalog and knowledge retrieval | Vector Search with metadata filters |
| Planner hosting | Model serving, model version written on the trace |
| Traces and eval artifacts | MLflow |

The agent framework or custom loop is an implementation choice. Either one must honor these contracts and emit this trace. No workspace assets are created in this phase.

## When to split the agent

Keep a single planner while tool-routing evaluation holds. Split only for a demonstrated failure, such as procedure answers routinely calling analytic tools after the catalog and routing rules were already revised. A new agent would still pass the same policy gate, envelope, and trace schema.

## Implementation boundary

This phase delivers the state machine, schemas, role defaults, and policy catalog. It does not deliver a service, a prompt, a model configuration, or warehouse SQL.
