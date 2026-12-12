from __future__ import annotations

import importlib.util
import unittest
from datetime import date
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "evidence_grade.py"
SPEC = importlib.util.spec_from_file_location("evidence_grade", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)

AS_OF = date(2026, 12, 2)


def row(i: int, **overrides):
    data = {
        "expression_id": f"e{i}",
        "lead_id": "lead-1",
        "lead_name": "公共浴室临时置物",
        "platform": "reddit",
        "source_url": f"https://reddit.com/r/example/comments/root{i % 4}/x{i}",
        "author_id": f"author-{i}",
        "root_discussion_id": f"root-{i % 4}",
        "body": "I need help finding a temporary place to put my towel in a public shower.",
        "published_at": "2026-11-20",
        "behavior_strength": "strong",
        "demand_type": "active_request",
        "is_commercial": False,
        "matched_queries": ["public shower towel temporary"],
    }
    data.update(overrides)
    return data


class NormalizeTests(unittest.TestCase):
    def test_normalize_adds_hash_and_platform_family(self):
        item = MODULE.normalize_expression(row(1))
        self.assertEqual(item["platform_family"], "discussion")
        self.assertEqual(item["published_at"], "2026-11-20")
        self.assertEqual(len(item["evidence_hash"]), 64)

    def test_invalid_date_becomes_none(self):
        item = MODULE.normalize_expression(row(1, published_at="not-a-date"))
        self.assertIsNone(item["published_at"])

    def test_behavior_and_demand_are_rule_inferred(self):
        item = MODULE.normalize_expression(row(1, behavior_strength="", demand_type="", body="Is there anything that works? I hate this mess."))
        self.assertIn(item["behavior_strength"], {"strong", "medium"})
        self.assertIn(item["demand_type"], {"active_request", "complaint"})

    def test_commercial_content_is_detected(self):
        item = MODULE.normalize_expression(row(1, is_commercial=None, body="Shop now, link in bio, use code SAVE20"))
        self.assertTrue(item["is_commercial"])


class DedupeTests(unittest.TestCase):
    def test_same_expression_id_is_deduped(self):
        items = [MODULE.normalize_expression(row(1)), MODULE.normalize_expression(row(1))]
        self.assertEqual(len(MODULE.dedupe_expressions(items)), 1)

    def test_same_author_and_root_are_not_duplicate_expressions_if_ids_differ(self):
        items = [
            MODULE.normalize_expression(row(1, expression_id="e1", author_id="a1", root_discussion_id="root-1")),
            MODULE.normalize_expression(row(2, expression_id="e2", author_id="a1", root_discussion_id="root-1")),
        ]
        self.assertEqual(len(MODULE.dedupe_expressions(items)), 2)


