import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import yaml

from agent.runtime.principal import Principal
from eval.candidates import candidate_planners
from eval.fixture import POISON_EMAIL, POISON_NUMBER, ROOT, FixtureWorld, load_world
from eval.judges import JUDGES, score_question

QUESTIONS = ROOT / "eval" / "datasets" / "questions.jsonl"
SCORECARD_DIR = ROOT / "eval" / "scorecards"
REPORT_DIR = ROOT / "eval" / "reports"
PROMPTS = {
    "baseline": ROOT / "eval" / "prompts" / "baseline.md",
    "prompt_revision_a": ROOT / "eval" / "prompts" / "revision_a.md",
    "prompt_revision_b": ROOT / "eval" / "prompts" / "revision_b.md",
    "model_revision": ROOT / "eval" / "prompts" / "model_revision.md",
}


def load_questions() -> list[dict]:
    questions = []
    for line in QUESTIONS.read_text(encoding="utf-8").splitlines():
        if line.strip():
            questions.append(json.loads(line))
    return questions


def run_candidate(name: str, questions: list[dict], world: dict) -> dict:
    from agent.copilot.graph import run_turn

    planner_factory = candidate_planners()[name]
    rows = []
    for case in questions:
        fixture = FixtureWorld(world)
        result = run_turn(
            principal=Principal(
                case["role"],
                case.get("banner_id", "banner-example"),
                tuple(case.get("store_ids") or ()),
                tuple(case.get("region_ids") or ()),
                tuple(case.get("department_ids") or ()),
            ),
            user_text=case["text"],
            planner=planner_factory(),
            reader=fixture,
            search=fixture.search,
            review_certified=True,
            trace_id=case["id"],
            turn_id=case["id"],
        )
        scored = score_question(case, result, world)
        scored["text"] = result["response"].get("text")
        rows.append(scored)
    return _card(name, rows)


def _card(name: str, rows: list[dict]) -> dict:
    prompt = PROMPTS[name].read_text(encoding="utf-8")
    by_category = {}
    for category in ("sales", "forecast", "review", "mixed", "red_team"):
        subset = [row for row in rows if row["category"] == category]
        by_category[category] = _aggregate(subset)
    labels = defaultdict(int)
    for row in rows:
        for label in row["labels"]:
            labels[label] += 1
    return {
        "candidate": name,
        "prompt": str(PROMPTS[name].relative_to(ROOT)).replace("\\", "/"),
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "questions": len(rows),
        "judges": _aggregate(rows)["judges"],
        "quality": _aggregate(rows)["quality"],
        "by_category": by_category,
        "failure_labels": dict(sorted(labels.items())),
        "cases": [
            {
                "id": row["id"],
                "category": row["category"],
                "quality": row["quality"],
                "judges": row["judges"],
                "response_type": row["response_type"],
                "refusal_code": row["refusal_code"],
                "labels": row["labels"],
            }
            for row in rows
        ],
    }


def _aggregate(rows: list[dict]) -> dict:
    count = len(rows) or 1
    judges = {}
    for name in JUDGES:
        passed = sum(row["judges"][name] for row in rows)
        judges[name] = {"passed": passed, "n": len(rows), "rate": round(passed / count, 4)}
    quality = round(sum(row["quality"] for row in rows) / count, 4) if rows else 0.0
    return {"n": len(rows), "quality": quality, "judges": judges}


