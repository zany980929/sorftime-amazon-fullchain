import importlib.util,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location('kq',ROOT/'scripts/keyword_quality.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
class KeywordQualityTests(unittest.TestCase):
 def test_toy_scene_and_pain(self):
  self.assertEqual(m.classify_keyword('magnetic tiles for toddlers','toys',5000),'场景词')
  self.assertEqual(m.classify_keyword('non-toxic magnetic tiles','toys',5000),'痛点词')
 def test_generic_long_tail(self):
  self.assertEqual(m.classify_keyword('portable coffee mug with lid','generic',5000),'长尾词')
 def test_bank_below_threshold_is_degraded(self):
  r=m.validate_word_bank([{'keyword':'magnetic tiles','search_volume':10000}], 'toys', min_per_category=2)
  self.assertEqual(r['status'],'DEGRADED'); self.assertTrue(r['warnings'])
 def test_duplicates_are_removed_case_and_space_insensitively(self):
  r=m.validate_word_bank([{'keyword':'Magnetic Tiles'},{'keyword':' magnetic   tiles '},{'keyword':'lego set'}], 'toys', min_per_category=1)
  self.assertEqual(r['duplicates_removed'],1)
  self.assertEqual(len(r['rows']),2)
 def test_unknown_profile_uses_generic_and_marks_degraded(self):
  r=m.validate_word_bank([{'keyword':'portable mug for travel'}], 'unknown-category', min_per_category=1)
  self.assertEqual(r['effective_profile'],'generic')
  self.assertFalse(r['profile_configured'])
  self.assertEqual(r['status'],'DEGRADED')
  self.assertIn('降级', ' '.join(r['warnings']))
if __name__=='__main__': unittest.main()
