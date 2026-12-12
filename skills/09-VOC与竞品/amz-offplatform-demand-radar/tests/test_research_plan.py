from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "research_plan.py"
SPEC = importlib.util.spec_from_file_location("research_plan", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class ResearchPlanTests(unittest.TestCase):
    def test_create_plan_has_queries_and_is_unapproved(self):
        plan = MODULE.create_research_plan("public shower towel storage", "US", ["gym"], ["no drilling"], ["CampingGear"])
        self.assertFalse(plan["approved"])
        self.assertGreaterEqual(len(plan["queries"]), 3)
        self.assertEqual(plan["market"], "US")
        self.assertEqual(MODULE.validate_research_plan(plan), [])

    def test_empty_plan_has_errors(self):
        errors = MODULE.validate_research_plan({"research_goal": "", "queries": []})
        self.assertTrue(any("research_goal" in e for e in errors))
        self.assertTrue(any("queries" in e for e in errors))

    def test_approval_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "research_plan.json"
            plan = MODULE.create_research_plan("pet travel water bottle", "US", ["travel"], ["leak"], ["dogs"])
            path.write_text(json.dumps(plan), encoding="utf-8")
            approved = MODULE.approve_research_plan(path, "seller")
            self.assertTrue(approved["approved"])
            self.assertEqual(approved["approved_by"], "seller")
            gate = MODULE.plan_gate(approved, require_approved=True)
            self.assertEqual(gate["status"], "APPROVED")
            self.assertEqual(gate["errors"], [])

    def test_unapproved_plan_is_blocked_when_required(self):
        plan = MODULE.create_research_plan("camping storage", "US", ["camping"], ["clutter"], ["CampingGear"])
        gate = MODULE.plan_gate(plan, require_approved=True)
        self.assertEqual(gate["status"], "BLOCKED")
        self.assertTrue(any("approval" in e for e in gate["errors"]))


if __name__ == "__main__":
    unittest.main()
