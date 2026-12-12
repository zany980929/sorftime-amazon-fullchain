from __future__ import annotations
import importlib.util, unittest
from pathlib import Path
PATH=Path(__file__).resolve().parents[1]/'scripts'/'fee_audit.py'
SPEC=importlib.util.spec_from_file_location('fee_audit',PATH)
M=importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

class FeeAuditTests(unittest.TestCase):
    def test_detects_fee_variances_and_missing_reimbursements(self):
        data={
            'asin':'B0TEST','price':139.99,'expected_referral_rate':0.15,'expected_fba_fee':8.00,
            'actual_referral_fee':24.00,'actual_fba_fee':8.67,
            'inventory_events':[{'event_id':'i1','type':'lost','units':5,'unit_value':50}],
            'reimbursements':[]
        }
        result=M.audit_fees(data)
        codes={x['code'] for x in result['findings']}
        self.assertIn('referral_fee_variance',codes)
        self.assertIn('fba_fee_variance',codes)
        self.assertIn('missing_reimbursement',codes)
        self.assertEqual(result['status'],'REVIEW_REQUIRED')

    def test_matching_reimbursement_clears_missing_claim(self):
        data={
            'asin':'B0TEST','price':139.99,'expected_referral_rate':0.15,'expected_fba_fee':8.67,
            'actual_referral_fee':21.00,'actual_fba_fee':8.67,
            'inventory_events':[{'event_id':'i1','type':'lost','units':2,'unit_value':50}],
            'reimbursements':[{'event_id':'i1','amount':100}]
        }
        result=M.audit_fees(data)
        self.assertNotIn('missing_reimbursement',{x['code'] for x in result['findings']})
        self.assertEqual(result['status'],'PASS_WITH_WARNINGS')
