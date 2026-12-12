#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end CLI for the overseas off-platform demand radar."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
from build_report import write_report  # noqa: E402
from evidence_grade import grade_lead, parse_date  # noqa: E402
from import_sources import import_auto  # noqa: E402
from opportunity_score import score_opportunities  # noqa: E402
from query_plan import merge_source_batches, update_watchlist  # noqa: E402
from research_plan import plan_gate  # noqa: E402
from source_health import check_source_health  # noqa: E402


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _default_next_actions(grade: str, cross: bool) -> list[str]:
    if grade in {"A", "B"} and cross:
        return ["进入 Amazon 轻量反查，确认现有方案和价格带", "B 且跨来源确认：可继续做深度 Amazon/1688 验证，但先做成本确认"]
    if grade == "B":
        return ["先做 Amazon 轻量反查，补第二个独立来源后再决定是否深度验证"]
    if grade == "C":
        return ["7 天后同口径复采，新增至少 3 名独立自然作者", "补充专业论坛或视频来源"]
    return ["补样后再进入正式页；不要把缺少数据写成没有需求"]


def _default_stop_conditions(grade: str) -> list[str]:
    if grade == "D":
        return ["扩大样本后仍达不到 C 级", "只有商业/推广内容，没有自然用户表达"]
    return ["7 天后无新增独立作者或重复任务阻碍", "出现强反方证据，证明现有方案已经满足核心任务"]


