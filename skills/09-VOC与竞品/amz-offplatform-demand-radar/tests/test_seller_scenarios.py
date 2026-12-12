from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "demand_radar.py"
SPEC = importlib.util.spec_from_file_location("demand_radar_scenarios", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def rows(count: int, platform: str, lead_id: str, lead_name: str):
    return [
        {
            "lead_id": lead_id,
            "lead_name": lead_name,
            "platform": platform if i < 5 else ("youtube" if platform == "reddit" and i % 2 else "reddit"),
            "source_url": f"https://example.com/{lead_id}/{i}",
            "author_id": f"{lead_id}-author-{i}",
            "root_discussion_id": f"{lead_id}-root-{i % 4}",
            "title": lead_name,
            "body": "I need help because the current option does not work and I use a temporary workaround.",
            "published_at": "2026-11-20",
            "behavior_strength": "strong",
            "demand_type": "active_request",
            "is_commercial": i == count - 1,
        }
        for i in range(count)
    ]


class SellerScenarioTests(unittest.TestCase):
    def test_pet_storage_outdoor_scenarios(self):
        scenarios = [
            ("pet", "宠物外出饮水", rows(9, "reddit", "pet", "宠物外出饮水")),
            ("storage", "小空间收纳", rows(10, "reddit", "storage", "小空间收纳")),
            ("outdoor", "户外露营收纳", rows(12, "reddit", "outdoor", "户外露营收纳")),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for key, name, data in scenarios:
                source = root / f"{key}.json"
                source.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                result = MODULE.run_pipeline([source], root / key, lead_name=name, as_of="2026-12-02")
                lead = result["leads"][0]
                self.assertIn(lead["grade"], {"A", "B", "C"})
                self.assertTrue((root / key / "report.html").exists())
                self.assertIn(name, (root / key / "report.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
