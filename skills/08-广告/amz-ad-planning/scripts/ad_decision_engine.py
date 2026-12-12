#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic Amazon ad decision engine.

The engine reads a rule catalog (90 rules), validates the data contract, evaluates
generic conditions, and returns recommendation-only actions. It never changes
Amazon Ads. Missing data blocks bid actions rather than inventing a decision.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CATALOG_PATH = ROOT / "references" / "ad-rules.json"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

PRIORITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "P4": 4}
DATA_ACTIONS = {"collect_data", "collect_rank_data", "refresh_data", "resolve_metrics", "set_target_acos", "set_breakeven_acos", "set_budget", "set_stage", "set_business_profile", "check_inventory"}
DOMAIN = {
    "collect_data": "data", "collect_rank_data": "data", "refresh_data": "data",
    "resolve_metrics": "data", "set_target_acos": "data", "set_breakeven_acos": "data",
    "set_budget": "data", "set_stage": "data", "set_business_profile": "data", "check_inventory": "data",
    "raise_bid": "bid", "lower_bid": "bid", "hold": "bid", "raise_placement": "bid", "lower_placement": "bid",
    "increase_budget": "budget", "decrease_budget": "budget", "stop_campaign": "budget", "scale_campaign": "budget",
    "negate_exact": "search", "negate_phrase": "search", "harvest_exact": "search", "protect_exact": "search",
    "optimize_listing": "conversion", "optimize_image": "conversion", "optimize_price": "conversion",
    "review_plan": "conversion", "build_a_plus": "conversion", "add_video": "conversion", "optimize_profit": "conversion",
    "investigate_rank_drop": "investigation", "investigate_data": "investigation",
}
CONFLICT_GROUPS = {
    "bid": {"raise_bid", "lower_bid", "raise_placement", "lower_placement"},
    "budget": {"increase_budget", "decrease_budget", "stop_campaign", "scale_campaign"},
    "search": {"negate_exact", "negate_phrase", "harvest_exact", "protect_exact"},
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_catalog(path: Path | None = None) -> dict:
    return _read(path or CATALOG_PATH)


def validate_catalog(catalog: dict) -> list[str]:
    errors = []
    rules = catalog.get("rules") or []
    if not isinstance(rules, list) or not rules:
        return ["rules must be a non-empty list"]
    ids = [r.get("rule_id") for r in rules]
    if len(ids) != len(set(ids)):
        errors.append("rule_id must be unique")
    for i, rule in enumerate(rules):
        for key in ("rule_id", "group", "title", "priority", "condition", "action_type", "action", "requires", "stop_condition"):
            if not rule.get(key):
                errors.append(f"rules[{i}] missing {key}")
        if rule.get("priority") not in PRIORITY_RANK:
            errors.append(f"{rule.get('rule_id')} invalid priority")
        if not isinstance(rule.get("condition"), dict):
            errors.append(f"{rule.get('rule_id')} condition must be object")
    return errors


def _normalize(text: Any) -> str:
    return " ".join(str(text or "").lower().split())


def _get(context: dict, field: str) -> Any:
    value: Any = context
    for part in field.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _resolve(value: Any, context: dict) -> Any:
    if isinstance(value, str) and value.startswith("$"):
        return _get(context, value[1:])
    return value


def _condition(condition: dict, context: dict) -> bool:
    if not isinstance(condition, dict):
        return False
    if "all" in condition:
        return all(_condition(c, context) for c in condition["all"])
    if "any" in condition:
        return any(_condition(c, context) for c in condition["any"])
    if "not" in condition:
        return not _condition(condition["not"], context)
    field = str(condition.get("field") or "")
    op = str(condition.get("op") or "")
    actual = _get(context, field)
    expected = _resolve(condition.get("value"), context)
    if op == "missing":
        return actual in (None, "", [], {})
    if op == "exists":
        return actual not in (None, "", [], {})
    if op == "truthy":
        return bool(actual)
    if op == "falsy":
        return not bool(actual)
    if op == "eq":
        return actual == expected
    if op == "neq":
        return actual != expected
    if op == "in":
        return actual in (expected or [])
    if op == "contains":
        return str(expected).lower() in str(actual).lower() if actual is not None else False
    left_num, right_num = _number(actual), _number(expected)
    if left_num is not None and right_num is not None:
        if op == "gt": return left_num > right_num
        if op == "gte": return left_num >= right_num
        if op == "lt": return left_num < right_num
        if op == "lte": return left_num <= right_num
    if isinstance(actual, str) and isinstance(expected, str):
        if op == "gt": return actual > expected
        if op == "gte": return actual >= expected
        if op == "lt": return actual < expected
        if op == "lte": return actual <= expected
    return False


def _prepare_context(raw: dict) -> dict:
    ctx = json.loads(json.dumps(raw, ensure_ascii=False, default=str))
    as_of = str(ctx.get("as_of") or "")[:10]
    try:
        today = date.fromisoformat(as_of)
        ctx["data_age_days"] = max(0, (datetime.now(timezone.utc).date() - today).days)
    except ValueError:
        ctx["data_age_days"] = None
    if _number(ctx.get("daily_budget")) and _number(ctx.get("spend_today")) is not None:
        budget = _number(ctx.get("daily_budget"))
        ctx["spend_pacing"] = (_number(ctx.get("spend_today")) or 0) / budget if budget else None
    rows = ctx.get("search_term_rows") or []
    ctx["search_term_row_count"] = len(rows) if isinstance(rows, list) else 0
    # term/root aggregates; only observed aggregates, no invented value.
    groups: dict[str, list[dict]] = {}
    exact: dict[str, dict] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        term = _normalize(row.get("search_term") or row.get("term"))
        if not term:
            continue
        root_words = re.findall(r"[a-z0-9]+", term)
        root = " ".join(root_words[:2]) if len(root_words) >= 2 else (root_words[0] if root_words else term)
        groups.setdefault(root, []).append(row)
        exact[term] = row
    ctx["_term_groups"] = groups
    ctx["_exact_terms"] = exact
    snapshots = ctx.get("keyword_snapshots") or []
    # Do not mutate user input; derived values are explicit in each snapshot.
    prepared = []
    for snap in snapshots if isinstance(snapshots, list) else []:
        if not isinstance(snap, dict):
            continue
        s = dict(snap)
        s["acos"] = s.get("acos") if s.get("acos") is not None else ((_number(s.get("spend")) or 0) / _number(s.get("sales")) if _number(s.get("sales")) else None)
        s["cvr"] = s.get("cvr") if s.get("cvr") is not None else ((_number(s.get("orders")) or 0) / _number(s.get("clicks")) if _number(s.get("clicks")) else None)
        s["rank_change"] = s.get("rank_change") if s.get("rank_change") is not None else ((_number(s.get("current_rank")) - _number(s.get("previous_rank"))) if _number(s.get("current_rank")) is not None and _number(s.get("previous_rank")) is not None else None)
        s["natural_clicks_change"] = s.get("natural_clicks_change") if s.get("natural_clicks_change") is not None else ((_number(s.get("natural_clicks")) - _number(s.get("previous_natural_clicks"))) if _number(s.get("natural_clicks")) is not None and _number(s.get("previous_natural_clicks")) is not None else None)
        term = _normalize(s.get("keyword"))
        s["search_term"] = term
        row = exact.get(term, {})
        s["_term_row"] = row
        s["root_clicks"] = s.get("root_clicks") if s.get("root_clicks") is not None else sum(_number(x.get("clicks")) or 0 for x in groups.get(term, []))
        s["root_orders"] = s.get("root_orders") if s.get("root_orders") is not None else sum(_number(x.get("orders")) or 0 for x in groups.get(term, []))
        s["long_tail"] = len(re.findall(r"[a-z0-9]+", term)) >= 3
        s["free_intent"] = any(x in term for x in ("free", "cheap", "clearance"))
        prepared.append(s)
    ctx["keyword_snapshots"] = prepared
    return ctx


def _rule_actions(catalog: dict, context: dict) -> tuple[list[dict], list[dict]]:
    triggered, skipped = [], []
    for rule in catalog.get("rules", []):
        scope = rule.get("scope", "global")
        candidates = context.get("keyword_snapshots", []) if scope == "keyword" else [None]
        for snapshot in candidates:
            eval_ctx = dict(context)
            if snapshot is not None:
                eval_ctx["keyword"] = snapshot
            if _condition(rule.get("condition") or {}, eval_ctx):
                action = {
                    "rule_id": rule["rule_id"], "group": rule["group"], "title": rule["title"],
                    "priority": rule["priority"], "action_type": rule["action_type"], "action": rule["action"],
                    "reason": rule.get("reason") or rule["title"], "requires": rule.get("requires", []),
                    "stop_condition": rule.get("stop_condition"), "scope": scope,
                    "keyword": snapshot.get("keyword") if snapshot else None,
                }
                triggered.append(action)
            else:
                skipped.append({"rule_id": rule["rule_id"], "reason": "condition_not_met"})
    return triggered, skipped


def _resolve_conflicts(actions: list[dict]) -> list[dict]:
    by_domain: dict[str, list[dict]] = {}
    for action in actions:
        domain = DOMAIN.get(action["action_type"], "other")
        by_domain.setdefault(domain, []).append(action)
    result: list[dict] = []
    for domain, group in by_domain.items():
        conflict_set = CONFLICT_GROUPS.get(domain)
        types = {a["action_type"] for a in group}
        if conflict_set and len(types & conflict_set) > 1:
            priorities = sorted({a["priority"] for a in group}, key=lambda p: PRIORITY_RANK.get(p, 9))
            result.append({
                "rule_id": "CONFLICT-" + domain.upper(), "group": "CONFLICT", "title": f"{domain} 动作冲突",
                "priority": priorities[0], "action_type": "hold", "action": "暂停该域动作，人工复盘",
                "reason": "同一域出现互斥动作：" + ", ".join(sorted(types & conflict_set)),
                "requires": ["人工复核"], "stop_condition": "冲突解除后重新评估",
                "scope": "global", "keyword": None, "conflict_actions": [a["rule_id"] for a in group],
            })
        elif group:
            result.extend(group)
    result.sort(key=lambda x: (PRIORITY_RANK.get(x["priority"], 9), x["rule_id"]))
    return result


def _apply_calibration_gate(actions: list[dict], calibration: dict | None) -> list[dict]:
    if not isinstance(calibration, dict):
        return actions
    calibration_status = str(calibration.get("status") or "").upper()
    if calibration_status not in {"BLOCKED", "DEGRADED"}:
        return actions
    mutation_domains = {"bid", "budget", "search"}
    kept = [a for a in actions if DOMAIN.get(a.get("action_type"), "other") not in mutation_domains]
    held = [a for a in actions if DOMAIN.get(a.get("action_type"), "other") in mutation_domains]
    if held:
        kept.append({
            "rule_id": "CALIBRATION-GATE",
            "group": "DQ",
            "title": "STR 校准未通过，冻结竞价/预算/否词动作",
            "priority": "P0" if calibration_status == "BLOCKED" else "P1",
            "action_type": "hold",
            "action": "保留诊断动作，暂不执行竞价、预算或搜索词变更",
            "reason": f"STR 校准状态为 {calibration_status}，规则输出与回归标签不一致；先复核数据口径和阈值。",
            "requires": ["真实 STR", "回归标签", "人工复核"],
            "stop_condition": "校准恢复 CALIBRATED 或确认 UNLABELED 方案可接受后重新评估",
            "scope": "global",
            "keyword": None,
            "held_rules": [a.get("rule_id") for a in held],
        })
    return sorted(kept, key=lambda x: (PRIORITY_RANK.get(x["priority"], 9), x["rule_id"]))


def decide(raw: dict, catalog: dict | None = None, calibration: dict | None = None) -> dict:
    catalog = catalog or load_catalog()
    errors = validate_catalog(catalog)
    if errors:
        return {"status": "BLOCKED", "execution_mode": "RECOMMEND_ONLY", "errors": errors, "actions": [], "role_views": _role_views([])}
    context = _prepare_context(raw)
    actions, skipped = _rule_actions(catalog, context)
    actions = _resolve_conflicts(actions)
    actions = _apply_calibration_gate(actions, calibration)
    calibration_status = str((calibration or {}).get("status") or "NOT_PROVIDED").upper()
    p0_data = [a for a in actions if a["priority"] == "P0" and a["action_type"] in DATA_ACTIONS]
    p1_data = [a for a in actions if a["priority"] == "P1" and a["action_type"] in DATA_ACTIONS]
    if p0_data or calibration_status == "BLOCKED":
        status = "BLOCKED"
    elif p1_data or calibration_status == "DEGRADED":
        status = "DEGRADED"
    elif actions:
        status = "READY"
    else:
        status = "NO_ACTION"
    return {
        "schema_version": "amz-ad-decision-v1",
        "status": status,
        "execution_mode": "RECOMMEND_ONLY",
        "context": {
            "business_profile": context.get("business_profile"),
            "product_stage": context.get("product_stage"),
            "target_acos": context.get("target_acos"),
            "breakeven_acos": context.get("breakeven_acos"),
            "data_age_days": context.get("data_age_days"),
            "search_term_row_count": context.get("search_term_row_count"),
            "keyword_count": len(context.get("keyword_snapshots") or []),
            "calibration_status": calibration_status,
        },
        "actions": actions,
        "rules_triggered": len(actions),
        "rules_skipped": len(skipped),
        "guardrails": [
            "没有 Search Term Report 和自然位时间序列时不得自动调竞价",
            "P0 风险优先，任何动作不得造成断货/合规/账号风险",
            "同一域冲突输出 HOLD，不自动执行",
            "精铺/精品共用规则，阈值由 business_profile 决定",
        ],
        "role_views": _role_views(actions),
    }


def _role_views(actions: list[dict]) -> dict:
    seller_actions = [a for a in actions if a["action_type"] not in DATA_ACTIONS]
    developer_actions = [a for a in actions if a["group"] in {"CV", "LIFE", "BIZ"}]
    pm_actions = [a for a in actions if a["priority"] in {"P0", "P1", "P2"}]
    return {
        "seller": {"action_queue": seller_actions, "focus": "本周预算/竞价/否词/Listing 动作"},
        "developer": {"validation_tasks": developer_actions, "focus": "动作缺口、Listing/产品验证、样品测试"},
        "product_manager": {"decision_actions": pm_actions, "focus": "机会优先级、风险、Go/No-Go"},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Amazon ad decision engine (90-rule catalog)")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--calibration", type=Path, help="ad_calibration.py 输出；DEGRADED/BLOCKED 会冻结竞价/预算/否词动作")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    calibration = _read(args.calibration) if args.calibration else None
    result = decide(_read(args.input), load_catalog(args.catalog) if args.catalog else None, calibration)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    if args.json or not args.output:
        print(payload)
    else:
        print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
