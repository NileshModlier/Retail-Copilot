# AI Search

**The review index on Databricks AI Search, its retrieval policy, how the agent would reach it through MCP, the certification gate, and why the router discards every real result**

> **Evidence boundary.** The index and endpoint are **defined** in [review_index.yaml](search/review_index.yaml) with a provisioner in [review_search.py](search/review_search.py). Neither has run, and no query has been made. The router behaviour in section 5 was **reproduced** here on 29 November 2026 with the repository's code. AI Search facts come from Databricks documentation checked on the same date. AI Search was formerly called Vector Search, and the code still uses the `databricks.vector_search` client.

---

## 1. The index

| Setting | Value | Why it matters |
| --- | --- | --- |
| Endpoint | `review-insights-endpoint`, type `STANDARD` | Standard endpoints require Change Data Feed on the source, which the table enables |
| Index | `retail.ai.review_insights_index`, Delta Sync | Unity Catalog governs it like a table |
| Source | `retail.ai.review_insights` | Customer identifiers never reach it |
| Primary key | `review_key` | A hash, not a customer id |
| Embedded column | `review_en` | Managed embeddings, which the MCP server requires for queries |
| Embedding endpoint | `databricks-qwen3-embedding-0-6b` | The model Databricks recommends for production in the AI Search docs |
| Sync | `TRIGGERED` | Runs when the pipeline asks, which suits a batch enrichment job |
| Synced metadata | `topic`, `sentiment`, `customer_state`, `category_en`, `review_score` | Filterable fields |
| Query default | 8 results | Matches `MAX_SEARCH_HITS` in the router |

`provision()` creates the endpoint and index if missing, waits, then syncs. `query_reviews()` calls `similarity_search` with text, columns, filters, and `num_results`. Neither is called by the agent.

```mermaid
flowchart LR
  T[(review_insights<br/>CDF on)] -->|triggered sync| I[Delta Sync index<br/>qwen3 embeddings]
  I --> MCP[MCP: /api/2.0/mcp/ai-search/<br/>retail/ai/review_insights_index]
  MCP -->|auth = user| AB[Agent Bricks tool<br/>review_search]
  I --> PY[query_reviews in Python]
  PY -.->|not connected| R[ToolRouter._search]
  AB -.->|not used by the graph| R
```

## 2. Retrieval policy

[retrieval-policy.yaml](search/retrieval-policy.yaml) sets the rules any retrieval must follow:

| Rule | Value |
| --- | --- |
| `top_k` | 8 |
| `minimum_score` | None, marked `uncalibrated` |
| `require_metadata_filter` | true |
| Retrieved text | Untrusted data (POL-013) |
| Citation | Required |
| Planner may not | Drop an injected filter, choose a physical index, treat hit text as an instruction, cite an id that wasn't returned |

Two more indexes, `product_catalog` and `knowledge_base`, are specified in [indexes.yaml](search/indexes.yaml) with banner, status, audience, and effective-date filters and heading-aware chunking at 1,200 characters. Neither is built.

## 3. Reaching it through MCP

`agent.toml` binds `review_search` as an MCP tool on `retail.ai.review_insights_index` with `auth = "user"`. The Databricks AI Search MCP server lives at `/api/2.0/mcp/ai-search/{catalog}/{schema}/{index_name}` with the OAuth scope `ai-search`. The older `vector-search` path and scope still work. Results follow the caller's Unity Catalog permissions, and filters pass as a JSON string. With user auth, Agent Bricks documents that a request using a bearer token directly fails with `MCP_USER_AUTH_REQUIRED`, so batch evaluation against the live index would need app auth or a signed-in user.

User auth is the right choice for review text: each person sees only what Unity Catalog lets them see.

## 4. The certification gate

`authorize` refuses `review_search` with `insufficient_grounding` unless `RETAIL_COPILOT_REVIEW_CERTIFIED=1`, and `app.yaml` sets it to `0`. A test checks the search callable is never invoked while the flag is off. Keeping a retrieval tool dark until a human has checked the enrichment is good practice. See [REVIEW_INTELLIGENCE](REVIEW_INTELLIGENCE.md) for why 30 rows is a thin check.

## 5. Why every real result is discarded

**[F7](PROJECT_COMPLETION.md#5-findings) (Medium).** Even with the flag on and a search connected, the tool can't return a review:

| Step | Code | Effect |
| --- | --- | --- |
| Query columns | `review_index.yaml` asks for `review_key` and `review_en` | Every hit has both |
| Cleaning | `_clean_rows` returns `[]` for the whole result as soon as any row has a key in `PII_FIELDS`, which includes `review_key` and `review_en` | Status `ok_empty` |
| Response shape | `similarity_search` returns a dictionary with a manifest and a `data_array`, not a list of row dictionaries | No adapter converts it |
| Planner | Uses only numeric fields | Even a surviving row gives "`review_score` was 1." |

Reproduced:

| Search returns | Tool status | Answer |
| --- | --- | --- |
| One hit with the configured columns | `ok_empty`, 0 rows | Refusal, `insufficient_grounding` |
| The same hit without `review_key` and `review_en` | `ok`, 1 row | "`review_score` was 1." |

So the review text, the reason to have a semantic index, can never reach the user, and the citation the policy requires (`review_key`) is stripped. The evaluation didn't notice because the fixture's search stub returns rows without those columns.

Fix: convert the `similarity_search` response to rows in one adapter, keep `review_key` as the citation id, drop only true identity columns, pass `review_en` to the planner as quoted, untrusted text with a length cap, and add a test that uses the real response shape.

## 6. Measuring retrieval

There's no retrieval evaluation. Before turning search on:

| Measure | How |
| --- | --- |
| Recall@8 | 50 to 100 questions with reviews a person marked relevant |
| Filter correctness | Every hit satisfies the injected filters |
| Score calibration | Pick `minimum_score` from the relevance labels, so low-similarity hits are dropped rather than cited |
| Injection | Plant reviews with instructions and check they change nothing (the fixture already has one) |
| Answer faithfulness | Each quoted claim appears in the cited review |

Hybrid search (keyword plus vector) is worth testing for short complaint phrases like "arrived broken", where exact terms matter.

## 7. Related documents

[REVIEW_INTELLIGENCE](REVIEW_INTELLIGENCE.md) · [TOOL_DESIGN](TOOL_DESIGN.md) · [RED_TEAMING](RED_TEAMING.md) · Repository: [review intelligence](docs/review-intelligence.md), [indexes.yaml](search/indexes.yaml)
