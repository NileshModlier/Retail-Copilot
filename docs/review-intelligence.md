# Review intelligence

**Status:** pipeline and search provisioner are in the repo. They run on a Databricks SQL warehouse and a Vector Search endpoint. This workspace has not executed them.

Olist review text becomes one governed row in `retail.ai.review_insights`, then a Delta Sync AI Search index. The published table has only:

| Column | Meaning |
| --- | --- |
| `review_key` | `sha2(review_id, order_id)`. Not a customer id |
| `review_en` | English translation of the title and message |
| `topic` | One label from `sql/review_insights/topics.yaml` |
| `sentiment` | `positive`, `negative`, `neutral`, or `mixed` |
| `customer_state` | Brazilian state code |
| `category_en` | English category of the highest-priced item on the order |
| `review_score` | Source score from 1 to 5 |

Customer id, customer unique id, zip, and city are not selected into the published table. Raw Portuguese text stays in the source view for the human sample and is not indexed. Review text is untrusted data. A sentence inside a review cannot change the topic labels or the agent policy.

## Flow

```mermaid
flowchart LR
  Olist[Olist bronze tables]
  Source[review_source]
  Translate[ai_translate]
  Classify[ai_classify]
  Sentiment[ai_analyze_sentiment]
  Table[retail.ai.review_insights]
  Sample[30-row human review]
  Endpoint[review-insights-endpoint]
  Index[Delta Sync index]

  Olist --> Source
  Source --> Translate
  Translate --> Classify
  Translate --> Sentiment
  Classify --> Table
  Sentiment --> Table
  Table --> Sample
  Table --> Index
  Endpoint --> Index
```

Translation runs first because `ai_classify` and `ai_analyze_sentiment` are tuned for English. Classification uses `ai_classify` version 2.1, one label, with the descriptions in the topic file. Sentiment is the function output, not a recode of `review_score`.

Rows with no title and no message are excluded. Rows whose text contains `@` go to `retail.ai.review_insights_quarantine` and are not published. A null translation, a topic outside the taxonomy, or a sentiment outside the four values is cached with a reject reason and is not published. Delete the cache row in `retail.ai.review_text_enrichment` to send a text through the functions again.

Unchanged text is not sent to the functions on the next run. The cache key is a hash of the source text.

## Run order

Use a SQL warehouse that supports AI Functions. AI Functions are not available on Databricks SQL Classic.

1. Copy the six public Olist CSV files into `/Volumes/retail/bronze/olist/`.
2. Run `sql/review_insights/00_load_olist.sql`.
3. Run `sql/review_insights/01_review_source.sql`.
4. Run `sql/review_insights/02_review_insights.sql`.
5. Run `sql/review_insights/03_human_review.sql` to freeze the sample.
6. After labels are loaded, run `sql/review_insights/03_human_review.sql` again and read `retail.ai.review_insights_certification`.
7. Provision search:

```text
python search/review_search.py provision
```

`provision` creates `review-insights-endpoint` if needed, creates Delta Sync index `retail.ai.review_insights_index` with pipeline type `TRIGGERED`, and starts a sync. Later refreshes are:

```text
python search/review_search.py sync
```

The source table has Change Data Feed enabled. The index embeds `review_en` and syncs the other published columns. The embedding endpoint is set in `search/review_index.yaml`.

```text
python search/review_search.py query "arrived damaged" --sentiment negative --category bed_bath_table
```

The index is the searchable layer. It is not a planner tool until `certified` is true. Retrieved review text stays untrusted under POL-013.

## 30-row human review

The sample is frozen on the first run that sees at least 30 published reviews. It takes 6 reviews from each score 1 through 5, ordered by `xxhash64(review_key)`. If a score has fewer than 6 text reviews, the remainder is filled from the rest of the table to reach 30. Later runs do not replace those keys.

The reviewer exports:

```sql
SELECT
  review_key, review_score, customer_state, category_en,
  source_text, review_en, topic, sentiment
FROM retail.ai.review_insights_human_sample
ORDER BY review_score, review_key;
```

Judgments go in `eval/datasets/review_insights_labels.csv`.

| Column | Rule |
| --- | --- |
| `translation_pass` | 1 when `review_en` preserves the meaning, facts, and polarity of `source_text`. Awkward English still passes. A dropped complaint, an added fact, or a translation that answers a different review fails |
| `topic_pass` | 1 when `topic` is the dominant theme in `sql/review_insights/topics.yaml`. If two themes are equally dominant, either of those two labels passes |
| `sentiment_pass` | 1 when `sentiment` matches the text. Do not grade it from `review_score` |
| `notes` | Required when any pass column is 0 |
| `reviewer` | Reviewer name |

Load the file into `retail.ai.review_insights_human_labels`. `translation_pass`, `topic_pass`, and `sentiment_pass` must be 0 or 1.

`retail.ai.review_insights_certification` reports three accuracies and `certified`. Certification requires all 30 frozen keys and:

| Metric | Minimum |
| --- | --- |
| Translation accuracy | 0.90 |
| Topic accuracy | 0.80 |
| Sentiment accuracy | 0.85 |

The thresholds are also in `eval/review_insights_gates.yaml`. A row the reviewer cannot read is a fail, not a blank. Blank labels leave `certified` false.

The sample stores source text so the translation can be checked. That sample table is a review artifact. It is not part of the search index.
