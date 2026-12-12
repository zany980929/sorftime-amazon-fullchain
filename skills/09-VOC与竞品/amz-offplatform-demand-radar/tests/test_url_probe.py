import importlib.util,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location('url_probe',ROOT/'scripts/url_probe.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class UrlProbeTests(unittest.TestCase):
 def test_invalid_url_marks_unreachable(self):
  rows=[{'source_url':'https://example.invalid/x','author_id':'a1'}]
  out=m.apply_probe_results(rows,probe_func=lambda _:False)
  self.assertFalse(out[0]['url_reachable']); self.assertEqual(out[0]['verification_status'],'partial')
 def test_valid_url_marks_reachable(self):
  rows=[{'source_url':'https://example.com/x','author_id':'a1'}]
  out=m.apply_probe_results(rows,probe_func=lambda _:True)
  self.assertTrue(out[0]['url_reachable'])
if __name__=='__main__':unittest.main()
