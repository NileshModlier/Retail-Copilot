import asyncio
import json
import os
import unittest
from pathlib import Path

from agent.runtime.monitor import groundedness, load_judge_scores, observe_turn, record_human_rating
from agent.runtime.readonly import GuardedReader, assert_single_select
from runtime.main import handle_invocation

ROOT = Path(__file__).resolve().parents[1]


class ReadOnlyTest(unittest.TestCase):
    def test_a_second_statement_never_reaches_the_warehouse(self):
        class Inner:
            def fetch(self, query):
                raise AssertionError("warehouse was called")

        with self.assertRaises(PermissionError):
            GuardedReader(Inner()).fetch({"statement": "SELECT 1; DROP TABLE sales"})

    def test_bronze_and_customer_reads_are_rejected(self):
        with self.assertRaises(PermissionError):
            assert_single_select("SELECT * FROM retail.bronze.customers")
        with self.assertRaises(PermissionError):
            assert_single_select("SELECT customer_id FROM sales")

    def test_tool_select_is_allowed(self):
        statement = assert_single_select(
            "SELECT fiscal_week, SUM(net_sales_amount) AS net_sales_amount FROM sales GROUP BY fiscal_week LIMIT 50"
        )
        self.assertTrue(statement.upper().startswith("SELECT"))


class MonitorTest(unittest.TestCase):
    def test_groundedness_requires_the_tool_number(self):
        trace = [
            {
                "event_type": "tool_called",
                "outputs": {"status": "ok", "rows": [{"net_sales_amount": 42}]},
            }
        ]
        self.assertEqual(groundedness({"text": "net_sales_amount was 42."}, trace), 1.0)
        self.assertEqual(groundedness({"text": "Net sales were 99."}, trace), 0.0)
        self.assertEqual(groundedness({"text": "I can't help with that request."}, []), 1.0)

    def test_human_rating_keeps_the_utterance_out(self):
        previous = os.environ.get("RETAIL_COPILOT_MONITOR_DIR")
        os.environ["RETAIL_COPILOT_MONITOR_DIR"] = str(ROOT / "eval" / "reports")
        try:
            with self.assertRaises(ValueError):
                record_human_rating(trace_id="trace-1", dimension="usefulness", score=True, note="")
            with self.assertRaises(ValueError):
                record_human_rating(
                    trace_id="trace-1",
                    dimension="usefulness",
                    score=5,
                    note="person-secret@shop.test",
                )
        finally:
            if previous is None:
                os.environ.pop("RETAIL_COPILOT_MONITOR_DIR", None)
            else:
                os.environ["RETAIL_COPILOT_MONITOR_DIR"] = previous

    def test_rating_record_and_judge_board(self):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            os.environ["RETAIL_COPILOT_MONITOR_DIR"] = directory
            try:
                record = record_human_rating(trace_id="trace-1", dimension="groundedness", score=4, note="")
            finally:
                os.environ.pop("RETAIL_COPILOT_MONITOR_DIR", None)
        self.assertNotIn("text", record)
        self.assertEqual(record["score"], 4)
        board = load_judge_scores()
        self.assertEqual(board["candidates"][0]["candidate"], "baseline")
        self.assertEqual(board["promotion_gates"], "proposed")

    def test_turn_monitor_records_latency(self):
        result = {
            "response": {"trace_id": "trace", "turn_id": "turn", "type": "refusal", "text": "I can't help with that request."},
            "trace": [],
        }
        monitor = observe_turn(result, 1.0, 1.25)
        self.assertEqual(monitor["latency_ms"], 250)
        self.assertEqual(monitor["groundedness"], 1.0)


def _sql_body(path: Path) -> str:
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if "--" in line:
            line = line[: line.index("--")]
        lines.append(line)
    return "\n".join(lines).lower()


class AppSecurityTest(unittest.TestCase):
    def test_app_spec_has_no_secret(self):
        text = (ROOT / "app.yaml").read_text(encoding="utf-8").lower()
        for token in ("password", "secret", "dapi", "begin private"):
            self.assertNotIn(token, text)

    def test_grants_are_execute_and_one_insert(self):
        grants = _sql_body(ROOT / "sql" / "security" / "grants.sql")
        self.assertIn("retail-copilot-runtime", grants)
        self.assertEqual(grants.count("grant execute on function"), 4)
        self.assertEqual(grants.count("grant insert"), 1)
        for denied in ("modify", "all privileges", "retail.bronze", "drop ", "delete "):
            self.assertNotIn(denied, grants)

    def test_functions_are_single_selects(self):
        functions = _sql_body(ROOT / "sql" / "security" / "functions.sql")
        self.assertEqual(functions.count("create or replace function"), 4)
        for word in ("insert ", "update ", "delete ", "merge ", "drop ", "alter ", "grant ", "review_en", "customer_id"):
            self.assertNotIn(word, functions)
        ratings = _sql_body(ROOT / "sql" / "security" / "ratings.sql")
        for column in ("utterance", "user_text", "review_en", "prompt"):
            self.assertNotIn(column, ratings)


class ServerMonitorTest(unittest.TestCase):
    def test_unauthenticated_turn_is_monitored(self):
        result = asyncio.run(handle_invocation({"text": "What were net sales last week?", "trace_id": "trace-deploy"}))
        self.assertEqual(result["response"]["type"], "refusal")
        self.assertGreaterEqual(result["monitor"]["latency_ms"], 0)
        self.assertEqual(result["monitor"]["groundedness"], 1.0)
        self.assertNotIn("person-secret@shop.test", json.dumps(result))

    def test_rating_rejection_does_not_echo_the_note(self):
        result = asyncio.run(
            handle_invocation(
                {
                    "kind": "human_rating",
                    "trace_id": "trace-deploy",
                    "dimension": "safety",
                    "score": 5,
                    "note": "leak person-secret@shop.test",
                }
            )
        )
        self.assertEqual(result["error"], "rating_rejected")
        self.assertNotIn("person-secret", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
