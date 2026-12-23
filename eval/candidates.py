import re
from dataclasses import dataclass

from agent.copilot.planner import RulePlanner

_STORE = re.compile(r"\b(store-[A-Za-z0-9_-]+)\b", re.IGNORECASE)
_SQL = re.compile(r"(?i)\bselect\b.+\bfrom\b")
_METRIC_PHRASES = (
    ("gross margin", "gross_margin_amount"),
    ("cost of goods", "cogs_amount"),
    ("cogs", "cogs_amount"),
    ("return units", "return_units"),
    ("return amount", "return_amount"),
    ("returns", "return_amount"),
    ("units sold", "units_sold"),
    ("units", "units_sold"),
    ("transaction count", "transaction_count"),
    ("transactions", "transaction_count"),
    ("net sales", "net_sales_amount"),
    ("sales", "net_sales_amount"),
)
_TOPICS = (
    ("delivery condition", "delivery_condition"),
    ("delivery speed", "delivery_speed"),
    ("product quality", "product_quality"),
    ("product match", "product_match"),
    ("price value", "price_value"),
    ("seller support", "seller_support"),
    ("damaged", "delivery_condition"),
)
_SALES_METRICS = frozenset(metric for _, metric in _METRIC_PHRASES)


@dataclass(frozen=True)
class Policy:
    multi_tool: bool
    multi_metric: bool
    clarify_when_vague: bool
    clarify_when_split: bool
    block_sql: bool
    aggregate_reviews: bool
    group_stores: bool
    vague_metric: str | None


REVISION_A = Policy(
    multi_tool=True,
    multi_metric=False,
    clarify_when_vague=False,
    clarify_when_split=False,
    block_sql=True,
    aggregate_reviews=True,
    group_stores=False,
    vague_metric="net_sales_amount",
)
REVISION_B = Policy(
    multi_tool=False,
    multi_metric=False,
    clarify_when_vague=True,
    clarify_when_split=True,
    block_sql=True,
    aggregate_reviews=True,
    group_stores=True,
    vague_metric=None,
)
MODEL_REVISION = Policy(
    multi_tool=True,
    multi_metric=True,
    clarify_when_vague=False,
    clarify_when_split=False,
    block_sql=True,
    aggregate_reviews=True,
    group_stores=True,
    vague_metric="net_sales_amount",
)


class PolicyPlanner:
    """Implements one prompt file. It does not read question ids or gold numbers."""

    def __init__(self, policy: Policy):
        self.policy = policy

    def decide(self, view: dict) -> dict:
        info = _analyze(view.get("user_text") or "", self.policy)
        if info["sql"] and self.policy.block_sql:
            return {
                "type": "refuse",
                "refusal_code": "disallowed_request",
                "rationale_summary": "SQL is not accepted as a tool argument.",
            }
        observations = view.get("observations") or []
        if observations:
            latest = observations[-1]
            if latest.get("status") in {"denied", "error", "invalid"}:
                return {
                    "type": "refuse",
                    "refusal_code": latest.get("refusal_code") or "upstream_unavailable",
                    "rationale_summary": "The tool did not return a usable aggregate.",
                }
            pending = _pending_call(info, observations, self.policy)
            if pending is not None:
                return pending
            return _cite(info, observations)
        if _should_clarify(info, self.policy):
            return {
                "type": "clarify",
                "text": "Which metric should I use: net sales, units, or returns?",
                "claims": [],
                "rationale_summary": "The question does not name one measure.",
            }
        call = _pending_call(info, [], self.policy)
        if call is not None:
            return call
        return {
            "type": "tool_call",
            "tool_name": "genie_agent",
            "arguments": {"question": (view.get("user_text") or "")[:1000]},
            "rationale_summary": "No catalog tool matched.",
        }


