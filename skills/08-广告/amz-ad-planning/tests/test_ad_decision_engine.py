from __future__ import annotations
import importlib.util,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('ad_decision_engine_r63',ROOT/'scripts/ad_decision_engine.py')
M=importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

BASE={
 'as_of':'2026-12-05','business_profile':'jingpin','product_stage':'growth','target_acos':0.25,'breakeven_acos':0.35,
 'inventory_days':30,'daily_budget':20,'spend_today':10,
 'search_term_rows':[{'search_term':'tote bag for women','impressions':1000,'clicks':40,'orders':2,'spend':20,'sales':54}],
 'keyword_snapshots':[{'keyword':'tote bag for women','impressions':1200,'clicks':50,'orders':3,'spend':25,'sales':81,'previous_rank':8,'current_rank':12,'previous_natural_clicks':20,'natural_clicks':18,'acos':25/81,'cvr':3/50}],
 'placements':{'TOS':{'cpc':0.8,'cvr':0.08,'share':0.2},'ROS':{'cpc':0.4,'cvr':0.04,'share':0.5},'PP':{'cpc':0.2,'cvr':0.02,'share':0.1}},
 'listing_signals':{'ctr':0.004,'cvr':0.06,'rating':4.6,'review_count':80,'main_image_score':70,'a_plus':True,'video':False}
}
class CatalogTests(unittest.TestCase):
 def test_catalog_has_90_unique_rules_and_nine_groups(self):
  c=M.load_catalog(); self.assertEqual(len(c['rules']),90); self.assertEqual(len({r['rule_id'] for r in c['rules']}),90); self.assertEqual(len({r['group'] for r in c['rules']}),9)
 def test_every_rule_has_guardrail_and_stop_condition(self):
  for r in M.load_catalog()['rules']:
   self.assertTrue(r.get('requires')); self.assertTrue(r.get('stop_condition')); self.assertIn(r.get('priority'),{'P0','P1','P2','P3','P4'})
class DecisionTests(unittest.TestCase):
 def test_missing_data_blocks_bid_action(self):
  x={k:v for k,v in BASE.items() if k not in {'keyword_snapshots','search_term_rows'}}
  r=M.decide(x); self.assertEqual(r['status'],'BLOCKED'); self.assertFalse(any(a['action_type'] in {'raise_bid','lower_bid'} for a in r['actions']))
 def test_rank_down_triggers_bid_or_listing_investigation(self):
  r=M.decide(BASE); types={a['action_type'] for a in r['actions']}; self.assertTrue(types & {'raise_bid','optimize_listing','investigate_rank_drop'})
 def test_conflict_resolves_to_hold_for_same_domain(self):
  ctx=dict(BASE); ctx['force_conflict']=True
  r=M.decide(ctx); self.assertTrue(any(a['action_type']=='hold' for a in r['actions']) or r['status']=='BLOCKED')
 def test_role_views_present(self):
  r=M.decide(BASE); self.assertIn('seller',r['role_views']); self.assertIn('developer',r['role_views']); self.assertIn('product_manager',r['role_views'])
 def test_output_is_recommendation_only(self):
  r=M.decide(BASE); self.assertEqual(r['execution_mode'],'RECOMMEND_ONLY')
 def test_degraded_calibration_blocks_bid_budget_and_search_actions(self):
  r=M.decide(BASE,calibration={'status':'DEGRADED','labels':{'accuracy':0.5}})
  final_types={a['action_type'] for a in r['actions']}
  self.assertFalse(final_types & {'raise_bid','lower_bid','increase_budget','decrease_budget','negate_exact','negate_phrase','harvest_exact','protect_exact'})
  self.assertTrue(any(a['action_type']=='hold' and '校准' in a['reason'] for a in r['actions']))
  self.assertIn(r['status'],{'DEGRADED','BLOCKED'})
 def test_blocked_calibration_is_propagated(self):
  r=M.decide(BASE,calibration={'status':'BLOCKED','data_status':'DATA_UNAVAILABLE'})
  self.assertEqual(r['status'],'BLOCKED')
  self.assertEqual(r['context']['calibration_status'],'BLOCKED')
if __name__=='__main__': unittest.main()
