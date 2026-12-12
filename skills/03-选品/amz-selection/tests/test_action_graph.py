from __future__ import annotations
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('action_graph_r63', ROOT/'scripts/action_graph.py')
M = importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)


def graph():
    return {
        'schema_version':'amz-action-graph-v1', 'scenario_id':'S-TEST', 'scenario':'开易拉罐',
        'personas':[{'persona_id':'P1','name':'长美甲女性','constraints':['长美甲','手部力量弱'],'skill_level':'novice'}],
        'environment':'户外', 'trigger':'想喝饮料',
        'evidence':[{'evidence_id':'E1','source_type':'review','summary':'long nails make opening cans hard','url':'https://example.com/review'}],
        'nodes':[{
            'action_id':'A1','name':'拉起拉环','sequence':1,'category':'opening','goal':'打开罐口',
            'depends_on':[], 'parallel_with':[], 'optional':False, 'retryable':True, 'loop_back_to':None,
            'preconditions':['罐口拉环存在'], 'objects':['易拉罐'], 'persona_refs':['P1'],
            'constraints':['长美甲'], 'success_condition':'罐口完全打开',
            'frictions':[{
                'friction_id':'F1','type':'physical','description':'拉环太薄，指甲受力打滑',
                'persona_refs':['P1'], 'frequency':4,'severity':5,'willingness':4,'complexity':2,'clarity':5,'difference':4,
                'evidence_level':'observed','evidence_refs':['E1'],
                'workarounds':[{'workaround_id':'W1','description':'用硬币或勺子撬','evidence_level':'observed','evidence_refs':['E1']}],
                'opportunities':[{'opportunity_id':'O1','name':'指腹省力开罐器','mechanism':'把拉环受力转移到指腹','feature':'加厚拉环/辅助工具','why_now':'同类长美甲用户有明确失败动作','risk':['携带性','清洁'],'amazon_keywords':['can opener'],'competitor_asins':[],'supplier_questions':['材料'],'patent_questions':['外观'],'sample_tests':['长美甲开罐'],'evidence_level':'observed','evidence_refs':['E1']}]
            }]
        }]
    }

class ValidationTests(unittest.TestCase):
    def test_valid_graph(self): self.assertEqual(M.validate_graph(graph()), [])
    def test_cycle_is_rejected(self):
        g=graph(); g['nodes'][0]['depends_on']=['A1']; self.assertTrue(any('cycle' in x for x in M.validate_graph(g)))
    def test_observed_friction_needs_evidence(self):
        g=graph(); g['nodes'][0]['frictions'][0]['evidence_refs']=[]; self.assertTrue(any('evidence' in x for x in M.validate_graph(g)))
    def test_bad_friction_type_is_rejected(self):
        g=graph(); g['nodes'][0]['frictions'][0]['type']='magic'; self.assertTrue(any('type' in x for x in M.validate_graph(g)))
    def test_explicit_loop_back_is_allowed(self):
        g=graph(); g['nodes'][0]['loop_back_to']='A1'; self.assertEqual(M.validate_graph(g), [])

class ScoringTests(unittest.TestCase):
    def test_observed_score_exceeds_hypothesis(self):
        observed=M.score_graph(graph()); g=graph(); g['nodes'][0]['frictions'][0]['evidence_level']='hypothesis'; g['nodes'][0]['frictions'][0]['evidence_refs']=[]
        hypothesis=M.score_graph(g); self.assertGreater(observed['action_score'], hypothesis['action_score'])
    def test_opportunity_flatten_has_roles(self):
        out=M.derive_opportunities(graph()); self.assertEqual(len(out),1); self.assertIn('seller',out[0]['views']); self.assertIn('developer',out[0]['views']); self.assertIn('product_manager',out[0]['views'])
    def test_decision_is_not_go_for_hypothesis(self):
        g=graph(); g['nodes'][0]['frictions'][0]['evidence_level']='hypothesis'; g['nodes'][0]['frictions'][0]['evidence_refs']=[]
        self.assertNotEqual(M.derive_opportunities(g)[0]['decision'],'SAMPLE')
    def test_report_writes_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'report.html'; M.write_report(graph(),out); self.assertIn('开易拉罐',out.read_text())

class DuplicateIdTests(unittest.TestCase):
    def test_duplicate_opportunity_id_is_rejected(self):
        g=graph(); g['nodes'][0]['frictions'][0]['opportunities'].append(dict(g['nodes'][0]['frictions'][0]['opportunities'][0]))
        self.assertTrue(any('opportunity_id' in x for x in M.validate_graph(g)))

if __name__ == '__main__':
    unittest.main()
