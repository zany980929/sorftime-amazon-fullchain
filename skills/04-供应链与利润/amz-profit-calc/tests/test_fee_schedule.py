from __future__ import annotations
import importlib.util,json,unittest
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
def load(name):
 p=BASE/'scripts'/f'{name}.py'; s=importlib.util.spec_from_file_location(name,p); m=importlib.util.module_from_spec(s); assert s.loader; s.loader.exec_module(m); return m
FS=load('fee_schedule'); FA=load('fee_audit')
SNAPSHOT=json.loads((BASE/'references'/'official-fee-schedule-us-20261129.json').read_text())
class FeeScheduleTests(unittest.TestCase):
 def test_classifies_office_calendar_at_15_percent(self):
  r=FS.resolve_referral_fee(139.99,['Office Products','Digital Calendars'],'digital calendar',SNAPSHOT)
  self.assertEqual(r['category'],'Office_Products')
  self.assertEqual(r['rate'],0.15)
  self.assertEqual(r['expected_fee'],21.0)
 def test_small_appliance_tier(self):
  r=FS.resolve_referral_fee(400,['Small Appliances'],'small appliance',SNAPSHOT)
  self.assertEqual(r['expected_fee'],53.0)
 def test_toys_category_resolves_strictly(self):
  r=FS.resolve_referral_fee(9.09,['Toys & Games','Building Sets'],'magnetic tiles',SNAPSHOT)
  self.assertEqual(r['status'],'RESOLVED')
  self.assertEqual(r['category'],'Toys_and_Games')
  self.assertEqual(r['rate'],0.15)

 def test_unknown_category_blocks_without_fallback(self):
  r=FS.resolve_referral_fee(9.09,['Unknown Category'],'unknown item',SNAPSHOT)
  self.assertEqual(r['status'],'UNKNOWN_CATEGORY')
  self.assertIsNone(r['expected_fee'])

 def test_fee_audit_uses_schedule(self):
  data={'asin':'B0TEST','price':139.99,'category_path':['Office Products','Digital Calendars'],'title':'digital calendar','expected_fba_fee':8.67,'actual_referral_fee':24.0,'actual_fba_fee':8.67,'fee_report_source':'preview','inventory_report_source':'ledger'}
  result=FA.audit_fees(data,fee_schedule=SNAPSHOT)
  self.assertEqual(result['expected_referral_fee'],21.0)
  self.assertIn('referral_fee_variance',{x['code'] for x in result['findings']})
