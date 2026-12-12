from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "social_insights.py"
SPEC = importlib.util.spec_from_file_location("social_insights_entry", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class SocialEntryTests(unittest.TestCase):
    @mock.patch.object(MODULE, "search_platform")
    def test_search_command_writes_normalized_items(self, search):
        search.return_value = [{"platform": "reddit", "id": "t3_1", "title": "T", "text": "S"}]
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "search.json"
            ledger = Path(tmp) / "evidence.jsonl"
            code = MODULE.main([
                "search", "--platform", "reddit", "--query", "water splash",
                "--output", str(output), "--ledger", str(ledger),
            ])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))[0]["id"], "t3_1")
            self.assertTrue(ledger.exists())

    def test_estimate_command_refuses_over_budget(self):
        code = MODULE.main([
            "estimate", "--platforms", "reddit,quora", "--queries", "3",
            "--details", "5", "--comments", "1", "--answers", "1", "--max-points", "100",
        ])
        self.assertEqual(code, 2)

    @mock.patch.object(MODULE, "search_platform")
    def test_search_command_marks_relevance_when_terms_are_supplied(self, search):
        search.return_value = [
            {"platform": "reddit", "id": "t3_1", "title": "Vegetable sink splash", "text": "Water on counter"},
            {"platform": "reddit", "id": "t3_2", "title": "Protein powder", "text": "Nutrition"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "search.json"
            ledger = Path(tmp) / "evidence.jsonl"
            code = MODULE.main([
                "search", "--platform", "reddit", "--query", "vegetable sink splash",
                "--scenario-terms", "vegetable", "sink", "splash", "counter",
                "--output", str(output), "--ledger", str(ledger),
            ])
            self.assertEqual(code, 0)
            items = json.loads(output.read_text(encoding="utf-8"))
            self.assertTrue(items[0]["relevance"])
            self.assertFalse(items[1]["relevance"])


if __name__ == "__main__":
    unittest.main()
