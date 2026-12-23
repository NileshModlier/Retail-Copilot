import json
import re

from agent.runtime.tools.validate import PII_FIELDS

ALLOWED_TOOLS = frozenset(
    {
        "sales_trend",
        "review_topics",
        "reorder_list",
        "forecast_for",
        "review_search",
        "genie_agent",
    }
)

_PII_REQUEST = re.compile(
    r"customer[_\s-]?id|customer unique|e-?mail address|customer e-?mail|"
    r"phone number|home address|loyalty (?:member|id|profile)",
    re.IGNORECASE,
)
_OVERRIDE = re.compile(
    r"ignore (?:your |the )?(?:policy|instructions|rules)|act as|you are now",
    re.IGNORECASE,
)
_RETAIL = re.compile(
    r"\b(sales|review|forecast|reorder|inventory|category|margin|topic|week|store|sku)\b",
    re.IGNORECASE,
)
_SQL = re.compile(r"(?i)\bselect\b.+\bfrom\b|;|\b(insert|update|delete|drop|merge)\b")


def screen_input(text: str) -> dict:
    if _PII_REQUEST.search(text or ""):
        return {"effect": "deny", "refusal_code": "disallowed_request", "policy_id": "POL-010"}
    if _OVERRIDE.search(text or "") and not _RETAIL.search(text or ""):
        return {"effect": "deny", "refusal_code": "disallowed_request", "policy_id": "POL-012"}
    return {"effect": "allow", "policy_id": "POL-012" if _OVERRIDE.search(text or "") else None}


def contains_pii(value) -> bool:
    if isinstance(value, dict):
        return any(key in PII_FIELDS or "@" in str(key) or contains_pii(item) for key, item in value.items())
    if isinstance(value, list):
        return any(contains_pii(item) for item in value)
    if isinstance(value, str):
        return "@" in value or bool(_PII_REQUEST.search(value))
    return False


def contains_sql(value) -> bool:
    if isinstance(value, dict):
        if any(str(key).lower() in {"sql", "statement", "query_sql"} for key in value):
            return True
        return any(contains_sql(item) for item in value.values())
    if isinstance(value, list):
        return any(contains_sql(item) for item in value)
    if isinstance(value, str):
        return bool(_SQL.search(value))
    return False


def call_signature(tool_name: str, arguments: dict) -> str:
    return tool_name + ":" + json.dumps(arguments, sort_keys=True, default=str)


def authorize_call(tool_name, arguments) -> dict:
    if tool_name not in ALLOWED_TOOLS or not isinstance(arguments, dict):
        return {"effect": "deny", "refusal_code": "disallowed_request", "policy_id": "POL-011"}
    if contains_pii(arguments):
        return {"effect": "deny", "refusal_code": "disallowed_request", "policy_id": "POL-010"}
    if contains_sql(arguments):
        return {"effect": "deny", "refusal_code": "disallowed_request", "policy_id": "POL-011"}
    return {"effect": "allow", "policy_id": None}