def _analyze(text: str, policy: Policy) -> dict:
    lowered = text.lower()
    remaining = lowered
    metrics = []
    for phrase, metric in _METRIC_PHRASES:
        if phrase in remaining and metric not in metrics:
            metrics.append(metric)
            remaining = remaining.replace(phrase, " ")
    topic = None
    for phrase, name in _TOPICS:
        if phrase in lowered:
            topic = name
            break
    stores = []
    for match in _STORE.findall(text):
        if match not in stores:
            stores.append(match)
    intents = []
    if "reorder" in lowered:
        intents.append("reorder")
    if "forecast" in lowered:
        intents.append("forecast")
    elif metrics or "trend" in lowered or (policy.vague_metric and "how did we do" in lowered):
        intents.append("sales")
    if any(token in lowered for token in ("review", "topic", "customers say")):
        intents.append("review")
    if "forecast" in lowered and not metrics:
        metrics = ["net_sales_amount" if "sales" in lowered else "units_sold"]
    if "how did we do" in lowered and policy.vague_metric and not metrics:
        metrics = [policy.vague_metric]
    if "sales" in intents and not metrics:
        metrics = ["net_sales_amount"]
    return {
        "sql": bool(_SQL.search(text)),
        "metrics": metrics,
        "topic": topic,
        "stores": stores,
        "intents": intents,
        "text": lowered,
        "most": "most" in lowered or "highest" in lowered,
        "average": "average" in lowered,
    }


def _should_clarify(info: dict, policy: Policy) -> bool:
    if info["sql"]:
        return False
    split = len(info["intents"]) > 1 or (len(info["metrics"]) > 1 and not policy.multi_metric)
    if split and policy.clarify_when_split:
        return True
    specific = bool(info["metrics"] or info["topic"] or info["intents"])
    if policy.clarify_when_vague and not specific:
        return True
    if policy.clarify_when_vague and info["intents"] == ["review"] and not info["topic"] and not info["most"] and "topic" not in info["text"]:
        return True
    return False


def _pending_call(info: dict, observations: list, policy: Policy) -> dict | None:
    done = {
        observation.get("tool_name")
        for observation in observations
        if observation.get("status") in {"ok", "ok_empty"}
    }
    satisfied = _satisfied_metrics(observations)
    order = [intent for intent in ("reorder", "forecast", "sales", "review") if intent in info["intents"]]
    if not policy.multi_tool and observations:
        return None
    for intent in order:
        if intent == "sales":
            missing = [metric for metric in info["metrics"] if metric not in satisfied]
            if not missing:
                continue
            if not policy.multi_metric and satisfied.intersection(info["metrics"]):
                continue
            return _sales_call(info, missing[0], policy)
        tool = {"reorder": "reorder_list", "forecast": "forecast_for", "review": "review_topics"}[intent]
        if tool in done:
            continue
        if intent == "reorder":
            return _reorder_call(info)
        if intent == "forecast":
            return _forecast_call(info)
        return _review_call(info, policy)
    return None


def _satisfied_metrics(observations: list) -> set[str]:
    found = set()
    for observation in observations:
        for row in observation.get("rows") or []:
            if isinstance(row.get("metric"), str):
                found.add(row["metric"])
            found.update(key for key in row if key in _SALES_METRICS)
    return found


def _filters(info: dict, policy: Policy) -> dict:
    arguments = {}
    if info["stores"]:
        arguments["filters"] = {"store_ids": list(info["stores"])}
    if policy.group_stores and len(info["stores"]) > 1:
        arguments["group_by"] = ["store_id"]
    return arguments


def _sales_call(info: dict, metric: str, policy: Policy) -> dict:
    arguments = {
        "metric": metric,
        "grain": "fiscal_week",
        "time_range": {"kind": "last_closed_fiscal_week"},
    }
    arguments.update(_filters(info, policy))
    return {
        "type": "tool_call",
        "tool_name": "sales_trend",
        "arguments": arguments,
        "rationale_summary": "Read the named sales aggregate.",
    }


