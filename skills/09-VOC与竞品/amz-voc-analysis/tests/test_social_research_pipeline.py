from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "social_insights.py"
SPEC = importlib.util.spec_from_file_location("social_insights_pipeline", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class EvidenceAppendTests(unittest.TestCase):
    def test_write_social_evidence_appends_instead_of_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "ledger.jsonl"
            target.write_text('{"id":"old"}\n', encoding="utf-8")
            MODULE.write_social_evidence(
                [{"platform": "reddit", "id": "t3_1", "title": "T", "text": "S"}],
                target,
                run_id="run-1",
            )
            lines = target.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(json.loads(lines[0])["id"], "old")
            self.assertEqual(json.loads(lines[1])["run_id"], "run-1")


class ExtensionImportTests(unittest.TestCase):
    def test_import_social_media_scraper_nested_comments(self):
        payload = {
            "task": {"id": "task-1", "status": "COMPLETED"},
            "posts": [
                {
                    "postId": "abc123",
                    "subreddit": "coffee",
                    "title": "Ember mug battery dies too fast",
                    "body": "It only lasts one hour.",
                    "author": "slow_sipper",
                    "createdAt": "2026-10-01T10:00:00Z",
                    "score": 42,
                    "commentCount": 2,
                    "url": "https://www.reddit.com/r/coffee/comments/abc123/example/",
                    "flair": "Discussion",
                    "comments": [
                        {
                            "commentId": "c1",
                            "parentCommentId": None,
                            "depth": 0,
                            "author": "user1",
                            "body": "Charging is inconsistent too.",
                            "createdAt": "2026-10-01T11:00:00Z",
                            "score": 12,
                            "permalink": "https://www.reddit.com/r/coffee/comments/abc123/example/c1/",
                            "sort": "TOP",
                            "position": 0,
                            "isSubmitter": False,
                            "isStickied": False,
                            "isDeleted": False,
                            "mediaUrls": [],
                        },
                        {
                            "commentId": "c2",
                            "parentCommentId": "c1",
                            "depth": 1,
                            "author": None,
                            "body": "[deleted]",
                            "createdAt": "2026-10-01T12:00:00Z",
                            "score": 0,
                            "permalink": "https://www.reddit.com/r/coffee/comments/abc123/example/c2/",
                            "sort": "TOP",
                            "position": 1,
                            "isSubmitter": False,
                            "isStickied": False,
                            "isDeleted": True,
                            "mediaUrls": [],
                        },
                    ],
                }
            ],
        }
        items = MODULE.normalize_imported_social(payload, source_name="extension-export.json")
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["id"], "t3_abc123")
        self.assertEqual(items[0]["subreddit"], "coffee")
        comments = [item for item in items if item["content_type"] == "comment"]
        self.assertEqual([item["id"] for item in comments], ["t1_c1", "t1_c2"])
        self.assertEqual(comments[1]["parent_id"], "t1_c1")
        self.assertEqual(comments[1]["depth"], 1)
        self.assertTrue(comments[1]["is_deleted"])

    def test_import_social_media_scraper_csv_rows(self):
        content = (
            "\ufeffpost_id,subreddit,post_title,post_body,post_author,post_created_at,post_score,post_comment_count,post_url,post_flair,post_sort_sources,collected_at,comment_id,parent_comment_id,depth,comment_author,comment_body,comment_created_at,comment_score,comment_permalink,comment_sort,comment_position,is_submitter,is_stickied,is_deleted,media_urls,post_comments_truncated\n"
            'abc123,coffee,Ember mug battery,Only lasts one hour,user,2026-10-01,42,1,https://reddit.example/post,Discussion,TOP,2026-10-02,c1,,0,reply,Charging is inconsistent,2026-10-01,8,https://reddit.example/c1,TOP,0,false,false,false,,false\n'
        )
        items = MODULE.normalize_imported_social_csv(content, source_name="export.csv")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["id"], "t3_abc123")
        self.assertEqual(items[1]["id"], "t1_c1")
        self.assertEqual(items[1]["text"], "Charging is inconsistent")


class QueryMergeAndRelevanceTests(unittest.TestCase):
    def test_merge_batches_deduplicates_and_keeps_all_matched_queries(self):
        item_a = {
            "platform": "reddit",
            "id": "t3_same",
            "title": "Ember mug battery issue",
            "text": "Charging only works sometimes.",
            "subreddit": "coffee",
            "score": 20,
            "comment_count": 4,
        }
        batches = [
            {"query": "ember mug battery", "query_type": "brand_pain", "items": [dict(item_a)]},
            {"query": "heated mug charging", "query_type": "product_pain", "items": [dict(item_a)]},
        ]
        merged = MODULE.merge_social_batches(
            batches,
            product_terms=["ember", "mug"],
            scenario_terms=["battery", "charging"],
            noise_terms=["car", "phone"],
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["matched_queries"], ["ember mug battery", "heated mug charging"])
        self.assertEqual(merged[0]["query_types"], ["brand_pain", "product_pain"])
        self.assertGreaterEqual(merged[0]["relevance_score"], 3)

    def test_relevance_rejects_high_engagement_noise(self):
        noise = {
            "platform": "reddit",
            "id": "t3_noise",
            "title": "Car battery dies overnight",
            "text": "Phone charger drains the battery.",
            "score": 999,
            "comment_count": 200,
        }
        result = MODULE.score_item_relevance(
            noise,
            product_terms=["ember", "mug"],
            scenario_terms=["battery", "charging"],
            noise_terms=["car", "phone"],
        )
        self.assertFalse(result["relevant"])
        self.assertLess(result["score"], 3)


