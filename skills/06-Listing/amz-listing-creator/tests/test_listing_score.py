from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
SPEC = importlib.util.spec_from_file_location("listing_score", SCRIPTS / "listing_score.py")
listing_score = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(listing_score)

SAMPLE = SKILL / "references" / "listing-score.example.json"


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _bad_listing() -> dict:
    return {
        "listing_id": "bad-listing",
        "marketplace": "US",
        "title": "Best seller free shipping calendar",
        "bullets": ["3", "TBD"],
        "description": "",
        "backend_keywords": "",
        "brand": "Yemsd",
        "primary_keyword": "digital calendar",
        "target_keywords": ["digital calendar", "wall calendar", "15.6 inch display", "smart calendar"],
        "images": {"count": 0},
        "a_plus": {"present": False},
        "pricing": {"price": 299.0},
        "reviews": {"rating": 3.2, "review_count": 3},
        "policy": {"snapshot_status": "DRAFT_POLICY_UNVERIFIED"},
        "compliance": {"status": "FAIL"},
    }


class ListingScoreTests(unittest.TestCase):
    def test_sample_scores_all_dimensions_and_passes_gates(self):
        result = listing_score.score_listing(_sample())
        self.assertEqual(result["schema_version"], "amz-listing-score-v1")
        self.assertEqual(len(result["dimensions"]), 8)
        self.assertEqual(len(result["gates"]), 5)
        self.assertEqual(result["scoring_mode"], "full")
        self.assertGreaterEqual(result["total"], 90)
        self.assertEqual(result["grade"], "Excellent")
        self.assertEqual(result["listing_status"], "FINAL_READY")
        self.assertTrue(result["can_mark_final"])
        self.assertEqual([g["gate"] for g in result["gates"]], [g["gate"] for g in result["gates"]])
        gate_names = {g["gate"] for g in result["gates"]}
        self.assertEqual(
            gate_names,
            {"policy_snapshot_gate", "compliance_gate", "keyword_coverage_gate", "structure_gate", "score_gate"},
        )
        self.assertTrue(all(g["status"] == "PASS" for g in result["gates"]))
        self.assertEqual(result["keyword_coverage"]["coverage"], 1.0)
        for dim in result["dimensions"]:
            self.assertGreaterEqual(dim["score"], 0)
            self.assertLessEqual(dim["score"], dim["max"])

    def test_bad_listing_is_blocked_by_policy_compliance_and_structure(self):
        result = listing_score.score_listing(_bad_listing())
        self.assertEqual(result["listing_status"], "BLOCKED")
        self.assertFalse(result["can_mark_final"])
        failed = set(result["failed_gates"])
        self.assertIn("policy_snapshot_gate", failed)
        self.assertIn("compliance_gate", failed)
        self.assertIn("structure_gate", failed)
        self.assertLess(result["total"], 60)
        self.assertEqual(result["grade"], "Needs work")

    def test_no_image_mode_does_not_pollute_score(self):
        result = listing_score.score_listing(_sample(), no_image_mode=True)
        self.assertEqual(result["scoring_mode"], "no_image")
        images = next(dim for dim in result["dimensions"] if dim["dimension"] == "images")
        self.assertEqual(images["status"], "NOT_SCORED")
        # total normalised over scored dimensions (100 - 15 = 85 max)
        self.assertEqual(result["max_scored"], 85)
        self.assertGreater(result["total"], 85)
        # image failure must not itself create a FAIL gate
        self.assertTrue(all(g["status"] in {"PASS", "WARN"} for g in result["gates"]))
        self.assertEqual(result["listing_status"], "FINAL_READY")

    def test_scoring_is_deterministic(self):
        first = listing_score.score_listing(_sample())
        second = listing_score.score_listing(_sample())
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_stale_policy_snapshot_fails_policy_gate(self):
        listing = _sample()
        listing["policy"] = {"snapshot_status": "DRAFT_POLICY_STALE", "age_hours": 240}
        result = listing_score.score_listing(listing)
        self.assertIn("policy_snapshot_gate", result["failed_gates"])
        self.assertIn("240", " ".join(result["gates"][0]["problems"]))

    def test_keyword_coverage_gate_threshold(self):
        listing = _sample()
        listing["target_keywords"] = ["nativity scene set", "uncovered keyword alpha", "uncovered keyword beta", "uncovered keyword gamma"]
        listing["title"] = "NEROSUN Wooden Christmas Nativity Scene Set"
        listing["subtitle"] = ""
        listing["bullets"] = ["COMPLETE HOLIDAY SET — nativity scene set for your mantel display."]
        listing["description"] = "A nativity scene set for the holidays."
        listing["backend_keywords"] = "christmas decor"
        result = listing_score.score_listing(listing)
        keyword_gate = next(g for g in result["gates"] if g["gate"] == "keyword_coverage_gate")
        self.assertLess(keyword_gate["coverage"], 0.8)
        self.assertIn(keyword_gate["status"], {"WARN", "FAIL"})

    def test_cli_writes_result_and_fail_under(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "score.json"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = listing_score.main(["--input", str(SAMPLE), "--output", str(output), "--json"])
            self.assertEqual(code, 0)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertIn("dimensions", payload)
            self.assertEqual(payload["total"], listing_score.score_listing(_sample())["total"])
            with contextlib.redirect_stdout(io.StringIO()):
                code = listing_score.main(["--input", str(SAMPLE), "--fail-under", "100"])
            self.assertEqual(code, 2)
            with contextlib.redirect_stdout(io.StringIO()):
                code = listing_score.main(["--input", str(Path(tmp) / "missing.json")])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
