from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from openpyxl import Workbook

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "source_health.py"
SPEC = importlib.util.spec_from_file_location("source_health", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class SourceHealthTests(unittest.TestCase):
    def test_brave_search_only_is_degraded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "brave.xlsx"
            wb = Workbook(); ws = wb.active; ws.title = "all_query_returns"
            ws.append(["platform", "query", "title", "url", "description"])
            ws.append(["reddit", "towel problem", "Towel problem", "https://reddit.com/r/x/comments/1", "Need help"])
            wb.save(path)
            result = MODULE.check_source_health([path])
            self.assertEqual(result["overall"], "DEGRADED")
            self.assertEqual(result["inputs"][0]["rows"], 1)
            self.assertTrue(result["inputs"][0]["search_result_only"])

    def test_reddit_export_with_author_and_url_is_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reddit.json"
            payload = {"posts": [{"postId": "p1", "title": "Towel", "body": "Need help", "author": "alice", "createdAt": "2026-11-20", "url": "https://reddit.com/r/x/comments/p1", "comments": [{"commentId": "c1", "author": "bob", "body": "I use a bag", "createdAt": "2026-11-21", "permalink": "https://reddit.com/r/x/comments/p1/c1"}]}]}
            path.write_text(json.dumps(payload), encoding="utf-8")
            result = MODULE.check_source_health([path])
            self.assertEqual(result["overall"], "READY")
            self.assertGreaterEqual(result["inputs"][0]["verifiable_rows"], 2)

    def test_missing_input_is_blocked(self):
        result = MODULE.check_source_health([Path("/tmp/does-not-exist-r61.json")])
        self.assertEqual(result["overall"], "BLOCKED")

    def test_empty_inputs_is_blocked(self):
        result = MODULE.check_source_health([])
        self.assertEqual(result["overall"], "BLOCKED")


    def test_large_low_ratio_verifiable_dataset_is_degraded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "items.json"
            rows = []
            for i in range(10):
                rows.append({"platform": "reddit", "id": f"id{i}", "author": "alice" if i == 0 else "", "body": "problem", "url": f"https://reddit.com/r/x/comments/{i}" if i == 0 else ""})
            path.write_text(json.dumps(rows), encoding="utf-8")
            result = MODULE.check_source_health([path])
            self.assertEqual(result["overall"], "DEGRADED")
            self.assertGreater(result["inputs"][0]["verifiable_ratio"], 0)


    def test_any_degraded_input_makes_overall_degraded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            brave = root / "brave.xlsx"
            wb = Workbook(); ws = wb.active; ws.title = "all_query_returns"
            ws.append(["platform", "query", "title", "url", "description"])
            ws.append(["reddit", "towel problem", "Towel problem", "https://reddit.com/r/x/comments/1", "Need help"])
            wb.save(brave)
            reddit = root / "reddit.json"
            reddit.write_text(json.dumps({"posts": [{"postId": "p1", "title": "Towel", "body": "Need help", "author": "alice", "url": "https://reddit.com/r/x/comments/p1", "comments": [{"commentId": "c1", "author": "bob", "body": "I use a bag", "permalink": "https://reddit.com/r/x/comments/p1/c1"}]}]}), encoding="utf-8")
            result = MODULE.check_source_health([brave, reddit])
            self.assertEqual(result["overall"], "DEGRADED")


if __name__ == "__main__":
    unittest.main()
