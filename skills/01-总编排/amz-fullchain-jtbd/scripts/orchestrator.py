#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Execute a declared G0-G9 stage plan with hard-stop gates.

A stage plan is JSON containing ``stages`` entries in G0..G9 order.  Each entry
may provide a command, a required flag, and an evidence path.  Commands are
executed without a shell; a non-zero exit or a non-GO gate blocks the run.
Every stage is written to ``status.json``; gaps are written to ``missing.json``.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import status_store  # noqa: E402
from capability_probe import probe_capabilities  # noqa: E402

STAGE_ORDER = status_store.STAGES
DEFAULT_STAGES = [
    {"stage": stage, "required": stage not in {"G0.5", "G1", "G8", "G9"}}
    for stage in STAGE_ORDER
]


def load_plan(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("stage plan must be an object")
    if "stages" not in data or not isinstance(data["stages"], list):
        raise ValueError("stage plan must contain a stages array")
    return data


def _cmd(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, list):
        return [str(x) for x in value]
    if isinstance(value, str):
        return shlex.split(value)
    raise ValueError("command must be a string or array")


def _evidence(args: argparse.Namespace, stage: dict, run_dir: Path) -> Path | None:
    raw = stage.get("evidence")
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else run_dir / p
    if args.evidence_dir:
        p = args.evidence_dir / f"{stage['stage']}.json"
        return p
    return None


def _gate_failure(stage: dict, output: str, returncode: int) -> list[str]:
    reasons = []
    if returncode != 0:
        reasons.append(f"command_exit_{returncode}")
    gate = stage.get("gate") or {}
    if isinstance(gate, dict):
        if gate.get("exit_code") is not None and returncode != int(gate["exit_code"]):
            reasons.append(f"gate_expected_exit_{gate['exit_code']}_got_{returncode}")
        marker = gate.get("stdout_contains")
        if marker and marker not in output:
            reasons.append(f"gate_missing_stdout_marker:{marker}")
    return reasons


def execute_plan(
    plan: dict[str, Any],
    run_dir: Path,
    *,
    dry_run: bool = False,
    cwd: Path | None = None,
    evidence_dir: Path | None = None,
) -> dict[str, Any]:
    run_dir = run_dir.expanduser().resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    status = status_store.init_status(
        run_dir,
        market_node=plan.get("market_node"),
        product_entity=plan.get("product_entity"),
        run_id=plan.get("run_id"),
    )
    missing: list[dict[str, Any]] = []
    capability = probe_capabilities(run_dir)
    (run_dir / "capability_status.json").write_text(json.dumps(capability, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    by_stage = {str(item.get("stage")): item for item in plan.get("stages", []) if isinstance(item, dict)}
    aborted = False
    aborted_at = None

    for stage in DEFAULT_STAGES:
        name = stage["stage"]
        spec = by_stage.get(name, {})
        required = bool(spec.get("required", stage["required"]))
        command = _cmd(spec.get("command"))
        evidence = _evidence(argparse.Namespace(evidence_dir=evidence_dir), spec, run_dir)
        if not command:
            state = "BLOCKED" if required else "SKIPPED"
            reason = "未提供 stage command；不能把未执行写成通过"
            if evidence and evidence.exists():
                state, reason = "PASS", "提供了显式 evidence 文件"
            status_store.record_stage(run_dir, name, state, evidence_path=evidence, evidence_type="observed" if state == "PASS" else "none", reason=reason)
            if state == "BLOCKED":
                missing.append({"stage": name, "code": "STAGE_COMMAND_MISSING", "severity": "blocking", "required": required, "what_would_fix": "在 stage plan 中提供 command 或显式 evidence"})
                aborted = True; aborted_at = name; break
            if state == "SKIPPED":
                missing.append({"stage": name, "code": "OPTIONAL_STAGE_NOT_RUN", "severity": "degraded", "required": False, "what_would_fix": "补充该阶段输入后再运行"})
            continue

        if dry_run:
            state = "BLOCKED" if required else "SKIPPED"
            reason = "dry-run 不执行 command；仅登记计划"
            status_store.record_stage(run_dir, name, state, evidence_path=evidence, reason=reason)
            if required:
                missing.append({"stage": name, "code": "DRY_RUN_REQUIRED_STAGE", "severity": "blocking", "required": True, "what_would_fix": "移除 --dry-run 执行真实阶段"})
                aborted = True; aborted_at = name; break
            continue

        logs = run_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(command, cwd=str(cwd or Path.cwd()), capture_output=True, text=True, env=os.environ.copy())
        (logs / f"{name}.stdout.log").write_text(proc.stdout or "", encoding="utf-8")
        (logs / f"{name}.stderr.log").write_text(proc.stderr or "", encoding="utf-8")
        reasons = _gate_failure(spec, (proc.stdout or "") + "\n" + (proc.stderr or ""), proc.returncode)
        state = "PASS" if not reasons else "BLOCKED"
        evidence_path = evidence if evidence and evidence.exists() else logs / f"{name}.stdout.log"
        status_store.record_stage(
            run_dir, name, state, evidence_path=evidence_path,
            evidence_type="observed", reason="command passed" if state == "PASS" else "; ".join(reasons),
            gate_reasons=reasons,
        )
        if state == "BLOCKED":
            missing.append({"stage": name, "code": "STAGE_GATE_FAILED", "severity": "blocking", "required": required, "reason": "; ".join(reasons), "what_would_fix": "修复命令/证据后重跑"})
            aborted = True; aborted_at = name; break

    final = status_store.load_status(run_dir) or status
    summary = final.get("summary", {})
    missing_payload = {
        "schema_version": "amz-missing-v1",
        "run_id": final.get("run_id"),
        "aborted": aborted,
        "aborted_at": aborted_at,
        "counts": {
            "blocking": sum(1 for x in missing if x.get("severity") == "blocking"),
            "degraded": sum(1 for x in missing if x.get("severity") == "degraded"),
        },
        "items": missing,
    }
    (run_dir / "missing.json").write_text(json.dumps(missing_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": final, "missing": missing_payload, "capability": capability, "exit_code": 2 if aborted else 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run G0-G9 stage plan with hard gates")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--cwd", type=Path)
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    result = execute_plan(load_plan(args.plan), args.run_dir, dry_run=args.dry_run, cwd=args.cwd, evidence_dir=args.evidence_dir)
    print(json.dumps({
        "run_dir": str(args.run_dir),
        "overall": result["status"]["summary"]["amazon_validation_status"],
        "can_claim_go": result["status"]["summary"]["can_claim_go"],
        "aborted": result["missing"]["aborted"],
        "aborted_at": result["missing"]["aborted_at"],
        "missing_blocking": result["missing"]["counts"]["blocking"],
        "missing_degraded": result["missing"]["counts"]["degraded"],
        "status": str(args.run_dir / "status.json"),
        "missing": str(args.run_dir / "missing.json"),
    }, ensure_ascii=False))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
