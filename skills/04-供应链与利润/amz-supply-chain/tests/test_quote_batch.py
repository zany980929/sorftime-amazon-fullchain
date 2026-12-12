from __future__ import annotations
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("quote_batch_r64", ROOT / "scripts" / "quote_batch.py")
M = importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

TARGET = {"dimensions_cm":"34.8x20.4x20.19","capacity_oz":220,"pack_count":1,"material":"ABS","package_type":"color_box"}
CANDIDATES = [
    {"candidate_id":"745151081263","price":25,"currency":"CNY","moq":1,"spec":{"dimensions_cm":"27.5x25.5x27.5","capacity_oz":220,"pack_count":1,"material":"ABS","package_type":"color_box"}},
    {"candidate_id":"OK-1","price":38,"currency":"CNY","moq":1,"spec":dict(TARGET)},
    {"candidate_id":"NO-PRICE","moq":1,"spec":dict(TARGET)},
]

class QuoteBatchTests(unittest.TestCase):
    def test_spec_mismatch_is_not_ranked_as_price_winner(self):
        out = M.batch_compare(TARGET, CANDIDATES, profile="general")
        by_id = {x["candidate_id"]:x for x in out["candidates"]}
        self.assertEqual(by_id["745151081263"]["spec_status"], "NOT_QUALIFIED")
        self.assertFalse(by_id["745151081263"]["price_comparable"])
        self.assertTrue(any("尺寸" in q for q in by_id["745151081263"]["supplier_questions"]))

    def test_missing_price_is_quote_incomplete(self):
        out = M.batch_compare(TARGET, CANDIDATES, profile="general")
        by_id = {x["candidate_id"]:x for x in out["candidates"]}
        self.assertEqual(by_id["NO-PRICE"]["quote_status"], "QUOTE_INCOMPLETE")
        self.assertFalse(by_id["NO-PRICE"]["price_comparable"])

    def test_only_qualified_complete_candidate_can_enter_profit_model(self):
        out = M.batch_compare(TARGET, CANDIDATES, profile="general")
        qualified = [x["candidate_id"] for x in out["candidates"] if x["qualified_for_profit_calc"]]
        self.assertEqual(qualified, ["OK-1"])
        self.assertEqual(out["summary"]["qualified"], 1)

    def test_currency_and_moq_are_preserved(self):
        out = M.batch_compare(TARGET, CANDIDATES, profile="general")
        ok = next(x for x in out["candidates"] if x["candidate_id"] == "OK-1")
        self.assertEqual(ok["quote"]["currency"], "CNY")
        self.assertEqual(ok["quote"]["moq"], 1)

if __name__ == "__main__":
    unittest.main()
