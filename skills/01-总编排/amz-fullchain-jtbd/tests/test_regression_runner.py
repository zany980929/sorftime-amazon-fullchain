from __future__ import annotations
import importlib.util,unittest
from pathlib import Path
PATH=Path(__file__).resolve().parents[1]/'scripts'/'regression_runner.py'
SPEC=importlib.util.spec_from_file_location('regression_runner',PATH);M=importlib.util.module_from_spec(SPEC);assert SPEC.loader;SPEC.loader.exec_module(M)
class RegressionRunnerTests(unittest.TestCase):
 def test_product_case_passes_core_invariants(self):
  case={'asin':'B0TEST','title':'Digital Calendar','price':139.99,'fba_fee':8.67,'ratings':4.5,'ratings_count':857,'category_path':['Office Products','Digital Calendars'],'rank':2,'image_count':8}
  r=M.check_product_case(case)
  self.assertEqual(r['status'],'PASS')
 def test_missing_title_fails(self):
  r=M.check_product_case({'asin':'B0TEST','price':139.99})
  self.assertEqual(r['status'],'FAIL')
  self.assertIn('title',r['missing_fields'])