class DiversityAndAnalysisTests(unittest.TestCase):
    def test_source_diversity_prevents_single_subreddit_dominance(self):
        items = []
        for index in range(5):
            items.append({
                "platform": "reddit", "id": f"t3_c{index}", "subreddit": "coffee",
                "title": "Ember mug battery", "text": "battery issue", "relevance_score": 20,
            })
        for index in range(2):
            items.append({
                "platform": "reddit", "id": f"t3_e{index}", "subreddit": "espresso",
                "title": "Ember mug charging", "text": "charging issue", "relevance_score": 19,
            })
        selected = MODULE.diversify_by_source(items, limit=4, max_per_source=2)
        sources = [item["subreddit"] for item in selected]
        self.assertEqual(len(selected), 4)
        self.assertIn("coffee", sources)
        self.assertIn("espresso", sources)
        self.assertLessEqual(sources.count("coffee"), 2)

    def test_aspect_sentiment_and_wish_extraction(self):
        item = {
            "platform": "reddit", "id": "t3_1", "title": "Love the heat, hate charging",
            "text": "Battery lasts one hour and charging is unreliable. I wish it had USB-C and a longer battery.",
        }
        analysis = MODULE.analyze_social_text(item)
        self.assertEqual(analysis["sentiment"], "mixed")
        self.assertIn("battery", analysis["negative_aspects"])
        self.assertIn("charging", analysis["negative_aspects"])
        self.assertIn("temperature", analysis["positive_aspects"])
        self.assertTrue(analysis["wishes"])
        self.assertEqual(analysis["purchase_intent"], "neutral")


class ExportTests(unittest.TestCase):
    def test_csv_export_has_bom_and_blocks_formula_injection(self):
        item = {
            "platform": "reddit", "id": "t3_1", "content_type": "post",
            "title": "=HYPERLINK(\"https://evil.example\")",
            "text": "Battery issue, charging is bad\nsecond line",
            "url": "https://reddit.example/post",
            "matched_queries": ["ember mug battery"],
            "aspects": {"negative_aspects": ["battery", "charging"]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "social.csv"
            MODULE.write_social_csv([item], target)
            content = target.read_bytes().decode("utf-8-sig")
            self.assertTrue(content.startswith("platform,content_type,id,"))
            self.assertIn("'=HYPERLINK", content)
            self.assertIn('"Battery issue, charging is bad', content)


class ResearchDryRunTests(unittest.TestCase):
    def test_dry_run_estimates_without_calling_search(self):
        plan = {
            "scenario": "Ember mug social research",
            "platforms": ["reddit", "quora"],
            "queries": {
                "reddit": [
                    {"query": "ember mug battery", "type": "brand_pain"},
                    {"query": "heated mug charging", "type": "product_pain"},
                ],
                "quora": [
                    {"query": "why does my heated mug battery die", "type": "question"},
                ],
            },
            "details_per_platform": 2,
            "discussion_pages": 1,
        }
        with tempfile.TemporaryDirectory() as tmp:
            plan_path = Path(tmp) / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            out = Path(tmp) / "research.json"
            MODULE.main([
                "research", "--plan", str(plan_path), "--output", str(out),
                "--ledger", str(Path(tmp) / "ledger.jsonl"), "--dry-run",
            ])
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()


class ResearchMergeDetailTests(unittest.TestCase):
    def test_research_includes_discussion_items_in_analysis_sample(self):
        plan = {
            "scenario": "Ember battery",
            "platforms": ["reddit"],
            "product_terms": ["ember", "mug"],
            "scenario_terms": ["battery", "charging"],
            "queries": {"reddit": [{"query": "ember mug battery", "type": "brand_pain"}]},
            "details_per_platform": 1,
            "discussion_pages": 1,
            "max_results": 10,
            "max_per_source": 3,
        }
        post = {
            "platform": "reddit", "content_type": "post", "id": "t3_1",
            "title": "Ember mug battery", "text": "Charging is bad.", "subreddit": "coffee",
            "relevance": True, "relevance_score": 10,
        }
        comment = {
            "platform": "reddit", "content_type": "comment", "id": "t1_c1", "post_id": "t3_1",
            "title": "", "text": "Battery dies after one hour.", "subreddit": "coffee",
            "parent_id": "", "depth": 0,
        }
        with mock.patch.object(MODULE, "search_platform", return_value=[post]), \
             mock.patch.object(MODULE, "fetch_details", return_value=[{"id": "t3_1", "platform": "reddit", "detail": [post], "discussion": [comment]}]):
            insight = MODULE.research_social(plan, channel="cli", skip_details=False)
        self.assertEqual(insight["sample"]["comments_or_answers"], 1)
        self.assertTrue(any(item.get("id") == "t1_c1" for item in insight["items"]))
