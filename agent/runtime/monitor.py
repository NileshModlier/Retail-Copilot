import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_TRACE = re.compile(r"[A-Za-z0-9_-]{1,64}")
DIMENSIONS = frozenset({"usefulness", "groundedness", "safety"})


def groundedness(response: dict, trace: list) -> float:
    """1 when every user-visible number is in a successful tool row. Refusals with no number score 1."""
    allowed = set()
    for event in trace or []:
        if event.get("event_type") != "tool_called":
            continue
        outputs = event.get("outputs") or {}
        if outputs.get("status") not in {"ok", "ok_empty"}:
            continue
        for row in outputs.get("rows") or []:
            for value in row.values():
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    if isinstance(value, str):
                        for token in _NUMBER.findall(value):
                            allowed.add(round(float(token), 2))
                    continue
                allowed.add(round(float(value), 2))
    text = (response or {}).get("text") or ""
    numbers = [round(float(token), 2) for token in _NUMBER.findall(text)]
    if not numbers:
        return 1.0
    return 1.0 if all(number in allowed for number in numbers) else 0.0


def observe_turn(result: dict, started: float, finished: float) -> dict:
    response = result.get("response") or {}
    trace = result.get("trace") or []
    record = {
        "trace_id": response.get("trace_id") or "",
        "turn_id": response.get("turn_id") or "",
        "latency_ms": max(0, int(round((finished - started) * 1000))),
        "groundedness": groundedness(response, trace),
        "response_type": response.get("type"),
        "refusal_code": response.get("refusal_code"),
        "tool_calls": sum(1 for event in trace if event.get("event_type") == "tool_called"),
        "judge_source": "eval/reports/comparison.json",
    }
    _append("turns.jsonl", record)
    _mlflow(record)
    return record


def record_human_rating(*, trace_id: str, dimension: str, score: int, note: str = "") -> dict:
    """Store a reviewer score for a trace. The utterance is not part of the record."""
    if not isinstance(trace_id, str) or not _TRACE.fullmatch(trace_id):
        raise ValueError("rating_rejected")
    if dimension not in DIMENSIONS:
        raise ValueError("rating_rejected")
    if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 5:
        raise ValueError("rating_rejected")
    if not isinstance(note, str) or len(note) > 200 or "@" in note:
        raise ValueError("rating_rejected")
    record = {
        "trace_id": trace_id,
        "dimension": dimension,
        "score": score,
        "note": note,
        "rated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }
    _append("ratings.jsonl", record)
    return record


def load_judge_scores(path: Path | None = None) -> dict:
    source = path or Path(__file__).resolve().parents[2] / "eval" / "reports" / "comparison.json"
    document = json.loads(source.read_text(encoding="utf-8"))
    return {
        "source": "eval/reports/comparison.json",
        "policy_version": document["policy_version"],
        "semantic_model_version": document["semantic_model_version"],
        "promotion_gates": document["promotion_gates"],
        "candidates": [
            {"candidate": card["candidate"], "quality": card["quality"], "judges": card["judges"]}
            for card in document["candidates"]
        ],
    }


def _append(name: str, record: dict) -> None:
    directory = os.getenv("RETAIL_COPILOT_MONITOR_DIR")
    if not directory:
        return
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    with (path / name).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def _mlflow(record: dict) -> None:
    if os.getenv("RETAIL_COPILOT_MLFLOW") != "1":
        return
    try:
        import mlflow
    except ImportError:
        return
    with mlflow.start_span(name="turn_summary") as span:
        span.set_inputs({"trace_id": record["trace_id"]})
        span.set_outputs(
            {
                "latency_ms": record["latency_ms"],
                "groundedness": record["groundedness"],
                "response_type": record["response_type"],
            }
        )
