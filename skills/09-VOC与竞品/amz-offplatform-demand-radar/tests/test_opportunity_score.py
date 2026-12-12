from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "opportunity_score.py"
SPEC = importlib.util.spec_from_file_location("opportunity_score", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def job_map():
    return {
        "job_statement": "在公共浴室临时、卫生地放置随身物品",
        "steps": [
            {"name": "进入浴室", "outcomes": [{"statement": "不接触公共表面", "importance": 9, "satisfaction": 3}, {"statement": "不占用主通道", "importance": 7, "satisfaction": 7}]},
            {"name": "使用中", "outcomes": [{"statement": "干湿物品分开", "importance": 8, "satisfaction": 5}]},
        ],
    }


class OpportunityScoreTests(unittest.TestCase):
    def test_underserved_outcome_is_critical(self):
        result = MODULE.score_outcome(9, 3)
        self.assertEqual(result["opportunity_score"], 15)
        self.assertEqual(result["classification"], "critical")

    def test_met_outcome_is_low(self):
        result = MODULE.score_outcome(7, 7)
        self.assertEqual(result["opportunity_score"], 7)
        self.assertEqual(result["classification"], "low")

    def test_significant_threshold(self):
        result = MODULE.score_outcome(8, 5)
        self.assertEqual(result["opportunity_score"], 11)
        self.assertEqual(result["classification"], "significant")

    def test_validate_job_map(self):
        self.assertEqual(MODULE.validate_job_map(job_map()), [])

    def test_missing_importance_is_invalid(self):
        data = job_map()
        del data["steps"][0]["outcomes"][0]["importance"]
        self.assertTrue(any("importance" in e for e in MODULE.validate_job_map(data)))

    def test_score_opportunities_returns_ranked_items(self):
        scores = MODULE.score_opportunities(job_map())
        self.assertEqual(len(scores), 3)
        self.assertEqual(scores[0]["opportunity_score"], 15)
        self.assertEqual(scores[0]["step_name"], "进入浴室")


if __name__ == "__main__":
    unittest.main()