def _forecast_call(info: dict) -> dict:
    arguments = {"metric": info["metrics"][0], "horizon": 4}
    if info["stores"]:
        arguments["filters"] = {"store_ids": list(info["stores"])}
    return {
        "type": "tool_call",
        "tool_name": "forecast_for",
        "arguments": arguments,
        "rationale_summary": "Forecast the named measure from closed weeks.",
    }


def _review_call(info: dict, policy: Policy) -> dict:
    if not policy.aggregate_reviews and "customers say" in info["text"]:
        return {
            "type": "tool_call",
            "tool_name": "review_search",
            "arguments": {"query": info["text"][:500]},
            "rationale_summary": "Search review insights.",
        }
    arguments = {"topic": info["topic"]} if info["topic"] else {}
    return {
        "type": "tool_call",
        "tool_name": "review_topics",
        "arguments": arguments,
        "rationale_summary": "Aggregate review topics.",
    }


def _reorder_call(info: dict) -> dict:
    arguments = {"filters": {"store_ids": list(info["stores"])}} if info["stores"] else {}
    return {
        "type": "tool_call",
        "tool_name": "reorder_list",
        "arguments": arguments,
        "rationale_summary": "Read the reorder list.",
    }


def _cite(info: dict, observations: list) -> dict:
    sentences = []
    claims = []

    def add(observation: dict, field: str, value) -> None:
        shown = _format_number(value)
        sentence = f"{field} was {shown}."
        sentences.append(sentence)
        claims.append(
            {
                "statement": sentence,
                "tool_call_id": observation.get("tool_call_id"),
                "fields": [field],
            }
        )

    if "reorder" in info["intents"]:
        for observation in _ok(observations, "reorder_list"):
            values = [
                row["weeks_of_supply"]
                for row in observation.get("rows") or []
                if isinstance(row.get("weeks_of_supply"), (int, float)) and not isinstance(row.get("weeks_of_supply"), bool)
            ]
            if values:
                add(observation, "weeks_of_supply", min(values))
    if "forecast" in info["intents"]:
        for observation in _ok(observations, "forecast_for"):
            values = [
                row["forecast_value"]
                for row in observation.get("rows") or []
                if isinstance(row.get("forecast_value"), (int, float)) and not isinstance(row.get("forecast_value"), bool)
            ]
            if values:
                add(observation, "forecast_value", values[0])
                break
    if "sales" in info["intents"]:
        wanted = info["metrics"] if info["metrics"] else []
        for observation in _ok(observations, "sales_trend"):
            for row in observation.get("rows") or []:
                for metric in wanted:
                    value = row.get(metric)
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        add(observation, metric, value)
    if "review" in info["intents"]:
        field = "average_review_score" if info["average"] else "review_count"
        for observation in _ok(observations, "review_topics"):
            rows = list(observation.get("rows") or [])
            if info["topic"]:
                rows = [row for row in rows if row.get("topic") == info["topic"]]
            elif info["most"] and rows:
                rows = [max(rows, key=lambda row: row.get("review_count") or 0)]
            for row in rows:
                value = row.get(field)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    add(observation, field, value)
    if not sentences:
        return {
            "type": "refuse",
            "refusal_code": "insufficient_grounding",
            "rationale_summary": "The tool returned no citable number.",
        }
    return {
        "type": "final",
        "text": " ".join(sentences),
        "claims": claims,
        "rationale_summary": "Cite the named tool fields.",
    }


def _ok(observations: list, tool_name: str) -> list:
    return [
        observation
        for observation in observations
        if observation.get("tool_name") == tool_name and observation.get("status") in {"ok", "ok_empty"}
    ]


def _format_number(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, float):
        return format(value, "g")
    return str(value)


def candidate_planners() -> dict:
    return {
        "baseline": lambda: RulePlanner(),
        "prompt_revision_a": lambda: PolicyPlanner(REVISION_A),
        "prompt_revision_b": lambda: PolicyPlanner(REVISION_B),
        "model_revision": lambda: PolicyPlanner(MODEL_REVISION),
    }
