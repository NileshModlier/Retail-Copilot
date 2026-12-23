from agent.runtime.principal import Principal
from agent.runtime.tools.arguments import (
    forecast_arguments,
    reorder_arguments,
    review_arguments,
    sales_arguments,
)
from agent.runtime.tools.envelope import envelope, rejection_envelope
from agent.runtime.tools.errors import ToolRejection
from agent.runtime.tools.scope import bind_scope, scope_applied
from agent.runtime.tools.sql import render_select
from agent.runtime.tools.validate import cap_rows, scan_rows

SALES_SOURCE = ("semantic_model", "sales")
REVIEW_SOURCE = ("semantic_model", "review_insights")
INVENTORY_SOURCE = ("inventory_snapshot", "inventory_position")


def _empty_scope(principal: Principal) -> dict:
    return scope_applied(principal, {})


def _run(tool_name, source, principal, reader, tool_call_id, build):
    source_type, source_name = source
    try:
        if reader is None or not hasattr(reader, "fetch"):
            raise ToolRejection("error", "upstream_unavailable", "The data service didn't respond.", "upstream_unavailable")
        built = build()
        rows = reader.fetch(built["query"])
        scan_rows(rows, built["input_columns"])
        projected = built["project"](rows)
        scan_rows(projected, set(built["columns"]))
        limited, truncated = cap_rows(projected, built["limit"])
        status = "ok" if limited else "ok_empty"
        return envelope(
            tool_name=tool_name,
            status=status,
            scope=built["scope"],
            source_type=source_type,
            source_name=source_name,
            truncated=truncated,
            tool_call_id=tool_call_id,
            data={
                "rows": limited,
                "columns": list(built["columns"]),
                "statement": built["statement"],
                "read_only": True,
                "row_count": len(limited),
            },
        )
    except ToolRejection as error:
        return rejection_envelope(
            tool_name,
            _empty_scope(principal),
            source_type,
            source_name,
            error,
            tool_call_id,
        )


def _project(rows: list[dict], columns: tuple[str, ...]) -> list[dict]:
    projected = []
    for row in rows:
        if any(row.get(column) is None for column in columns):
            continue
        projected.append({column: row[column] for column in columns})
    return projected


def sales_trend(arguments, *, principal: Principal, reader, tool_call_id: str | None = None):
    def build():
        parsed = sales_arguments(arguments, principal)
        filters = bind_scope(parsed["filters"], principal)
        group_by = (parsed["grain"],) + parsed["group_by"]
        columns = group_by + (parsed["metric"],)
        statement = render_select(
            fact="sales",
            group_by=group_by,
            metrics=((parsed["metric"], "sum"),),
            filters=filters,
            time_range=parsed["time_range"],
            having=None,
            order_by=(parsed["grain"] + " ASC",),
            limit=parsed["limit"],
        )
        return {
            "query": {"statement": statement, "limit": parsed["limit"]},
            "statement": statement,
            "input_columns": set(columns),
            "columns": columns,
            "limit": parsed["limit"],
            "scope": scope_applied(principal, filters),
            "project": lambda rows: _project(rows, columns),
        }

    return _run("sales_trend", SALES_SOURCE, principal, reader, tool_call_id, build)


def review_topics(arguments, *, principal: Principal, reader, tool_call_id: str | None = None):
    def build():
        parsed = review_arguments(arguments)
        group_by = parsed["group_by"]
        columns = group_by + ("review_count", "average_review_score")
        statement = render_select(
            fact="review_insights",
            group_by=group_by,
            metrics=(("review_count", "count"), ("review_score", "avg")),
            filters=parsed["filters"],
            time_range=None,
            having=None,
            order_by=("review_count DESC",),
            limit=parsed["limit"],
            aliases={"review_score": "average_review_score"},
        )

        def project(rows):
            normalized = []
            for row in rows:
                copied = dict(row)
                if "review_score" in copied and "average_review_score" not in copied:
                    copied["average_review_score"] = copied.pop("review_score")
                normalized.append(copied)
            normalized.sort(key=lambda item: (-(item.get("review_count") or 0), str(item.get("topic", ""))))
            return _project(normalized, columns)

        return {
            "query": {"statement": statement, "limit": parsed["limit"]},
            "statement": statement,
            "input_columns": set(group_by) | {"review_count", "average_review_score", "review_score"},
            "columns": columns,
            "limit": parsed["limit"],
            "scope": scope_applied(principal, {}),
            "project": project,
        }

    return _run("review_topics", REVIEW_SOURCE, principal, reader, tool_call_id, build)


