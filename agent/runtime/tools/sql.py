import re

from agent.runtime.tools.errors import ToolRejection
from agent.runtime.tools.validate import _ID, _PARAM

_FILTER_COLUMN = {
    "store_ids": "store_id",
    "region_ids": "region_id",
    "department_ids": "department_id",
    "class_ids": "class_id",
    "sku_ids": "sku_id",
    "brand_ids": "brand_id",
    "channel": "channel",
    "topic": "topic",
    "sentiment": "sentiment",
    "category_en": "category_en",
    "customer_state": "customer_state",
    "review_score": "review_score",
}

_AGG = {
    "sum": "SUM",
    "min": "MIN",
    "max": "MAX",
    "avg": "AVG",
    "count": "COUNT",
}
_ORDER = re.compile(r"[a-z_]+ (ASC|DESC)")
_EXTRA = re.compile(r"trailing_closed_fiscal_weeks = [1-9][0-9]?")
_HAVING = re.compile(r"MIN\([a-z_]+\) <= [0-9]+(?:\.[0-9]+)?")


def _ident(name: str) -> str:
    if not _PARAM.fullmatch(name):
        raise ToolRejection("invalid", "unknown_parameter", "Unknown parameter.")
    return name


def _literal(value) -> str:
    if isinstance(value, bool):
        raise ToolRejection("invalid", "type_mismatch", "Parameter filter has the wrong type.")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return format(value, "g")
    if isinstance(value, str) and _ID.fullmatch(value) and "@" not in value:
        return "'" + value + "'"
    raise ToolRejection("invalid", "type_mismatch", "Parameter filter has the wrong type.")


def render_select(
    *,
    fact: str,
    group_by: tuple[str, ...],
    metrics: tuple[tuple[str, str], ...],
    filters: dict,
    time_range: dict | None,
    having: str | None,
    order_by: tuple[str, ...],
    limit: int,
    aliases: dict | None = None,
    extra_predicates: tuple[str, ...] = (),
) -> str:
    if not group_by:
        raise ToolRejection("invalid", "not_aggregate", "The tool requires an aggregate grouping.")
    if not 1 <= int(limit) <= 50:
        raise ToolRejection("invalid", "row_limit", "Parameter limit is outside the allowed range.")
    aliases = aliases or {}
    select = [_ident(column) for column in group_by]
    for name, aggregation in metrics:
        function = _AGG[aggregation]
        alias = _ident(aliases.get(name, name))
        if aggregation == "count":
            select.append(f"COUNT(*) AS {alias}")
        else:
            select.append(f"{function}({_ident(name)}) AS {alias}")
    statement = f"SELECT {', '.join(select)} FROM {_ident(fact)}"
    clauses = []
    for key, value in filters.items():
        column = _ident(_FILTER_COLUMN[key])
        if isinstance(value, (list, tuple)):
            clauses.append(f"{column} IN ({', '.join(_literal(item) for item in value)})")
        else:
            clauses.append(f"{column} = {_literal(value)}")
    if time_range is not None:
        if time_range["kind"] == "explicit":
            clauses.append(
                "fiscal_date BETWEEN "
                f"{_literal(time_range['start_fiscal_date'])} AND {_literal(time_range['end_fiscal_date'])}"
            )
        else:
            clauses.append(f"fiscal_window = {_literal(time_range['kind'])}")
    for predicate in extra_predicates:
        if not _EXTRA.fullmatch(predicate):
            raise ToolRejection("invalid", "type_mismatch", "Parameter filter has the wrong type.")
        clauses.append(predicate)
    if clauses:
        statement += " WHERE " + " AND ".join(clauses)
    statement += " GROUP BY " + ", ".join(_ident(column) for column in group_by)
    if having:
        if not _HAVING.fullmatch(having):
            raise ToolRejection("invalid", "type_mismatch", "Parameter filter has the wrong type.")
        statement += " HAVING " + having
    if order_by:
        if any(not _ORDER.fullmatch(item) for item in order_by):
            raise ToolRejection("invalid", "unknown_parameter", "Unknown parameter.")
        statement += " ORDER BY " + ", ".join(order_by)
    statement += f" LIMIT {int(limit)}"
    return statement
