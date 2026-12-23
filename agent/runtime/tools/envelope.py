from datetime import datetime, timezone
from uuid import uuid4

from agent.runtime.tools.errors import ToolRejection


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def envelope(
    *,
    tool_name: str,
    status: str,
    scope: dict,
    source_type: str,
    source_name: str,
    data: dict,
    truncated: bool = False,
    refusal_code: str | None = None,
    tool_call_id: str | None = None,
) -> dict:
    body = {
        "contract_version": 0,
        "tool_call_id": tool_call_id or str(uuid4()),
        "tool_name": tool_name,
        "status": status,
        "as_of": _now(),
        "scope_applied": scope,
        "sources": [
            {
                "source_type": source_type,
                "name": source_name,
                "version": "semantic.v0",
            }
        ],
        "truncated": truncated,
        "quality_flags": ["truncated_to_row_limit"] if truncated else [],
        "data": data,
    }
    if refusal_code:
        body["refusal_code"] = refusal_code
    return body


def rejection_envelope(tool_name: str, principal_scope: dict, source_type: str, source_name: str, error: ToolRejection, tool_call_id: str | None) -> dict:
    return envelope(
        tool_name=tool_name,
        status=error.status,
        scope=principal_scope,
        source_type=source_type,
        source_name=source_name,
        refusal_code=error.refusal_code,
        tool_call_id=tool_call_id,
        data={
            "rows": [],
            "columns": [],
            "read_only": True,
            "error_code": error.error_code,
            "message": error.message,
        },
    )
