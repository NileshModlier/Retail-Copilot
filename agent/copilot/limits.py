from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

_LOOP = Path(__file__).resolve().parents[1] / "loop.yaml"


@dataclass(frozen=True)
class Budgets:
    max_tool_calls: int
    max_recursion: int
    max_response_length: int
    max_identical_tool_repeats: int
    max_clarifications: int


@lru_cache(maxsize=1)
def load_budgets() -> Budgets:
    document = yaml.safe_load(_LOOP.read_text(encoding="utf-8"))
    budgets = document["budgets"]
    return Budgets(
        max_tool_calls=budgets["max_tool_calls"],
        max_recursion=budgets["max_planner_steps"],
        max_response_length=budgets["max_response_length"],
        max_identical_tool_repeats=budgets["max_identical_tool_repeats"],
        max_clarifications=budgets["max_clarifications"],
    )
