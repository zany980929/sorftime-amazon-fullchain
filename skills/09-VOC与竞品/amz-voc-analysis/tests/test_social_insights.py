from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "social_insights.py"
SPEC = importlib.util.spec_from_file_location("social_insights", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class SocialNormalizationTests(unittest.TestCase):
    def test_normalize_reddit_preserves_ids_and_thread_fields(self):
        payload = {
            "Code": 0,
            "Data": [
                {
                    "RedditId": "t3_abc123",
                    "Subreddit": "Cooking",
                    "Author": "cook",
                    "PublishedTime": "2026-11-20T10:00:00Z",
                    "Title": "Water splashes everywhere",
                    "Summary": "Washing vegetables makes a mess.",
                    "LikeCount": 42,
                    "ReplyCount": 7,
                    "Url": "https://reddit.example/post",
                }
            ],
        }

        items = MODULE.normalize_reddit(payload, "vegetable washing water splash")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["platform"], "reddit")
        self.assertEqual(items[0]["content_type"], "post")
        self.assertEqual(items[0]["id"], "t3_abc123")
        self.assertEqual(items[0]["title"], "Water splashes everywhere")
        self.assertEqual(items[0]["score"], 42)
        self.assertEqual(items[0]["comment_count"], 7)

    def test_normalize_quora_preserves_question_context(self):
        payload = {
            "Code": 0,
            "Data": [
                {
                    "QuoraId": "225097861",
                    "Title": "How do I stop water splashing while washing vegetables?",
                    "Summary": "A sink and countertop question.",
                    "PublishedTime": "2026-10-01",
                    "LikeCount": 8,
                    "ViewCount": 1200,
                    "Url": "https://quora.example/q/225097861",
                }
            ],
        }

        items = MODULE.normalize_quora(payload, "washing vegetables")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["platform"], "quora")
        self.assertEqual(items[0]["content_type"], "question")
        self.assertEqual(items[0]["id"], "225097861")
        self.assertEqual(items[0]["view_count"], 1200)

    def test_normalization_accepts_raw_list_and_lowercase_fields(self):
        items = MODULE.normalize_reddit(
            [{"reddit_id": "t3_x", "title": "T", "summary": "S"}], "t"
        )
        self.assertEqual(items[0]["id"], "t3_x")
        self.assertEqual(items[0]["text"], "S")


class SocialValidationTests(unittest.TestCase):
    def test_validate_social_items_checks_platform_specific_id_format(self):
        items = [
            {"platform": "reddit", "id": "abc", "text": "bad reddit id"},
            {"platform": "quora", "id": "t3_123", "text": "bad quora id"},
            {"platform": "reddit", "id": "t3_good", "text": "ok"},
            {"platform": "quora", "id": "12345", "text": "ok"},
        ]

        errors = MODULE.validate_social_items(items)

        self.assertEqual(len(errors), 2)
        self.assertTrue(any("RedditId" in error for error in errors))
        self.assertTrue(any("QuoraId" in error for error in errors))

    def test_dedupe_items_keeps_first_valid_item(self):
        items = [
            {"platform": "reddit", "id": "t3_same", "text": "first"},
            {"platform": "reddit", "id": "t3_same", "text": "second"},
            {"platform": "quora", "id": "123", "text": "q1"},
        ]

        deduped = MODULE.dedupe_items(items, "reddit")

        self.assertEqual(len(deduped), 2)
        self.assertEqual(deduped[0]["text"], "first")


class SocialBudgetTests(unittest.TestCase):
    def test_smoke_budget_uses_official_search_and_detail_points(self):
        result = MODULE.estimate_points(
            platforms=["reddit", "quora"],
            queries_per_platform=1,
            details_per_platform=1,
            comment_pages_per_detail=0,
            answer_pages_per_detail=0,
        )
        self.assertEqual(result["search_calls"], 2)
        self.assertEqual(result["search_points"], 50)
        self.assertEqual(result["detail_points"], 10)
        self.assertEqual(result["total_points"], 60)
        self.assertEqual(result["mode"], "smoke")

    def test_standard_budget_counts_comment_and_answer_pages(self):
        result = MODULE.estimate_points(
            platforms=["reddit", "quora"],
            queries_per_platform=2,
            details_per_platform=3,
            comment_pages_per_detail=1,
            answer_pages_per_detail=1,
        )
        self.assertEqual(result["search_points"], 100)
        self.assertEqual(result["detail_points"], 30)
        self.assertEqual(result["discussion_points"], 30)
        self.assertEqual(result["total_points"], 160)
        self.assertEqual(result["mode"], "standard")


if __name__ == "__main__":
    unittest.main()
