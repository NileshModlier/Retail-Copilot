# Review Intelligence

**How Olist customer reviews become a governed, English, topic-labelled table with Databricks AI Functions, how failures are quarantined, how a human certifies the output, and what still leaks through**

> **Evidence boundary.** The pipeline is **defined** in four SQL files under [sql/review_insights/](sql/review_insights/02_review_insights.sql). It has **never run**: no review has been translated or classified, and the human label file holds only a header. Five contract tests check the SQL text and were **run** on 29 November 2026. AI Function behaviour below comes from Databricks documentation, checked on the same date.

---

## 1. The flow

```mermaid
flowchart LR
  V[(UC volume<br/>Olist CSVs)] --> B[bronze tables<br/>read_files]
  B --> C[review_candidates<br/>text + state + category]
  C --> S[review_source<br/>no '@']
  C --> Q1[rejected_email]
  S --> T[ai_translate to en<br/>new text_hash only]
  T --> K[ai_classify 2.1<br/>+ ai_analyze_sentiment]
  K --> E[(review_text_enrichment<br/>by text_hash)]
  E --> I[(review_insights<br/>7 columns)]
  E --> Q2[(quarantine)]
  Q1 --> Q2
  I --> H[30-row human sample]
  H --> CERT{certified?}
```

| Step | File | What it does |
| --- | --- | --- |
| Load | `00_load_olist.sql` | Creates `retail.bronze.olist_*` from six CSVs in a volume with `read_files` |
| Source | `01_review_source.sql` | One row per review and order: title and message joined, state, category of the highest-priced item, `review_key = sha2(review_id|order_id)`, `text_hash = sha2(text)`. Drops reviews with no text. Splits off text containing `@` |
| Enrich | `02_review_insights.sql` | Translates only text hashes not seen before, classifies topic and sentiment, records reject reasons, publishes seven columns |
| Certify | `03_human_review.sql` | Freezes a stratified 30-row sample once, joins human labels, computes a `certified` flag |

Customer id, unique id, ZIP prefix, and city stop at the source view. The published table is `review_key`, `review_en`, `topic`, `sentiment`, `customer_state`, `category_en`, `review_score`, with a primary key and Change Data Feed on, which the AI Search Delta Sync index needs.

## 2. The AI Functions

| Function | Call in the repository | Documented behaviour |
| --- | --- | --- |
| `ai_translate(text, 'en')` | Portuguese source to English | Supports English, French, German, Hindi, Italian, Portuguese, Spanish, Thai. "Tuned for English" |
| `ai_classify(text, labels, options)` | Labels as a JSON object of seven topics with descriptions. `map('version', '2.1', 'multilabel', 'false', 'instructions', ...)` | Version 2.1 returns a `VARIANT`: `response[0].value`, plus `error_message`. Object-form labels carry descriptions up to 1,000 characters. Not on SQL Classic. Can't be used in a view |
| `ai_analyze_sentiment(text)` | On the English text | Returns `positive`, `negative`, `neutral`, or `mixed`, or `NULL` if undetected |

The repository uses each one correctly as documented: version 2.1 is pinned, the result is read with `topic_result:response[0].value::STRING`, classification runs in a `CREATE TABLE AS` rather than a view, and the instructions say text inside the review can't change the label set. Topic and sentiment run on the English text, so their quality depends on the translation.

The seven topics ([topics.yaml](sql/review_insights/topics.yaml)): `delivery_speed`, `delivery_condition`, `product_quality`, `product_match`, `price_value`, `seller_support`, `other`.

## 3. Quarantine and idempotency

| Reject reason | Retryable | Cause |
| --- | --- | --- |
| `possible_email` | No | Source text contains `@` |
| `null_translation` | Yes | `ai_translate` returned null or blank |
| `classify_error` | No | `ai_classify` returned null or an `error_message` |
| `topic_out_of_taxonomy` | No | Label outside the seven |
| `sentiment_out_of_range` | No | Sentiment outside the four values |

Enrichment is keyed by `text_hash`, so identical text is translated once, and reruns only process new text. The final `MERGE` updates a published row only when a value changed, and a `DELETE` removes rows whose source disappeared or whose enrichment was rejected. That's a careful, incremental design. Two gaps: `null_translation` is marked retryable, but the enrichment table already holds that hash, so the anti-join never retries it; and nothing records which model version produced a label.

## 4. Personal data

**[F12](PROJECT_COMPLETION.md#5-findings) (Medium).** The only content screen anywhere in the pipeline, the runtime, and the traces is the `@` character:

| Where | Screen | What passes |
| --- | --- | --- |
| `review_source` | `source_text NOT LIKE '%@%'` | Phone numbers, CPF numbers, names, street addresses written in the review |
| `review_insights.review_en` | None beyond the above | The same, translated, then embedded into the AI Search index |
| Runtime output check | `@` plus a keyword regex | Phone and document numbers |
| Trace redaction | Keys named like PII, strings with `@` | A phone number in the question ([MONITORING](MONITORING.md)) |

How often Olist reviews contain such details wasn't measured, because the data isn't in the repository. Databricks lists `ai_mask` among the AI Functions for masking entities in text. Running it on `review_en` before publishing, and keeping a pattern screen for Brazilian phone and CPF formats as a second layer, would close most of this. The human sample table also stores the raw `source_text`, so its access should be limited to the reviewers.

## 5. Human certification

`03_human_review.sql` freezes 30 reviews, six per review score, and certifies when every row is labelled and translation accuracy is at least 0.90, topic 0.80, and sentiment 0.85. The app keeps review search off until a person sets `RETAIL_COPILOT_REVIEW_CERTIFIED=1`.

**[F17](PROJECT_COMPLETION.md#5-findings) (Low).** Thirty labels are a sanity check, not a measurement:

| Result at the gate | Point estimate | 95% interval (Wilson) |
| --- | ---: | --- |
| Topic, 24 of 30 | 0.80 | 0.63 to 0.91 |
| Sentiment, 26 of 30 | 0.87 | 0.70 to 0.95 |
| Translation, 27 of 30 | 0.90 | 0.74 to 0.97 |

Put the other way, by the binomial distribution: a classifier with 70% true topic accuracy passes the 0.80 gate 16% of the time, one at 75% passes 35% of the time, and one at exactly 80% fails 39% of the time. Also, the labels file holds only its header, so certification has never happened, and the flag is an environment variable a person sets by hand, not a value read from the certification view. Better: 200 to 400 labelled rows stratified by topic as well as score, per-topic accuracy, a second labeller on a subset for agreement, and the app reading `certified` from the view.

## 6. Cost and scale

Not measured. The public Olist dataset has about 100,000 reviews, of which a minority have text. Each distinct text costs three model calls (translate, classify, sentiment). The `text_hash` design means that cost is paid once. AI Functions bill compute and, for some functions, inference separately, with usage in `system.billing.usage`. Run the pipeline once on a sample, read the billing table, and extrapolate before scheduling it.

## 7. What a reviewer can check today

| Check | How |
| --- | --- |
| Published columns and no identity columns | `tests/test_review_insights_contract.py` |
| Topic labels in SQL match `topics.yaml` | Same file |
| Gates in SQL match `review_insights_gates.yaml` | Same file |
| The provisioner reads `review_index.yaml` | Same file |

These test text, not behaviour. The first behavioural test is a run on a workspace.

## 8. Related documents

[AI_SEARCH](AI_SEARCH.md) · [GUARDRAILS](GUARDRAILS.md) · Repository: [review intelligence](docs/review-intelligence.md), [gates](eval/review_insights_gates.yaml)
