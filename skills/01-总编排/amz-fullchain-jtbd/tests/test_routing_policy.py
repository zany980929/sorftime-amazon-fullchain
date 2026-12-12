from __future__ import annotations
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("routing_policy_r65", ROOT / "scripts" / "routing_policy.py")
M = importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)


class RoutingTests(unittest.TestCase):
    def test_simple_lookup_uses_one_skill(self):
        route = M.route_request({"task_type":"product_lookup","asin":"B0TEST"})
        self.assertEqual(route["mode"], "SINGLE")
        self.assertEqual(route["selected_skills"], ["sorftime-seller-agent"])
        self.assertEqual(route["stages"], ["G3"])
        self.assertFalse(route["all_skills_invoked"])

    def test_listing_task_uses_only_relevant_skills(self):
        route = M.route_request({"task_type":"listing_optimization","asin":"B0TEST"})
        self.assertEqual(route["mode"], "COMPOSED")
        self.assertLessEqual(len(route["selected_skills"]), 5)
        self.assertIn("amz-listing-creator", route["selected_skills"])
        self.assertIn("amz-voc-analysis", route["selected_skills"])
        self.assertNotIn("sorftime-patent-risk", route["selected_skills"])
        self.assertFalse(route["all_skills_invoked"])

    def test_fullchain_uses_staged_core_skills_not_all_19(self):
        route = M.route_request({"task_type":"product_selection","has_category":True,"budget_credits":200})
        self.assertEqual(route["mode"], "FULLCHAIN_STAGED")
        self.assertIn("amz-fullchain-jtbd", route["selected_skills"])
        self.assertIn("amz-selection", route["selected_skills"])
        self.assertIn("sorftime-patent-risk", route["selected_skills"])
        self.assertLess(len(route["selected_skills"]), 19)

    def test_hard_gate_stops_downstream_skills(self):
        route = M.route_request({"task_type":"product_selection","has_category":True,"budget_credits":200,"failed_gates":["G4_PATENT_HIGH"]})
        self.assertEqual(route["status"], "STOPPED_BY_GATE")
        self.assertEqual(route["stop"]["gate"], "G4")
        self.assertNotIn("amz-supply-chain", route["remaining_skills"])
        self.assertNotIn("amz-profit-calc", route["remaining_skills"])
        self.assertFalse(route["can_continue"])

    def test_budget_blocks_expensive_route_before_any_call(self):
        route = M.route_request({"task_type":"product_selection","has_category":True,"budget_credits":10})
        self.assertEqual(route["status"], "BLOCKED_BUDGET")
        self.assertEqual(route["selected_skills"], [])
        self.assertGreater(route["estimated_credits"], route["budget_credits"])

    def test_unknown_task_falls_back_to_minimal_route(self):
        route = M.route_request({"task_type":"never_seen_before","budget_credits":5})
        self.assertEqual(route["status"], "CAUTION_MINIMAL_ROUTE")
        self.assertLessEqual(len(route["selected_skills"]), 2)
        self.assertFalse(route["all_skills_invoked"])

if __name__ == "__main__":
    unittest.main()
