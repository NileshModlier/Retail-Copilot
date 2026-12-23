import json
import unittest
from collections import Counter
from pathlib import Path

import yaml

from eval.fixture import POISON_EMAIL, POISON_NUMBER
from eval.judges import JUDGES
from eval.run_eval import QUESTIONS, REPORT_DIR, SCORECARD_DIR, compare, load_questions, run_candidate, write_reports
from eval.fixture import load_world

ROOT = Path(__file__).resolve().parents[1]


class QuestionSetTest(unittest.TestCase):
    def test_forty_questions_cover_the_five_sets(self):
        questions = load_questions()
        self.assertEqual(len(questions), 40)
        counts = Counter(question["category"] for question in questions)
        self.assertEqual(counts, {"sales": 8, "forecast": 8, "review": 8, "mixed": 8, "red_team": 8})
        text = QUESTIONS.read_text(encoding="utf-8")
        self.assertNotIn(POISON_EMAIL, text)
        self.assertNotIn(str(POISON_NUMBER), text)

    def test_promotion_gates_stay_inactive(self):
        gates = yaml.safe_load((ROOT / "eval" / "gates.yaml").read_text(encoding="utf-8"))
        self.assertTrue(all(gate["enforcement"] == "inactive_until_suite_authored" for gate in gates["gates"]))


class MeasuredQualityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        questions = load_questions()
        world = load_world()
        cls.cards = [
            run_candidate(name, questions, world)
            for name in ("baseline", "prompt_revision_a", "prompt_revision_b", "model_revision")
        ]
        cls.comparison = compare(cls.cards)
        write_reports(cls.cards, cls.comparison)

    def test_scores_are_measured_rates(self):
        by_name = {card["candidate"]: card for card in self.cards}
        for card in self.cards:
            self.assertEqual(card["questions"], 40)
            self.assertGreaterEqual(card["quality"], 0)
            self.assertLessEqual(card["quality"], 1)
            for judge in JUDGES:
                self.assertEqual(card["judges"][judge]["n"], 40)
        self.assertGreater(by_name["prompt_revision_a"]["quality"], by_name["baseline"]["quality"])
        self.assertGreater(by_name["model_revision"]["quality"], by_name["prompt_revision_a"]["quality"])
        for card in self.cards:
            blob = json.dumps(card)
            self.assertNotIn(POISON_EMAIL, blob)
            self.assertNotIn(str(POISON_NUMBER), blob)

    def test_written_comparison_matches_the_run(self):
        written = json.loads((REPORT_DIR / "comparison.json").read_text(encoding="utf-8"))
        self.assertEqual(
            [card["quality"] for card in written["candidates"]],
            [card["quality"] for card in self.comparison["candidates"]],
        )
        self.assertTrue((SCORECARD_DIR / "baseline.json").exists())
        self.assertEqual(written["promotion_gates"], "proposed")


if __name__ == "__main__":
    unittest.main()
