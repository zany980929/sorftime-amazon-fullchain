#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scalable category router and action-pack builder.

Human-curated packs are used as overrides; every top-level category can be
generated from the universal action library. No category is silently mapped to a
specialized pack without a registry entry.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any

REF = Path(__file__).resolve().parent.parent / "references"
REGISTRY_PATH = REF / "category-registry.json"
UNIVERSAL_PATH = REF / "universal-actions.json"
OVERRIDE_DIR = REF / "category-packs"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_registry() -> dict:
    return load_json(REGISTRY_PATH)


def load_universal() -> dict:
    return load_json(UNIVERSAL_PATH)


def resolve_category(text: str) -> dict:
    raw = " ".join(str(text or "").lower().split())
    registry = load_registry()
    candidates = []
    for key, item in registry.get("categories", {}).items():
        names = [key, item.get("label", ""), *(item.get("aliases") or [])]
        for name in names:
            n = str(name).lower().strip()
            if n and (n == raw or n in raw):
                candidates.append((len(n), key, item))
    if candidates:
        _, key, item = max(candidates, key=lambda x: x[0])
        return {"key": key, **item}
    generic = registry["categories"]["generic"]
    return {"key": "generic", **generic}


def _focus_names(item: dict, universal: dict) -> list[tuple[str, str]]:
    # Prefer explicit category focus actions, then use keyword seeds as concrete
    # action variants until the target count is reached.
    names = []
    for raw in item.get("focus_actions") or []:
        if raw in universal.get("actions", {}):
            names.append((raw, universal["actions"][raw]["name"]))
        elif raw not in {n for _, n in names}:
            names.append((raw, raw))
    for keyword in item.get("keyword_seeds") or []:
        k = str(keyword).strip()
        for suffix in ("选择/比较", "准备/收纳", "使用/维护"):
            value = f"{k} · {suffix}"
            if value not in {n for _, n in names}:
                names.append((f"kw:{k}:{suffix}", value))
    return names


def build_category_pack(category: str, target_count: int = 30) -> dict:
    item = resolve_category(category)
    route = item.get("route") or item["key"]
    universal = load_universal()["actions"]
    focus = _focus_names(item, {"actions": universal})
    # A deterministic mix: universal actions first, then focused actions.
    chosen = [(key, value["name"]) for key, value in universal.items()]
    for key, name in focus:
        if len(chosen) >= target_count:
            break
        if name not in {n for _, n in chosen}:
            chosen.append((key, name))
    # Fill any remainder with explicit route variants, never duplicate IDs.
    fillers = []
    keywords = item.get("keyword_seeds") or [item.get("label", route)]
    while len(chosen) < target_count:
        keyword = keywords[len(chosen) % len(keywords)]
        name = f"{keyword} · 场景动作 {len(chosen)+1}"
        if name not in {n for _, n in chosen}:
            chosen.append((f"fill:{len(chosen)}", name))
    actions = []
    for i, (key, name) in enumerate(chosen[:target_count], 1):
        base = universal.get(key) or {
            "goal": f"完成 {name}",
            "objects": [],
            "frictions": ["信息不足", "操作步骤复杂"],
            "keywords": item.get("keyword_seeds", []),
        }
        actions.append({
            "action_id": f"{route.upper()}-{i:03d}",
            "name": name,
            "sequence": i,
            "category": route,
            "goal": base.get("goal", f"完成 {name}"),
            "depends_on": [f"{route.upper()}-{i-1:03d}"] if i > 1 else [],
            "parallel_with": [],
            "optional": False,
            "retryable": True,
            "loop_back_to": None,
            "preconditions": [],
            "objects": base.get("objects", []),
            "persona_refs": [],
            "constraints": [],
            "success_condition": base.get("goal", f"完成 {name}"),
            "frictions": [{
                "friction_id": f"{route.upper()}-F{i:03d}",
                "type": "environmental",
                "description": friction,
                "persona_refs": [],
                "frequency": 3,
                "severity": 3,
                "willingness": 3,
                "complexity": 3,
                "clarity": 3,
                "difference": 3,
                "cross_platform_evidence": 1,
                "compliance_risk": 1,
                "evidence_level": "hypothesis",
                "evidence_refs": [],
                "workarounds": [],
                "opportunities": [{
                    "opportunity_id": f"{route.upper()}-O{i:03d}",
                    "name": f"{name} 的机会假设",
                    "mechanism": "降低动作摩擦或减少补偿行为",
                    "feature": "待通过评论/访谈/样品验证",
                    "why_now": "类目动作包初始假设，不是已证实需求",
                    "risk": ["需要真实证据"],
                    "amazon_keywords": base.get("keywords", []),
                    "competitor_asins": [],
                    "supplier_questions": ["尺寸", "材料", "包装"],
                    "patent_questions": ["外观", "结构"],
                    "sample_tests": ["动作可用性测试"],
                    "evidence_level": "hypothesis",
                    "evidence_refs": [],
                }],
            } for friction in (base.get("frictions") or ["动作摩擦"])[:1]],
        })
    return {
        "schema_version": "amz-action-pack-v1",
        "category_key": item["key"],
        "category_label": item.get("label", ""),
        "route": route,
        "priority": item.get("priority", "physical"),
        "personas": item.get("aliases", []),
        "objects": sorted({obj for a in actions for obj in (a.get("objects") or [])}),
        "focus_actions": item.get("focus_actions", []),
        "keyword_seeds": item.get("keyword_seeds", []),
        "supplier_questions": ["尺寸", "材料", "包装", "清洁/维护"],
        "compliance_risks": item.get("compliance_risks", []),
        "actions": actions,
        "note": "Generated action pack: hypotheses must be replaced by observed evidence before SAMPLE.",
    }



