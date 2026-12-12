from __future__ import annotations
import importlib.util, unittest
from pathlib import Path
PATH=Path(__file__).resolve().parents[1]/'scripts'/'search_term_optimizer.py'
SPEC=importlib.util.spec_from_file_location('search_term_optimizer',PATH)
M=importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

class SearchTermOptimizerTests(unittest.TestCase):
    def test_bucket_rules_cover_negative_harvest_and_scale(self):
        rows=[
            {'search_term':'free calendar app','impressions':100,'clicks':12,'orders':0,'spend':8,'sales':0,'existing_exact':False},
            {'search_term':'family calendar wall','impressions':300,'clicks':20,'orders':0,'spend':12,'sales':0,'existing_exact':False},
            {'search_term':'family calendar wall for kitchen','impressions':200,'clicks':8,'orders':1,'spend':5,'sales':150,'existing_exact':False},
            {'search_term':'digital calendar wall mount','impressions':400,'clicks':10,'orders':4,'spend':12,'sales':560,'existing_exact':False},
            {'search_term':'smart calendar display','impressions':1200,'clicks':50,'orders':5,'spend':100,'sales':700,'existing_exact':True},
            {'search_term':'calendar','impressions':100,'clicks':5,'orders':0,'spend':2,'sales':0,'existing_exact':False},
        ]
        result=M.optimize_search_terms(rows,target_acos=0.25,baseline_cvr=0.05,min_clicks_negative=10,min_root_clicks=25)
        self.assertEqual(result['summary']['negative_exact'],1)
        self.assertGreaterEqual(result['summary']['negative_phrase'],1)
        self.assertEqual(result['summary']['exact_harvest'],1)
        self.assertEqual(result['summary']['hero_scale'],1)
        self.assertIn('customer_question_mining',result['cross_module_actions'])
        self.assertIn('listing_compliance',result['cross_module_actions'])
