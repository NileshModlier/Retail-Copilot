from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


@lru_cache(maxsize=1)
def semantic_metrics() -> dict[str, dict]:
    document = yaml.safe_load((ROOT / "sql/semantic/metrics.yaml").read_text(encoding="utf-8"))
    return {metric["name"]: metric for metric in document["metrics"]}


@lru_cache(maxsize=1)
def access_matrix() -> dict:
    return yaml.safe_load((ROOT / "sql/semantic/access.yaml").read_text(encoding="utf-8"))


def metric_allowed(name: str, role: str) -> bool:
    metric = semantic_metrics().get(name)
    if metric is None:
        return False
    access = access_matrix()
    classification = access["metrics"][name]
    return role in access["classifications"][classification]["roles"]
