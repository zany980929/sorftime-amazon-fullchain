#!/usr/bin/env python3
"""Run-directory status contract for the G0-G9 full chain (P2-14).

Every stage (G0-G9 plus G0.5) writes one machine-readable entry into
``<run-dir>/status.json``:

    state:       PASS | BLOCKED | DEGRADED | SKIPPED | NOT_RUN
    timestamp:   ISO-8601 UTC of the last update
    evidence_path: path of the handover/input that backs the state (or null)
    evidence_type: observed | observed_cached | derived | user_input | none
    reason:      one-line explanation, never empty for non-PASS states

The summary can therefore answer "which stages were not verified?" without
re-reading the prose report.  ``amazon_validation_status`` is derived from
G2/G3 instead of being hard-coded to ``not_run``.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:  # allow ``python3 scripts/status_store.py``
    sys.path.insert(0, str(SCRIPT_DIR))

STAGES = ["G0", "G0.5", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9"]
STAGE_TITLES = {
    "G0": "任务定义 / 场景动作链",
    "G0.5": "海外需求雷达",
    "G1": "行为信号 / 社媒",
    "G2": "市场验证",
    "G3": "候选全排序",
    "G4": "专利闸门",
    "G5": "供应与利润",
    "G6": "关键词",
    "G7": "Listing + 合规 + 图片",
    "G8": "广告规划",
    "G9": "VOC + 监控",
}
STATES = ("PASS", "BLOCKED", "DEGRADED", "SKIPPED", "NOT_RUN")
EVIDENCE_TYPES = ("observed", "observed_cached", "derived", "user_input", "none")
SCHEMA_VERSION = "amz-run-status-v1"
STATUS_FILENAME = "status.json"


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _status_path(run_dir: Path) -> Path:
    return Path(run_dir) / STATUS_FILENAME


def _relative(run_dir: Path, path: str | Path | None) -> str | None:
    if not path:
        return None
    raw = str(path)
    if "://" in raw or raw.startswith("cli:"):
        return raw
    candidate = Path(raw)
    if not candidate.is_absolute():
        return raw.replace(os.sep, "/")
    try:
        return candidate.resolve().relative_to(Path(run_dir).resolve()).as_posix()
    except ValueError:
        return str(candidate)


def empty_status(
    *,
    market_node: str | None = None,
    product_entity: str | None = None,
    run_id: str | None = None,
    extra: dict | None = None,
) -> dict:
    now = utc_now()
    stages = {
        stage: {
            "stage": stage,
            "title": STAGE_TITLES[stage],
            "state": "NOT_RUN",
            "timestamp": now,
            "evidence_path": None,
            "evidence_type": "none",
            "reason": "尚未执行",
            "gate_reasons": [],
            "attempts": 0,
        }
        for stage in STAGES
    }
    status = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id or f"run-{now.replace(':', '').replace('-', '')}",
        "market_node": str(market_node) if market_node is not None else None,
        "product_entity": product_entity,
        "created_at": now,
        "updated_at": now,
        "stages": stages,
    }
    if extra:
        status.update(extra)
    recompute_summary(status)
    return status


def recompute_summary(status: dict) -> dict:
    counts = {state: 0 for state in STATES}
    unverified: list[dict] = []
    blocked: list[str] = []
    degraded: list[str] = []
    skipped: list[str] = []
    for stage in STAGES:
        entry = status.get("stages", {}).get(stage)
        if not entry:
            continue
        state = str(entry.get("state") or "NOT_RUN").upper()
        if state not in STATES:
            state = "NOT_RUN"
            entry["state"] = state
        counts[state] += 1
        if state != "PASS":
            unverified.append(
                {
                    "stage": stage,
                    "state": state,
                    "reason": entry.get("reason") or "",
                    "evidence_path": entry.get("evidence_path"),
                }
            )
        if state == "BLOCKED":
            blocked.append(stage)
        elif state == "DEGRADED":
            degraded.append(stage)
        elif state == "SKIPPED":
            skipped.append(stage)
    blocks = [s for s in STAGES if status.get("stages", {}).get(s, {}).get("state") == "BLOCKED"]
    amazon = amazon_validation_status(status)
    summary = {
        "counts": counts,
        "unverified_stages": unverified,
        "unverified_count": len(unverified),
        "blocked_stages": blocks,
        "degraded_stages": degraded,
        "skipped_stages": skipped,
        "amazon_validation_status": amazon,
        "can_claim_go": counts["PASS"] == len(STAGES)
        and not blocked
        and not degraded
        and not skipped
        and counts["NOT_RUN"] == 0,
        "decision_grade": status.get("decision_grade", False),
        "last_updated": status.get("updated_at"),
    }
    status["summary"] = summary
    return status


def amazon_validation_status(status: dict) -> str:
    """Derive the former hard-coded ``amazon_validation_status``.

    Values:
      validated  - G2 and G3 both PASS with observed/observed_cached evidence
      partial    - one of G2/G3 PASS or a degradation exists on either stage
      blocked    - G2 or G3 is BLOCKED
      not_run    - neither G2 nor G3 was executed
    """
    stages = status.get("stages", {})
    g2 = str(stages.get("G2", {}).get("state") or "NOT_RUN").upper()
    g3 = str(stages.get("G3", {}).get("state") or "NOT_RUN").upper()
    if "BLOCKED" in (g2, g3):
        return "blocked"
    if g2 == "PASS" and g3 == "PASS":
        return "validated"
    if g2 in {"PASS", "DEGRADED"} or g3 in {"PASS", "DEGRADED"}:
        return "partial"
    return "not_run"


def load_status(run_dir: Path) -> dict | None:
    path = _status_path(run_dir)
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} 不是 JSON 对象")
    data.setdefault("schema_version", SCHEMA_VERSION)
    data.setdefault("stages", {})
    recompute_summary(data)
    return data


def write_status(run_dir: Path, status: dict) -> Path:
    status["updated_at"] = utc_now()
    recompute_summary(status)
    path = _status_path(run_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def init_status(
    run_dir: Path,
    *,
    market_node: str | None = None,
    product_entity: str | None = None,
    run_id: str | None = None,
    reset: bool = True,
) -> dict:
    path = _status_path(run_dir)
    if path.exists() and not reset:
        status = load_status(run_dir)
        assert status is not None
        if market_node is not None:
            status["market_node"] = str(market_node)
        if product_entity is not None:
            status["product_entity"] = product_entity
        write_status(run_dir, status)
        return status
    status = empty_status(market_node=market_node, product_entity=product_entity, run_id=run_id)
    write_status(run_dir, status)
    return status


def record_stage(
    run_dir: Path,
    stage: str,
    state: str,
    *,
    evidence_path: str | Path | None = None,
    evidence_type: str = "none",
    reason: str = "",
    gate_reasons: Iterable[str] | None = None,
    extra: dict | None = None,
) -> dict:
    if stage not in STAGES:
        raise ValueError(f"未知阶段 {stage}，可选 {STAGES}")
    state = str(state).upper()
    if state not in STATES:
        raise ValueError(f"非法状态 {state}，可选 {STATES}")
    evidence_type = str(evidence_type)
    if evidence_type not in EVIDENCE_TYPES:
        raise ValueError(f"非法 evidence_type {evidence_type}，可选 {EVIDENCE_TYPES}")
    if evidence_path is not None and not str(evidence_path).strip():
        evidence_path = None
    status = load_status(run_dir)
    if status is None:
        status = empty_status()
    entry = status["stages"].setdefault(
        stage,
        {
            "stage": stage,
            "title": STAGE_TITLES.get(stage, stage),
            "attempts": 0,
        },
    )
    entry.update(
        {
            "state": state,
            "timestamp": utc_now(),
            "evidence_path": _relative(Path(run_dir), evidence_path),
            "evidence_type": evidence_type,
            "reason": reason or ("通过" if state == "PASS" else "未说明原因"),
            "gate_reasons": list(gate_reasons or []),
            "attempts": int(entry.get("attempts") or 0) + 1,
        }
    )
    if extra:
        entry.update(extra)
    write_status(Path(run_dir), status)
    return status


def backfill_from_evaluation(run_dir: Path, evaluation: dict, *, decision_grade: bool = False) -> dict:
    """Map a ``stage_runner.evaluate_run`` result back into status.json."""
    status = load_status(run_dir) or empty_status()
    status["decision_grade"] = bool(decision_grade)
    run_dir = Path(run_dir)
    for item in evaluation.get("stages", []):
        stage = item.get("stage")
        if stage not in STAGES:
            continue
        declared = str(item.get("status") or "MISSING").upper()
        if not item.get("present"):
            existing = status.get("stages", {}).get(stage, {})
            if existing.get("state") == "SKIPPED" and int(existing.get("attempts") or 0) > 0:
                # Orchestrator deliberately skipped an optional stage; keep that
                # state instead of downgrading it to NOT_RUN on re-evaluation.
                continue
            state, evidence_type = "NOT_RUN", "none"
            reason = "缺少阶段交接文件，不能把模型续写当成已完成阶段"
            evidence = None
        elif declared == "GO":
            existing = status.get("stages", {}).get(stage, {})
            # Never silently upgrade a deliberately degraded/skipped stage to PASS:
            # the orchestrator may have recorded a capability degradation (e.g.
            # image_mode=no_image) that a bare handover evaluation cannot see.
            if existing.get("state") in {"DEGRADED", "SKIPPED"} and int(existing.get("attempts") or 0) > 0:
                continue
            state, evidence_type = "PASS", "observed"
            reason = "交接、硬闸门与 decision-grade 台账均闭合"
            evidence = run_dir / "handover" / f"{stage}.json"
        elif declared in {"STOP", "BLOCKED", "MISSING"}:
            state, evidence_type = "BLOCKED", "observed"
            reason = "；".join(item.get("gate_reasons") or item.get("schema_errors") or ["闸门未通过"])
            evidence = run_dir / "handover" / f"{stage}.json"
        else:
            state, evidence_type = "DEGRADED", "observed"
            reason = "；".join(item.get("gate_reasons") or item.get("schema_errors") or [f"状态为 {declared}"])
            evidence = run_dir / "handover" / f"{stage}.json"
        record_stage(
            run_dir,
            stage,
            state,
            evidence_path=evidence,
            evidence_type=evidence_type,
            reason=reason,
            gate_reasons=(item.get("gate_reasons") or []) + (item.get("schema_errors") or []),
        )
    # Re-load to publish the latest summary.
    final = load_status(run_dir) or status
    return final


def summarize_human(status: dict) -> str:
    summary = status.get("summary") or recompute_summary(status).get("summary", {})
    lines = [
        f"run_id={status.get('run_id')} market_node={status.get('market_node')} product_entity={status.get('product_entity')}",
        f"amazon_validation_status={summary.get('amazon_validation_status')} can_claim_go={summary.get('can_claim_go')}",
    ]
    for stage in STAGES:
        entry = status.get("stages", {}).get(stage, {})
        evidence = entry.get("evidence_path") or "-"
        lines.append(f"{stage:<5} {entry.get('state','NOT_RUN'):<8} {entry.get('reason','')} | evidence={evidence}")
    unverified = summary.get("unverified_stages") or []
    if unverified:
        lines.append("未验证环节：" + ", ".join(f"{x['stage']}({x['state']})" for x in unverified))
    else:
        lines.append("未验证环节：无")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="G0-G9 run status store (status.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="初始化 run 目录 status.json")
    p_init.add_argument("--run-dir", type=Path, required=True)
    p_init.add_argument("--market-node")
    p_init.add_argument("--product-entity")
    p_init.add_argument("--run-id")
    p_init.add_argument("--keep", action="store_true", help="保留已有状态，只更新元信息")

    p_record = sub.add_parser("record", help="回写单个阶段状态")
    p_record.add_argument("--run-dir", type=Path, required=True)
    p_record.add_argument("--stage", required=True, choices=STAGES)
    p_record.add_argument("--state", required=True, choices=STATES)
    p_record.add_argument("--evidence-path")
    p_record.add_argument("--evidence-type", default="none", choices=EVIDENCE_TYPES)
    p_record.add_argument("--reason", default="")
    p_record.add_argument("--gate-reason", action="append", default=[])

    p_show = sub.add_parser("show", help="打印状态摘要（默认人类可读，--json 输出原文）")
    p_show.add_argument("--run-dir", type=Path, required=True)
    p_show.add_argument("--json", action="store_true")

    p_status = sub.add_parser("amazon-status", help="只输出 amazon_validation_status")
    p_status.add_argument("--run-dir", type=Path, required=True)

    p_summary = sub.add_parser("summary", help="导出 summary 到 JSON 文件")
    p_summary.add_argument("--run-dir", type=Path, required=True)
    p_summary.add_argument("--output", type=Path)

    args = parser.parse_args(argv)
    run_dir = args.run_dir.expanduser()

    if args.command == "init":
        status = init_status(
            run_dir,
            market_node=args.market_node,
            product_entity=args.product_entity,
            run_id=args.run_id,
            reset=not args.keep,
        )
        print(json.dumps(status["summary"], ensure_ascii=False, indent=2))
        return 0
    if args.command == "record":
        status = record_stage(
            run_dir,
            args.stage,
            args.state,
            evidence_path=args.evidence_path,
            evidence_type=args.evidence_type,
            reason=args.reason,
            gate_reasons=args.gate_reason,
        )
        print(json.dumps(status["summary"], ensure_ascii=False, indent=2))
        return 0
    if args.command == "show":
        status = load_status(run_dir)
        if status is None:
            print(f"ERROR: {run_dir / STATUS_FILENAME} 不存在，先运行 init 或 orchestrate", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(status, ensure_ascii=False, indent=2))
        else:
            print(summarize_human(status))
        return 0
    if args.command == "amazon-status":
        status = load_status(run_dir)
        if status is None:
            print("not_run")
            return 2
        print(status["summary"]["amazon_validation_status"])
        return 0
    if args.command == "summary":
        status = load_status(run_dir)
        if status is None:
            print("ERROR: status.json 不存在", file=sys.stderr)
            return 2
        payload = {"run_id": status.get("run_id"), "market_node": status.get("market_node"), **status["summary"]}
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        if args.output:
            args.output.expanduser().parent.mkdir(parents=True, exist_ok=True)
            args.output.expanduser().write_text(text + "\n", encoding="utf-8")
            print(args.output.expanduser())
        else:
            print(text)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