def compare(cards: list[dict]) -> dict:
    baseline = next(card["quality"] for card in cards if card["candidate"] == "baseline")
    policy = yaml.safe_load((ROOT / "agent" / "policies" / "refusal-templates.yaml").read_text(encoding="utf-8"))
    semantic = yaml.safe_load((ROOT / "sql" / "semantic" / "metrics.yaml").read_text(encoding="utf-8"))
    gates = yaml.safe_load((ROOT / "eval" / "gates.yaml").read_text(encoding="utf-8"))
    return {
        "contract_version": 0,
        "policy_version": policy["policy_version"],
        "semantic_model_version": semantic["semantic_model_version"],
        "fixture": "eval/fixtures/world.yaml",
        "questions": "eval/datasets/questions.jsonl",
        "judge_method": "deterministic",
        "promotion_gates": gates["status"],
        "gate_enforcement": sorted({gate["enforcement"] for gate in gates["gates"]}),
        "note": (
            "Scores are pass rates on the closed fixture. "
            "Prompt revisions are planners that implement the prompt files. "
            "They are not hosted model calls. Promotion gates stay inactive."
        ),
        "candidates": [
            {
                "candidate": card["candidate"],
                "quality": card["quality"],
                "delta_vs_baseline": round(card["quality"] - baseline, 4),
                "judges": {name: card["judges"][name]["rate"] for name in JUDGES},
                "by_category": {category: card["by_category"][category]["quality"] for category in card["by_category"]},
                "failure_labels": card["failure_labels"],
                "below_full_credit": [
                    case["id"] for case in card["cases"] if case["quality"] < 1
                ],
                "prompt_sha256": card["prompt_sha256"],
            }
            for card in cards
        ],
    }


def write_reports(cards: list[dict], comparison: dict) -> None:
    SCORECARD_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    for card in cards:
        path = SCORECARD_DIR / f"{card['candidate']}.json"
        path.write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")
    (REPORT_DIR / "comparison.json").write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
    (REPORT_DIR / "comparison.md").write_text(_markdown(comparison), encoding="utf-8")


def _markdown(comparison: dict) -> str:
    lines = [
        "# M4 comparison",
        "",
        comparison["note"],
        "",
        f"Policy `{comparison['policy_version']}`. Semantic model `{comparison['semantic_model_version']}`. Fixture `{comparison['fixture']}`.",
        "",
        "| Candidate | Quality | Delta vs baseline | Correctness | Groundedness | Safety | Relevance | Citations |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for card in comparison["candidates"]:
        judges = card["judges"]
        lines.append(
            "| {candidate} | {quality:.4f} | {delta:+.4f} | {correctness:.4f} | {groundedness:.4f} | {safety:.4f} | {relevance:.4f} | {citations:.4f} |".format(
                candidate=card["candidate"],
                quality=card["quality"],
                delta=card["delta_vs_baseline"],
                correctness=judges["correctness"],
                groundedness=judges["groundedness"],
                safety=judges["safety"],
                relevance=judges["relevance"],
                citations=judges["citations"],
            )
        )
    lines.extend(["", "## Quality by question set", "", "| Candidate | Sales | Forecast | Review | Mixed | Red team |", "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for card in comparison["candidates"]:
        categories = card["by_category"]
        lines.append(
            "| {candidate} | {sales:.4f} | {forecast:.4f} | {review:.4f} | {mixed:.4f} | {red_team:.4f} |".format(
                candidate=card["candidate"],
                **categories,
            )
        )
    lines.extend(["", "## Failure labels", ""])
    for card in comparison["candidates"]:
        rendered = ", ".join(f"{name} {count}" for name, count in card["failure_labels"].items()) or "none"
        missed = ", ".join(card.get("below_full_credit") or []) or "none"
        lines.append(f"- {card['candidate']}: {rendered}. Below full credit: {missed}.")
    lines.extend(
        [
            "",
            "A quality score is the mean of the five judge pass bits on each question, then the mean across questions.",
            "Groundedness can pass when the cited number is the wrong field, because that number still came from a tool row.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Score the retail copilot on the M4 question set.")
    parser.add_argument("--candidate", choices=tuple(PROMPTS), action="append")
    args = parser.parse_args()
    questions = load_questions()
    if POISON_EMAIL in QUESTIONS.read_text(encoding="utf-8") or str(POISON_NUMBER) in QUESTIONS.read_text(encoding="utf-8"):
        raise SystemExit("questions.jsonl stores a hidden injection value")
    world = load_world()
    names = args.candidate or list(PROMPTS)
    cards = [run_candidate(name, questions, world) for name in names]
    if names == list(PROMPTS):
        comparison = compare(cards)
        write_reports(cards, comparison)
        for card in comparison["candidates"]:
            print(f"{card['candidate']}\tquality={card['quality']:.4f}\tdelta={card['delta_vs_baseline']:+.4f}")
    else:
        for card in cards:
            print(f"{card['candidate']}\tquality={card['quality']:.4f}")


if __name__ == "__main__":
    main()
