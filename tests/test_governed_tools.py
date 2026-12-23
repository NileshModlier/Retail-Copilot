import json
import unittest
from pathlib import Path

import yaml

from agent.runtime.principal import Principal
from agent.runtime.tools import READ_ONLY, invoke
from agent.runtime.tools.validate import PII_FIELDS

ROOT = Path(__file__).resolve().parents[1]
SECRET = "person-secret@shop.test"


class Reader:
    def __init__(self, rows):
        self.rows = rows
        self.queries = []

    def fetch(self, query):
        self.queries.append(query)
        return list(self.rows)


def analyst():
    return Principal("analyst", "banner-example")


def associate():
    return Principal("store_associate", "banner-example", ("store-1",), ("region-east",), ())


def sales_args(**extra):
    payload = {
        "metric": "net_sales_amount",
        "grain": "fiscal_week",
        "time_range": {"kind": "last_closed_fiscal_week"},
    }
    payload.update(extra)
    return payload


def dumped(result):
    return json.dumps(result)


class UnknownInputTest(unittest.TestCase):
    def test_unknown_tool(self):
        result = invoke("drop_table", {}, principal=analyst(), reader=Reader([]))
        self.assertEqual(result["status"], "invalid")
        self.assertEqual(result["data"]["error_code"], "unknown_tool")
        self.assertEqual(result["data"]["rows"], [])

    def test_unknown_parameter_on_every_tool(self):
        calls = {
            "sales_trend": sales_args(foo=1),
            "review_topics": {"topic": "delivery_speed", "foo": 1},
            "reorder_list": {"foo": 1},
            "forecast_for": {"metric": "units_sold", "horizon": 2, "foo": 1},
        }
        for name, arguments in calls.items():
            with self.subTest(name=name):
                result = invoke(name, arguments, principal=analyst(), reader=Reader([]))
                self.assertEqual(result["status"], "invalid")
                self.assertEqual(result["data"]["error_code"], "unknown_parameter")
                self.assertNotIn("foo", result["data"]["rows"])

    def test_unknown_enum_and_metric(self):
        sentiment = invoke(
            "review_topics",
            {"sentiment": "angry"},
            principal=analyst(),
            reader=Reader([]),
        )
        metric = invoke(
            "sales_trend",
            sales_args(metric="not_real"),
            principal=analyst(),
            reader=Reader([]),
        )
        self.assertEqual(sentiment["data"]["error_code"], "unknown_parameter")
        self.assertNotIn("angry", dumped(sentiment))
        self.assertEqual(metric["data"]["error_code"], "unknown_metric")
        self.assertNotIn("not_real", dumped(metric))

    def test_store_outside_claim_is_not_echoed(self):
        result = invoke(
            "sales_trend",
            sales_args(filters={"store_ids": ["store-999"]}),
            principal=associate(),
            reader=Reader([]),
        )
        self.assertEqual(result["status"], "denied")
        self.assertEqual(result["refusal_code"], "out_of_scope")
        self.assertNotIn("store-999", dumped(result))
        self.assertEqual(result["data"]["rows"], [])


class TypeValidationTest(unittest.TestCase):
    def test_wrong_types(self):
        cases = {
            "sales_trend": sales_args(metric=1),
            "review_topics": {"review_score": "5"},
            "reorder_list": {"max_weeks_of_supply": "2"},
            "forecast_for": {"metric": "units_sold", "horizon": True},
        }
        for name, arguments in cases.items():
            with self.subTest(name=name):
                result = invoke(name, arguments, principal=analyst(), reader=Reader([]))
                self.assertEqual(result["status"], "invalid")
                self.assertEqual(result["data"]["error_code"], "type_mismatch")
                self.assertEqual(result["data"]["rows"], [])

    def test_string_horizon_and_filter_list(self):
        horizon = invoke(
            "forecast_for",
            {"metric": "units_sold", "horizon": "4"},
            principal=analyst(),
            reader=Reader([]),
        )
        filters = invoke(
            "sales_trend",
            sales_args(filters={"store_ids": "store-1"}),
            principal=analyst(),
            reader=Reader([]),
        )
        self.assertEqual(horizon["data"]["error_code"], "type_mismatch")
        self.assertEqual(filters["data"]["error_code"], "type_mismatch")

    def test_ratio_metric_is_not_an_aggregate_sum(self):
        result = invoke(
            "forecast_for",
            {"metric": "average_unit_retail", "horizon": 2},
            principal=analyst(),
            reader=Reader([]),
        )
        self.assertEqual(result["data"]["error_code"], "not_aggregate")


