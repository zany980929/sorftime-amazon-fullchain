import importlib.util,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location('img',ROOT/'scripts/image_plan_gate.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class ImagePlanGateTests(unittest.TestCase):
 def test_single_variant_skips_variants(self):
  self.assertFalse(m.variation_required(0,m.resolve_category('toys')[1]))
 def test_single_variant_with_variants_module_blocks(self):
  self.assertIn('variants_module_not_required_for_single_or_missing_variant',m.validate_image_plan({'title':'magnetic tiles','category_path':['Toys & Games'],'variation_count':0,'modules':['Infographic','Variants']}))
 def test_toy_category_resolves(self):
  self.assertEqual(m.resolve_category('Toys & Games Building Sets')[0],'toys')
if __name__=='__main__':unittest.main()
