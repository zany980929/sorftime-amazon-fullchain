from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "listing_policy.py"
SPEC = importlib.util.spec_from_file_location("listing_policy", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


AS_OF = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def snapshot(captured_at=None):
    text = "Official Amazon product detail page rules and category requirements."
    captured_at = captured_at or (AS_OF - timedelta(hours=2)).isoformat()
    return {
        "marketplace": "US",
        "category": "Home & Kitchen",
        "captured_at": captured_at,
        "sources": [
            {
                "url": "https://sellercentral.amazon.com/help/hub/reference/example",
                "title": "Product detail page rules",
                "retrieved_at": captured_at,
                "text": text,
                "sha256": hashlib.sha256(text.encode()).hexdigest(),
            }
        ],
        "rules": {
            "title": {"max_chars": 80, "forbidden_patterns": ["best seller"]},
            "bullets": {"min_count": 3, "max_count": 5, "max_chars_each": 500},
            "description": {"max_chars": 2000},
            "images": {"min_count": 3, "main_background": "white"},
            "claims": {"forbidden_patterns": ["FDA approved", "cures disease"]},
        },
    }


def listing():
    return {
        "title": "Heat Guard Sink Splash Barrier for Kitchen Counter",
        "bullets": [
            "Keeps water on the sink side of the counter.",
            "Flexible silicone fits standard kitchen sinks.",
            "Easy to remove and clean after cooking.",
        ],
        "description": "A practical splash barrier for everyday kitchen prep.",
        "image_count": 5,
        "main_image_background": "white",
        "claims": ["reduces splashes"],
    }


class SnapshotValidationTests(unittest.TestCase):
    def test_valid_snapshot_passes(self):
        self.assertEqual(MODULE.validate_snapshot(snapshot(), 168, AS_OF), [])

    def test_stale_snapshot_is_rejected(self):
        old = (AS_OF - timedelta(hours=169)).isoformat()
        errors = MODULE.validate_snapshot(snapshot(old), 168, AS_OF)
        self.assertTrue(any("stale" in error for error in errors))

    def test_missing_official_url_is_rejected(self):
        data = snapshot()
        data["sources"][0]["url"] = ""
        errors = MODULE.validate_snapshot(data, 168, AS_OF)
        self.assertTrue(any("url" in error for error in errors))

    def test_future_timestamp_is_rejected(self):
        future = (AS_OF + timedelta(hours=2)).isoformat()
        errors = MODULE.validate_snapshot(snapshot(future), 168, AS_OF)
        self.assertTrue(any("future" in error for error in errors))


class ListingAuditTests(unittest.TestCase):
    def test_valid_listing_is_final_candidate(self):
        audit = MODULE.audit_listing(snapshot(), listing(), as_of=AS_OF)
        self.assertEqual(audit["status"], "FINAL_POLICY_VERIFIED")
        self.assertEqual(audit["violations"], [])
        self.assertTrue(audit["source_urls"])

    def test_official_rule_controls_length_not_hardcoded_legacy_limit(self):
        item = listing()
        item["title"] = "A" * 79
        audit = MODULE.audit_listing(snapshot(), item, as_of=AS_OF)
        self.assertNotIn("title_too_long", [v["code"] for v in audit["violations"]])

    def test_too_long_title_blocks_final(self):
        item = listing()
        item["title"] = "A" * 81
        audit = MODULE.audit_listing(snapshot(), item, as_of=AS_OF)
        self.assertEqual(audit["status"], "DRAFT_POLICY_VIOLATION")
        self.assertTrue(any(v["code"] == "title_too_long" for v in audit["violations"]))

    def test_forbidden_claim_blocks_final(self):
        item = listing()
        item["claims"].append("FDA approved")
        audit = MODULE.audit_listing(snapshot(), item, as_of=AS_OF)
        self.assertEqual(audit["status"], "DRAFT_POLICY_VIOLATION")

    def test_stale_snapshot_blocks_final(self):
        stale = snapshot((AS_OF - timedelta(hours=169)).isoformat())
        audit = MODULE.audit_listing(stale, listing(), as_of=AS_OF)
        self.assertEqual(audit["status"], "DRAFT_POLICY_STALE")

    def test_missing_snapshot_returns_unverified(self):
        audit = MODULE.audit_listing({}, listing(), as_of=AS_OF)
        self.assertEqual(audit["status"], "DRAFT_POLICY_UNVERIFIED")


class PolicyReportTests(unittest.TestCase):
    def test_report_includes_status_and_official_source(self):
        audit = MODULE.audit_listing(snapshot(), listing(), as_of=AS_OF)
        html = MODULE.render_policy_report(audit)
        self.assertIn("FINAL_POLICY_VERIFIED", html)
        self.assertIn("sellercentral.amazon.com", html)

    def test_cli_validate_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / "policy.json"
            lp = Path(tmp) / "listing.json"
            out = Path(tmp) / "audit.json"
            sp.write_text(json.dumps(snapshot()), encoding="utf-8")
            lp.write_text(json.dumps(listing()), encoding="utf-8")
            self.assertEqual(MODULE.main(["validate-snapshot", "--input", str(sp), "--max-age-hours", "168"]), 0)
            self.assertEqual(MODULE.main(["audit", "--snapshot", str(sp), "--listing", str(lp), "--output", str(out)]), 0)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["status"], "FINAL_POLICY_VERIFIED")


if __name__ == "__main__":
    unittest.main()
