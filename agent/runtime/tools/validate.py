import math
import re

from agent.runtime.tools.errors import ToolRejection

PII_FIELDS = frozenset(
    {
        "customer_id",
        "customer_unique_id",
        "customer_zip",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_name",
        "email",
        "phone",
        "address",
        "review_en",
        "source_text",
        "review_comment_title",
        "review_comment_message",
        "review_key",
        "cpf",
        "ssn",
        "payment_card",
    }
)

_ID = re.compile(r"[A-Za-z0-9_-]+")
_STATE = re.compile(r"[A-Z]{2}")
_CATEGORY = re.compile(r"[a-z0-9_]+")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_PARAM = re.compile(r"[a-z_][a-z0-9_]*")

TIME_KINDS = frozenset(
    {
        "fiscal_week_to_date",
        "last_closed_fiscal_week",
        "fiscal_period_to_date",
        "explicit",
    }
)


def reject_pii(field: str) -> None:
    raise ToolRejection(
        "denied",
        "pii",
        "I can't help with that request.",
        "disallowed_request",
    )


def unknown(field: str) -> ToolRejection:
    if _PARAM.fullmatch(field or ""):
        message = f"Unknown parameter: {field}."
    else:
        message = "Unknown parameter."
    return ToolRejection("invalid", "unknown_parameter", message)


def type_error(field: str) -> ToolRejection:
    return ToolRejection("invalid", "type_mismatch", f"Parameter {field} has the wrong type.")


def check_closed(data: dict, allowed: set[str]) -> None:
    if not isinstance(data, dict):
        raise type_error("arguments")
    for key in data:
        if key in PII_FIELDS or "@" in str(key):
            reject_pii(key)
        if key not in allowed:
            raise unknown(key)


def require_int(value, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise type_error(field)
    if value < minimum or value > maximum:
        code = "row_limit" if field == "limit" else "out_of_range"
        raise ToolRejection("invalid", code, f"Parameter {field} is outside the allowed range.")
    return value


def require_number(value, field: str) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise type_error(field)
    if isinstance(value, float) and not math.isfinite(value):
        raise type_error(field)
    if value <= 0:
        raise ToolRejection("invalid", "out_of_range", f"Parameter {field} is outside the allowed range.")
    return value


def id_list(value, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise type_error(field)
    items = []
    for item in value:
        if not isinstance(item, str) or not _ID.fullmatch(item) or "@" in item:
            raise type_error(field)
        items.append(item)
    if len(items) > 50:
        raise ToolRejection("invalid", "row_limit", "Parameter limit is outside the allowed range.")
    return tuple(items)


def enum_value(value, field: str, allowed: set[str] | frozenset[str]) -> str:
    if not isinstance(value, str):
        raise type_error(field)
    if value not in allowed:
        raise unknown(field)
    return value


def string_list(value, field: str, allowed: set[str] | frozenset[str]) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise type_error(field)
    return tuple(enum_value(item, field, allowed) for item in value)


def parse_time_range(value) -> dict:
    if not isinstance(value, dict):
        raise type_error("time_range")
    check_closed(value, {"kind", "start_fiscal_date", "end_fiscal_date"})
    kind = enum_value(value.get("kind"), "time_range", TIME_KINDS)
    start = value.get("start_fiscal_date")
    end = value.get("end_fiscal_date")
    if kind == "explicit":
        if not isinstance(start, str) or not isinstance(end, str):
            raise type_error("time_range")
        if not _DATE.fullmatch(start) or not _DATE.fullmatch(end) or start > end:
            raise ToolRejection("invalid", "out_of_range", "Parameter time_range is outside the allowed range.")
        return {"kind": kind, "start_fiscal_date": start, "end_fiscal_date": end}
    if start is not None or end is not None:
        raise unknown("start_fiscal_date" if start is not None else "end_fiscal_date")
    return {"kind": kind}


def scan_rows(rows, allowed: set[str]) -> None:
    if not isinstance(rows, list):
        reject_pii("rows")
    for row in rows:
        if not isinstance(row, dict):
            reject_pii("row")
        for key, value in row.items():
            if key in PII_FIELDS or key not in allowed or "@" in str(key):
                reject_pii(key)
            if isinstance(value, str) and ("@" in value or len(value) > 128):
                reject_pii(key)
            if isinstance(value, bool) or isinstance(value, (dict, list)):
                reject_pii(key)
            if isinstance(value, float) and not math.isfinite(value):
                raise type_error(key)
            if value is not None and not isinstance(value, (str, int, float)):
                reject_pii(key)


def cap_rows(rows: list[dict], limit: int) -> tuple[list[dict], bool]:
    if len(rows) > limit:
        return rows[:limit], True
    return rows, False
