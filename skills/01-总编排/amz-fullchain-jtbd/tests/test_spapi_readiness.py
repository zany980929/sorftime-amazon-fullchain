from __future__ import annotations
import importlib.util,unittest
from pathlib import Path
PATH=Path(__file__).resolve().parents[1]/'scripts'/'spapi_readiness.py'
SPEC=importlib.util.spec_from_file_location('spapi_readiness',PATH);M=importlib.util.module_from_spec(SPEC);assert SPEC.loader;SPEC.loader.exec_module(M)
class SpapiReadinessTests(unittest.TestCase):
 def test_missing_config_is_blocked(self):
  r=M.assess_spapi_readiness({})
  self.assertEqual(r['status'],'BLOCKED')
 def test_connector_config_is_ready_but_read_only(self):
  r=M.assess_spapi_readiness({'SPAPI_CONNECTOR_URL':'https://sellingpartner-ai.amazon.com/mcp','SPAPI_AUTH_READY':'1'})
  self.assertEqual(r['status'],'READY')
  self.assertEqual(r['mode'],'READ_ONLY')
 def test_report_export_fallback_is_partial(self):
  r=M.assess_spapi_readiness({'SPAPI_REPORT_EXPORT_DIR':'/tmp/exports'})
  self.assertEqual(r['status'],'PARTIAL')
  self.assertEqual(r['mode'],'REPORT_IMPORT')
