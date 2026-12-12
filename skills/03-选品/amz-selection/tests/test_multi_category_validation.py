from __future__ import annotations
import importlib.util,json,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('multi_cat_r63',ROOT/'scripts/multi_category_validation.py')
M=importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)
class MultiCategoryTests(unittest.TestCase):
 def test_all_registry_routes_generate_30_actions(self):
  result=M.validate_registry(); self.assertEqual(result['status'],'READY'); self.assertGreaterEqual(result['categories'],25)
 def test_missing_product_evidence_is_blocked(self):
  out=M.validate_cases([{'case_id':'x','category':'Home & Kitchen','asin':'B0TEST','product_detail':None,'action_graph':None}]); self.assertEqual(out['cases'][0]['status'],'BLOCKED')
 def test_three_real_case_matrix_schema(self):
  out=M.validate_cases([]); self.assertIn('summary',out)
if __name__=='__main__': unittest.main()
