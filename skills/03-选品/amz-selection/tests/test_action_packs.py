from __future__ import annotations
import json, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PACKS=ROOT/'references'/'category-packs'
class ActionPackTests(unittest.TestCase):
 def test_three_packs_have_30_unique_actions(self):
  for name in ['kitchen','personal_care','commute_travel']:
   data=json.loads((PACKS/f'{name}.json').read_text())
   actions=data['actions']; ids=[a['action_id'] for a in actions]
   self.assertEqual(len(actions),30,name); self.assertEqual(len(ids),len(set(ids)),name)
   self.assertTrue(all(a.get('goal') and a.get('success_condition') for a in actions),name)
if __name__=='__main__': unittest.main()
