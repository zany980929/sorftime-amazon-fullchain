from __future__ import annotations
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('quick_validate', ROOT / 'quick_validate.py')
QV = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(QV)


class QuickValidateTests(unittest.TestCase):
    def test_bundled_skills_pass(self):
        skills = list((ROOT / 'skills').rglob('SKILL.md'))
        self.assertEqual(len(skills), 19)
        self.assertTrue(all(not QV.validate_skill(path.parent) for path in skills))

    def test_missing_description_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / 'bad-skill'
            skill.mkdir()
            (skill / 'SKILL.md').write_text('---\nname: bad-skill\n---\n# Bad\n', encoding='utf-8')
            errors = QV.validate_skill(skill)
            self.assertTrue(any('description' in e for e in errors))


if __name__ == '__main__':
    unittest.main()
