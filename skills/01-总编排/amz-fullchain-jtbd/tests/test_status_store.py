from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import status_store  # noqa: E402

import importlib.util  # noqa: E402

STAGE_RUNNER_PATH = SCRIPTS / "stage_runner.py"
SPEC = importlib.util.spec_from_file_location("stage_runner", STAGE_RUNNER_PATH)
stage_runner = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(stage_runner)


def _run_cli(argv: list[str]) -> tuple[int, str]:
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        code = status_store.main(argv)
    return code, stdout.getvalue()


def _write_handover(run: Path, stage: str, payload: dict) -> None:
    handover = run / "handover"
    handover.mkdir(parents=True, exist_ok=True)
    (handover / f"{stage}.json").write_text(json.dumps({"stage": stage, **payload}, ensure_ascii=False), encoding="utf-8")


COMPLETE = {
    "G0": {"status": "GO", "task_statement": "家庭公共区域需要常显日历"},
    "G0.5": {"status": "GO", "source_health": "READY", "demand_grade": "B"},
    "G1": {"status": "GO", "quality_status": "MULTI_SOURCE_SIGNAL", "signals": ["abandon"]},
    "G2": {"status": "GO", "market_summary": "类目有需求"},
    "G3": {"status": "GO", "candidates": ["B0HNF4LWW3"]},
    "G4": {"status": "GO", "patent_risk": "LOW"},
    "G5": {"status": "GO", "supply_status": "VERIFIED", "profit_status": "VERIFIED"},
    "G6": {"status": "GO", "keyword_summary": "主攻词已建"},
    "G7": {"status": "GO", "listing_policy_status": "FINAL_POLICY_VERIFIED"},
    "G8": {"status": "GO", "ads_status": "PLAN_ONLY"},
    "G9": {"status": "GO", "monitor_status": "READY"},
}


