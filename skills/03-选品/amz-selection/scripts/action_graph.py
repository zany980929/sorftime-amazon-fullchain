#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Action Graph: decompose jobs into observable actions and product opportunities.

The graph is deliberately evidence-first:
ActionNode -> Friction -> Workaround -> Opportunity.
It allows explicit retry/loop-back edges but rejects accidental dependency cycles.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FRICTION_TYPES = {"physical", "cognitive", "emotional", "environmental", "social"}
EVIDENCE_LEVELS = {"observed", "derived", "hypothesis"}
VIEWS = ("seller", "developer", "product_manager")
WEIGHTS = {
    "frequency": 15,
    "severity": 20,
    "willingness": 15,
    "low_complexity": 15,
    "clarity": 10,
    "difference": 10,
    "cross_platform_evidence": 10,
    "risk_safety": 5,
}
EVIDENCE_FACTOR = {"observed": 1.0, "derived": 0.7, "hypothesis": 0.35}


def _num(value: Any, default: float = 1.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return min(5.0, max(1.0, number))


def _ids(nodes: list[dict]) -> tuple[set[str], set[str], set[str], set[str]]:
    action_ids = {str(n.get("action_id")) for n in nodes if n.get("action_id")}
    friction_ids, workaround_ids, opportunity_ids = set(), set(), set()
    for node in nodes:
        for friction in node.get("frictions") or []:
            if friction.get("friction_id"):
                friction_ids.add(str(friction["friction_id"]))
            for workaround in friction.get("workarounds") or []:
                if workaround.get("workaround_id"):
                    workaround_ids.add(str(workaround["workaround_id"]))
            for opp in friction.get("opportunities") or []:
                if opp.get("opportunity_id"):
                    opportunity_ids.add(str(opp["opportunity_id"]))
    return action_ids, friction_ids, workaround_ids, opportunity_ids


def _has_cycle(nodes: list[dict]) -> bool:
    """Cycle check on explicit dependencies; loop_back_to is an explicit exception."""
    by_id = {str(n.get("action_id")): n for n in nodes if n.get("action_id")}
    visiting, visited = set(), set()

    def visit(node_id: str) -> bool:
        if node_id in visiting:
            return True
        if node_id in visited:
            return False
        visiting.add(node_id)
        node = by_id.get(node_id, {})
        for dep in node.get("depends_on") or []:
            if dep in by_id and visit(str(dep)):
                return True
        visiting.remove(node_id)
        visited.add(node_id)
        return False

    return any(visit(node_id) for node_id in by_id)


def validate_graph(graph: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(graph, dict):
        return ["graph must be an object"]
    if not str(graph.get("scenario_id", "")).strip():
        errors.append("scenario_id is required")
    if not str(graph.get("scenario", "")).strip():
        errors.append("scenario is required")
    personas = graph.get("personas") or []
    if not isinstance(personas, list) or not personas:
        errors.append("personas must be a non-empty list")
    persona_ids = {str(p.get("persona_id")) for p in personas if isinstance(p, dict) and p.get("persona_id")}
    if len(persona_ids) != len(personas):
        errors.append("personas require unique persona_id")
    evidence = graph.get("evidence") or []
    evidence_ids = {str(e.get("evidence_id")) for e in evidence if isinstance(e, dict) and e.get("evidence_id")}
    nodes = graph.get("nodes") or []
    if not isinstance(nodes, list) or not nodes:
        return errors + ["nodes must be a non-empty list"]
    action_ids, friction_ids, workaround_ids, opportunity_ids = _ids(nodes)
    friction_count = sum(len(n.get("frictions") or []) for n in nodes)
    workaround_count = sum(len(f.get("workarounds") or []) for n in nodes for f in (n.get("frictions") or []))
    opportunity_count = sum(len(f.get("opportunities") or []) for n in nodes for f in (n.get("frictions") or []))
    if len(action_ids) != len(nodes):
        errors.append("action_id must be unique and non-empty")
    if len(friction_ids) != friction_count:
        errors.append("friction_id must be unique and non-empty")
    if len(workaround_ids) != workaround_count:
        errors.append("workaround_id must be unique and non-empty")
    if len(opportunity_ids) != opportunity_count:
        errors.append("opportunity_id must be unique and non-empty")
    if _has_cycle(nodes):
        errors.append("action dependency cycle is not allowed; use explicit loop_back_to for retries")
    positions = {str(n.get("action_id")): n.get("sequence", 0) for n in nodes if n.get("action_id")}
    for i, node in enumerate(nodes):
        aid = str(node.get("action_id", ""))
        if not aid:
            errors.append(f"nodes[{i}].action_id is required")
        if not str(node.get("name", "")).strip():
            errors.append(f"nodes[{i}].name is required")
        if not str(node.get("goal", "")).strip():
            errors.append(f"nodes[{i}].goal is required")
        for dep in node.get("depends_on") or []:
            if dep not in action_ids:
                errors.append(f"{aid or i}: unknown dependency {dep}")
        for par in node.get("parallel_with") or []:
            if par not in action_ids:
                errors.append(f"{aid or i}: unknown parallel node {par}")
        loop_to = node.get("loop_back_to")
        if loop_to and loop_to not in action_ids:
            errors.append(f"{aid or i}: unknown loop_back_to {loop_to}")
        elif loop_to and positions.get(loop_to, 10**9) > positions.get(aid, 0):
            errors.append(f"{aid or i}: loop_back_to must point to an earlier or same action")
        for ref in node.get("persona_refs") or []:
            if ref not in persona_ids:
                errors.append(f"{aid or i}: unknown persona_ref {ref}")
        frictions = node.get("frictions") or []
        if not isinstance(frictions, list) or not frictions:
            errors.append(f"{aid or i}: frictions must be non-empty")
            continue
        for j, friction in enumerate(frictions):
            if not str(friction.get("friction_id", "")).strip():
                errors.append(f"{aid or i}.frictions[{j}] friction_id is required")
            if friction.get("type") not in FRICTION_TYPES:
                errors.append(f"{aid or i}.frictions[{j}] invalid type {friction.get('type')!r}")
            level = friction.get("evidence_level")
            if level not in EVIDENCE_LEVELS:
                errors.append(f"{aid or i}.frictions[{j}] invalid evidence_level {level!r}")
            refs = [str(x) for x in friction.get("evidence_refs") or []]
            if level == "observed" and not refs:
                errors.append(f"{aid or i}.frictions[{j}] observed evidence requires evidence_refs")
            for ref in refs:
                if ref not in evidence_ids:
                    errors.append(f"{aid or i}.frictions[{j}] unknown evidence_ref {ref}")
            for ref in friction.get("persona_refs") or []:
                if ref not in persona_ids:
                    errors.append(f"{aid or i}.frictions[{j}] unknown persona_ref {ref}")
            for key in ("frequency", "severity", "willingness", "complexity", "clarity", "difference"):
                if key in friction and not 1 <= _num(friction.get(key)) <= 5:
                    errors.append(f"{aid or i}.frictions[{j}] {key} must be 1..5")
            for workaround in friction.get("workarounds") or []:
                if not str(workaround.get("workaround_id", "")).strip() or not str(workaround.get("description", "")).strip():
                    errors.append(f"{aid or i}.frictions[{j}] workaround requires id and description")
                if workaround.get("evidence_level") not in EVIDENCE_LEVELS:
                    errors.append(f"{aid or i}.frictions[{j}] workaround invalid evidence_level")
            for opp in friction.get("opportunities") or []:
                if not str(opp.get("opportunity_id", "")).strip():
                    errors.append(f"{aid or i}.frictions[{j}] opportunity_id is required")
                if not str(opp.get("name", "")).strip():
                    errors.append(f"{aid or i}.frictions[{j}] opportunity name is required")
                if not str(opp.get("mechanism", "")).strip():
                    errors.append(f"{aid or i}.frictions[{j}] opportunity mechanism is required")
                if opp.get("evidence_level") not in EVIDENCE_LEVELS:
                    errors.append(f"{aid or i}.frictions[{j}] opportunity invalid evidence_level")
    return errors


def _evidence_profile(frictions: list[dict]) -> dict:
    counts = {level: 0 for level in ("observed", "derived", "hypothesis")}
    for friction in frictions:
        level = str(friction.get("evidence_level") or "hypothesis")
        counts[level if level in counts else "hypothesis"] += 1
        for opportunity in friction.get("opportunities") or []:
            opp_level = str(opportunity.get("evidence_level") or level)
            counts[opp_level if opp_level in counts else "hypothesis"] += 1
    total = sum(counts.values())
    ratios = {key: (round(value / total, 4) if total else 0.0) for key, value in counts.items()}
    return {"counts": counts, "ratios": ratios, "total": total}


def score_graph(graph: dict) -> dict:
    errors = validate_graph(graph)
    if errors:
        return {"status": "BLOCKED", "errors": errors, "action_score": 0, "evidence_confidence": 0,
                "evidence_ratios": {"observed": 0.0, "derived": 0.0, "hypothesis": 0.0},
                "sample_eligible": False}
    nodes = graph.get("nodes") or []
    node_scores = []
    all_counts = {"observed": 0, "derived": 0, "hypothesis": 0}
    for node in nodes:
        frictions = node.get("frictions") or []
        components = {
            "frequency": sum(_num(f.get("frequency")) for f in frictions) / len(frictions),
            "severity": sum(_num(f.get("severity")) for f in frictions) / len(frictions),
            "willingness": sum(_num(f.get("willingness")) for f in frictions) / len(frictions),
            "low_complexity": 6 - sum(_num(f.get("complexity")) for f in frictions) / len(frictions),
            "clarity": sum(_num(f.get("clarity")) for f in frictions) / len(frictions),
            "difference": sum(_num(f.get("difference")) for f in frictions) / len(frictions),
            "cross_platform_evidence": sum(_num(f.get("cross_platform_evidence", 1)) for f in frictions) / len(frictions),
            "risk_safety": 6 - sum(_num(f.get("compliance_risk", 1)) for f in frictions) / len(frictions),
        }
        evidence_factor = max(EVIDENCE_FACTOR.get(f.get("evidence_level"), 0.35) for f in frictions)
        raw = sum(WEIGHTS[k] * components[k] / 5 for k in WEIGHTS)
        score = round(raw * evidence_factor, 1)
        profile = _evidence_profile(frictions)
        for key in all_counts:
            all_counts[key] += profile["counts"][key]
        sample_eligible = bool(score >= 75 and profile["ratios"]["observed"] >= 0.4 and profile["counts"]["observed"] > 0)
        node_scores.append({
            "action_id": node.get("action_id"),
            "action_name": node.get("name"),
            "action_score": score,
            "components": {k: round(v, 2) for k, v in components.items()},
            "evidence_factor": evidence_factor,
            "evidence_ratios": profile["ratios"],
            "evidence_counts": profile["counts"],
            "observed_ratio": profile["ratios"]["observed"],
            "sample_eligible": sample_eligible,
            "sample_block_reason": None if sample_eligible else "需要 action_score>=75 且 OBSERVED 证据占比>=40%，并至少有一条 OBSERVED",
        })
    total_evidence = sum(all_counts.values())
    ratios = {key: (round(value / total_evidence, 4) if total_evidence else 0.0) for key, value in all_counts.items()}
    overall = round(sum(x["action_score"] for x in node_scores) / len(node_scores), 1)
    sample_eligible = bool(overall >= 75 and ratios["observed"] >= 0.4 and all_counts["observed"] > 0)
    return {
        "status": "READY",
        "action_score": overall,
        "evidence_confidence": round(sum(x["evidence_factor"] for x in node_scores) / len(node_scores), 2),
        "evidence_counts": all_counts,
        "evidence_ratios": ratios,
        "observed_ratio": ratios["observed"],
        "sample_eligible": sample_eligible,
        "sample_policy": "SAMPLE 需要 action_score>=75、OBSERVED 占比>=40% 且至少一条 OBSERVED；HYPOTHESIS 只能进入探索池",
        "nodes": node_scores,
    }


def derive_opportunities(graph: dict) -> list[dict]:
    errors = validate_graph(graph)
    if errors:
        raise ValueError("invalid graph: " + "; ".join(errors))
    node_score = {x["action_id"]: x for x in score_graph(graph)["nodes"]}
    out = []
    for node in graph.get("nodes") or []:
        for friction in node.get("frictions") or []:
            for opp in friction.get("opportunities") or []:
                level = opp.get("evidence_level") or friction.get("evidence_level") or "hypothesis"
                node_metrics = node_score.get(node.get("action_id"), {})
                action_score = node_metrics.get("action_score", 0)
                evidence_factor = EVIDENCE_FACTOR.get(level, 0.35)
                node_sample_eligible = bool(node_metrics.get("sample_eligible"))
                if level == "observed" and action_score >= 75 and node_sample_eligible:
                    decision = "SAMPLE"
                elif level in {"observed", "derived"} and action_score >= 55:
                    decision = "EXPLORE"
                else:
                    decision = "HOLD"
                out.append({
                    "opportunity_id": opp.get("opportunity_id"),
                    "scenario": graph.get("scenario"),
                    "persona": graph.get("personas") or [],
                    "action_id": node.get("action_id"),
                    "action_name": node.get("name"),
                    "friction_id": friction.get("friction_id"),
                    "friction_type": friction.get("type"),
                    "friction": friction.get("description"),
                    "workaround": friction.get("workarounds") or [],
                    "product_hypothesis": opp.get("name"),
                    "mechanism": opp.get("mechanism"),
                    "feature": opp.get("feature", ""),
                    "why_now": opp.get("why_now", ""),
                    "risk": opp.get("risk", []),
                    "amazon_keywords": opp.get("amazon_keywords", []),
                    "competitor_asins": opp.get("competitor_asins", []),
                    "supplier_questions": opp.get("supplier_questions", []),
                    "patent_questions": opp.get("patent_questions", []),
                    "sample_tests": opp.get("sample_tests", []),
                    "evidence_level": level,
                    "evidence_factor": evidence_factor,
                    "evidence_ratios": node_metrics.get("evidence_ratios", {}),
                    "observed_ratio": node_metrics.get("observed_ratio", 0.0),
                    "sample_eligible": node_sample_eligible,
                    "action_score": action_score,
                    "opportunity_score": round(action_score * evidence_factor, 1),
                    "decision": decision,
                    "decision_reason": "需要完成 Amazon 需求、供应商、专利和样品验证" if decision != "HOLD" else "证据不足、OBSERVED 占比不足 40% 或动作机会分偏低",
                    "views": {v: True for v in VIEWS},
                })
    return out


def _esc(value: Any) -> str:
    import html
    return html.escape(str(value if value is not None else ""))


def render_report(graph: dict, opportunities: list[dict] | None = None) -> str:
    opportunities = opportunities if opportunities is not None else derive_opportunities(graph)
    rows = "".join(
        f"<tr><td>{_esc(x['action_name'])}</td><td>{_esc(x['friction_type'])}<br>{_esc(x['friction'])}</td><td>{_esc(x['product_hypothesis'])}<br><span class='muted'>{_esc(x['mechanism'])}</span></td><td class='{x['decision'].lower()}'>{_esc(x['decision'])}</td><td>{_esc(x['opportunity_score'])}</td></tr>"
        for x in opportunities
    )
    nodes = "".join(f"<li><b>{_esc(n.get('sequence'))}. {_esc(n.get('name'))}</b> — {_esc(n.get('goal'))}</li>" for n in graph.get("nodes", []))
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>Action Opportunity · {_esc(graph.get('scenario'))}</title><style>body{{font:15px/1.7 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;max-width:1100px;margin:30px auto;padding:0 18px;background:#f6f8fc;color:#172033}}.hero{{background:#15243b;color:#fff;border-radius:16px;padding:22px}}.muted{{color:#64748b}}.table{{width:100%;border-collapse:collapse;background:#fff}}.table th,.table td{{padding:10px;border-bottom:1px solid #e5eaf2;text-align:left;vertical-align:top}}.table th{{background:#eef4ff}}.sample{{color:#15803d;font-weight:700}}.explore{{color:#a16207;font-weight:700}}.hold{{color:#b91c1c;font-weight:700}}.card{{background:#fff;border:1px solid #e5eaf2;border-radius:12px;padding:16px;margin:16px 0}}</style></head><body><div class="hero"><h1>{_esc(graph.get('scenario'))}</h1><p>{_esc(graph.get('scenario_id'))} · {_esc(graph.get('environment'))} · generated {datetime.now(timezone.utc).isoformat()}</p></div><div class="card"><h2>动作链</h2><ol>{nodes}</ol></div><div class="card"><h2>机会卡</h2><table class="table"><tr><th>动作</th><th>摩擦</th><th>产品假设</th><th>决策</th><th>分</th></tr>{rows}</table></div><p class="muted">动作分不等于选品分；OBSERVED 以外的机会必须继续验证。</p></body></html>''' + "\n"


def write_report(graph: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(graph), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate, score and report action opportunity graphs")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("validate", "score", "opportunities", "report"):
        p = sub.add_parser(command)
        p.add_argument("--input", type=Path, required=True)
        p.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    graph = json.loads(args.input.read_text(encoding="utf-8"))
    if args.command == "validate":
        errors = validate_graph(graph)
        print(json.dumps({"status": "PASS" if not errors else "FAIL", "errors": errors}, ensure_ascii=False, indent=2))
        return 0 if not errors else 2
    if args.command == "score":
        result = score_graph(graph)
        payload = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True); args.output.write_text(payload + "\n", encoding="utf-8")
        else: print(payload)
        return 0 if result["status"] == "READY" else 2
    opportunities = derive_opportunities(graph)
    if args.command == "opportunities":
        payload = json.dumps(opportunities, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True); args.output.write_text(payload + "\n", encoding="utf-8")
        else: print(payload)
        return 0
    target = args.output or Path("action-opportunity-report.html")
    write_report(graph, target); print(target); return 0


if __name__ == "__main__":
    raise SystemExit(main())
