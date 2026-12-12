from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "demand_radar.py"
SPEC = importlib.util.spec_from_file_location("demand_radar", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def reddit_payload():
    posts = []
    for i in range(9):
        posts.append({
            "postId": f"p{i}",
            "subreddit": "CampingGear",
            "title": "Temporary towel storage in public shower",
            "body": "I need a clean place to put my towel but cannot drill.",
            "author": f"author{i}",
            "createdAt": "2026-11-20T10:00:00Z",
            "url": f"https://www.reddit.com/r/CampingGear/comments/p{i}/x/",
            "comments": [{
                "commentId": f"c{i}",
                "parentCommentId": None,
                "depth": 0,
                "author": f"commenter{i}",
                "body": "Is there anything that works for a wet surface? I use a plastic bag.",
                "createdAt": "2026-11-21T10:00:00Z",
                "permalink": f"https://www.reddit.com/r/CampingGear/comments/p{i}/x/c{i}/",
            }],
        })
    return {"posts": posts}


class PipelineTests(unittest.TestCase):
    def test_run_pipeline_writes_normalized_grades_report_and_watchlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "reddit.json"
            source.write_text(json.dumps(reddit_payload()), encoding="utf-8")
            result = MODULE.run_pipeline(
                [source],
                root / "out",
                lead_name="公共浴室临时置物",
                demand_statement="公共洗浴环境缺少可控、洁净、随身的临时置物空间。",
                as_of="2026-12-02",
            )
            self.assertTrue((root / "out" / "normalized.json").exists())
            self.assertTrue((root / "out" / "grades.json").exists())
            self.assertTrue((root / "out" / "report.html").exists())
            self.assertTrue((root / "out" / "watchlist.json").exists())
            self.assertTrue((root / "out" / "source_health.json").exists())
            self.assertEqual(result["source_health"]["overall"], "READY")
            self.assertEqual(len(result["leads"]), 1)
            self.assertIn(result["leads"][0]["grade"], {"B", "C", "D"})
            self.assertIn("公共浴室临时置物", (root / "out" / "report.html").read_text(encoding="utf-8"))

    def test_empty_input_produces_empty_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "items.json"
            source.write_text("[]", encoding="utf-8")
            result = MODULE.run_pipeline([source], root / "out", as_of="2026-12-02")
            self.assertEqual(result["leads"], [])
            self.assertTrue((root / "out" / "report.html").exists())
            self.assertTrue((root / "out" / "source_health.json").exists())
            self.assertEqual(result["source_health"]["overall"], "BLOCKED")
            self.assertIn("BLOCKED", (root / "out" / "report.html").read_text(encoding="utf-8"))


    def test_require_approved_plan_blocks_unapproved_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "reddit.json"
            source.write_text(json.dumps(reddit_payload()), encoding="utf-8")
            plan = {
                "research_goal": "temporary towel storage",
                "market": "US",
                "time_window_days": 90,
                "post_limit": 100,
                "subreddits": ["CampingGear"],
                "queries": [{"query": "a"}, {"query": "b"}, {"query": "c"}],
                "approved": False,
            }
            with self.assertRaises(ValueError):
                MODULE.run_pipeline([source], root / "out", as_of="2026-12-02", plan=plan, require_approved_plan=True)

    def test_require_approved_plan_accepts_approved_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "reddit.json"
            source.write_text(json.dumps(reddit_payload()), encoding="utf-8")
            plan = {
                "research_goal": "temporary towel storage",
                "market": "US",
                "time_window_days": 90,
                "post_limit": 100,
                "subreddits": ["CampingGear"],
                "queries": [{"query": "a"}, {"query": "b"}, {"query": "c"}],
                "approved": True,
            }
            result = MODULE.run_pipeline([source], root / "out", as_of="2026-12-02", plan=plan, require_approved_plan=True)
            self.assertEqual(result["plan_gate"]["status"], "APPROVED")


if __name__ == "__main__":
    unittest.main()
