from __future__ import annotations
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("evidence_replay_r65", ROOT / "scripts" / "evidence_replay.py")
M = importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)


def write(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class ReplayTests(unittest.TestCase):
    def test_raw_1688_shape_is_parsed_and_spec_mismatch_blocks_profit(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write(base/"target.json", {"dimensions_cm":["34.8","20.4","20.19"],"pack_count":1,"material":None,"package_type":None})
            detail_data={"price":25,"product_id":"745151081263","min_order_quantity":1}
            var_data=[{"sku_id":"1","price":21,"width":27.5,"height":25.5,"length":27.5,"weight":2}]
            write(base/"detail.json", {"returncode":0,"stdout":json.dumps(detail_data,ensure_ascii=False)})
            write(base/"vars.json", {"returncode":0,"stdout":json.dumps(var_data,ensure_ascii=False)})
            manifest={"case_id":"C1","required_sections":["supply"],"sections":{"supply":{"target":"target.json","detail_raw":"detail.json","variations_raw":"vars.json"}}}
            out=M.replay_manifest(manifest, base)
            supply=out["sections"]["supply"]
            self.assertEqual(supply["status"], "NOT_QUALIFIED")
            self.assertTrue(any("尺寸" in q for q in supply["supplier_questions"]))
            self.assertFalse(out["can_claim_go"])

    def test_patent_server_error_is_degraded_not_no_risk(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            write(base/"patent.json", {"error":True,"status":"server_error","message":"invoke failed"})
            manifest={"case_id":"C2","required_sections":["patent"],"sections":{"patent":{"responses":["patent.json"]}}}
            out=M.replay_manifest(manifest, base)
            self.assertEqual(out["sections"]["patent"]["status"], "DEGRADED")
            self.assertIn("不得解释为无风险", out["sections"]["patent"]["message"])
            self.assertFalse(out["can_claim_go"])

    def test_profit_estimates_are_provisional(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            write(base/"profit.json", {"decision_status":"PROVISIONAL: estimated landed_cost","data_quality":{"price":"VERIFIED","landed_cost":"ESTIMATED"}})
            manifest={"case_id":"C3","required_sections":["profit"],"sections":{"profit":{"input":"profit.json"}}}
            out=M.replay_manifest(manifest, base)
            self.assertEqual(out["sections"]["profit"]["status"], "PROVISIONAL")
            self.assertFalse(out["can_claim_go"])

    def test_missing_required_input_blocks_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            manifest={"case_id":"C4","required_sections":["supply"],"sections":{"supply":{"target":"missing.json","candidates":"missing.json"}}}
            out=M.replay_manifest(manifest, base)
            self.assertEqual(out["status"], "BLOCKED")
            self.assertFalse(out["can_claim_go"])

    def test_all_required_clean_sections_can_be_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            target={"dimensions_cm":"30x20x10","pack_count":1,"material":"ABS","package_type":"color_box"}
            cand={"candidate_id":"OK","price":20,"currency":"CNY","moq":1,"spec":dict(target)}
            write(base/"target.json", target)
            write(base/"candidates.json", [cand])
            write(base/"patent.json", {"Code":0,"Data":{"PublicationNo":"USD1","Title":"example"}})
            write(base/"profit.json", {"decision_status":"VERIFIED","data_quality":{"price":"VERIFIED","landed_cost":"VERIFIED"}})
            manifest={"case_id":"C5","required_sections":["supply","patent","profit"],"sections":{
                "supply":{"target":"target.json","candidates":"candidates.json"},
                "patent":{"responses":["patent.json"]},
                "profit":{"input":"profit.json"}
            }}
            out=M.replay_manifest(manifest, base)
            self.assertEqual(out["status"], "READY")
            self.assertTrue(out["can_claim_go"])
            self.assertEqual(len(out["source_hashes"]), 4)

    def test_optional_ad_blocked_degrades_overall_to_caution(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            target={"dimensions_cm":"30x20x10","pack_count":1,"material":"ABS","package_type":"color_box"}
            write(base/"target.json", target)
            write(base/"candidates.json", [{"candidate_id":"OK","price":20,"currency":"CNY","moq":1,"spec":dict(target)}])
            write(base/"patent.json", {"Code":0,"Data":{"PublicationNo":"USD1"}})
            write(base/"profit.json", {"decision_status":"VERIFIED","data_quality":{"landed_cost":"VERIFIED"}})
            write(base/"ad.json", {"search_term_rows":[]})
            manifest={"case_id":"C6","required_sections":["supply","patent","profit"],"sections":{
                "supply":{"target":"target.json","candidates":"candidates.json"},
                "patent":{"responses":["patent.json"]},
                "profit":{"input":"profit.json"},
                "ad":{"input":"ad.json"}
            }}
            out=M.replay_manifest(manifest, base)
            self.assertEqual(out["sections"]["ad"]["status"], "BLOCKED")
            self.assertEqual(out["status"], "CAUTION")
            self.assertFalse(out["can_claim_go"])

if __name__ == "__main__":
    unittest.main()
