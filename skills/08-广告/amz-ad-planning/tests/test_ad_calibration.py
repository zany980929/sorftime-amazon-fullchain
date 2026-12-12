from __future__ import annotations
import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("ad_calibration_r64", ROOT / "scripts" / "ad_calibration.py")
M = importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

ROWS = [
    {"customer_search_term":"free calendar app","impressions":100,"clicks":12,"orders":0,"spend":8,"sales":0,"campaign_name":"Auto","ad_group_name":"Discovery"},
    {"customer_search_term":"family calendar wall for kitchen","impressions":220,"clicks":28,"orders":1,"spend":17,"sales":0,"campaign_name":"Auto","ad_group_name":"Calendar"},
    {"customer_search_term":"digital calendar wall mount","impressions":400,"clicks":10,"orders":4,"spend":12,"sales":560,"campaign_name":"Core","ad_group_name":"Manual"},
    {"customer_search_term":"smart calendar display","impressions":1200,"clicks":50,"orders":5,"spend":100,"sales":700,"existing_exact":True,"campaign_name":"Core","ad_group_name":"Manual"},
]

class ImportTests(unittest.TestCase):
    def test_amazon_aliases_are_normalized_and_aggregated(self):
        report = M.normalize_rows(ROWS + [dict(ROWS[0], clicks=8, spend=4)])
        self.assertEqual(len(report["rows"]), 4)
        free = next(x for x in report["rows"] if x["search_term"] == "free calendar app")
        self.assertEqual(free["clicks"], 20)
        self.assertEqual(report["quality"]["duplicate_groups_merged"], 1)
        self.assertEqual(report["quality"]["invalid_rows"], 0)

    def test_negative_spend_is_invalid_not_clamped(self):
        bad = dict(ROWS[0]); bad["spend"] = -5
        report = M.normalize_rows([bad])
        self.assertEqual(report["rows"], [])
        self.assertEqual(report["quality"]["invalid_rows"], 1)

    def test_empty_report_is_data_unavailable(self):
        report = M.calibrate([], {}, target_acos=0.25, baseline_cvr=0.05)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["data_status"], "DATA_UNAVAILABLE")
        self.assertFalse(report["can_generate_bid_actions"])

class CalibrationTests(unittest.TestCase):
    def test_bucket_accuracy_and_confusion_are_reported(self):
        labels = {
            "free calendar app":"negative_exact",
            "family calendar wall for kitchen":"negative_phrase",
            "digital calendar wall mount":"exact_harvest",
            "smart calendar display":"hero_scale",
        }
        report = M.calibrate(ROWS, labels=labels, target_acos=0.25, baseline_cvr=0.05,
                             min_clicks_negative=10, min_root_clicks=25)
        self.assertEqual(report["status"], "CALIBRATED")
        self.assertEqual(report["labels"]["accuracy"], 1.0)
        self.assertEqual(report["labels"]["macro_recall"], 1.0)
        self.assertEqual(len(report["labels"]["confusion"]), 4)

    def test_rule_evidence_coverage_never_claims_all_90_calibrated(self):
        report = M.calibrate(ROWS, {}, target_acos=0.25, baseline_cvr=0.05)
        coverage = report["rule_evidence_coverage"]
        self.assertEqual(coverage["rules_total"], 90)
        self.assertLess(coverage["evidence_ready"], 90)
        self.assertEqual(coverage["evidence_ready"] + coverage["blocked"], 90)
        self.assertIn("90 条规则", report["claim_boundary"])

    def test_no_labels_is_ready_but_not_calibrated(self):
        report = M.calibrate(ROWS, {}, target_acos=0.25, baseline_cvr=0.05)
        self.assertEqual(report["status"], "UNLABELED")
        self.assertEqual(report["labels"]["status"], "NOT_PROVIDED")

    def test_csv_cli_writes_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "str.csv"
            with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(key for row in ROWS for key in row)))
                w.writeheader(); w.writerows(ROWS)
            out = Path(tmp) / "calibration.json"
            code = M.main(["--str", str(csv_path), "--target-acos", "0.25", "--baseline-cvr", "0.05", "--output", str(out)])
            self.assertEqual(code, 0)
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(payload["summary"]["rows"], 4)

if __name__ == "__main__":
    unittest.main()
