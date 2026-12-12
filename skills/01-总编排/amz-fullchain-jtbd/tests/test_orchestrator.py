from __future__ import annotations

import json
import tempfile
from pathlib import Path

import importlib.util
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
import sys
sys.path.insert(0, str(SCRIPTS))
import orchestrator
import quality_gate
import status_store


class OrchestratorTests(unittest.TestCase):
    def _plan(self, fail_stage=None):
        stages = []
        for stage in status_store.STAGES:
            command = ["python3", "-c", "print('ok')"]
            if stage == fail_stage:
                command = ["python3", "-c", "raise SystemExit(7)"]
            stages.append({"stage": stage, "required": stage != "G0.5", "command": command, "gate": {"stdout_contains": "ok"}})
        return {"run_id": "test-run", "market_node": "166099011", "product_entity": "magnetic tiles", "stages": stages}

    def test_all_stages_command_passes_and_writes_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / 'run'
            result = orchestrator.execute_plan(self._plan(), run, cwd=Path('/'))
            self.assertEqual(result['exit_code'], 0)
            self.assertFalse(result['missing']['aborted'])
            status = json.loads((run / 'status.json').read_text())
            self.assertEqual(status['summary']['counts']['PASS'], 11)
            self.assertTrue(status['summary']['can_claim_go'])
            self.assertTrue((run / 'missing.json').exists())
            self.assertTrue((run / 'capability_status.json').exists())

    def test_failed_stage_is_blocked_and_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / 'run'
            result = orchestrator.execute_plan(self._plan('G4'), run, cwd=Path('/'))
            self.assertEqual(result['exit_code'], 2)
            self.assertTrue(result['missing']['aborted'])
            self.assertEqual(result['missing']['aborted_at'], 'G4')
            status = json.loads((run / 'status.json').read_text())
            self.assertEqual(status['stages']['G4']['state'], 'BLOCKED')
            self.assertEqual(status['stages']['G5']['state'], 'NOT_RUN')

    def test_missing_optional_command_is_skipped_not_pass(self):
        plan = self._plan()
        for stage in plan['stages']:
            if stage['stage'] == 'G0.5':
                stage.pop('command')
        with tempfile.TemporaryDirectory() as tmp:
            result = orchestrator.execute_plan(plan, Path(tmp) / 'run', cwd=Path('/'))
            status = json.loads((Path(tmp) / 'run' / 'status.json').read_text())
            self.assertEqual(status['stages']['G0.5']['state'], 'SKIPPED')
            self.assertIn('OPTIONAL_STAGE_NOT_RUN', [x['code'] for x in result['missing']['items']])

    def test_quality_gate_rejects_empty_profit_semantics_but_accepts_complete(self):
        complete_status = status_store.empty_status(market_node='1')
        for stage in status_store.STAGES:
            complete_status['stages'][stage].update({'state': 'PASS', 'evidence_path': 'evidence.json', 'evidence_type': 'observed', 'reason': 'ok'})
        status_store.recompute_summary(complete_status)
        bad = quality_gate.evaluate_quality(status=complete_status, profit={'profit': 3.0})
        self.assertEqual(bad['overall'], 'BLOCKED')
        self.assertIn('profit_semantics', bad['failed_gates'])
        good_profit = {'profit_semantics': {'amazon_fee_contribution': 3}, 'sorftime_profit_label': 'AMAZON_FEE_CONTRIBUTION_NOT_NET_PROFIT'}
        listing = {
            'dimensions': [{'dimension': str(i)} for i in range(8)],
            'gates': [{'gate': str(i), 'status': 'PASS'} for i in range(5)],
            'failed_gates': [],
        }
        good = quality_gate.evaluate_quality(status=complete_status, profit=good_profit, listing=listing, schema={'source': 'server', 'tools': [{}]}, evidence={'items': [{}]})
        self.assertEqual(good['overall'], 'READY')

    def test_capability_probe_has_matrix_and_degrade_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = orchestrator.probe_capabilities(Path(tmp))
            self.assertEqual(result['schema_version'], 'amz-capability-status-v1')
            self.assertIn('image_gen', result['capabilities'])
            self.assertIn('degrade_modes', result)


if __name__ == '__main__':
    unittest.main()
