from __future__ import annotations
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("action_graph_r64_ratio", ROOT / "scripts" / "action_graph.py")
M = importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)


def graph(level="observed"):
    return {
        "schema_version":"amz-action-graph-v1", "scenario_id":"S-RATIO", "scenario":"测试动作",
        "personas":[{"persona_id":"P1","name":"用户","constraints":[],"skill_level":"novice"}],
        "environment":"home", "trigger":"task",
        "evidence":[{"evidence_id":"E1","source_type":"review","summary":"observed","url":"https://example.com"}],
        "nodes":[{
            "action_id":"A1","name":"执行动作","sequence":1,"category":"test","goal":"完成",
            "depends_on":[],"parallel_with":[],"optional":False,"retryable":True,"loop_back_to":None,
            "preconditions":[],"objects":[],"persona_refs":["P1"],"constraints":[],"success_condition":"完成",
            "frictions":[{
                "friction_id":"F1","type":"physical","description":"阻力","persona_refs":["P1"],
                "frequency":5,"severity":5,"willingness":5,"complexity":1,"clarity":5,"difference":5,
                "cross_platform_evidence":5,"compliance_risk":1,
                "evidence_level":level,"evidence_refs":["E1"] if level == "observed" else [],
                "workarounds":[],"opportunities":[{
                    "opportunity_id":"O1","name":"机会","mechanism":"机制","feature":"功能","why_now":"现在",
                    "risk":[],"amazon_keywords":[],"competitor_asins":[],"supplier_questions":[],"patent_questions":[],"sample_tests":[],
                    "evidence_level":level,"evidence_refs":["E1"] if level == "observed" else []
                }]
            }]
        }]
    }

class EvidenceRatioTests(unittest.TestCase):
    def test_observed_graph_has_ratios_and_sample_eligibility(self):
        score = M.score_graph(graph("observed"))
        self.assertEqual(score["evidence_ratios"], {"observed":1.0,"derived":0.0,"hypothesis":0.0})
        self.assertTrue(score["sample_eligible"])
        opp = M.derive_opportunities(graph("observed"))[0]
        self.assertTrue(opp["sample_eligible"])
        self.assertEqual(opp["evidence_ratios"]["observed"], 1.0)

    def test_hypothesis_graph_cannot_be_sample(self):
        score = M.score_graph(graph("hypothesis"))
        self.assertFalse(score["sample_eligible"])
        opp = M.derive_opportunities(graph("hypothesis"))[0]
        self.assertFalse(opp["sample_eligible"])
        self.assertEqual(opp["decision"], "HOLD")

    def test_low_observed_ratio_blocks_sample_even_if_one_opportunity_is_observed(self):
        g = graph("hypothesis")
        f = g["nodes"][0]["frictions"][0]
        f["evidence_level"] = "observed"; f["evidence_refs"] = ["E1"]
        f["opportunities"][0]["evidence_level"] = "observed"; f["opportunities"][0]["evidence_refs"] = ["E1"]
        # Add many hypotheses to dilute evidence to 2/7.
        for i in range(2, 6):
            g["nodes"][0]["frictions"].append({
                "friction_id":f"F{i}","type":"physical","description":"hypothesis","persona_refs":["P1"],
                "frequency":5,"severity":5,"willingness":5,"complexity":1,"clarity":5,"difference":5,
                "evidence_level":"hypothesis","evidence_refs":[],"workarounds":[],"opportunities":[]
            })
        score = M.score_graph(g)
        self.assertLess(score["evidence_ratios"]["observed"], 0.4)
        self.assertFalse(score["sample_eligible"])

if __name__ == "__main__":
    unittest.main()