class GradeTests(unittest.TestCase):
    def test_a_grade_requires_audit_approval(self):
        rows = [row(i, platform="reddit" if i % 2 == 0 else "forum", author_id=f"a{i}", root_discussion_id=f"r{i % 6}") for i in range(16)]
        result = MODULE.grade_lead(rows, AS_OF, audit_status="approved")
        self.assertEqual(result["grade"], "A")

    def test_rule_based_grade_is_capped_at_b(self):
        rows = [row(i, platform="reddit" if i % 2 == 0 else "forum", author_id=f"a{i}", root_discussion_id=f"r{i % 6}") for i in range(16)]
        result = MODULE.grade_lead(rows, AS_OF, audit_status="rule_based")
        self.assertEqual(result["grade"], "B")
        self.assertTrue(any("audit" in reason for reason in result["reasons"]))

    def test_b_grade_does_not_require_cross_source(self):
        rows = [row(i) for i in range(9)]
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertEqual(result["grade"], "B")
        self.assertFalse(result["metrics"]["cross_source_confirmed"])

    def test_b_grade_with_reddit_and_youtube_is_cross_source_confirmed(self):
        rows = [row(i, platform="reddit" if i < 5 else "youtube") for i in range(9)]
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertEqual(result["grade"], "B")
        self.assertTrue(result["metrics"]["cross_source_confirmed"])

    def test_c_grade_needs_active_authors_and_roots(self):
        rows = [
            row(1, author_id="a1", root_discussion_id="r1", behavior_strength="medium", demand_type="personal_experience"),
            row(2, author_id="a2", root_discussion_id="r2", behavior_strength="weak", demand_type="personal_experience"),
            row(3, author_id="a3", root_discussion_id="r3", behavior_strength="medium", demand_type="active_request"),
        ]
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertEqual(result["grade"], "C")

    def test_insufficient_sample_is_d(self):
        rows = [row(1), row(2, author_id="author-1", root_discussion_id="root-0")]
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertEqual(result["grade"], "D")
        self.assertIn("insufficient_evidence", result["reasons"])

    def test_commercial_rows_do_not_count(self):
        rows = [row(i) for i in range(8)]
        rows += [row(100 + i, is_commercial=True) for i in range(20)]
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertEqual(result["metrics"]["valid_expressions"], 8)
        self.assertGreaterEqual(result["metrics"]["commercial_content_pct"], 20)

    def test_single_root_share_blocks_b(self):
        rows = [row(i, root_discussion_id="root-0") for i in range(9)]
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertNotEqual(result["grade"], "B")

    def test_unknown_authors_cannot_pass_b(self):
        rows = [row(i, author_id="") for i in range(9)]
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertEqual(result["grade"], "D")
        self.assertTrue(any("author_independence" in reason for reason in result["reasons"]))


class IntegrityAndSignalTests(unittest.TestCase):
    def test_verification_status_and_missing_flags(self):
        item = MODULE.normalize_expression(row(1, source_url="", author_id="alice", root_discussion_id="", expression_id="e1"))
        self.assertTrue(item["source_url_missing"])
        self.assertTrue(item["root_discussion_missing"])
        self.assertFalse(item["author_missing"])
        self.assertEqual(item["verification_status"], "partial")

    def test_signal_taxonomy_question_workaround_and_noise(self):
        question = MODULE.normalize_expression(row(1, body="Is there anything that works for a wet surface?"))
        workaround = MODULE.normalize_expression(row(2, body="I use a plastic bag as a workaround."))
        noise = MODULE.normalize_expression(row(3, body="Shop now, link in bio, use code SAVE20", is_commercial=None))
        self.assertEqual(question["signal_type"], "question")
        self.assertEqual(workaround["signal_type"], "workaround")
        self.assertEqual(noise["signal_type"], "noise")

    def test_missing_url_over_20_percent_downgrades_b_to_c(self):
        rows = [row(i) for i in range(9)]
        for i in range(3):
            rows[i]["source_url"] = ""
            rows[i]["root_discussion_id"] = ""
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertEqual(result["grade"], "C")
        self.assertTrue(any("source_url_integrity" in x for x in result["downgrades"]))
        self.assertGreater(result["metrics"]["evidence_integrity"]["missing_url_pct"], 20)

    def test_cross_source_requires_urls_from_both_platforms(self):
        rows = [row(i, platform="reddit", source_url="") for i in range(5)]
        rows += [row(10 + i, platform="youtube", source_url=f"https://youtube.com/watch?v={i}") for i in range(4)]
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertFalse(result["metrics"]["cross_source_confirmed"])

    def test_signal_type_counts_are_returned(self):
        rows = [row(1, body="Is there anything that works?"), row(2, body="I use a bag as a workaround.")]
        result = MODULE.grade_lead(rows, AS_OF)
        self.assertGreaterEqual(result["metrics"]["signal_type_counts"].get("question", 0), 1)
        self.assertGreaterEqual(result["metrics"]["signal_type_counts"].get("workaround", 0), 1)


    def test_normalize_is_idempotent_for_missing_flags(self):
        first = MODULE.normalize_expression(row(1, source_url="", root_discussion_id="", expression_id="e1"))
        second = MODULE.normalize_expression(first)
        self.assertTrue(second["source_url_missing"])
        self.assertTrue(second["root_discussion_missing"])


if __name__ == "__main__":
    unittest.main()
