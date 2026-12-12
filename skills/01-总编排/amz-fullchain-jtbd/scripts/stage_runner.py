#!/usr/bin/env python3
"""Walk G0–G9 (including G0.5 demand radar) handovers, hard gates, and ledger decision-grade before allowing GO."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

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
# Fields that must be present (and non-empty) for a stage handover to be valid.
REQUIRED_FIELDS = {
    "G0": ["task_statement"],
    "G0.5": ["source_health"],
    "G1": ["quality_status"],
    "G2": ["market_summary"],
    "G3": ["candidates"],
    "G4": ["patent_risk"],
    "G5": ["supply_status", "profit_status"],
    "G6": ["keyword_summary"],
    "G7": ["listing_policy_status"],
    "G8": ["ads_status"],
    "G9": ["monitor_status"],
}
LEDGER_REQUIRED = {
    "G2": ["G2"],
    "G3": ["G3"],
    "G4": ["G4"],
    "G5": ["G5"],
}
STOP_STATUSES = {"STOP", "BLOCKED"}
WEAK_STATUSES = {"CAUTION", "DRAFT", "MISSING", "INCOMPLETE", "PROVISIONAL"}
VALID_STATUSES = {"GO", "CAUTION", "DRAFT", "STOP", "BLOCKED", "MISSING", "INCOMPLETE", "PROVISIONAL"}


def _nonempty(value: Any) -> bool:
    return value not in (None, "", [], {})


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_handover(run_dir: Path, stage: str) -> dict | None:
    for candidate in (
        run_dir / "handover" / f"{stage}.json",
        run_dir / f"{stage}.json",
    ):
        if candidate.exists():
            data = _read_json(candidate)
            if isinstance(data, dict):
                data.setdefault("stage", stage)
                return data
    return None


def _load_ledger(run_dir: Path, ledger_path: Path | None) -> list[dict]:
    path = ledger_path or run_dir / "ledger.jsonl" or run_dir / "evidence" / "ledger.jsonl"
    if not path.exists():
        alt = run_dir / "evidence" / "ledger.jsonl"
        path = alt if alt.exists() else path
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        records.append(json.loads(line))
    return records


def _evaluate_gates(stage: str, handover: dict) -> list[str]:
    reasons = []
    status = str(handover.get("status") or "").upper()
    if stage == "G0" and not str(handover.get("task_statement") or "").strip():
        reasons.append("任务闸门：没有任务陈述，不能进入选品")
    if stage == "G0.5":
        health = str(handover.get("source_health") or "").upper()
        grade = str(handover.get("demand_grade") or handover.get("grade") or "").upper()
        if health == "BLOCKED":
            reasons.append("需求雷达闸门：Source Health 为 BLOCKED，不能把空报告当成需求结论")
        if health == "DEGRADED" and status == "GO":
            reasons.append("需求雷达闸门：Source Health 为 DEGRADED，最高 CAUTION，不能标 GO")
        if grade == "D" and status == "GO":
            reasons.append("需求雷达闸门：证据等级为 D，不能作为开品 GO")
    if stage == "G1":
        quality = str(handover.get("quality_status") or "").upper()
        if quality in {"INSUFFICIENT", "SINGLE_SOURCE_SIGNAL"} and status == "GO":
            reasons.append("社媒闸门：INSUFFICIENT / SINGLE_SOURCE_SIGNAL 不能作为 GO，最高 CAUTION")
    if stage == "G4":
        risk = str(handover.get("patent_risk") or "").upper()
        if risk in {"HIGH", "RED", "HIGH_ACTIVE"} or handover.get("high_risk_unresolved") is True:
            reasons.append("专利闸门：高相关 Active 专利未解除，必须停止采购和放量")
    if stage == "G5":
        if str(handover.get("supply_status") or "").upper() in {"UNVERIFIED", "MISSING", "FAIL"}:
            reasons.append("供应闸门：规格、MOQ 或认证未核实，只能算线索")
        if str(handover.get("profit_status") or "").upper() in {"UNVERIFIED", "ESTIMATED", "BLOCKED", "MISSING"}:
            reasons.append("利润闸门：关键成本未验证，不能给精确净利或 GO")
    if stage == "G7":
        policy = str(handover.get("listing_policy_status") or "").upper()
        if policy and policy != "FINAL_POLICY_VERIFIED" and status in {"GO", "FINAL"}:
            reasons.append("Listing 政策闸门：无有效官方快照或未通过审计，只能 DRAFT")
        if handover.get("image_is_concept") is True and status in {"GO", "FINAL"}:
            reasons.append("图片闸门：不能用概念图冒充正式商品图")
    missing = handover.get("missing") or []
    if missing and status == "GO":
        reasons.append("证据闸门：仍有 missing 项时不能标 GO")
    return reasons


def _coerce_status(stage: str, handover: dict, gate_reasons: list[str]) -> str:
    declared = str(handover.get("status") or "MISSING").upper()
    if declared not in VALID_STATUSES:
        declared = "CAUTION"
    if stage == "G0" and not str(handover.get("task_statement") or "").strip():
        return "STOP"
    if stage == "G0.5":
        health = str(handover.get("source_health") or "").upper()
        grade = str(handover.get("demand_grade") or handover.get("grade") or "").upper()
        if health == "BLOCKED":
            return "BLOCKED"
        if (health == "DEGRADED" or grade == "D") and declared == "GO":
            return "CAUTION"
    if stage == "G4" and (
        str(handover.get("patent_risk") or "").upper() in {"HIGH", "RED", "HIGH_ACTIVE"}
        or handover.get("high_risk_unresolved") is True
    ):
        return "STOP"
    if stage == "G7":
        policy = str(handover.get("listing_policy_status") or "").upper()
        if policy and policy != "FINAL_POLICY_VERIFIED":
            return "DRAFT" if declared not in STOP_STATUSES else declared
    if stage == "G1" and str(handover.get("quality_status") or "").upper() in {
        "INSUFFICIENT",
        "SINGLE_SOURCE_SIGNAL",
    }:
        if declared == "GO":
            return "CAUTION"
    if declared == "GO" and gate_reasons:
        return "CAUTION"
    return declared


def _ledger_ok(records: list[dict], stages: list[str], decision_grade: bool) -> tuple[bool, list[str]]:
    if not stages:
        return True, []
    errors = []
    pool = records
    if decision_grade:
        pool = [r for r in records if r.get("evidence_type") == "observed"]
        if not pool:
            errors.append("decision-grade 需要 observed 台账记录，当前为 0")
    for stage in stages:
        if not any(r.get("stage") == stage for r in pool):
            label = "observed " if decision_grade else ""
            errors.append(f"缺少 {stage} 的{label}证据")
    return not errors, errors


def evaluate_stage(
    stage: str,
    handover: dict,
    *,
    ledger_records: list[dict] | None = None,
    decision_grade: bool = True,
) -> dict:
    """Evaluate one in-memory stage handover.

    Shared by ``evaluate_run`` and the orchestrator so that gate semantics cannot
    drift between the two entry points.
    """
    if stage not in STAGES:
        raise ValueError(f"stage must be one of {STAGES}")
    schema_errors = []
    if str(handover.get("stage") or stage) != stage:
        schema_errors.append("stage 字段与文件名不一致")
    for field in REQUIRED_FIELDS.get(stage, []):
        if not _nonempty(handover.get(field)):
            schema_errors.append(f"缺少必填字段 {field}")
    gate_reasons = _evaluate_gates(stage, handover)
    status = _coerce_status(stage, handover, gate_reasons + schema_errors)
    if schema_errors and status == "GO":
        status = "CAUTION"
    ledger_errors: list[str] = []
    if decision_grade and stage in LEDGER_REQUIRED and status not in STOP_STATUSES | {"MISSING"}:
        ok, ledger_errors = _ledger_ok(ledger_records or [], LEDGER_REQUIRED[stage], True)
        if not ok and status == "GO":
            status = "BLOCKED"
            gate_reasons.append("证据闸门：decision-grade 台账不足，不能继续标 GO")
    return {
        "stage": stage,
        "title": STAGE_TITLES[stage],
        "status": status,
        "present": True,
        "declared_status": str(handover.get("status") or ""),
        "schema_errors": schema_errors,
        "gate_reasons": gate_reasons,
        "ledger_errors": ledger_errors,
    }


def evaluate_run(run_dir: Path, *, through: str = "G9", ledger_path: Path | None = None, decision_grade: bool = True) -> dict:
    if through not in STAGES:
        raise ValueError(f"through must be one of {STAGES}")
    target_index = STAGES.index(through)
    required = STAGES[: target_index + 1]
    records = _load_ledger(run_dir, ledger_path)
    stage_results = []
    first_block = None
    can_continue = True
    for stage in required:
        handover = _load_handover(run_dir, stage)
        if handover is None:
            item = {
                "stage": stage,
                "title": STAGE_TITLES[stage],
                "status": "MISSING",
                "present": False,
                "schema_errors": [f"缺少交接文件 {stage}.json"],
                "gate_reasons": ["缺少交接，不能把模型续写当成已完成阶段"],
                "ledger_errors": [],
            }
            stage_results.append(item)
            if first_block is None:
                first_block = item
            can_continue = False
            continue
        item = evaluate_stage(stage, handover, ledger_records=records, decision_grade=decision_grade)
        status = item["status"]
        gate_reasons = item["gate_reasons"]
        stage_results.append(item)
        if status in STOP_STATUSES or not can_continue:
            can_continue = False
            if first_block is None and status in STOP_STATUSES:
                first_block = item

    statuses = [item["status"] for item in stage_results]
    if any(s == "STOP" for s in statuses):
        overall = "STOP"
    elif any(s == "BLOCKED" for s in statuses) or any(s == "MISSING" for s in statuses):
        overall = "BLOCKED" if any(s == "BLOCKED" for s in statuses) else "INCOMPLETE"
    elif any(s in {"DRAFT"} for s in statuses):
        overall = "DRAFT"
    elif any(s in WEAK_STATUSES for s in statuses):
        overall = "CAUTION"
    elif stage_results and all(s == "GO" for s in statuses):
        overall = "GO"
    else:
        overall = "INCOMPLETE"

    return {
        "through": through,
        "overall": overall,
        "can_claim_go": overall == "GO",
        "first_blocking_stage": None if overall == "GO" else (first_block or next((s for s in stage_results if s["status"] != "GO"), None)),
        "stages": stage_results,
        "guidance": {
            "GO": "阶段交接、硬闸门和 decision-grade 台账均闭合，可以继续。",
            "CAUTION": "有信号但存在缺口，只能 CAUTION，不得写成确定 GO。",
            "DRAFT": "Listing/政策或图片未达 FINAL，只能输出 DRAFT。",
            "INCOMPLETE": "所需阶段的交接文件不完整，模型不得自行补齐后继续。",
            "BLOCKED": "关键证据缺失或未达到 decision-grade，必须停止并把缺口写出来。",
            "STOP": "硬闸门触发（如专利高风险或无任务陈述），必须停止。",
        }.get(overall, ""),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate G0–G9 (including G0.5) handovers, gates and ledger decision-grade")
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--through", default="G9", choices=STAGES)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--no-decision-grade", action="store_true")
    parser.add_argument(
        "--write-status",
        action="store_true",
        help="把评估结果回写到 run_dir/status.json（若已存在则默认回写）",
    )
    args = parser.parse_args(argv)
    run_dir = args.run_dir.expanduser()
    result = evaluate_run(
        run_dir,
        through=args.through,
        ledger_path=args.ledger.expanduser() if args.ledger else None,
        decision_grade=not args.no_decision_grade,
    )
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
        print(args.output)
    else:
        print(text)
    print(f"overall={result['overall']} can_claim_go={result['can_claim_go']}")
    should_backfill = args.write_status or (run_dir / "status.json").exists()
    if should_backfill:
        try:
            from status_store import backfill_from_evaluation
        except ImportError:  # pragma: no cover - package layout variance
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from status_store import backfill_from_evaluation
        status = backfill_from_evaluation(run_dir, result, decision_grade=not args.no_decision_grade)
        print(f"status={run_dir / 'status.json'} amazon_validation_status={status['summary']['amazon_validation_status']}")
    return 0 if result["overall"] in {"GO", "CAUTION", "DRAFT"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
