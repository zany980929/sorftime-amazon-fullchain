from __future__ import annotations
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("category_batch_r64", ROOT / "scripts" / "category_batch.py")
M = importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

class CategoryBatchTests(unittest.TestCase):
    def test_plan_covers_all_registered_categories_without_faking_asins(self):
        plan = M.build_plan(batch_id="TEST", as_of="2026-12-05", top_subcategories=3, asins_per_subcategory=3)
        self.assertEqual(plan["status"], "PLANNED")
        self.assertEqual(plan["summary"]["categories"], 31)
        self.assertEqual(plan["summary"]["asins_per_subcategory"], 3)
        self.assertEqual(plan["summary"]["tasks"], 31 * 3 * 3)
        self.assertTrue(all(not task["asin"] for task in plan["tasks"]))
        self.assertTrue(all(task["discovery_required"] for task in plan["tasks"]))

    def test_results_are_partial_until_every_slot_has_observed_evidence(self):
        plan = M.build_plan(batch_id="TEST", as_of="2026-12-05")
        results = [{"task_id":plan["tasks"][0]["task_id"],"status":"OBSERVED","asin":"B0TEST0001","evidence":{"product_detail":"data/p.json"}}]
        merged = M.merge_results(plan, results)
        self.assertEqual(merged["status"], "PARTIAL")
        self.assertEqual(merged["summary"]["observed"], 1)
        self.assertEqual(merged["summary"]["missing"], plan["summary"]["tasks"] - 1)

    def test_all_tasks_blocked_is_blocked_not_green(self):
        plan = M.build_plan(batch_id="TEST", as_of="2026-12-05", top_subcategories=1, asins_per_subcategory=1)
        results = [{"task_id":x["task_id"],"status":"BLOCKED","reason":"quota"} for x in plan["tasks"]]
        merged = M.merge_results(plan, results)
        self.assertEqual(merged["status"], "BLOCKED")
        self.assertEqual(merged["summary"]["observed"], 0)
        self.assertEqual(merged["summary"]["blocked"], len(plan["tasks"]))

    def test_cost_estimate_requires_explicit_price_model(self):
        plan = M.build_plan(batch_id="TEST", as_of="2026-12-05", top_subcategories=1, asins_per_subcategory=1)
        estimate = M.estimate_credits(plan, {"discovery":5,"product_detail":1,"calls_per_asin":2})
        self.assertEqual(estimate["status"], "ESTIMATE_ONLY")
        self.assertGreater(estimate["credits_max"], 0)
        self.assertIn("不是实际扣点", estimate["note"])

if __name__ == "__main__":
    unittest.main()
