from __future__ import annotations
import importlib.util, unittest
from datetime import datetime, timezone
from pathlib import Path

PATH=Path(__file__).resolve().parents[1]/'scripts'/'listing_compliance.py'
SPEC=importlib.util.spec_from_file_location('listing_compliance',PATH)
M=importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

SNAPSHOT={'marketplace':'US','category':'General non-media product detail pages','captured_at':datetime.now(timezone.utc).isoformat(),
'sources':[{'url':'https://sellercentral.amazon.com/help/hub/reference/external/G200390640','title':'规则','text':'商品详情页面规则和图片要求必须真实、准确、可验证。','sha256':'a'*64}],
'rules':{'title':{'max_chars':75,'forbidden_patterns':['http://','www.','@','free shipping','best seller']},'bullets':{'max_chars_each':125},'images':{'min_count':1,'recommended_count':6,'main_background':'white'},'claims':{'forbidden_patterns':['FDA approved','best seller','Amazon']}}}
PROFILE={'required_attributes':['brand','model_number','dimensions','material'],'high_risk_categories':['battery','electronics','food_contact']}

class ListingComplianceTests(unittest.TestCase):
    def test_prohibited_claims_urls_and_missing_attributes_fail(self):
        listing={'title':'Best seller smart calendar free shipping','bullets':['Contact us at test@example.com','See https://example.com for details'], 'description':'', 'image_count':4, 'main_image_background':'white', 'claims':['FDA approved'], 'attributes':{'brand':'Yemsd'}}
        result=M.audit_listing_compliance(listing,SNAPSHOT,PROFILE)
        codes={v['code'] for v in result['violations']}
        self.assertIn('prohibited_claim',codes)
        self.assertIn('prohibited_content',codes)
        self.assertIn('missing_attribute',codes)
        self.assertEqual(result['status'],'FAIL')

    def test_placeholder_bullet_is_a_content_violation(self):
        listing={'title':'Digital Calendar','bullets':['3'],'description':'','image_count':8,'main_image_background':'white','claims':[],'attributes':{'brand':'Yemsd','model_number':'LW-DC156','dimensions':'15.6 inch','material':'Acrylic'}}
        result=M.audit_listing_compliance(listing,SNAPSHOT,PROFILE)
        self.assertIn('bullet_content_insufficient',{v['code'] for v in result['violations']})
        self.assertEqual(result['status'],'FAIL')

    def test_clean_listing_returns_pass_with_warnings_only(self):
        listing={'title':'15.6 Inch Digital Calendar Wall Display','bullets':['Large touch screen display.'], 'description':'A wall calendar for family planning.', 'image_count':6, 'main_image_background':'white', 'claims':[], 'attributes':{'brand':'Yemsd','model_number':'YC156','dimensions':'15.6 inch','material':'Plastic'}}
        result=M.audit_listing_compliance(listing,SNAPSHOT,PROFILE)
        self.assertEqual(result['status'],'PASS_WITH_WARNINGS')
        self.assertEqual(result['violations'],[])
