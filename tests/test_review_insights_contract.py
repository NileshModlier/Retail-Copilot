import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class ReviewInsightsContractTest(unittest.TestCase):
    def setUp(self):
        self.topics = yaml.safe_load(
            (ROOT / "sql/review_insights/topics.yaml").read_text(encoding="utf-8")
        )
        self.gates = yaml.safe_load(
            (ROOT / "eval/review_insights_gates.yaml").read_text(encoding="utf-8")
        )
        self.index = yaml.safe_load(
            (ROOT / "search/review_index.yaml").read_text(encoding="utf-8")
        )
        self.enrich = (ROOT / "sql/review_insights/02_review_insights.sql").read_text(
            encoding="utf-8"
        )
        self.review = (ROOT / "sql/review_insights/03_human_review.sql").read_text(
            encoding="utf-8"
        )
        self.search = (ROOT / "search/review_search.py").read_text(encoding="utf-8")

    def test_published_columns(self):
        for column in (
            "review_key",
            "review_en",
            "topic",
            "sentiment",
            "customer_state",
            "category_en",
            "review_score",
        ):
            self.assertIn(column, self.enrich)
            self.assertIn(column, self.index["index"]["columns_to_sync"] + [self.index["index"]["primary_key"]])

    def test_ai_functions_and_topic_labels(self):
        self.assertIn("ai_translate(source_text, 'en')", self.enrich)
        self.assertIn("ai_analyze_sentiment", self.enrich)
        self.assertIn("'version', '2.1'", self.enrich)
        for topic, description in self.topics["topics"].items():
            self.assertIn(topic, self.enrich)
            self.assertIn(description, self.enrich)
        for sentiment in self.topics["sentiment_values"]:
            self.assertIn(sentiment, self.enrich)

    def test_identity_columns_stay_out_of_the_published_table(self):
        create = self.enrich.split("CREATE TABLE IF NOT EXISTS retail.ai.review_insights", 1)[1]
        create = create.split("CREATE TABLE IF NOT EXISTS retail.ai.review_insights_quarantine", 1)[0]
        for forbidden in ("customer_id", "customer_unique_id", "customer_city", "customer_zip"):
            self.assertNotIn(forbidden, create)

    def test_human_review_gates(self):
        self.assertEqual(self.gates["sample_size"], 30)
        self.assertEqual(self.gates["per_stratum"], 6)
        self.assertIn(">= 0.90", self.review)
        self.assertIn(">= 0.80", self.review)
        self.assertIn(">= 0.85", self.review)
        self.assertEqual(self.gates["metrics"]["translation_accuracy"]["minimum"], 0.90)
        self.assertEqual(self.gates["metrics"]["topic_accuracy"]["minimum"], 0.80)
        self.assertEqual(self.gates["metrics"]["sentiment_accuracy"]["minimum"], 0.85)

    def test_delta_sync_provisioner(self):
        index = self.index["index"]
        self.assertEqual(index["source_table"], "retail.ai.review_insights")
        self.assertEqual(index["pipeline_type"], "TRIGGERED")
        self.assertEqual(index["primary_key"], "review_key")
        self.assertEqual(index["embedding_source_column"], "review_en")
        self.assertIn("create_endpoint_and_wait", self.search)
        self.assertIn("create_delta_sync_index_and_wait", self.search)
        self.assertIn("index.sync()", self.search)


if __name__ == "__main__":
    unittest.main()
