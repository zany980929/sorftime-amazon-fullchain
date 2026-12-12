from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "voc_collect.py"
SPEC = importlib.util.spec_from_file_location("voc_collect", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def review(asin: str, index: int = 1) -> dict:
    return {
        "ReviewId": f"R-{asin}-{index}",
        "Asin": asin,
        "Title": "Works well",
        "Content": f"Review body for {asin} #{index}",
        "ReviewsDate": "2026-11-20",
        "Star": 4,
        "IsVP": True,
    }


def products_payload(count: int = 5) -> dict:
    rows = [
        {"Asin": f"B0TEST{index:04d}", "Title": f"Product {index}", "Brand": "NEROSUN", "RatingsCount": (index + 1) * 100, "VariationASINCount": 0}
        for index in range(count)
    ]
    return {"Code": 0, "Message": "Success", "Data": {"Products": rows}}


class FakeRunner:
    def __init__(self, reviews_by_asin: dict[str, dict | None], products: dict | None = None, fail_endpoints: set[str] | None = None):
        self.reviews_by_asin = reviews_by_asin
        self.products = products or products_payload()
        self.fail_endpoints = fail_endpoints or set()
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, endpoint: str, params: dict, domain: int):
        self.calls.append((endpoint, params))
        if endpoint in self.fail_endpoints:
            raise RuntimeError("cli unavailable")
        if endpoint == "CategoryProducts":
            return self.products
        if endpoint == "ProductReviewsQuery":
            asin = params["asin"]
            payload = self.reviews_by_asin.get(asin)
            if payload is None:
                return {"Code": 0, "Message": "Success", "Data": []}
            return payload
        raise AssertionError(endpoint)


class SampleReadyTests(unittest.TestCase):
    def test_sample_reviews_are_ready(self):
        runner = FakeRunner({"B0SAMPLE01": {"Code": 0, "Data": [review("B0SAMPLE01")]}})
        result = MODULE.collect_voc("B0SAMPLE01", node_id="702630011", runner=runner)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["data_status"], "READY")
        self.assertEqual(result["review_count"], 1)
        self.assertIsNone(result["degraded_from"])


class NeighborFallbackTests(unittest.TestCase):
    def test_sample_without_reviews_uses_top3_neighbors(self):
        reviews = {
            "B0SAMPLE01": {"Code": 0, "Data": []},
            "B0TEST0004": {"Code": 0, "Data": [review("B0TEST0004", 1), review("B0TEST0004", 2)]},
            "B0TEST0003": {"Code": 0, "Data": [review("B0TEST0003")]},
            "B0TEST0002": {"Code": 0, "Data": []},
            "B0TEST0001": {"Code": 0, "Data": []},
        }
        runner = FakeRunner(reviews)
        result = MODULE.collect_voc("B0SAMPLE01", node_id="702630011", runner=runner)
        self.assertEqual(result["status"], "DEGRADED_NEIGHBOR_SAMPLES")
        self.assertEqual(result["data_status"], "NO_REVIEWS_FOR_SAMPLE")
        self.assertEqual(result["review_count"], 3)
        self.assertEqual(result["degraded_from"]["asin"], "B0SAMPLE01")
        self.assertEqual(result["degraded_from"]["neighbor_asins"], ["B0TEST0004", "B0TEST0003", "B0TEST0002"])
        self.assertEqual([x["asin"] for x in result["neighbor_samples"]][:2], ["B0TEST0004", "B0TEST0003"])
        self.assertTrue(all(row["neighbor_asin"] for row in result["reviews"]))

    def test_neighbor_order_is_by_reviews_desc_and_excludes_sample(self):
        products = [
            {"asin": "SAMPLE", "ratings_count": 999},
            {"asin": "A", "ratings_count": 10},
            {"asin": "B", "ratings_count": 500},
            {"asin": "C", "ratings_count": 50},
            {"asin": "D", "ratings_count": 0},
        ]
        selected = MODULE.select_neighbor_samples(products, "SAMPLE", 3)
        self.assertEqual([x["asin"] for x in selected], ["B", "C", "A"])


