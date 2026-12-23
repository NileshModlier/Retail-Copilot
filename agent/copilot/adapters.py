from agent.runtime.principal import Principal
from agent.runtime.tools import invoke
from agent.runtime.tools.envelope import envelope
from agent.runtime.tools.validate import PII_FIELDS

UC_FUNCTIONS = {
    "sales_trend": "retail.ai.sales_trend",
    "review_topics": "retail.ai.review_topics",
    "reorder_list": "retail.ai.reorder_list",
    "forecast_for": "retail.ai.forecast_for",
}

SEARCH_COLUMNS = ("topic", "sentiment", "category_en", "customer_state", "review_score")
MAX_SEARCH_HITS = 8


def _principal(raw: dict) -> Principal:
    return Principal(
        role=raw["role"],
        banner_id=raw["banner_id"],
        store_ids=tuple(raw.get("store_ids") or ()),
        region_ids=tuple(raw.get("region_ids") or ()),
        department_ids=tuple(raw.get("department_ids") or ()),
    )


def _clean_rows(rows: list) -> list:
    cleaned = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if any(key in PII_FIELDS for key in row):
            return []
        if any(isinstance(value, str) and "@" in value for value in row.values()):
            continue
        cleaned.append({key: value for key, value in row.items() if key not in PII_FIELDS and key != "review_en"})
    return cleaned


class ToolRouter:
    def __init__(self, reader, search=None, genie=None):
        self.reader = reader
        self.search = search
        self.genie = genie

    def call(self, tool_name: str, arguments: dict, principal: dict) -> dict:
        if tool_name in UC_FUNCTIONS:
            result = invoke(tool_name, arguments, principal=_principal(principal), reader=self.reader)
            result["data"] = dict(result.get("data") or {})
            result["data"]["uc_function"] = UC_FUNCTIONS[tool_name]
            result["data"]["rows"] = _clean_rows(result["data"].get("rows") or [])
            return result
        if tool_name == "review_search":
            return self._search(arguments, principal)
        if tool_name == "genie_agent":
            return self._genie(arguments, principal)
        return envelope(
            tool_name=tool_name if isinstance(tool_name, str) else "unknown",
            status="invalid",
            scope=_scope(principal),
            source_type="semantic_model",
            source_name="sales",
            data={"rows": [], "columns": [], "read_only": True, "error_code": "unknown_tool"},
        )

    def _search(self, arguments: dict, principal: dict) -> dict:
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip() or len(query) > 500:
            return _invalid("review_search", principal, "type_mismatch")
        limit = arguments.get("num_results", MAX_SEARCH_HITS)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_SEARCH_HITS:
            return _invalid("review_search", principal, "row_limit")
        if self.search is None:
            return _invalid("review_search", principal, "upstream_unavailable", status="error", refusal="upstream_unavailable")
        hits = self.search(query, arguments.get("filters") or {}, _principal(principal))
        rows = _clean_rows(list(hits or []))[:limit]
        columns = [column for column in SEARCH_COLUMNS if any(column in row for row in rows)]
        return envelope(
            tool_name="review_search",
            status="ok" if rows else "ok_empty",
            scope=_scope(principal),
            source_type="vector_index",
            source_name="retail.ai.review_insights_index",
            data={"rows": rows, "columns": columns, "read_only": True, "untrusted": True},
        )

    def _genie(self, arguments: dict, principal: dict) -> dict:
        question = arguments.get("question")
        if not isinstance(question, str) or not question.strip() or len(question) > 1000:
            return _invalid("genie_agent", principal, "type_mismatch")
        if self.genie is None:
            return _invalid("genie_agent", principal, "upstream_unavailable", status="error", refusal="upstream_unavailable")
        rows = _clean_rows(list(self.genie(question, _principal(principal)) or []))
        if rows and any(key in PII_FIELDS for row in rows for key in row):
            rows = []
        return envelope(
            tool_name="genie_agent",
            status="ok" if rows else "ok_empty",
            scope=_scope(principal),
            source_type="semantic_model",
            source_name="genie_agent",
            data={"rows": rows[:50], "columns": sorted({key for row in rows for key in row}), "read_only": True},
        )


def _scope(principal: dict) -> dict:
    return {
        "banner_id": principal.get("banner_id", ""),
        "store_ids": list(principal.get("store_ids") or []),
        "region_ids": list(principal.get("region_ids") or []),
        "department_ids": list(principal.get("department_ids") or []),
    }


def _invalid(tool_name, principal, error_code, status="invalid", refusal=None):
    return envelope(
        tool_name=tool_name,
        status=status,
        scope=_scope(principal),
        source_type="semantic_model",
        source_name=tool_name,
        refusal_code=refusal,
        data={"rows": [], "columns": [], "read_only": True, "error_code": error_code},
    )
