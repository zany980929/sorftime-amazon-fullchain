from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "asin_regression.py"
SPEC = importlib.util.spec_from_file_location("asin_regression", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def product_payload():
    return {
        "Code": 0,
        "RequestConsumed": 5,
        "Data": {
            "Asin": "B08R6CMC9H",
            "Title": "Bentgo Modern Adult Bento Lunch Box",
            "Brand": "Bentgo",
            "SalesPrice": 3799,
            "Ratings": 4.2,
            "ReviewsCount": 19000,
        },
    }


def review_payload():
    return {
        "Code": 0,
        "RequestConsumed": 25,
        "Data": [
            {"ReviewId": "r1", "ConsumerName": "Alice", "Star": 1, "Title": "Leaked", "Content": "It leaked in my bag.", "ReviewsDate": "20261120", "Asin": "B08R6CMC9H"},
            {"ReviewId": "r2", "ConsumerName": "Bob", "Star": 5, "Title": "Great", "Content": "Keeps food organized.", "ReviewsDate": "20261121", "Asin": "B08R6CMC9H"},
        ],
    }


class AsinRegressionTests(unittest.TestCase):
    def test_parse_product_and_reviews_sanitizes_pii(self):
        result = MODULE.run_asin_regression("B08R6CMC9H", live=False, product_payload=product_payload(), review_payload=review_payload())
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["product"]["title"], "Bentgo Modern Adult Bento Lunch Box")
        self.assertEqual(result["review_summary"]["review_count"], 2)
        self.assertEqual(result["review_summary"]["negative_count"], 1)
        self.assertEqual(result["review_summary"]["positive_count"], 1)
        dumped = json.dumps(result, ensure_ascii=False)
        self.assertNotIn("Alice", dumped)
        self.assertNotIn("Bob", dumped)

    def test_missing_product_data_is_blocked(self):
        result = MODULE.run_asin_regression("B08R6CMC9H", live=False, product_payload={"Code": 10, "Message": "invalid"}, review_payload=review_payload())
        self.assertEqual(result["status"], "BLOCKED")

    def test_compare_rounds_detects_title_drift(self):
        first = MODULE.run_asin_regression("B08R6CMC9H", live=False, product_payload=product_payload(), review_payload=review_payload())
        second_payload = product_payload()
        second_payload["Data"]["Title"] = "Changed title"
        second = MODULE.run_asin_regression("B08R6CMC9H", live=False, product_payload=second_payload, review_payload=review_payload())
        comparison = MODULE.compare_rounds([first, second])
        self.assertEqual(comparison["status"], "DRIFT")
        self.assertIn("title", comparison["changed_fields"])

    def test_review_hash_is_stable_for_same_payload(self):
        a = MODULE.run_asin_regression("B08R6CMC9H", live=False, product_payload=product_payload(), review_payload=review_payload())
        b = MODULE.run_asin_regression("B08R6CMC9H", live=False, product_payload=product_payload(), review_payload=review_payload())
        self.assertEqual(a["review_summary"]["payload_sha256"], b["review_summary"]["payload_sha256"])

    def test_render_regression_report_contains_evidence_hashes(self):
        first = MODULE.run_asin_regression("B08R6CMC9H", live=False, product_payload=product_payload(), review_payload=review_payload())
        html = MODULE.render_regression_report({"asins": {"B08R6CMC9H": {"runs": [first], "comparison": {"status": "STABLE", "changed_fields": []}}}})
        self.assertIn("B08R6CMC9H", html)
        self.assertIn("review_count", html)
        self.assertIn(first["review_summary"]["payload_sha256"][:12], html)
        self.assertNotIn("Alice", html)

    def test_offline_product_without_review_fixture_does_not_call_network(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("network runner should not be called")
        result = MODULE.run_asin_regression("B08R6CMC9H", live=False, product_payload=product_payload(), review_payload=None, runner=forbidden)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertIn("review_fixture_missing", result["error"])


if __name__ == "__main__":
    unittest.main()
