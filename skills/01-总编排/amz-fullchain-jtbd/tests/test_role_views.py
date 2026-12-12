from __future__ import annotations
import importlib.util,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('role_views_r63',ROOT/'scripts/role_views.py')
M=importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

OPPS=[{'opportunity_id':'O1','scenario':'通勤','action_name':'肩背','product_hypothesis':'多隔层通勤托特','mechanism':'分层承重','feature':'肩带+电脑层','risk':['样品'],'evidence_level':'observed','decision':'SAMPLE','supplier_questions':['肩带承重'],'patent_questions':['外观'],'sample_tests':['承重测试'],'views':{'seller':True,'developer':True,'product_manager':True}}]
AD={'status':'DEGRADED','actions':[{'rule_id':'BID-001','action_type':'raise_bid','priority':'P2','action':'加价','keyword':'tote bag'}],'role_views':{'seller':{'action_queue':[]},'developer':{'validation_tasks':[]},'product_manager':{'decision_actions':[]}}}
class RoleViewTests(unittest.TestCase):
 def test_three_roles_share_source(self):
  x=M.build_role_views(OPPS,AD,{'asin':'B0TEST'}); self.assertEqual(set(x),{'seller','developer','product_manager'}); self.assertEqual(x['developer']['product_opportunities'][0]['opportunity_id'],'O1')
 def test_blocked_ad_is_not_go(self):
  x=M.build_role_views(OPPS,{'status':'BLOCKED','actions':[],'role_views':{}},{}); self.assertFalse(x['product_manager']['can_claim_go'])
 def test_html_contains_all_roles(self):
  x=M.build_role_views(OPPS,AD,{'asin':'B0TEST'}); html=M.render_role_html(x); self.assertIn('运营',html); self.assertIn('开发',html); self.assertIn('产品经理',html)
if __name__=='__main__': unittest.main()