def _lead_record(group_key: str, rows: list[dict[str, Any]], grade_result: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    lead_name = _clean(meta.get("lead_name") or next((x.get("lead_name") for x in rows if x.get("lead_name")), "未命名需求"))
    demand_statement = _clean(meta.get("demand_statement") or "待补充：用户在什么场景完成什么任务，卡在哪一步。")
    hypotheses = meta.get("hypotheses")
    if not isinstance(hypotheses, list):
        hypotheses = []
    expressions = sorted(rows, key=lambda x: (x.get("evidence_hash", ""), x.get("expression_id", "")))[:12]
    metrics = grade_result["metrics"]
    platforms = metrics.get("platforms") or []
    commercial = metrics.get("commercial_expressions", 0)
    facts = [
        f"有效自然表达 {metrics.get('valid_expressions', 0)} 条，来自 {metrics.get('independent_authors', 0)} 名独立作者和 {metrics.get('independent_root_discussions', 0)} 个根讨论。",
        f"覆盖平台：{'、'.join(platforms) if platforms else '暂无'}；最大根帖贡献 {metrics.get('max_root_post_contribution_pct', 0)}%。",
    ]
    if commercial:
        facts.append(f"已识别并排除 {commercial} 条商业/推广内容。")
    return {
        "lead_id": group_key,
        "lead_name": lead_name,
        "demand_statement": demand_statement,
        "audience": meta.get("audience") or "待补充",
        "scene": meta.get("scene") or "待补充",
        "constraints": meta.get("constraints") or [],
        "task_actions": meta.get("task_actions") or [],
        "compensation_actions": meta.get("compensation_actions") or [],
        "pain_clusters": meta.get("pain_clusters") or [],
        "facts": facts,
        "inferences": meta.get("inferences") or [],
        "hypotheses": hypotheses,
        "counter_evidence": meta.get("counter_evidence") or [],
        "next_actions": meta.get("next_actions") or _default_next_actions(grade_result["grade"], metrics.get("cross_source_confirmed", False)),
        "stop_conditions": meta.get("stop_conditions") or _default_stop_conditions(grade_result["grade"]),
        "grade": grade_result["grade"],
        "metrics": metrics,
        "decision_gate": grade_result.get("decision_gate", "archive_only"),
        "downgrades": grade_result.get("downgrades", []),
        "audit_status": grade_result.get("audit_status", "rule_based"),
        "expressions": expressions,
    }


def run_pipeline(
    inputs: list[Path],
    output_dir: Path,
    lead_name: str = "",
    demand_statement: str = "",
    as_of: str | date | None = None,
    audit_status: str = "rule_based",
    metadata: dict[str, Any] | None = None,
    plan: dict[str, Any] | None = None,
    require_approved_plan: bool = False,
    job_map: dict[str, Any] | None = None,
    network: bool = False,
) -> dict[str, Any]:
    as_of_date = parse_date(as_of) if as_of else date.today()
    if as_of_date is None:
        raise ValueError("invalid as_of date")
    plan_status = None
    if require_approved_plan:
        if not plan:
            raise ValueError("approved research plan is required")
        plan_status = plan_gate(plan, require_approved=True)
        if plan_status["status"] == "BLOCKED":
            raise ValueError("research plan gate blocked: " + "; ".join(plan_status["errors"]))
    opportunity_rows = score_opportunities(job_map) if job_map else []
    source_health = check_source_health(inputs, network=network)
    batches = [import_auto(path) for path in inputs]
    merged = merge_source_batches(batches)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in merged:
        grouped[_clean(row.get("lead_id") or "unassigned")].append(row)
    global_meta = dict(metadata or {})
    if lead_name:
        global_meta["lead_name"] = lead_name
    if demand_statement:
        global_meta["demand_statement"] = demand_statement
    leads: list[dict[str, Any]] = []
    grades: dict[str, Any] = {}
    for key, rows in grouped.items():
        result = grade_lead(rows, as_of_date, audit_status=audit_status)
        lead_meta = dict(global_meta)
        # Per-lead metadata may be supplied as {"leads": {"lead-key": {...}}}.
        lead_meta.update((global_meta.get("leads") or {}).get(key, {}))
        lead = _lead_record(key, rows, result, lead_meta)
        if opportunity_rows:
            lead["job_map"] = job_map
            lead["opportunity_scores"] = opportunity_rows
        leads.append(lead)
        grades[key] = result
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "normalized.json").write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "grades.json").write_text(json.dumps(grades, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "source_health.json").write_text(json.dumps(source_health, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if plan_status:
        (output_dir / "research_plan_gate.json").write_text(json.dumps(plan_status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if opportunity_rows:
        (output_dir / "opportunity_scores.json").write_text(json.dumps(opportunity_rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_report(leads, {"title": "海外需求雷达日报", "date": as_of_date.isoformat(), "source_summary": "Brave / Reddit / 公开网页导入", "source_health": source_health, "plan_gate": plan_status or {}, "job_map": job_map or {}}, output_dir / "report.html")
    watchlist_path = output_dir / "watchlist.json"
    for lead in leads:
        update_watchlist(watchlist_path, lead)
    return {"leads": leads, "grades": grades, "output_dir": str(output_dir), "normalized_count": len(merged), "source_health": source_health, "plan_gate": plan_status, "opportunity_scores": opportunity_rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Overseas off-platform demand radar pipeline")
    parser.add_argument("--input", type=Path, action="append", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--lead-name", default="")
    parser.add_argument("--demand-statement", default="")
    parser.add_argument("--as-of", default=date.today().isoformat())
    parser.add_argument("--audit-status", default="rule_based", choices=["rule_based", "approved", "pending", "rejected"])
    parser.add_argument("--meta", type=Path, help="optional lead metadata JSON")
    parser.add_argument("--plan", type=Path, help="optional research_plan.json")
    parser.add_argument("--require-approved-plan", action="store_true")
    parser.add_argument("--job-map", type=Path, help="optional Job Map JSON for Opportunity Score")
    parser.add_argument("--network", action="store_true", help="probe sampled source URLs and downgrade unreachable evidence")
    args = parser.parse_args(argv)
    metadata = json.loads(args.meta.read_text(encoding="utf-8")) if args.meta else None
    plan = json.loads(args.plan.read_text(encoding="utf-8")) if args.plan else None
    job_map = json.loads(args.job_map.read_text(encoding="utf-8")) if args.job_map else None
    try:
        result = run_pipeline(args.input, args.output_dir, args.lead_name, args.demand_statement, args.as_of, args.audit_status, metadata, plan, args.require_approved_plan, job_map, args.network)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"leads": len(result["leads"]), "normalized": result["normalized_count"], "output_dir": result["output_dir"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
