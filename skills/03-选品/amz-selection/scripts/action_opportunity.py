#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Action Opportunity Map: turn life actions into verifiable product hypotheses."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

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


def validate_action_map(data: dict) -> list[str]:
    errors: list[str] = []
    if not str(data.get("scenario", "")).strip():
        errors.append("scenario is required")
    actions = data.get("actions")
    if not isinstance(actions, list) or not actions:
        return errors + ["actions must be a non-empty list"]
    seen: set[str] = set()
    for index, action in enumerate(actions):
        action_id = str(action.get("action_id", "")).strip()
        if not action_id:
            errors.append(f"actions[{index}] action_id is required")
        elif action_id in seen:
            errors.append(f"duplicate action_id: {action_id}")
        seen.add(action_id)
        if not str(action.get("name", "")).strip():
            errors.append(f"actions[{index}] name is required")
        if not str(action.get("goal", "")).strip():
            errors.append(f"actions[{index}] goal is required")
        if not isinstance(action.get("frictions"), list) or not action["frictions"]:
            errors.append(f"actions[{index}] frictions must be non-empty")
        if not isinstance(action.get("product_hypotheses"), list) or not action["product_hypotheses"]:
            errors.append(f"actions[{index}] product_hypotheses must be non-empty")
        for h_index, hypothesis in enumerate(action.get("product_hypotheses") or []):
            if not str(hypothesis.get("name", "")).strip():
                errors.append(f"actions[{index}].product_hypotheses[{h_index}] name is required")
            if not str(hypothesis.get("mechanism", "")).strip():
                errors.append(f"actions[{index}].product_hypotheses[{h_index}] mechanism is required")
    return errors


def _avg(items: list[dict], key: str) -> float:
    values = []
    for item in items:
        try:
            values.append(min(5.0, max(1.0, float(item.get(key, 1)))))
        except (TypeError, ValueError):
            values.append(1.0)
    return sum(values) / len(values) if values else 1.0


def score_action(action: dict) -> dict:
    frictions = action.get("frictions") or []
    components = {
        "frequency": _avg(frictions, "frequency"),
        "severity": _avg(frictions, "severity"),
        "willingness": _avg(frictions, "willingness"),
        "low_complexity": 6 - _avg(frictions, "complexity"),
        "clarity": _avg(frictions, "clarity"),
        "difference": _avg(frictions, "difference"),
        "cross_platform_evidence": _avg(frictions, "cross_platform_evidence"),
        "risk_safety": 6 - _avg(frictions, "compliance_risk"),
    }
    raw = sum(WEIGHTS[key] * components[key] / 5 for key in WEIGHTS)
    severe_penalty = any(
        float(friction.get("complexity", 1)) >= 5
        or float(friction.get("compliance_risk", 1)) >= 5
        for friction in frictions
    )
    final_score = round(raw * 0.8 if severe_penalty else raw, 1)
    return {
        "action_id": action.get("action_id"),
        "action_name": action.get("name"),
        "action_score": final_score,
        "weight_total": sum(WEIGHTS.values()),
        "components": {key: round(value, 2) for key, value in components.items()},
        "opportunity_count": len(action.get("product_hypotheses") or []),
        "decision": "CAUTION",
        "decision_reason": "动作假设尚未完成 Amazon 需求、供应商报价和专利闸门验证",
    }


def merge_social_evidence(action_map: dict, social: dict) -> list[dict]:
    social_items = {str(item.get("id")): item for item in social.get("items", [])}
    output: list[dict] = []
    for action in action_map.get("actions", []):
        score = score_action(action)
        for hypothesis in action.get("product_hypotheses", []):
            requested_ids = [str(item) for item in hypothesis.get("evidence_ids", [])]
            bound_ids = [evidence_id for evidence_id in requested_ids if evidence_id in social_items]
            missing = []
            if not bound_ids:
                missing.append("social_evidence")
            output.append({
                "opportunity_id": f"{action.get('action_id')}:{hypothesis.get('name')}",
                "action_id": action.get("action_id"),
                "action_name": action.get("name"),
                "product_hypothesis": hypothesis.get("name"),
                "mechanism": hypothesis.get("mechanism"),
                "target_user": action_map.get("persona"),
                "evidence_ids": bound_ids,
                "social_evidence_count": len(bound_ids),
                "amazon_keywords": hypothesis.get("amazon_keywords", []),
                "competitor_asins": hypothesis.get("competitor_asins", []),
                "action_score": score["action_score"],
                "amazon_validation_status": "not_run",
                "decision": "CAUTION",
                "missing_data": missing,
            })
    return output


