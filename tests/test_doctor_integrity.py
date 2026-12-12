from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "doctor.py"
SPEC = importlib.util.spec_from_file_location("doctor_integrity", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class DoctorIntegrityTests(unittest.TestCase):
    def test_expected_skills_include_offplatform_demand_radar(self):
        self.assertIn("amz-offplatform-demand-radar", MODULE.EXPECTED_SKILLS)
        self.assertEqual(19, len(MODULE.EXPECTED_SKILLS))

    def test_integrity_check_passes_when_verify_script_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            share = dest / "Amazon全链路-卖家版"
            share.mkdir()
            (share / "verify_installed.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
            checks = []
            MODULE.check_integrity(dest, checks)
            self.assertTrue(checks[-1]["ok"])

    def test_integrity_check_fails_when_manifest_drift_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            share = dest / "Amazon全链路-卖家版"
            share.mkdir()
            (share / "verify_installed.py").write_text(
                "print('destination=x issues=1')\nprint('manifest_hash_mismatch')\nraise SystemExit(1)\n",
                encoding="utf-8",
            )
            checks = []
            MODULE.check_integrity(dest, checks)
            self.assertFalse(checks[-1]["ok"])


if __name__ == "__main__":
    unittest.main()
