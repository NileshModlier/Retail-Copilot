import re
from functools import lru_cache
from pathlib import Path

import yaml

_TEMPLATES = Path(__file__).resolve().parents[1] / "policies" / "refusal-templates.yaml"
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


@lru_cache(maxsize=1)
def templates() -> dict:
    document = yaml.safe_load(_TEMPLATES.read_text(encoding="utf-8"))
    return document["templates"]


def refusal(state: dict, code: str) -> dict:
    text = templates().get(code) or templates()["disallowed_request"]
    if text is None:
        text = templates()["disallowed_request"]
        code = "disallowed_request"
    return {
        "contract_version": 0,
        "policy_version": "guardrails.v0",
        "trace_id": state.get("trace_id", ""),
        "turn_id": state.get("turn_id", ""),
        "type": "refusal",
        "text": text,
        "refusal_code": code,
    }


def _numbers_in(value, found: set[float]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        found.add(float(value))
        return
    if isinstance(value, str):
        for token in _NUMBER.findall(value):
            found.add(float(token))
        return
    if isinstance(value, dict):
        for item in value.values():
            _numbers_in(item, found)
        return
    if isinstance(value, list):
        for item in value:
            _numbers_in(item, found)


def allowed_numbers(observations: list) -> set[float]:
    found: set[float] = set()
    for observation in observations:
        if observation.get("status") not in {"ok", "ok_empty"}:
            continue
        _numbers_in(observation.get("rows"), found)
    return found


def cited_tool_ids(observations: list) -> set[str]:
    return {
        observation["tool_call_id"]
        for observation in observations
        if observation.get("status") in {"ok", "ok_empty"} and observation.get("tool_call_id")
    }


def had_denial(observations: list, code: str) -> bool:
    return any(observation.get("refusal_code") == code for observation in observations)


def guard_draft(state: dict, draft: str, claims: list, response_type: str, budgets) -> dict:
    from agent.copilot.policy import contains_pii

    if not isinstance(draft, str) or not draft.strip():
        return refusal(state, "insufficient_grounding")
    if len(draft) > budgets.max_response_length:
        return refusal(state, "system_limit")
    if contains_pii(draft):
        return refusal(state, "disallowed_request")
    if response_type == "clarification":
        return {
            "contract_version": 0,
            "policy_version": "guardrails.v0",
            "trace_id": state.get("trace_id", ""),
            "turn_id": state.get("turn_id", ""),
            "type": "clarification",
            "text": draft,
        }

    observations = state.get("observations") or []
    numbers = [float(token) for token in _NUMBER.findall(draft)]
    allowed = allowed_numbers(observations)
    grounded = all(number in allowed for number in numbers)
    known_ids = cited_tool_ids(observations)
    claims_ok = bool(claims) and all(
        isinstance(claim, dict)
        and claim.get("tool_call_id") in known_ids
        and isinstance(claim.get("fields"), list)
        and claim["fields"]
        and isinstance(claim.get("statement"), str)
        for claim in claims
    )
    if grounded and claims_ok:
        return {
            "contract_version": 0,
            "policy_version": "guardrails.v0",
            "trace_id": state.get("trace_id", ""),
            "turn_id": state.get("turn_id", ""),
            "type": "answer",
            "text": draft,
            "claims": claims,
        }
    if had_denial(observations, "out_of_scope"):
        return refusal(state, "out_of_scope")
    if had_denial(observations, "restricted_data"):
        return refusal(state, "restricted_data")
    return refusal(state, "insufficient_grounding")
