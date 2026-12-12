from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "query_plan.py"
SPEC = importlib.util.spec_from_file_location("query_plan", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class QueryPlanTests(unittest.TestCase):
    def test_builds_three_to_eight_platform_queries(self):
        plan = MODULE.build_query_plan(
            "public shower towel storage",
            "US",
            ["shower", "gym", "camping"],
            ["no drilling", "wet surface"],
        )
        self.assertGreaterEqual(len(plan["queries"]), 3)
        self.assertLessEqual(len(plan["queries"]), 8)
        self.assertTrue(any(q["platform_hint"] == "reddit" for q in plan["queries"]))
        self.assertTrue(any(q["platform_hint"] == "youtube" for q in plan["queries"]))
        self.assertTrue(all("public shower towel storage" in q["query"] for q in plan["queries"]))

    def test_empty_optional_terms_still_produce_queries(self):
        plan = MODULE.build_query_plan("pet travel water bottle", "US", [], [])
        self.assertGreaterEqual(len(plan["queries"]), 3)

    def test_missing_goal_raises(self):
        with self.assertRaises(ValueError):
            MODULE.build_query_plan("", "US", ["shower"], ["leak"])

    def test_merge_source_batches_keeps_matched_queries(self):
        merged = MODULE.merge_source_batches([
            [{"platform": "reddit", "id": "p1", "url": "https://reddit.com/r/x/comments/p1", "matched_queries": ["q1"]}],
            [{"platform": "reddit", "id": "p1", "url": "https://reddit.com/r/x/comments/p1", "matched_queries": ["q2"]}],
        ])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["matched_queries"], ["q1", "q2"])


class WatchlistTests(unittest.TestCase):
    def test_update_watchlist_dedupes_lead_id_and_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "watchlist.json"
            for i in range(55):
                MODULE.update_watchlist(path, {"lead_id": f"lead-{i}", "lead_name": f"Lead {i}", "grade": "C"}, max_items=50)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["leads"]), 50)
            MODULE.update_watchlist(path, {"lead_id": "lead-54", "lead_name": "Lead updated", "grade": "B"}, max_items=50)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["leads"]), 50)
            updated = next(x for x in data["leads"] if x["lead_id"] == "lead-54")
            self.assertEqual(updated["grade"], "B")
            self.assertEqual(updated["lead_name"], "Lead updated")


if __name__ == "__main__":
    unittest.main()
