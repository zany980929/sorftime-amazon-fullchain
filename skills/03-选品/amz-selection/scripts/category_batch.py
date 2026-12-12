#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Full-category batch plan, checkpoint merge and explicit coverage report.

The plan is not market evidence. It creates discovery slots for each registered
category. A slot becomes observed only when a real product payload is attached.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REF = HERE.parent / "references"
REGISTRY_PATH = REF / "category-registry.json"


def _registry() -> dict:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def _subcategory_seeds(category: dict, count: int) -> list[dict]:
    seeds = [str(x).strip() for x in category.get("keyword_seeds") or [] if str(x).strip()]
    result = []
    for index in range(count):
        if index < len(seeds):
            result.append({"query": seeds[index], "verified": False, "basis": "registry_keyword_seed"})
        else:
            result.append({"query": f"{category.get('label', category.get('key', 'category'))} 子类待发现 {index + 1}", "verified": False, "basis": "discovery_placeholder"})
    return result


def build_plan(batch_id: str, as_of: str, top_subcategories: int = 3, asins_per_subcategory: int = 3) -> dict:
    if top_subcategories <= 0 or asins_per_subcategory <= 0:
        raise ValueError("top_subcategories 和 asins_per_subcategory 必须为正整数")
    registry = _registry()
    categories = registry.get("categories") or {}
    tasks = []
    category_rows = []
    for key, category in categories.items():
        route = category.get("route") or key
        subs = _subcategory_seeds(category, top_subcategories)
        category_rows.append({
            "category_key": key,
            "category_label": category.get("label", key),
            "route": route,
            "subcategory_slots": subs,
            "note": "子类槽位来自 registry 关键词种子；是否 Top 3 必须通过真实子类搜索确认。",
        })
        for sub_index, sub in enumerate(subs, 1):
            for asin_slot in range(1, asins_per_subcategory + 1):
                task_id = f"{batch_id}:{key}:S{sub_index}:A{asin_slot}"
                tasks.append({
                    "task_id": task_id,
                    "category_key": key,
                    "category_label": category.get("label", key),
                    "route": route,
                    "subcategory_index": sub_index,
                    "subcategory_query": sub["query"],
                    "subcategory_verified": sub["verified"],
                    "subcategory_basis": sub["basis"],
                    "asin_slot": asin_slot,
                    "asin": None,
                    "discovery_required": True,
                    "status": "PLANNED",
                    "required_evidence": ["category_or_child_node", "product_search_page", "product_detail", "action_graph_input"],
                    "observed_evidence": [],
                    "missing": ["real_subcategory_verification", "asin_discovery", "product_detail"],
                })
    return {
        "schema_version": "amz-category-batch-plan-v1",
        "batch_id": batch_id,
        "as_of": as_of,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "PLANNED",
        "claim_boundary": "31 类目路由覆盖只证明计划可生成；未获得真实商品数据前不得称为全类目实跑完成。",
        "summary": {
            "categories": len(categories),
            "subcategory_slots_per_category": top_subcategories,
            "asins_per_subcategory": asins_per_subcategory,
            "tasks": len(tasks),
            "observed": 0,
            "missing": len(tasks),
        },
        "categories": category_rows,
        "tasks": tasks,
    }


def estimate_credits(plan: dict, cost_model: dict) -> dict:
    discovery = max(0.0, float(cost_model.get("discovery", 0) or 0))
    detail = max(0.0, float(cost_model.get("product_detail", 0) or 0))
    calls = max(1, int(cost_model.get("calls_per_asin", 1) or 1))
    categories = len(plan.get("categories") or [])
    subcats = sum(len(c.get("subcategory_slots") or []) for c in plan.get("categories") or [])
    tasks = len(plan.get("tasks") or [])
    base = subcats * discovery + tasks * detail * calls
    return {
        "schema_version": "amz-category-batch-cost-v1",
        "status": "ESTIMATE_ONLY",
        "cost_model": {"discovery": discovery, "product_detail": detail, "calls_per_asin": calls},
        "categories": categories,
        "subcategory_slots": subcats,
        "asin_slots": tasks,
        "credits_base": round(base, 2),
        "credits_min": round(base * 0.8, 2),
        "credits_max": round(base * 1.2, 2),
        "note": "基于用户提供 cost_model 的预算区间，不是实际扣点承诺；真实消耗以 Sorftime 账户记录为准。",
    }


