# -*- coding: utf-8 -*-
import importlib.util,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def load(name):
 p=ROOT/f'{name}.py'; s=importlib.util.spec_from_file_location(name,p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
V=load('verify_package'); B=load('build_manifest')
class ManifestGuardTests(unittest.TestCase):
 def test_tree_digest_is_stable_for_relative_posix_sort(self):
  with tempfile.TemporaryDirectory() as tmp:
   d=Path(tmp)/'skill'; (d/'z').mkdir(parents=True); (d/'A').write_text('a'); (d/'z'/'b').write_text('b'); (d/'a').write_text('c')
   first=V._tree_digest(d); second=V._tree_digest(d); self.assertEqual(first,second)
 def test_tree_only_drift_is_warning(self): self.assertEqual(V.issue_severity({'type':'manifest_tree_hash_mismatch'}),'warning')
 def test_file_hash_drift_is_fatal(self): self.assertEqual(V.issue_severity({'type':'manifest_hash_mismatch'}),'fatal')
if __name__=='__main__': unittest.main()