class NoDataTests(unittest.TestCase):
    def test_sample_and_neighbors_without_reviews_is_no_data(self):
        runner = FakeRunner({"B0SAMPLE01": {"Code": 0, "Data": []}})
        result = MODULE.collect_voc("B0SAMPLE01", node_id="702630011", runner=runner)
        self.assertEqual(result["status"], "NO_DATA")
        self.assertEqual(result["data_status"], "NO_REVIEWS_FOR_SAMPLE")
        self.assertIn("sample_no_reviews", result["limitations"])
        self.assertIn("no_reviews_in_neighbor_samples", result["limitations"])

    def test_endpoint_failure_is_endpoint_no_data_not_sample_no_reviews(self):
        runner = FakeRunner({}, fail_endpoints={"ProductReviewsQuery"})
        result = MODULE.collect_voc("B0SAMPLE01", node_id="702630011", runner=runner)
        self.assertEqual(result["status"], "NO_DATA")
        self.assertEqual(result["data_status"], "ENDPOINT_NO_DATA")
        self.assertIn("sample_endpoint_no_data", result["limitations"])

    def test_missing_node_id_is_structured_not_empty_report(self):
        runner = FakeRunner({"B0SAMPLE01": {"Code": 0, "Data": []}})
        result = MODULE.collect_voc("B0SAMPLE01", node_id=None, runner=runner)
        self.assertEqual(result["status"], "NO_DATA")
        self.assertEqual(result["data_status"], "NO_REVIEWS_FOR_SAMPLE")
        self.assertIn("no_node_id_for_neighbor_fallback", result["limitations"])

    def test_api_error_code_is_endpoint_no_data(self):
        runner = FakeRunner({"B0SAMPLE01": {"Code": 401, "Message": "quota exhausted"}})
        result = MODULE.collect_voc("B0SAMPLE01", node_id=None, runner=runner)
        self.assertEqual(result["data_status"], "ENDPOINT_NO_DATA")
        self.assertIn("api_error_code_401", result["degraded_from"]["reason"])


class FixtureResilienceTests(unittest.TestCase):
    def test_injected_cached_products_and_reviews_need_no_network(self):
        products = [
            {"asin": "B0SAMPLE01", "ratings_count": 0},
            {"asin": "B0NEIGH01", "ratings_count": 800},
        ]
        result = MODULE.collect_voc(
            "B0SAMPLE01",
            node_id="702630011",
            products=products,
            reviews_by_asin={
                "B0SAMPLE01": [],
                "B0NEIGH01": [MODULE._normalize_review(review("B0NEIGH01"))],
            },
        )
        self.assertEqual(result["status"], "DEGRADED_NEIGHBOR_SAMPLES")
        self.assertEqual(result["review_count"], 1)

    def test_report_markdown_exposes_status_and_degraded_from(self):
        runner = FakeRunner({
            "B0SAMPLE01": {"Code": 0, "Data": []},
            "B0TEST0004": {"Code": 0, "Data": [review("B0TEST0004")]},
        })
        result = MODULE.collect_voc("B0SAMPLE01", node_id="702630011", runner=runner)
        markdown = MODULE.report_markdown(result)
        self.assertIn("`DEGRADED_NEIGHBOR_SAMPLES`", markdown)
        self.assertIn("`NO_REVIEWS_FOR_SAMPLE`", markdown)
        self.assertIn("B0SAMPLE01", markdown)
        self.assertIn("B0TEST0004", markdown)
        self.assertIn("邻居样本", markdown)

    def test_report_markdown_no_data_does_not_claim_no_demand(self):
        runner = FakeRunner({"B0SAMPLE01": {"Code": 0, "Data": []}})
        result = MODULE.collect_voc("B0SAMPLE01", node_id="702630011", runner=runner)
        markdown = MODULE.report_markdown(result)
        self.assertIn("NO_DATA", markdown)
        self.assertIn("不得写成", markdown)

    def test_no_reviews_sentinel_is_sample_level_empty_not_endpoint_error(self):
        self.assertEqual(MODULE._extract_reviews({"data": "No reviews found."}), [])
        with self.assertRaises(MODULE.EndpointNoData):
            MODULE._extract_reviews({"Code": 0, "Data": "not-a-list"})


if __name__ == "__main__":
    unittest.main()
