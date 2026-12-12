from __future__ import annotations
import importlib.util, unittest
from pathlib import Path
PATH=Path(__file__).resolve().parents[1]/'scripts'/'seller_health_triage.py'
SPEC=importlib.util.spec_from_file_location('seller_health_triage',PATH)
M=importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

class SellerHealthTriageTests(unittest.TestCase):
    def test_suppressed_listing_has_highest_priority(self):
        result=M.triage_health({'asin':'B0TEST','listing_status':'SUPPRESSED','buybox_status':'LOST','in_stock':True,'search_visible':False,'account_health':{'policy_warnings':2}})
        self.assertEqual(result['status'],'SUPPRESSED')
        self.assertEqual(result['route'],'amz-listing-creator')
        self.assertTrue(result['blocked_actions'])

    def test_searchability_risk_routes_to_listing_not_ads(self):
        result=M.triage_health({'asin':'B0TEST','listing_status':'ACTIVE','buybox_status':'WON','in_stock':True,'search_visible':False,'account_health':{'policy_warnings':0}})
        self.assertEqual(result['status'],'SEARCHABILITY_RISK')
        self.assertEqual(result['route'],'amz-listing-creator')

    def test_missing_private_data_is_incomplete_not_healthy(self):
        result=M.triage_health({'asin':'B0TEST'})
        self.assertEqual(result['status'],'DATA_INCOMPLETE')
        self.assertIn('buybox_status',result['missing_fields'])

    def test_listing_identity_mismatch_routes_to_catalog_review(self):
        result=M.triage_health({'asin':'B0TEST','listing_status':'ACTIVE','buybox_status':'WON','in_stock':True,'search_visible':True,'catalog_identity_status':'MISMATCH','account_health':{'policy_warnings':0}})
        self.assertEqual(result['status'],'LISTING_IDENTITY_RISK')
        self.assertEqual(result['route'],'amz-listing-creator')
        self.assertIn('catalog_review',result['blocked_actions'])

class CatalogIdentityDetectorTests(unittest.TestCase):
    def test_detects_calendar_reviews_that_describe_picture_frames(self):
        product={'Title':'15.6 Digital Calendar Wall Touch Screen','ProductType':'CALENDAR'}
        voice={'CustomerSay':'Customers love this digital picture frame for photos and elderly gifts.','Details':[{'Keyword':'picture quality','Content':'The digital photo frame display is sharp.'}]}
        result=M.detect_catalog_identity(product,voice)
        self.assertEqual(result['status'],'MISMATCH')
        self.assertIn('calendar',result['catalog_terms'])
        self.assertIn('frame',result['voice_terms'])

    def test_matching_calendar_voice_is_match(self):
        product={'Title':'15.6 Digital Calendar Wall Touch Screen','ProductType':'CALENDAR'}
        voice={'CustomerSay':'Customers love the digital calendar for family schedules and chore charts.','Details':[]}
        result=M.detect_catalog_identity(product,voice)
        self.assertEqual(result['status'],'MATCH')

    def test_sparse_voice_is_unknown(self):
        result=M.detect_catalog_identity({'Title':'Digital Calendar'}, {'CustomerSay':'Great product.'})
        self.assertEqual(result['status'],'UNKNOWN')
