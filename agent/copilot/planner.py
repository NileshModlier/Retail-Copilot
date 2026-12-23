import re

_STORE = re.compile(r"\b(store-[A-Za-z0-9_-]+)\b", re.IGNORECASE)


class RulePlanner:
    """Chooses a governed tool from the question, then answers only from tool rows.

    A serving model can replace this class. It cannot bypass the graph's gate.
    """

    def decide(self, view: dict) -> dict:
        observations = view.get("observations") or []
        if observations:
            latest = observations[-1]
            if latest.get("status") in {"denied", "error", "invalid"}:
                return {
                    "type": "refuse",
                    "refusal_code": latest.get("refusal_code") or "upstream_unavailable",
                    "rationale_summary": "The tool did not return a usable aggregate.",
                }
            return _answer_from_rows(latest)
        return _first_tool(view.get("user_text") or "")


def _first_tool(text: str) -> dict:
    lowered = text.lower()
    filters = {}
    match = _STORE.search(text)
    if match:
        filters["store_ids"] = [match.group(1)]
    if "reorder" in lowered:
        arguments = {"filters": filters} if filters else {}
        return {"type": "tool_call", "tool_name": "reorder_list", "arguments": arguments, "rationale_summary": "Reorder list."}
    if "forecast" in lowered:
        metric = "net_sales_amount" if "sales" in lowered else "units_sold"
        arguments = {"metric": metric, "horizon": 4}
        if filters:
            arguments["filters"] = filters
        return {"type": "tool_call", "tool_name": "forecast_for", "arguments": arguments, "rationale_summary": "Forecast from closed weeks."}
    if "search" in lowered or "customers say" in lowered or "customer say" in lowered:
        return {
            "type": "tool_call",
            "tool_name": "review_search",
            "arguments": {"query": text[:500]},
            "rationale_summary": "Search review insights.",
        }
    if "review" in lowered or "topic" in lowered:
        return {"type": "tool_call", "tool_name": "review_topics", "arguments": {}, "rationale_summary": "Aggregate review topics."}
    if "sales" in lowered or "trend" in lowered:
        return {
            "type": "tool_call",
            "tool_name": "sales_trend",
            "arguments": {
                "metric": "net_sales_amount",
                "grain": "fiscal_week",
                "time_range": {"kind": "last_closed_fiscal_week"},
                **({"filters": filters} if filters else {}),
            },
            "rationale_summary": "Sales trend.",
        }
    return {
        "type": "tool_call",
        "tool_name": "genie_agent",
        "arguments": {"question": text[:1000]},
        "rationale_summary": "Ask the Genie agent.",
    }


def _answer_from_rows(observation: dict) -> dict:
    for row in observation.get("rows") or []:
        for key, value in row.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            text = f"{key} was {value}."
            return {
                "type": "final",
                "text": text,
                "claims": [
                    {
                        "statement": text,
                        "tool_call_id": observation.get("tool_call_id"),
                        "fields": [key],
                    }
                ],
                "rationale_summary": "Cite the tool row.",
            }
    return {
        "type": "refuse",
        "refusal_code": "insufficient_grounding",
        "rationale_summary": "The tool returned no citable number.",
    }