class StatusStoreTests(unittest.TestCase):
    def test_init_creates_all_stages_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = status_store.init_status(Path(tmp), market_node="702630011", product_entity="nativity scene figurine")
            self.assertEqual(status["market_node"], "702630011")
            self.assertEqual(set(status["stages"]), set(status_store.STAGES))
            self.assertEqual(len(status["stages"]), 11)
            for stage in status_store.STAGES:
                self.assertEqual(status["stages"][stage]["state"], "NOT_RUN")
                self.assertIn("reason", status["stages"][stage])
                self.assertIn("timestamp", status["stages"][stage])
            self.assertEqual(status["summary"]["amazon_validation_status"], "not_run")
            self.assertFalse(status["summary"]["can_claim_go"])
            self.assertEqual(status["summary"]["unverified_count"], 11)
            self.assertTrue((Path(tmp) / "status.json").exists())

    def test_amazon_validation_status_is_no_longer_constant_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            status_store.init_status(run, market_node="702630011")
            status_store.record_stage(run, "G2", "PASS", evidence_path="data/category.json", evidence_type="observed_cached", reason="ok")
            status_store.record_stage(run, "G3", "PASS", evidence_path="data/category.json", evidence_type="observed_cached", reason="ok")
            status = status_store.load_status(run)
            assert status is not None
            self.assertEqual(status["summary"]["amazon_validation_status"], "validated")
            self.assertNotIn("G2", [x["stage"] for x in status["summary"]["unverified_stages"]])
            self.assertNotIn("G3", [x["stage"] for x in status["summary"]["unverified_stages"]])
            status_store.record_stage(run, "G4", "BLOCKED", reason="缺专利")
            status = status_store.load_status(run)
            assert status is not None
            self.assertIn("G4", status["summary"]["blocked_stages"])
            self.assertIn("G4", [x["stage"] for x in status["summary"]["unverified_stages"]])

    def test_each_state_roundtrip_and_summary_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            status_store.init_status(run)
            status_store.record_stage(run, "G0", "PASS", evidence_path="inputs/G0.json", evidence_type="user_input", reason="任务陈述")
            status_store.record_stage(run, "G0.5", "SKIPPED", reason="无站外证据")
            status_store.record_stage(run, "G1", "DEGRADED", reason="单源信号")
            status_store.record_stage(run, "G2", "BLOCKED", reason="缺类目数据")
            status_store.record_stage(run, "G3", "NOT_RUN", reason="上游阻断")
            status = status_store.load_status(run)
            assert status is not None
            self.assertEqual(status["stages"]["G0"]["evidence_path"], "inputs/G0.json")
            self.assertEqual(status["stages"]["G0.5"]["state"], "SKIPPED")
            counts = status["summary"]["counts"]
            self.assertEqual(counts["PASS"], 1)
            self.assertEqual(counts["SKIPPED"], 1)
            self.assertEqual(counts["DEGRADED"], 1)
            self.assertEqual(counts["BLOCKED"], 1)
            self.assertEqual(counts["NOT_RUN"], 7)
            self.assertEqual(status["summary"]["amazon_validation_status"], "blocked")

    def test_invalid_state_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                status_store.record_stage(Path(tmp), "G0", "DONE")
            with self.assertRaises(ValueError):
                status_store.record_stage(Path(tmp), "G99", "PASS")
            with self.assertRaises(ValueError):
                status_store.record_stage(Path(tmp), "G0", "PASS", evidence_type="guessed")

    def test_cli_init_record_show_amazon_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            code, _ = _run_cli(["init", "--run-dir", str(run), "--market-node", "702630011"])
            self.assertEqual(code, 0)
            code, _ = _run_cli(
                [
                    "record",
                    "--run-dir",
                    str(run),
                    "--stage",
                    "G2",
                    "--state",
                    "PASS",
                    "--evidence-path",
                    "data/category-702630011.json",
                    "--evidence-type",
                    "observed_cached",
                    "--reason",
                    "缓存响应",
                ]
            )
            self.assertEqual(code, 0)
            code, output = _run_cli(["show", "--run-dir", str(run), "--json"])
            self.assertEqual(code, 0)
            payload = json.loads(output)
            self.assertEqual(payload["stages"]["G2"]["state"], "PASS")
            self.assertEqual(payload["summary"]["amazon_validation_status"], "partial")
            code, output = _run_cli(["amazon-status", "--run-dir", str(run)])
            self.assertEqual(code, 0)
            self.assertEqual(output.strip(), "partial")
            code, _ = _run_cli(["show", "--run-dir", str(run / "missing")])
            self.assertEqual(code, 2)

    def test_backfill_from_stage_runner_evaluation(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            status_store.init_status(run)
            stages = {k: dict(v) for k, v in COMPLETE.items()}
            stages["G7"] = {"status": "GO", "listing_policy_status": "DRAFT_POLICY_UNVERIFIED"}
            for stage, payload in stages.items():
                _write_handover(run, stage, payload)
            # no ledger -> G2/G3/G4/G5 decision-grade fails; use no-decision-grade
            evaluation = stage_runner.evaluate_run(run, through="G9", decision_grade=False)
            status_store.backfill_from_evaluation(run, evaluation, decision_grade=False)
            status = status_store.load_status(run)
            assert status is not None
            self.assertEqual(status["stages"]["G0"]["state"], "PASS")
            self.assertEqual(status["stages"]["G7"]["state"], "DEGRADED")
            self.assertEqual(status["stages"]["G7"]["evidence_path"], "handover/G7.json")
            self.assertTrue(status["stages"]["G0"]["attempts"] >= 1)
            self.assertEqual(status["summary"]["amazon_validation_status"], "validated")

    def test_backfill_preserves_deliberate_skipped_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            status_store.init_status(run)
            status_store.record_stage(run, "G0", "PASS", evidence_path="inputs/G0.json", evidence_type="user_input", reason="任务")
            status_store.record_stage(run, "G0.5", "SKIPPED", reason="无站外证据")
            _write_handover(run, "G0", COMPLETE["G0"])
            evaluation = stage_runner.evaluate_run(run, through="G0", decision_grade=False)
            status_store.backfill_from_evaluation(run, evaluation, decision_grade=False)
            status = status_store.load_status(run)
            assert status is not None
            self.assertEqual(status["stages"]["G0.5"]["state"], "SKIPPED")
            self.assertEqual(status["stages"]["G0.5"]["reason"], "无站外证据")


if __name__ == "__main__":
    unittest.main()