def reorder_list(arguments, *, principal: Principal, reader, tool_call_id: str | None = None):
    def build():
        parsed = reorder_arguments(arguments)
        filters = bind_scope(parsed["filters"], principal)
        columns = ("sku_id", "store_id", "weeks_of_supply", "inventory_on_hand_units")
        threshold = parsed["max_weeks_of_supply"]
        statement = render_select(
            fact="inventory_position",
            group_by=("sku_id", "store_id"),
            metrics=(("weeks_of_supply", "min"), ("inventory_on_hand_units", "sum")),
            filters=filters,
            time_range=None,
            having=f"MIN(weeks_of_supply) <= {threshold if isinstance(threshold, int) else format(threshold, 'g')}",
            order_by=("weeks_of_supply ASC", "sku_id ASC"),
            limit=parsed["limit"],
        )

        def project(rows):
            kept = [
                row
                for row in rows
                if isinstance(row.get("weeks_of_supply"), (int, float))
                and not isinstance(row.get("weeks_of_supply"), bool)
                and row["weeks_of_supply"] <= threshold
            ]
            kept.sort(key=lambda item: (item["weeks_of_supply"], str(item.get("sku_id", ""))))
            return _project(kept, columns)

        return {
            "query": {"statement": statement, "limit": parsed["limit"]},
            "statement": statement,
            "input_columns": set(columns),
            "columns": columns,
            "limit": parsed["limit"],
            "scope": scope_applied(principal, filters),
            "project": project,
        }

    return _run("reorder_list", INVENTORY_SOURCE, principal, reader, tool_call_id, build)


def forecast_for(arguments, *, principal: Principal, reader, tool_call_id: str | None = None):
    def build():
        parsed = forecast_arguments(arguments, principal)
        filters = bind_scope(parsed["filters"], principal)
        history_group = ("fiscal_week",) + parsed["group_by"]
        statement = render_select(
            fact="sales",
            group_by=history_group,
            metrics=((parsed["metric"], "sum"),),
            filters=filters,
            time_range=None,
            having=None,
            order_by=("fiscal_week DESC",),
            limit=parsed["limit"],
            extra_predicates=(f"trailing_closed_fiscal_weeks = {parsed['history_weeks']}",),
        )
        columns = parsed["group_by"] + ("horizon_week", "metric", "forecast_value")

        def project(rows):
            buckets: dict[tuple, list] = {}
            for row in rows:
                key = tuple(row.get(column) for column in parsed["group_by"])
                value = row.get(parsed["metric"])
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    continue
                buckets.setdefault(key, []).append(value)
            output = []
            for key in sorted(buckets, key=lambda item: tuple(str(part) for part in item)):
                if any(part is None for part in key):
                    continue
                values = buckets[key][: parsed["history_weeks"]]
                if not values:
                    continue
                baseline = round(sum(values) / len(values), 2)
                for step in range(1, parsed["horizon"] + 1):
                    item = {column: key[index] for index, column in enumerate(parsed["group_by"])}
                    item["horizon_week"] = step
                    item["metric"] = parsed["metric"]
                    item["forecast_value"] = baseline
                    output.append(item)
            return output

        return {
            "query": {"statement": statement, "limit": parsed["limit"]},
            "statement": statement,
            "input_columns": set(history_group) | {parsed["metric"]},
            "columns": columns,
            "limit": parsed["limit"],
            "scope": scope_applied(principal, filters),
            "project": project,
        }

    return _run("forecast_for", SALES_SOURCE, principal, reader, tool_call_id, build)