def merge_results(plan: dict, results: list[dict]) -> dict:
    by_id = {x.get("task_id"): x for x in results if isinstance(x, dict)}
    rows = []
    counts = {"OBSERVED": 0, "BLOCKED": 0, "SKIPPED": 0, "ERROR": 0, "PLANNED": 0}
    for task in plan.get("tasks") or []:
        result = by_id.get(task["task_id"], {})
        status = str(result.get("status") or "PLANNED").upper()
        if status not in counts:
            status = "ERROR"
        if status == "OBSERVED" and not result.get("evidence"):
            status = "BLOCKED"
            result = dict(result, reason="status=OBSERVED 但缺少 evidence，降级为 BLOCKED")
        merged = dict(task)
        merged.update({
            "status": status,
            "asin": result.get("asin") or None,
            "observed_evidence": result.get("evidence") or [],
            "reason": result.get("reason"),
            "missing": [] if status == "OBSERVED" else (task.get("missing") or []) + ([result.get("reason")] if result.get("reason") else []),
        })
        counts[status] += 1
        rows.append(merged)
    total = len(rows)
    observed = counts["OBSERVED"]
    blocked_like = counts["BLOCKED"] + counts["ERROR"]
    if total and observed == total:
        status = "READY"
    elif total and observed == 0 and blocked_like == total:
        status = "BLOCKED"
    elif observed == 0 and counts["PLANNED"] == total:
        status = "PLANNED"
    else:
        status = "PARTIAL"
    return {
        "schema_version": "amz-category-batch-result-v1",
        "batch_id": plan.get("batch_id"),
        "as_of": plan.get("as_of"),
        "status": status,
        "summary": {
            "tasks": total,
            "observed": observed,
            "blocked": counts["BLOCKED"],
            "skipped": counts["SKIPPED"],
            "error": counts["ERROR"],
            "planned": counts["PLANNED"],
            "missing": total - observed,
            "observed_pct": round(100 * observed / total, 2) if total else 0.0,
        },
        "claim_boundary": "只有 OBSERVED 且有 evidence 的任务计入覆盖；PLANNED/SKIPPED/BLOCKED/ERROR 都不算完成。",
        "tasks": rows,
    }


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Amazon full-category batch planner and coverage merger")
    sub = parser.add_subparsers(dest="command", required=True)
    p_plan = sub.add_parser("plan")
    p_plan.add_argument("--batch-id", default="category-batch")
    p_plan.add_argument("--as-of", default=datetime.now(timezone.utc).date().isoformat())
    p_plan.add_argument("--subcategories", type=int, default=3)
    p_plan.add_argument("--asins", type=int, default=3)
    p_plan.add_argument("--output", type=Path, required=True)
    p_merge = sub.add_parser("merge")
    p_merge.add_argument("--plan", type=Path, required=True)
    p_merge.add_argument("--results", type=Path, required=True)
    p_merge.add_argument("--output", type=Path, required=True)
    p_cost = sub.add_parser("estimate-cost")
    p_cost.add_argument("--plan", type=Path, required=True)
    p_cost.add_argument("--cost-model", type=Path, required=True)
    p_cost.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "plan":
        result = build_plan(args.batch_id, args.as_of, args.subcategories, args.asins)
    elif args.command == "merge":
        result = merge_results(_read(args.plan), _read(args.results))
    else:
        result = estimate_credits(_read(args.plan), _read(args.cost_model))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
