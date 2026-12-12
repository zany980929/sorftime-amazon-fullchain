from __future__ import annotations
import importlib.util, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('review_quality_r62', ROOT/'scripts/review_quality.py')
M = importlib.util.module_from_spec(spec); assert spec.loader; spec.loader.exec_module(M)

class ReviewVariantIdentityTests(unittest.TestCase):
    def test_mcp_variantAsin_is_used_for_stable_identity(self):
        rows = [
            {'variant_attribute':'Color=Pastel Blue','variantAsin':'B0CN62WHV4','title':'Great','content':'Fits my laptop','review_date':'20261120','star_rating':5},
            {'variant_attribute':'Color=Pastel Blue','variantAsin':'B0CN62WHV4','title':'Good','content':'Nice organizer','review_date':'20261121','star_rating':4},
            {'variant_attribute':'Color=Jet Black','variantAsin':'B0CN66Q9RL','title':'Other','content':'Different color','review_date':'20261122','star_rating':3},
        ]
        cleaned, report = M.clean_reviews(rows, 'Pastel Blue', 'ambiguous', 'B0CN62WHV4', True, 'Color:Pastel Blue')
        self.assertEqual(report['target_identity_status'], 'RESOLVED_STABLE_ID')
        self.assertEqual(report['target_variant_rows'], 2)
        self.assertTrue(report['accounting_consistent'])

if __name__ == '__main__': unittest.main()
