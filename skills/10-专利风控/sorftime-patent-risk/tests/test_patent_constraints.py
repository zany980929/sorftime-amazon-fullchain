from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
SPEC = importlib.util.spec_from_file_location("patent_constraints", SCRIPTS / "patent_constraints.py")
patent_constraints = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(patent_constraints)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CONFIG = SKILL / "references" / "patent-entity-constraints.json"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _run_cli(argv: list[str]) -> tuple[int, str]:
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        code = patent_constraints.main(["--config", str(CONFIG), *argv])
    return code, stdout.getvalue()


class PatentConstraintTests(unittest.TestCase):
    def test_combined_keyword_software_drift_is_filtered(self):
        result = patent_constraints.filter_results(_fixture("patent_results_software_drift.json"), "磁力片")
        self.assertEqual(result["entity"]["resolved_key"], "magnetic-tiles")
        self.assertTrue(result["entity"]["configured"])
        self.assertEqual(result["counts"]["total"], 5)
        statuses = {item["publication_no"]: item["status"] for item in result["results"]}
        # software/GUI matches carrying "magnetic tiles" must not be treated as in-scope
        self.assertEqual(statuses["US11111111B2"], "out_of_scope")
        self.assertEqual(statuses["US44444444B2"], "out_of_scope")
        # toy magnetic building tiles must be retained
        self.assertEqual(statuses["US22222222B2"], "in_scope")
        # datacenter blocking tiles must not be treated as toy tiles
        self.assertEqual(statuses["US33333333B2"], "out_of_scope")
        # a record without title/classification must be manual review, not silently dropped
        self.assertEqual(statuses["US55555555B2"], "manual_review")
        self.assertGreaterEqual(result["counts"]["software_drift"], 2)
        self.assertTrue(result["manual_review_required"])
        self.assertEqual(result["risk_status"], "NEEDS_MANUAL_REVIEW")
        self.assertIn("不是侵权判定", result["disclaimer"])

    def test_nativity_figurine_filter(self):
        result = patent_constraints.filter_results(_fixture("patent_results_nativity.json"), "圣诞耶稣诞生场景摆件")
        self.assertEqual(result["entity"]["resolved_key"], "nativity-scene-figurine")
        statuses = {item["publication_no"]: item["status"] for item in result["results"]}
        self.assertEqual(statuses["USD111111S1"], "in_scope")
        self.assertEqual(statuses["USD222222S1"], "in_scope")
        self.assertEqual(statuses["US33333333B2"], "out_of_scope")
        self.assertEqual(result["counts"]["in_scope"], 2)
        self.assertTrue(result["manual_review_required"])

    def test_empty_patent_response_is_insufficient_data_not_no_risk(self):
        result = patent_constraints.filter_results({"Code": 0, "Data": []}, "nativity scene figurine")
        self.assertEqual(result["counts"]["total"], 0)
        self.assertEqual(result["risk_status"], "INSUFFICIENT_DATA")
        self.assertTrue(result["manual_review_required"])
        self.assertIn("空结果不等于无侵权风险", result["risk_reason"])

    def test_unconfigured_entity_requires_manual_review(self):
        payload = {"Code": 0, "Data": [{"PublicationNo": "US999", "Title": "A totally unknown widget frame"}]}
        result = patent_constraints.filter_results(payload, "从未配置过的产品实体")
        self.assertEqual(result["entity"]["resolved_key"], "generic")
        self.assertFalse(result["entity"]["configured"])
        self.assertEqual(result["results"][0]["status"], "manual_review")
        self.assertTrue(result["manual_review_required"])
        self.assertIn("未配置", " ".join(result["results"][0]["reasons"]))

    def test_real_response_shape_and_unknown_schema(self):
        real_like = {
            "RequestLeft": 200049,
            "RequestConsumed": 0,
            "Code": 0,
            "Message": "Success",
            "Data": [
                {
                    "Photo": "https://example.com/a.png",
                    "Title": "Magnetic tiles construction set and accessories kit therefor",
                    "PublicationNo": "US10857475B2",
                    "Applicant": "MOSKOWITZ, MAX",
                    "ApplicationDate": "2016-09-02",
                    "PublicationDate": "2020-12-08",
                }
            ],
        }
        result = patent_constraints.filter_results(real_like, "magnetic tiles")
        self.assertEqual(result["counts"]["total"], 1)
        self.assertEqual(result["results"][0]["publication_no"], "US10857475B2")
        self.assertEqual(result["results"][0]["status"], "in_scope")
        self.assertEqual(len(result["input_sha256"]), 64)

    def test_emit_queries_carries_entity_and_class_anchors(self):
        queries = patent_constraints.emit_queries("磁力片", config=patent_constraints.load_config(CONFIG))
        self.assertEqual(queries["schema_version"], "amz-patent-queries-v1")
        self.assertGreaterEqual(len(queries["queries"]), 3)
        for query in queries["queries"]:
            self.assertIn("magnetic", query["keyword"].lower())
            self.assertEqual(query["country"], ["US"])
            self.assertEqual(query["patent_type"], [4])
            self.assertEqual(query["legal_status"], [2, 3])
        self.assertIn("magnetic tile", " ".join(queries["constraints"]["entity_terms"]))
        self.assertTrue(any(loc.startswith("A63H") for loc in queries["constraints"]["loc_classes"]))

    def test_emit_queries_unknown_entity_falls_back(self):
        queries = patent_constraints.emit_queries("weird widget", config=patent_constraints.load_config(CONFIG))
        self.assertFalse(queries["entity"]["configured"])
        self.assertEqual(len(queries["queries"]), 1)
        self.assertEqual(queries["queries"][0]["keyword"], "weird widget")

    def test_cli_filter_and_emit_queries(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "filtered.json"
            code, _ = _run_cli(["filter", "--input", str(FIXTURES / "patent_results_software_drift.json"), "--entity", "磁力片", "--output", str(output)])
            self.assertEqual(code, 0)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], "amz-patent-filter-v1")
            self.assertEqual(payload["counts"]["in_scope"], 1)

            queries_path = Path(tmp) / "queries.json"
            code, _ = _run_cli(["emit-queries", "--entity", "magnetic tiles", "--output", str(queries_path)])
            self.assertEqual(code, 0)
            self.assertGreaterEqual(len(json.loads(queries_path.read_text(encoding="utf-8"))["queries"]), 3)

            code, output_text = _run_cli(["list-entities"])
            self.assertEqual(code, 0)
            self.assertIn("magnetic-tiles", output_text)
            self.assertIn("nativity-scene-figurine", output_text)


if __name__ == "__main__":
    unittest.main()
