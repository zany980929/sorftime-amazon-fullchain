from __future__ import annotations
import importlib.util,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('supplier_match',ROOT/'scripts/supplier_match.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
TOY_TARGET={'dimensions_cm':'30x20x10','pack_count':1,'material':'ABS','age_range':'3+','small_parts_hazard':False,'assembly_required':False,'package_type':'color_box'}
TOY_CAND=dict(TOY_TARGET)
FOOD_TARGET={'capacity_oz':14,'dimensions_cm':'10x10x15','pack_count':1,'lid_included':True,'microwave_safe':False,'freezer_safe':False,'dishwasher_safe':True,'food_contact_docs':True}
FOOD_CAND=dict(FOOD_TARGET)
class SupplyProfileTests(unittest.TestCase):
 def test_toy_profile_does_not_require_food_fields(self):
  r=m.compare(TOY_TARGET,TOY_CAND,profile='toy')
  self.assertEqual(r['conclusion'],'QUALIFIED')
  self.assertNotIn('capacity_oz',{c['field'] for c in r['checks']})
 def test_food_profile_requires_food_contact_docs(self):
  t=dict(FOOD_TARGET); c=dict(FOOD_CAND); c['food_contact_docs']='N/A'
  r=m.compare(t,c,profile='food_container')
  self.assertNotEqual(r['conclusion'],'QUALIFIED')
 def test_not_applicable_boolean_does_not_block(self):
  t=dict(TOY_TARGET); c=dict(TOY_CAND); c['small_parts_hazard']='N/A'
  r=m.compare(t,c,profile='toy')
  self.assertEqual(r['conclusion'],'QUALIFIED')
 def test_unknown_profile_blocks(self):
  r=m.compare(TOY_TARGET,TOY_CAND,profile='missing_profile')
  self.assertEqual(r['conclusion'],'INVALID_PROFILE')
if __name__=='__main__': unittest.main()
