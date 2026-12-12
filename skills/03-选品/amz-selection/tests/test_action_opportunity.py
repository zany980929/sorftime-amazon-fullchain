from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "action_opportunity.py"
SPEC = importlib.util.spec_from_file_location("action_opportunity", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def action_map():
    return {
        "scenario": "厨房做饭",
        "persona": "租房、小厨房、讨厌清洁",
        "environment": "家庭厨房",
        "trigger": "准备一顿家常饭",
        "actions": [
            {
                "action_id": "A1",
                "sequence": 1,
                "name": "洗菜",
                "goal": "把蔬菜洗干净",
                "context": "水槽较小",
                "frictions": [
                    {"name": "水花外溅", "frequency": 5, "severity": 4, "willingness": 4, "complexity": 2, "clarity": 5, "difference": 4, "cross_platform_evidence": 4, "compliance_risk": 1}
                ],
                "alternatives": ["毛巾", "盆"],
                "product_hypotheses": [
                    {"name": "水槽挡水条", "mechanism": "阻挡水花", "evidence_ids": ["t3_1"], "amazon_keywords": ["sink splash guard"]}
                ],
            }
        ],
    }


class ActionValidationTests(unittest.TestCase):
    def test_valid_action_map_has_no_errors(self):
        self.assertEqual(MODULE.validate_action_map(action_map()), [])

    def test_duplicate_action_ids_are_rejected(self):
        data = action_map()
        data["actions"].append(dict(data["actions"][0]))
        errors = MODULE.validate_action_map(data)
        self.assertTrue(any("duplicate action_id" in error for error in errors))

    def test_action_requires_product_hypothesis(self):
        data = action_map()
        data["actions"][0]["product_hypotheses"] = []
        errors = MODULE.validate_action_map(data)
        self.assertTrue(any("product_hypotheses" in error for error in errors))


class ActionScoringTests(unittest.TestCase):
    def test_score_action_uses_all_weighted_dimensions(self):
        result = MODULE.score_action(action_map()["actions"][0])
        self.assertGreater(result["action_score"], 60)
        self.assertEqual(result["weight_total"], 100)
        self.assertEqual(result["opportunity_count"], 1)

    def test_high_complexity_and_risk_reduce_score(self):
        action = action_map()["actions"][0]
        action["frictions"][0].update({"complexity": 5, "compliance_risk": 5})
        result = MODULE.score_action(action)
        self.assertLessEqual(result["action_score"], 65)


class SocialMergeTests(unittest.TestCase):
    def test_merge_social_binds_explicit_evidence_id(self):
        social = {
            "items": [
                {"platform": "reddit", "id": "t3_1", "title": "Water splash", "text": "The sink splashes."}
            ]
        }
        opportunities = MODULE.merge_social_evidence(action_map(), social)
        self.assertEqual(opportunities[0]["evidence_ids"], ["t3_1"])
        self.assertEqual(opportunities[0]["social_evidence_count"], 1)

    def test_missing_evidence_is_recorded(self):
        opportunities = MODULE.merge_social_evidence(action_map(), {"items": []})
        self.assertEqual(opportunities[0]["missing_data"], ["social_evidence"])


class ActionReportTests(unittest.TestCase):
    def test_report_contains_action_and_decision(self):
        opportunities = MODULE.merge_social_evidence(action_map(), {"items": [{"platform": "reddit", "id": "t3_1", "title": "x", "text": "y"}]})
        html = MODULE.render_action_report(opportunities)
        self.assertIn("洗菜", html)
        self.assertIn("CAUTION", html)

    def test_cli_validate_and_score_write_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            map_path = Path(tmp) / "map.json"
            out = Path(tmp) / "opportunities.json"
            map_path.write_text(json.dumps(action_map(), ensure_ascii=False), encoding="utf-8")
            self.assertEqual(MODULE.main(["validate", "--input", str(map_path)]), 0)
            self.assertEqual(MODULE.main(["score", "--input", str(map_path), "--output", str(out)]), 0)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))[0]["action_name"], "洗菜")


if __name__ == "__main__":
    unittest.main()
