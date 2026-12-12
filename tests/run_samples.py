#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline CI gate for shipped JSON examples and their scripts."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
CASES: list[tuple[str, bool, str]] = []


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=180)


def record(name: str, ok: bool, detail: str = "") -> None:
    CASES.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail and not ok else ""))


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        voc = ROOT / 'skills/09-VOC与竞品/amz-voc-analysis'
        out = tmp / 'questions.json'
        p = run([PY, str(voc/'scripts/question_mining.py'), '--input', str(voc/'references/question-mining.example.json'), '--output', str(out)], voc)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('voc question_mining example', p.returncode == 0 and payload.get('summary', {}).get('total') == 4, (p.stderr or p.stdout)[-300:])

        out = tmp / 'social-plan.json'
        p = run([PY, str(voc/'scripts/social_insights.py'), 'research', '--plan', str(voc/'references/social-research-plan.example.json'), '--output', str(out), '--ledger', str(tmp/'social-ledger.jsonl'), '--dry-run', '--max-points', '10000'], voc)
        record('voc social plan example', p.returncode == 0 and 'estimated_total_points' in p.stdout, (p.stderr or p.stdout)[-300:])

        profit = ROOT / 'skills/04-供应链与利润/amz-profit-calc'
        out = tmp / 'fee-audit.json'
        p = run([PY, str(profit/'scripts/fee_audit.py'), '--input', str(profit/'references/fee-audit.example.json'), '--schedule', str(profit/'references/official-fee-schedule-us-20261129.json'), '--output', str(out)], profit)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('profit fee audit example', p.returncode == 0 and payload.get('fee_schedule', {}).get('status') == 'UNKNOWN_CATEGORY', (p.stderr or p.stdout)[-300:])

        monitor = ROOT / 'skills/09-VOC与竞品/amz-competitor-monitor'
        out = tmp / 'seller-health.json'
        p = run([PY, str(monitor/'scripts/seller_health_triage.py'), '--input', str(monitor/'references/seller-health.example.json'), '--output', str(out)], monitor)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('competitor seller health example', p.returncode == 0 and payload.get('status') == 'HEALTHY', (p.stderr or p.stdout)[-300:])

        listing = ROOT / 'skills/06-Listing/amz-listing-creator'
        out = tmp / 'listing-score.json'
        p = run([PY, str(listing/'scripts/listing_score.py'), '--input', str(listing/'references/listing-score.example.json'), '--output', str(out)], listing)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('listing score example', p.returncode == 0 and len(payload.get('dimensions', [])) == 8 and len(payload.get('gates', [])) == 5, (p.stderr or p.stdout)[-300:])

        image = ROOT / 'skills/07-图片与A+/product-shots-main-image'
        image_sample = image / 'references/image-plan-single-variant.example.json'
        out = tmp / 'image-plan.json'
        p = run([PY, str(image/'scripts/image_plan_gate.py'), '--input', str(image_sample), '--output', str(out)], image)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('image single-variant example', p.returncode == 0 and payload.get('status') == 'READY', (p.stderr or p.stdout)[-300:])

        selection = ROOT / 'skills/03-选品/amz-selection'
        for example in sorted((selection/'references/examples').glob('*.json')):
            p = run([PY, str(selection/'scripts/action_graph.py'), 'validate', '--input', str(example)], selection)
            record(f'action graph {example.name}', p.returncode == 0 and '"status": "PASS"' in p.stdout, (p.stderr or p.stdout)[-300:])

        out = tmp / 'category-coverage.json'
        p = run([PY, str(selection/'scripts/category_pack.py'), 'validate-all', '--output', str(out)], selection)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('all-category registry coverage', p.returncode == 0 and payload.get('status') == 'READY' and payload.get('categories', 0) >= 25, (p.stderr or p.stdout)[-300:])

        ads = ROOT / 'skills/08-广告/amz-ad-planning'
        out = tmp / 'ad-decision.json'
        p = run([PY, str(ads/'scripts/ad_decision_engine.py'), '--input', str(ads/'references/ad-decision.example.json'), '--output', str(out), '--json'], ads)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('90-rule ad decision example', p.returncode == 0 and payload.get('execution_mode') == 'RECOMMEND_ONLY' and payload.get('status') in {'READY','DEGRADED'}, (p.stderr or p.stdout)[-300:])
        out = tmp / 'ad-calibration.json'
        p = run([PY, str(ads/'scripts/ad_calibration.py'), '--str', str(ads/'references/search-term-report.example.csv'), '--labels', str(ads/'references/ad-calibration-labels.example.csv'), '--target-acos', '0.25', '--baseline-cvr', '0.05', '--output', str(out)], ads)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('STR calibration example', p.returncode == 0 and payload.get('status') == 'CALIBRATED' and payload.get('labels', {}).get('accuracy') == 1.0, (p.stderr or p.stdout)[-300:])

        out = tmp / 'category-batch-plan.json'
        p = run([PY, str(selection/'scripts/category_batch.py'), 'plan', '--batch-id', 'sample', '--as-of', '2026-12-05', '--subcategories', '3', '--asins', '3', '--output', str(out)], selection)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('full-category batch plan', p.returncode == 0 and payload.get('summary', {}).get('tasks') == 279, (p.stderr or p.stdout)[-300:])

        out = tmp / 'action-score.json'
        sample_graph = selection/'references/examples/open-can-long-nails.json'
        p = run([PY, str(selection/'scripts/action_graph.py'), 'score', '--input', str(sample_graph), '--output', str(out)], selection)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('action evidence ratio example', p.returncode == 0 and payload.get('sample_eligible') is True and payload.get('observed_ratio') == 1.0, (p.stderr or p.stdout)[-300:])

        supply = ROOT / 'skills/04-供应链与利润/amz-supply-chain'
        out = tmp / 'quote-batch.json'
        p = run([PY, str(supply/'scripts/quote_batch.py'), '--target', str(supply/'references/supplier-quote-target.example.json'), '--candidates', str(supply/'references/supplier-quote-candidates.example.json'), '--output', str(out)], supply)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('supplier quote batch gate', p.returncode == 0 and payload.get('summary', {}).get('qualified') == 1 and payload.get('ranked_qualified') == ['QUOTE-OK-EXAMPLE'], (p.stderr or p.stdout)[-300:])
        routing = ROOT / 'skills/01-总编排/amz-fullchain-jtbd'
        request = tmp / 'route-request.json'
        request.write_text(json.dumps({'task_type':'product_lookup','asin':'B0DCFW2LQT'}), encoding='utf-8')
        out = tmp / 'route.json'
        p = run([PY, str(routing/'scripts/routing_policy.py'), '--input', str(request), '--output', str(out)], routing)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('dynamic single-skill route', p.returncode == 0 and payload.get('mode') == 'SINGLE' and len(payload.get('selected_skills', [])) == 1, (p.stderr or p.stdout)[-300:])

        replay_case = ROOT / 'docs/R6.5-REPLAY/pet-feeder-b0dcfw2lqt'
        out = tmp / 'replay-result.json'
        p = run([PY, str(routing/'scripts/evidence_replay.py'), '--manifest', str(replay_case/'manifest.json'), '--base-dir', str(replay_case), '--output', str(out)], routing)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('real evidence replay pet feeder', p.returncode == 0 and payload.get('status') == 'CAUTION' and payload.get('can_claim_go') is False, (p.stderr or p.stdout)[-300:])

        mcp_fixture = tmp / 'mcp.json'; cli_fixture = tmp / 'cli.json'; out = tmp / 'consistency.json'
        mcp_fixture.write_text(json.dumps({'Code':0,'RequestLeft':10,'Data':{'asin':'B0TEST','price':20,'Photos':['https://a/1.png?sig=1'],'DataUpdatedAt':'2026-12-05 02:09:31'}}), encoding='utf-8')
        cli_fixture.write_text(json.dumps({'Code':0,'RequestLeft':9,'Data':{'asin':'B0TEST','price':20,'Photos':['https://b/x.png'],'DataUpdatedAt':'2026-12-05 02:09:30'}}), encoding='utf-8')
        governor = ROOT / 'skills/00-Sorftime数据层/sorftime-seller-agent'
        p = run([PY, str(governor/'scripts/utils/call_governor.py'), 'compare', '--mcp', str(mcp_fixture), '--cli', str(cli_fixture), '--output', str(out)], governor)
        payload = json.loads(out.read_text()) if out.exists() else {}
        record('MCP CLI consistency comparison', p.returncode == 0 and payload.get('status') == 'MATCH', (p.stderr or p.stdout)[-300:])

    failed = [x for x in CASES if not x[1]]

    print(f"\nSAMPLES: {len(CASES)-len(failed)}/{len(CASES)} passed")
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
