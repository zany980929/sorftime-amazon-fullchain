from __future__ import annotations

import contextlib
import importlib.util
import io
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('picker_r62', ROOT / 'scripts' / 'picker.py')
PICKER = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(PICKER)

PRODUCT = {
    'asin': 'B00AU56C5W',
    'title': 'PicassoTiles Magnetic Tiles Building Set',
    'brand': 'PicassoTiles',
    'price': 29.99,
    'review_count': 200,
    'monthly_sales_volume': 10000,
    'star_rating': 4.7,
    'category': 'Toys & Games',
    'variation_count': 1,
}


class PickerDataGuardTests(unittest.TestCase):
    def setUp(self):
        self.cache_get = mock.patch.object(PICKER, 'get', return_value=None)
        self.cache_set = mock.patch.object(PICKER, 'set', return_value=None)
        self.cache_get.start(); self.cache_set.start()
        self.addCleanup(self.cache_get.stop)
        self.addCleanup(self.cache_set.stop)

    def test_potential_data_unavailable_is_warning_not_abort(self):
        calls = []

        def fake_call(tool, params):
            calls.append((tool, params))
            if tool == 'potential_product':
                raise RuntimeError('DATA_UNAVAILABLE: potential_product response has no potential_index/potential_score fields')
            return {'data': [PRODUCT]}

        out = io.StringIO()
        with mock.patch.object(PICKER, 'call_tool_json', side_effect=fake_call), contextlib.redirect_stdout(out):
            ok = PICKER.run_blueocean('amazon', 'US', 'magnetic tiles', profile=PICKER.get_profile('grower'))
        text = out.getvalue()
        self.assertTrue(ok)
        self.assertIn('DATA_UNAVAILABLE', text)
        self.assertIn('potential_product', text)
        self.assertIn('PicassoTiles', text)
        self.assertIn(('product_search', {'amz_site': 'US', 'keyword': 'magnetic tiles'}), calls)

    def test_product_search_data_unavailable_returns_failure_and_no_conclusion(self):
        def fake_call(tool, params):
            if tool == 'potential_product':
                return {'data': []}
            raise RuntimeError('DATA_UNAVAILABLE: product_search relevance guard failed for keyword="magnetic tiles"')

        out = io.StringIO()
        with mock.patch.object(PICKER, 'call_tool_json', side_effect=fake_call), contextlib.redirect_stdout(out):
            ok = PICKER.run_blueocean('amazon', 'US', 'magnetic tiles', profile=PICKER.get_profile('grower'))
        text = out.getvalue()
        self.assertFalse(ok)
        self.assertIn('DATA_UNAVAILABLE', text)
        self.assertNotIn('Brand Monopoly Risk', text)
        self.assertNotIn('Opportunity Window', text)

    def test_newbie_uses_real_product_search_schema_names(self):
        seen = {}
        def fake_call(tool, params):
            seen[tool] = params
            return {'data': [PRODUCT]}
        out = io.StringIO()
        with mock.patch.object(PICKER, 'call_tool_json', side_effect=fake_call), contextlib.redirect_stdout(out):
            ok = PICKER.run_newbie('amazon', 'US', 'magnetic tiles', profile=PICKER.get_profile('newbie'))
        self.assertTrue(ok)
        params = seen['product_search']
        self.assertEqual(params['keyword'], 'magnetic tiles')
        self.assertEqual(params['comment_count_range_min'], 0)
        self.assertEqual(params['price_range_min'], 15)
        self.assertNotIn('search_name', params)
        self.assertNotIn('ratings_count_min', params)


if __name__ == '__main__':
    unittest.main()
