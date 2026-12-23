from agent.runtime.principal import Principal
from agent.runtime.tools.envelope import envelope
from agent.runtime.tools.execute import forecast_for, reorder_list, review_topics, sales_trend

TOOLS = {
    "sales_trend": sales_trend,
    "review_topics": review_topics,
    "reorder_list": reorder_list,
    "forecast_for": forecast_for,
}

READ_ONLY = frozenset(TOOLS)


def invoke(tool_name, arguments, *, principal: Principal, reader, tool_call_id: str | None = None):
    if not isinstance(tool_name, str) or tool_name not in TOOLS:
        return envelope(
            tool_name=tool_name if isinstance(tool_name, str) else "unknown",
            status="invalid",
            scope={
                "banner_id": principal.banner_id,
                "store_ids": [],
                "region_ids": [],
                "department_ids": [],
            },
            source_type="semantic_model",
            source_name="sales",
            tool_call_id=tool_call_id,
            data={
                "rows": [],
                "columns": [],
                "read_only": True,
                "error_code": "unknown_tool",
                "message": "Unknown parameter.",
            },
        )
    return TOOLS[tool_name](
        arguments,
        principal=principal,
        reader=reader,
        tool_call_id=tool_call_id,
    )
