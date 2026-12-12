from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "import_sources.py"
SPEC = importlib.util.spec_from_file_location("import_sources", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class BraveImportTests(unittest.TestCase):
    def test_import_brave_xlsx_merges_duplicate_url_queries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "brave.xlsx"
            wb = Workbook()
            ws = wb.active
            ws.title = "all_query_returns"
            ws.append(["report_day", "lead_key", "lead_name", "query_index", "platform", "query", "result_rank", "title", "url", "description"])
            ws.append(["2026-08-03", "lead-1", "公共浴室临时置物", 1, "reddit", "public shower towel", 1, "Towel problem", "https://reddit.com/r/x/comments/1", "I need a place to put my towel."])
            ws.append(["2026-08-03", "lead-1", "公共浴室临时置物", 2, "reddit", "public shower towel workaround", 2, "Towel problem", "https://reddit.com/r/x/comments/1", "I need a place to put my towel."])
            wb.save(path)
            rows = MODULE.import_brave_xlsx(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["platform"], "reddit")
            self.assertEqual(rows[0]["matched_queries"], ["public shower towel", "public shower towel workaround"])


class RedditExportTests(unittest.TestCase):
    def test_import_reddit_json_keeps_comment_tree_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reddit.json"
            payload = {
                "task": {"id": "task-1", "parameters": {"researchGoal": "public shower towel"}},
                "posts": [{
                    "postId": "p1",
                    "subreddit": "CampingGear",
                    "title": "No place for a towel",
                    "body": "I need a temporary hook.",
                    "author": "poster",
                    "createdAt": "2026-11-20T10:00:00Z",
                    "score": 12,
                    "commentCount": 1,
                    "url": "https://www.reddit.com/r/CampingGear/comments/p1/no_place/",
                    "staticComments": [
                        {"commentId": "c1", "parentCommentId": None, "depth": 0, "author": "alice", "body": "I use a plastic bag.", "createdAt": "2026-11-21T10:00:00Z", "score": 4, "permalink": "https://www.reddit.com/r/CampingGear/comments/p1/no_place/c1/"}
                    ],
                }],
            }
            path.write_text(json.dumps(payload), encoding="utf-8")
            rows = MODULE.import_reddit_export(path)
            self.assertGreaterEqual(len(rows), 2)
            comment = next(r for r in rows if r["expression_id"] == "c1")
            self.assertEqual(comment["author_id"], "alice")
            self.assertEqual(comment["root_discussion_id"], "p1")
            self.assertEqual(comment["depth"], 0)
            self.assertEqual(comment["demand_type"], "workaround")

    def test_import_reddit_csv_uses_comment_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reddit.csv"
            path.write_text(
                "post_id,subreddit,post_title,post_body,post_author,post_created_at,post_score,post_comment_count,post_url,comment_id,parent_comment_id,depth,comment_author,comment_body,comment_created_at,comment_score,comment_permalink,comment_sort,comment_position,is_submitter,is_stickied,is_deleted,media_urls\n"
                "p1,CampingGear,Towel hook,Need help,p1author,2026-11-20,10,1,https://reddit.com/r/x/comments/p1,c1,,0,alice,I use a bag,2026-11-21,2,https://reddit.com/r/x/comments/p1/c1,best,0,false,false,false,\n",
                encoding="utf-8",
            )
            rows = MODULE.import_reddit_export(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["expression_id"], "c1")
            self.assertEqual(rows[0]["root_discussion_id"], "p1")


class GenericImportTests(unittest.TestCase):
    def test_generic_json_list_is_normalized(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "items.json"
            path.write_text(json.dumps([{"platform": "youtube", "url": "https://youtube.com/watch?v=1", "title": "Shower hack", "text": "I use a bag."}]), encoding="utf-8")
            rows = MODULE.import_generic_json(path)
            self.assertEqual(rows[0]["platform"], "youtube")
            self.assertTrue(rows[0]["evidence_hash"])

    def test_generic_csv_requires_url_or_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "items.csv"
            path.write_text("platform,title,text\nreddit,No towel,Is there anything that works?\n", encoding="utf-8")
            rows = MODULE.import_generic_csv(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["platform"], "reddit")


if __name__ == "__main__":
    unittest.main()