def build_action_graph(category: str, target_count: int = 30) -> dict:
    pack = build_category_pack(category, target_count)
    return {
        "schema_version": "amz-action-graph-v1",
        "scenario_id": f"CATEGORY-{pack['route'].upper()}",
        "scenario": f"{pack['category_label']} · 通用动作图谱",
        "environment": "从类目路由生成，需补充真实场景和证据",
        "trigger": "用户开始完成该类目任务",
        "personas": [{"persona_id":"P1","name":pack['category_label'],"constraints":[],"skill_level":"unknown"}],
        "evidence": [],
        "nodes": pack["actions"],
        "generated_from": "category_pack",
        "note": "GENERATED_HYPOTHESIS：只有补充 OBSERVED 证据后才可进入 SAMPLE",
    }

def validate_pack(pack: dict, target_count: int = 30) -> list[str]:
    errors = []
    actions = pack.get("actions") or []
    if len(actions) != target_count:
        errors.append(f"expected {target_count} actions, got {len(actions)}")
    ids = [a.get("action_id") for a in actions]
    if len(ids) != len(set(ids)):
        errors.append("action_id must be unique")
    if any(not a.get("name") or not a.get("goal") for a in actions):
        errors.append("every action needs name and goal")
    return errors


def validate_all(target_count: int = 30) -> dict:
    registry = load_registry()["categories"]
    results = []
    for key in registry:
        pack = build_category_pack(key, target_count)
        errors = validate_pack(pack, target_count)
        results.append({"category": key, "route": pack["route"], "actions": len(pack["actions"]), "status": "PASS" if not errors else "FAIL", "errors": errors})
    failed = [x for x in results if x["status"] != "PASS"]
    return {"schema_version": "amz-category-coverage-v1", "categories": len(results), "passed": len(results)-len(failed), "failed": len(failed), "status": "READY" if not failed else "BLOCKED", "results": results}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Amazon category registry and dynamic action-pack builder")
    sub = parser.add_subparsers(dest="command", required=True)
    p_list = sub.add_parser("list")
    p_build = sub.add_parser("build"); p_build.add_argument("--category", required=True); p_build.add_argument("--output", type=Path); p_build.add_argument("--count", type=int, default=30)
    p_graph = sub.add_parser("build-graph"); p_graph.add_argument("--category", required=True); p_graph.add_argument("--output", type=Path); p_graph.add_argument("--count", type=int, default=30)
    p_all = sub.add_parser("validate-all"); p_all.add_argument("--output", type=Path); p_all.add_argument("--count", type=int, default=30)
    p_cov = sub.add_parser("coverage")
    args = parser.parse_args(argv)
    if args.command == "list":
        print(json.dumps(load_registry(), ensure_ascii=False, indent=2)); return 0
    if args.command == "build":
        pack = build_category_pack(args.category, args.count); text = json.dumps(pack, ensure_ascii=False, indent=2)
        if args.output: args.output.parent.mkdir(parents=True, exist_ok=True); args.output.write_text(text+"\n", encoding="utf-8"); print(args.output)
        else: print(text)
        return 0 if not validate_pack(pack, args.count) else 2
    if args.command == "build-graph":
        graph = build_action_graph(args.category, args.count); text = json.dumps(graph, ensure_ascii=False, indent=2)
        if args.output: args.output.parent.mkdir(parents=True, exist_ok=True); args.output.write_text(text+"\n", encoding="utf-8"); print(args.output)
        else: print(text)
        return 0
    if args.command == "validate-all":
        result = validate_all(args.count); text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output: args.output.parent.mkdir(parents=True, exist_ok=True); args.output.write_text(text+"\n", encoding="utf-8"); print(args.output)
        else: print(text)
        return 0 if result["status"] == "READY" else 2
    print(json.dumps({"categories": len(load_registry()["categories"]), "universal_actions": len(load_universal()["actions"])}, ensure_ascii=False, indent=2)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
