# -*- coding: utf-8 -*-
from __future__ import annotations
import importlib.util, sys, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
MC_PATH=ROOT/'scripts/utils/mcp_client.py'
spec=importlib.util.spec_from_file_location('mcp_client_r62', MC_PATH)
module=importlib.util.module_from_spec(spec); assert spec.loader; spec.loader.exec_module(module)

PRODUCT_SCHEMA={'type':'object','properties':{
 'amz_site':{'type':'string'},'keyword':{'type':'string'},
 'price_range_min':{'type':'number'},'price_range_max':{'type':'number'},
 'comment_count_range_min':{'type':'integer'},'comment_count_range_max':{'type':'integer'},
 'star_range_min':{'type':'number'},'star_range_max':{'type':'number'},
 'month_sale_volume_range_min':{'type':'integer'},'month_sale_volume_range_max':{'type':'integer'},
 'sub_category_rank_range_min':{'type':'integer'},'sub_category_rank_range_max':{'type':'integer'},
 'variation_count_range_min':{'type':'integer'},'variation_count_range_max':{'type':'integer'},
 'peak_selling_season':{'type':'string'},'attribute_name':{'type':'string'},
},'required':[]}
POT_SCHEMA={'type':'object','properties':{'amz_site':{'type':'string'},'search_name':{'type':'string'},'price_min':{'type':'number'},'price_max':{'type':'number'}},'required':[]}

class ParamGuardTests(unittest.TestCase):
 def setUp(self): module._SCHEMA_CACHE={'product_search':PRODUCT_SCHEMA,'potential_product':POT_SCHEMA}
 def test_old_search_name_is_corrected_to_keyword(self):
  out=module._validate_and_normalize_params('product_search',{'amz_site':'US','search_name':'magnetic tiles'})
  self.assertIn('keyword',out); self.assertNotIn('search_name',out)
 def test_old_filter_names_are_corrected(self):
  out=module._validate_and_normalize_params('product_search',{'keyword':'magnetic tiles','ratings_count_min':0,'ratings_count_max':500,'price_min':15,'price_max':40})
  self.assertEqual(out['comment_count_range_min'],0); self.assertEqual(out['comment_count_range_max'],500); self.assertEqual(out['price_range_min'],15); self.assertEqual(out['price_range_max'],40)
 def test_unknown_parameter_raises(self):
  with self.assertRaises(RuntimeError): module._validate_and_normalize_params('product_search',{'keyword':'magnetic tiles','nonsense':1})
 def test_potential_product_keeps_valid_price_min(self):
  out=module._validate_and_normalize_params('potential_product',{'amz_site':'US','price_min':10,'price_max':30})
  self.assertEqual(out['price_min'],10); self.assertEqual(out['price_max'],30)
 def test_raw_proxy_validates_inner_tool(self):
  out=module._validate_and_normalize_params('sorftime_raw_call',{'tool_name':'product_search','arguments':{'search_name':'magnetic tiles','price_min':10}})
  self.assertEqual(out['tool_name'],'product_search'); self.assertEqual(out['arguments']['keyword'],'magnetic tiles'); self.assertEqual(out['arguments']['price_range_min'],10)
 def test_raw_proxy_rejects_unknown_inner_tool(self):
  with self.assertRaises(RuntimeError):
   module._validate_and_normalize_params('sorftime_raw_call',{'tool_name':'not_a_tool','arguments':{}})

class ResponseGuardTests(unittest.TestCase):
 def test_irrelevant_product_search_fails(self):
  parsed={'data':[{'title':'Bounty Paper Towels'},{'title':'Scott Paper Towels'},{'title':'Kleenex Tissue'}]}
  with self.assertRaises(RuntimeError): module._validate_response_contract('product_search',{'keyword':'magnetic tiles'},parsed)
 def test_relevant_product_search_passes(self):
  parsed={'data':[{'title':'PicassoTiles Magnetic Tiles'},{'title':'MAGNA-TILES Building Set'}]}
  self.assertEqual(module._validate_response_contract('product_search',{'keyword':'magnetic tiles'},parsed),parsed)
 def test_potential_product_missing_index_fails(self):
  parsed={'data':[{'asin':'A1','title':'x'}]}
  with self.assertRaises(RuntimeError): module._validate_response_contract('potential_product',{'amz_site':'US'},parsed)
 def test_potential_product_with_index_passes(self):
  parsed={'data':[{'asin':'A1','potential_index':88}]}
  self.assertEqual(module._validate_response_contract('potential_product',{'amz_site':'US'},parsed),parsed)

if __name__=='__main__': unittest.main()
