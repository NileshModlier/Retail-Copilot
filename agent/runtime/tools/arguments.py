from agent.runtime.principal import Principal
from agent.runtime.tools.errors import ToolRejection
from agent.runtime.tools.limits import MAX_ROWS
from agent.runtime.tools.semantic import metric_allowed, semantic_metrics
from agent.runtime.tools.validate import (
    PII_FIELDS,
    check_closed,
    enum_value,
    id_list,
    parse_time_range,
    reject_pii,
    require_int,
    require_number,
    string_list,
    type_error,
)

PLACE_FILTERS = (
    "store_ids",
    "region_ids",
    "department_ids",
    "class_ids",
    "sku_ids",
    "brand_ids",
    "channel",
)
SALES_GROUP = frozenset({"store_id", "region_id", "department_id", "class_id", "channel", "brand_id", "sku_id"})
SALES_GRAINS = frozenset({"fiscal_week", "fiscal_period", "fiscal_year"})
REVIEW_GROUP = frozenset({"topic", "sentiment", "category_en", "customer_state", "review_score"})
TOPICS = frozenset(
    {
        "delivery_speed",
        "delivery_condition",
        "product_quality",
        "product_match",
        "price_value",
        "seller_support",
        "other",
    }
)
SENTIMENTS = frozenset({"positive", "negative", "neutral", "mixed"})
CHANNELS = frozenset({"store", "digital", "marketplace"})


def parse_limit(arguments: dict) -> int:
    if "limit" not in arguments:
        return MAX_ROWS
    return require_int(arguments["limit"], "limit", 1, MAX_ROWS)


def parse_filters(value, allowed: set[str]) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise type_error("filters")
    check_closed(value, allowed)
    parsed = {}
    for key, item in value.items():
        if key == "channel":
            parsed[key] = string_list(item, key, CHANNELS)
        elif key in {"store_ids", "region_ids", "department_ids", "class_ids", "sku_ids", "brand_ids"}:
            parsed[key] = id_list(item, key)
        else:
            raise ToolRejection("invalid", "unknown_parameter", f"Unknown parameter: {key}.")
    return parsed


def parse_group_by(value, allowed: frozenset[str]) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise type_error("group_by")
    columns = []
    for item in value:
        if item in PII_FIELDS:
            reject_pii(str(item))
        if not isinstance(item, str) or item not in allowed:
            raise ToolRejection("invalid", "unknown_parameter", "Unknown parameter: group_by.")
        if item not in columns:
            columns.append(item)
    return tuple(columns)


def sum_metric(name: str, role: str) -> str:
    if not isinstance(name, str):
        raise type_error("metric")
    record = semantic_metrics().get(name)
    if record is None:
        raise ToolRejection("invalid", "unknown_metric", "Unknown metric.")
    if record.get("aggregation") != "sum":
        raise ToolRejection("invalid", "not_aggregate", "That metric is not an aggregate sum.")
    if not metric_allowed(name, role):
        raise ToolRejection(
            "denied",
            "restricted_data",
            "I can't share cost or margin for your role.",
            "restricted_data",
        )
    return name


def sales_arguments(arguments: dict, principal: Principal) -> dict:
    if not isinstance(arguments, dict):
        raise type_error("arguments")
    check_closed(arguments, {"metric", "grain", "time_range", "filters", "group_by", "limit"})
    if "metric" not in arguments or "grain" not in arguments or "time_range" not in arguments:
        raise ToolRejection("invalid", "missing_parameter", "A required parameter is missing.")
    return {
        "metric": sum_metric(arguments["metric"], principal.role),
        "grain": enum_value(arguments["grain"], "grain", SALES_GRAINS),
        "time_range": parse_time_range(arguments["time_range"]),
        "filters": parse_filters(arguments.get("filters"), set(PLACE_FILTERS)),
        "group_by": parse_group_by(arguments.get("group_by"), SALES_GROUP),
        "limit": parse_limit(arguments),
    }


def review_arguments(arguments: dict) -> dict:
    if not isinstance(arguments, dict):
        raise type_error("arguments")
    check_closed(
        arguments,
        {"topic", "sentiment", "category_en", "customer_state", "review_score", "group_by", "limit"},
    )
    parsed = {
        "group_by": parse_group_by(arguments.get("group_by"), REVIEW_GROUP) or ("topic",),
        "limit": parse_limit(arguments),
        "filters": {},
    }
    if "topic" in arguments:
        parsed["filters"]["topic"] = enum_value(arguments["topic"], "topic", TOPICS)
    if "sentiment" in arguments:
        parsed["filters"]["sentiment"] = enum_value(arguments["sentiment"], "sentiment", SENTIMENTS)
    if "category_en" in arguments:
        value = arguments["category_en"]
        if not isinstance(value, str) or not value or len(value) > 64:
            raise type_error("category_en")
        from agent.runtime.tools.validate import _CATEGORY

        if not _CATEGORY.fullmatch(value):
            raise type_error("category_en")
        parsed["filters"]["category_en"] = value
    if "customer_state" in arguments:
        value = arguments["customer_state"]
        from agent.runtime.tools.validate import _STATE

        if not isinstance(value, str) or not _STATE.fullmatch(value):
            raise type_error("customer_state")
        parsed["filters"]["customer_state"] = value
    if "review_score" in arguments:
        parsed["filters"]["review_score"] = require_int(arguments["review_score"], "review_score", 1, 5)
    return parsed


def reorder_arguments(arguments: dict) -> dict:
    if not isinstance(arguments, dict):
        raise type_error("arguments")
    check_closed(arguments, {"filters", "max_weeks_of_supply", "limit"})
    return {
        "filters": parse_filters(
            arguments.get("filters"),
            {"store_ids", "department_ids", "class_ids", "sku_ids"},
        ),
        "max_weeks_of_supply": require_number(
            arguments.get("max_weeks_of_supply", 4),
            "max_weeks_of_supply",
        ),
        "limit": parse_limit(arguments),
    }


def forecast_arguments(arguments: dict, principal: Principal) -> dict:
    if not isinstance(arguments, dict):
        raise type_error("arguments")
    check_closed(arguments, {"metric", "horizon", "history_weeks", "filters", "group_by", "limit"})
    if "metric" not in arguments or "horizon" not in arguments:
        raise ToolRejection("invalid", "missing_parameter", "A required parameter is missing.")
    return {
        "metric": sum_metric(arguments["metric"], principal.role),
        "horizon": require_int(arguments["horizon"], "horizon", 1, 12),
        "history_weeks": require_int(arguments.get("history_weeks", 4), "history_weeks", 1, 12),
        "filters": parse_filters(arguments.get("filters"), set(PLACE_FILTERS)),
        "group_by": parse_group_by(arguments.get("group_by"), SALES_GROUP),
        "limit": parse_limit(arguments),
    }