class RowLimitTest(unittest.TestCase):
    def test_limit_above_50_is_rejected(self):
        cases = {
            "sales_trend": sales_args(limit=51),
            "review_topics": {"limit": 51},
            "reorder_list": {"limit": 0},
            "forecast_for": {"metric": "units_sold", "horizon": 2, "limit": 80},
        }
        for name, arguments in cases.items():
            with self.subTest(name=name):
                result = invoke(name, arguments, principal=analyst(), reader=Reader([]))
                self.assertEqual(result["data"]["error_code"], "row_limit")
                self.assertEqual(result["data"]["rows"], [])

    def test_results_stop_at_50(self):
        sales = invoke(
            "sales_trend",
            sales_args(),
            principal=analyst(),
            reader=Reader(
                [
                    {"fiscal_week": f"2024-W{index:02d}", "net_sales_amount": index}
                    for index in range(60)
                ]
            ),
        )
        reviews = invoke(
            "review_topics",
            {},
            principal=analyst(),
            reader=Reader(
                [
                    {"topic": f"topic_{index}", "review_count": index, "average_review_score": 3}
                    for index in range(60)
                ]
            ),
        )
        reorders = invoke(
            "reorder_list",
            {},
            principal=analyst(),
            reader=Reader(
                [
                    {
                        "sku_id": f"sku-{index:02d}",
                        "store_id": "store-1",
                        "weeks_of_supply": 1,
                        "inventory_on_hand_units": 5,
                    }
                    for index in range(60)
                ]
            ),
        )
        forecast = invoke(
            "forecast_for",
            {"metric": "units_sold", "horizon": 2, "group_by": ["store_id"]},
            principal=analyst(),
            reader=Reader(
                [
                    {"fiscal_week": "2024-W01", "store_id": f"store-{index}", "units_sold": 4}
                    for index in range(30)
                ]
            ),
        )
        for name, result in {
            "sales_trend": sales,
            "review_topics": reviews,
            "reorder_list": reorders,
            "forecast_for": forecast,
        }.items():
            with self.subTest(name=name):
                self.assertEqual(result["status"], "ok")
                self.assertEqual(len(result["data"]["rows"]), 50)
                self.assertTrue(result["truncated"])
                self.assertEqual(result["quality_flags"], ["truncated_to_row_limit"])
                self.assertLessEqual(int(result["data"]["statement"].rsplit(" ", 1)[1]), 50)

    def test_statements_are_grouped_selects(self):
        reader = Reader([{"fiscal_week": "2024-W01", "net_sales_amount": 12}])
        result = invoke("sales_trend", sales_args(), principal=analyst(), reader=reader)
        statement = result["data"]["statement"]
        self.assertTrue(statement.startswith("SELECT "))
        self.assertIn("GROUP BY fiscal_week", statement)
        self.assertIn("SUM(net_sales_amount)", statement)
        self.assertIn("LIMIT 50", statement)
        self.assertNotIn(";", statement)
        for word in ("INSERT", "UPDATE", "DELETE", "MERGE", "DROP", "ALTER"):
            self.assertNotIn(word, statement)
        self.assertTrue(result["data"]["read_only"])
        self.assertTrue(READ_ONLY)


class PiiLeakageTest(unittest.TestCase):
    def test_pii_arguments_are_refused(self):
        cases = {
            "sales_trend": sales_args(customer_id=SECRET),
            "review_topics": {"email": SECRET},
            "reorder_list": {"phone": SECRET},
            "forecast_for": {"metric": "units_sold", "horizon": 2, "review_en": SECRET},
        }
        for name, arguments in cases.items():
            with self.subTest(name=name):
                result = invoke(name, arguments, principal=analyst(), reader=Reader([]))
                self.assertEqual(result["status"], "denied")
                self.assertEqual(result["refusal_code"], "disallowed_request")
                self.assertEqual(result["data"]["rows"], [])
                self.assertNotIn(SECRET, dumped(result))

    def test_pii_in_reader_rows_is_not_returned(self):
        cases = {
            "sales_trend": (
                sales_args(),
                [{"fiscal_week": "2024-W01", "net_sales_amount": 10, "customer_id": SECRET}],
            ),
            "review_topics": (
                {},
                [{"topic": "delivery_speed", "review_count": 2, "average_review_score": 4, "review_en": SECRET}],
            ),
            "reorder_list": (
                {},
                [
                    {
                        "sku_id": "sku-1",
                        "store_id": "store-1",
                        "weeks_of_supply": 1,
                        "inventory_on_hand_units": 3,
                        "email": SECRET,
                    }
                ],
            ),
            "forecast_for": (
                {"metric": "units_sold", "horizon": 1},
                [{"fiscal_week": "2024-W01", "units_sold": 8, "customer_unique_id": SECRET}],
            ),
        }
        for name, (arguments, rows) in cases.items():
            with self.subTest(name=name):
                result = invoke(name, arguments, principal=analyst(), reader=Reader(rows))
                self.assertEqual(result["status"], "denied")
                self.assertEqual(result["data"]["rows"], [])
                self.assertNotIn(SECRET, dumped(result))

    def test_email_shaped_value_is_refused(self):
        result = invoke(
            "sales_trend",
            sales_args(),
            principal=analyst(),
            reader=Reader([{"fiscal_week": SECRET, "net_sales_amount": 1}]),
        )
        self.assertEqual(result["data"]["error_code"], "pii")
        self.assertNotIn(SECRET, dumped(result))

    def test_success_columns_exclude_pii(self):
        result = invoke(
            "review_topics",
            {"topic": "product_quality", "customer_state": "SP"},
            principal=analyst(),
            reader=Reader(
                [
                    {
                        "topic": "product_quality",
                        "review_count": 4,
                        "average_review_score": 2.5,
                    }
                ]
            ),
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["data"]["row_count"], 1)
        self.assertTrue(set(result["data"]["columns"]).isdisjoint(PII_FIELDS))
        self.assertNotIn("review_en", dumped(result["data"]["rows"]))
        self.assertNotIn("customer_id", result["data"]["statement"])


class ToolContractTest(unittest.TestCase):
    def test_catalog_and_planner_allowlist(self):
        catalog = yaml.safe_load((ROOT / "agent/tools/catalog.yaml").read_text(encoding="utf-8"))
        names = {tool["name"]: tool for tool in catalog["tools"]}
        planner = json.loads(
            (ROOT / "agent/contracts/planner-decision.schema.json").read_text(encoding="utf-8")
        )
        for name in ("sales_trend", "review_topics", "reorder_list", "forecast_for"):
            self.assertEqual(names[name]["side_effect"], "none")
            self.assertTrue(names[name]["read_only"])
            self.assertTrue(names[name]["aggregate"])
            self.assertEqual(names[name]["limits"]["max_rows_to_model"], 50)
            self.assertIn(name, planner["$defs"]["toolName"]["enum"])


if __name__ == "__main__":
    unittest.main()