def render_action_report(opportunities: list[dict]) -> str:
    rows = "".join(
        f"<tr><td>{item.get('action_name','')}</td><td>{item.get('product_hypothesis','')}</td>"
        f"<td>{item.get('action_score','')}</td><td>{item.get('decision','')}</td>"
        f"<td>{', '.join(item.get('missing_data', [])) or '-'}</td></tr>"
        for item in opportunities
    )
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>动作机会图谱</title>
<style>body{{font:15px/1.6 -apple-system,BlinkMacSystemFont,sans-serif;max-width:1100px;margin:30px auto;padding:0 20px}}table{{width:100%;border-collapse:collapse}}td,th{{padding:9px;border-bottom:1px solid #ddd;text-align:left}}</style>
<h1>动作机会图谱</h1><p>动作先产生产品假设；没有 Amazon 需求、供应商报价和专利证据时，结论保持 CAUTION。</p>
<table><thead><tr><th>动作</th><th>产品假设</th><th>动作分</th><th>决策</th><th>缺口</th></tr></thead><tbody>{rows}</tbody></table></html>"""


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Action Opportunity Map")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "score", "report"):
        p = sub.add_parser(name)
        p.add_argument("--input", type=Path, required=True)
        if name != "validate":
            p.add_argument("--output", type=Path)
            p.add_argument("--html", type=Path)
    merge = sub.add_parser("merge-social")
    merge.add_argument("--action-map", type=Path, required=True)
    merge.add_argument("--social", type=Path, required=True)
    merge.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    data = json.loads(args.input.read_text(encoding="utf-8")) if hasattr(args, "input") else None
    if args.command == "validate":
        errors = validate_action_map(data)
        print(json.dumps({"errors": errors}, ensure_ascii=False))
        return 1 if errors else 0
    if args.command == "score":
        opportunities = []
        for action in data.get("actions", []):
            score = score_action(action)
            for hypothesis in action.get("product_hypotheses", []):
                opportunities.append({
                    "opportunity_id": f"{action.get('action_id')}:{hypothesis.get('name')}",
                    "action_id": action.get("action_id"),
                    "action_name": action.get("name"),
                    "product_hypothesis": hypothesis.get("name"),
                    "mechanism": hypothesis.get("mechanism"),
                    "action_score": score["action_score"],
                    "decision": score["decision"],
                    "amazon_validation_status": "not_run",
                    "missing_data": ["amazon_validation", "supplier_quote", "patent_check"],
                })
        target = args.output or (args.html.with_suffix(".json") if args.html else Path("action_opportunities.json"))
        _write_json(target, opportunities)
        print(str(target))
        return 0
    if args.command == "merge-social":
        action_map = json.loads(args.action_map.read_text(encoding="utf-8"))
        social = json.loads(args.social.read_text(encoding="utf-8"))
        opportunities = merge_social_evidence(action_map, social)
        _write_json(args.output, opportunities)
        print(str(args.output))
        return 0
    if args.command == "report":
        target = args.html or args.output or Path("action_opportunity_report.html")
        target.parent.mkdir(parents=True, exist_ok=True)
        if data and isinstance(data, dict) and "actions" in data:
            opportunities = merge_social_evidence(data, {"items": []})
        else:
            opportunities = data if isinstance(data, list) else []
        target.write_text(render_action_report(opportunities), encoding="utf-8")
        print(str(target))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
