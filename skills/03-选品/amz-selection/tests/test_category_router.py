from __future__ import annotations
import importlib.util, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('category_pack_r63',ROOT/'scripts/category_pack.py')
M=importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

class CategoryRouterTests(unittest.TestCase):
 def test_registry_covers_all_top_level_entries(self):
  x=M.load_registry(); self.assertGreaterEqual(len(x['categories']),25); self.assertIn('generic',x['categories'])
 def test_alias_and_fallback(self):
  self.assertEqual(M.resolve_category('Home & Kitchen > Kitchen & Dining')['route'],'kitchen_home')
  self.assertEqual(M.resolve_category('Beauty & Personal Care > Skin Care')['route'],'personal_care')
  self.assertEqual(M.resolve_category('unheard of category')['route'],'generic')
 def test_every_category_builds_30_unique_actions(self):
  for key in M.load_registry()['categories']:
   pack=M.build_category_pack(key,30); ids=[a['action_id'] for a in pack['actions']]
   self.assertEqual(len(ids),30,key); self.assertEqual(len(ids),len(set(ids)),key)
 def test_validate_all_registry(self):
  result=M.validate_all(); self.assertEqual(result['status'],'READY'); self.assertEqual(result['failed'],0)
if __name__=='__main__': unittest.main()
