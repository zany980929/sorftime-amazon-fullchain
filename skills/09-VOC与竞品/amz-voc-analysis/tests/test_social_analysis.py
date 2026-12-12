from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "social_insights.py"
SPEC = importlib.util.spec_from_file_location("social_insights_analysis", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class SocialRelevanceTests(unittest.TestCase):
    def test_relevant_reddit_item_requires_more_than_one_scenario_term(self):
        item = {
            "platform": "reddit",
            "id": "t3_1",
            "title": "Washing vegetables makes water splash over the sink",
            "text": "I use a towel but the countertop gets wet.",
        }
        relevant, reasons = MODULE.filter_relevance(
            item, ["vegetable", "water", "splash", "sink", "countertop"]
        )
        self.assertTrue(relevant)
        self.assertGreaterEqual(len(reasons), 2)

    def test_irrelevant_quora_item_is_rejected(self):
        item = {
            "platform": "quora",
            "id": "99",
            "title": "Best protein powder for weight loss",
            "text": "Nutrition question.",
        }
        relevant, reasons = MODULE.filter_relevance(
            item, ["vegetable", "water", "splash", "sink"]
        )
        self.assertFalse(relevant)
        self.assertEqual(reasons, [])


class SocialInsightTests(unittest.TestCase):
    def test_cluster_terms_uses_actual_text_only(self):
        items = [
            {
                "title": "Water splashes on the counter",
                "text": "Water and vegetables create a mess.",
            },
            {
                "title": "Sink splash guard",
                "text": "A splash guard keeps the counter dry.",
            },
        ]
        terms = MODULE.cluster_terms(items, top_n=5)
        self.assertEqual(terms[0]["term"], "water")
        self.assertGreaterEqual(terms[0]["count"], 2)

    def test_build_social_insights_reports_samples_and_limitations(self):
        items = [
            {"platform": "reddit", "id": "t3_1", "title": "Water splash", "text": "Wet counter"},
            {"platform": "quora", "id": "2", "title": "How to stop splash", "text": "Use a guard"},
        ]
        insight = MODULE.build_social_insights(items, "厨房洗菜")
        self.assertEqual(insight["scenario"], "厨房洗菜")
        self.assertEqual(insight["sample"]["total"], 2)
        self.assertEqual(insight["sample"]["reddit"], 1)
        self.assertEqual(insight["sample"]["quora"], 1)
        self.assertTrue(insight["limitations"])

    def test_write_social_evidence_records_sha256(self):
        items = [{"platform": "reddit", "id": "t3_1", "title": "T", "text": "S"}]
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "evidence.jsonl"
            digest = MODULE.write_social_evidence(items, target)
            record = json.loads(target.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(len(digest), 64)
            self.assertEqual(record["payload_sha256"], digest)
            self.assertIn("captured_at", record)


if __name__ == "__main__":
    unittest.main()
