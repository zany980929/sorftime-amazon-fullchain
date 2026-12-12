#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Research plan creation, approval and gate checks."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
from query_plan import build_query_plan  # noqa: E402


def _clean(value: Any) -> str:
    return str(value or "").strip()


def create_research_plan(
    research_goal: str,
    market: str = "US",
    scene_terms: list[str] | None = None,
    pain_terms: list[str] | None = None,
    subreddits: list[str] | None = None,
    time_window_days: int = 90,
    post_limit: int = 100,
) -> dict[str, Any]:
    plan = build_query_plan(research_goal, market, scene_terms or [], pain_terms or [])
    signature = f"{_clean(research_goal)}|{_clean(market)}|{time_window_days}|{post_limit}"
    return {
        "plan_id": hashlib.sha256(signature.encode("utf-8")).hexdigest()[:16],
        "research_goal": _clean(research_goal),
        "market": _clean(market) or "US",
        "scene_terms": scene_terms or [],
        "pain_terms": pain_terms or [],
        "subreddits": subreddits or [],
        "time_window_days": time_window_days,
        "post_limit": post_limit,
        "queries": plan["queries"],
        "approved": False,
        "approved_by": None,
        "approved_at": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_policy": {
            "paid_calls_require_explicit_cost_confirmation": True,
            "missing_url_author_root_must_downgrade": True,
            "no_silent_empty_report": True,
        },
    }


def validate_research_plan(plan: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not _clean(plan.get("research_goal")):
        errors.append("research_goal is required")
    if not isinstance(plan.get("queries"), list) or len(plan.get("queries", [])) < 3:
        errors.append("at least 3 queries are required")
    try:
        days = int(plan.get("time_window_days", 0))
        if days < 1 or days > 365:
            errors.append("time_window_days must be 1..365")
    except Exception:
        errors.append("time_window_days must be an integer")
    try:
        limit = int(plan.get("post_limit", 0))
        if limit < 10 or limit > 500:
            errors.append("post_limit must be 10..500")
    except Exception:
        errors.append("post_limit must be an integer")
    if not isinstance(plan.get("subreddits", []), list):
        errors.append("subreddits must be a list")
    return errors


def approve_research_plan(path: Path, approved_by: str = "user") -> dict[str, Any]:
    plan = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_research_plan(plan)
    if errors:
        raise ValueError("; ".join(errors))
    plan["approved"] = True
    plan["approved_by"] = _clean(approved_by) or "user"
    plan["approved_at"] = datetime.now(timezone.utc).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return plan


def plan_gate(plan: dict[str, Any], require_approved: bool = False) -> dict[str, Any]:
    errors = validate_research_plan(plan)
    if require_approved and not plan.get("approved"):
        errors.append("research plan approval is required")
    return {"status": "BLOCKED" if errors else ("APPROVED" if plan.get("approved") else "PENDING"), "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create, validate and approve a demand-radar research plan")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--goal", required=True)
    create.add_argument("--market", default="US")
    create.add_argument("--scene", action="append", default=[])
    create.add_argument("--pain", action="append", default=[])
    create.add_argument("--subreddit", action="append", default=[])
    create.add_argument("--time-window-days", type=int, default=90)
    create.add_argument("--post-limit", type=int, default=100)
    create.add_argument("--output", type=Path, required=True)
    validate = sub.add_parser("validate")
    validate.add_argument("--input", type=Path, required=True)
    approve = sub.add_parser("approve")
    approve.add_argument("--input", type=Path, required=True)
    approve.add_argument("--approved-by", default="user")
    gate = sub.add_parser("gate")
    gate.add_argument("--input", type=Path, required=True)
    gate.add_argument("--require-approved", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            plan = create_research_plan(args.goal, args.market, args.scene, args.pain, args.subreddit, args.time_window_days, args.post_limit)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps({"plan_id": plan["plan_id"], "output": str(args.output), "approved": plan["approved"]}, ensure_ascii=False))
        elif args.command == "validate":
            plan = json.loads(args.input.read_text(encoding="utf-8"))
            errors = validate_research_plan(plan)
            print(json.dumps({"errors": errors}, ensure_ascii=False, indent=2))
            return 1 if errors else 0
        elif args.command == "approve":
            plan = approve_research_plan(args.input, args.approved_by)
            print(json.dumps({"plan_id": plan["plan_id"], "approved": True, "approved_by": plan["approved_by"]}, ensure_ascii=False))
        else:
            plan = json.loads(args.input.read_text(encoding="utf-8"))
            result = plan_gate(plan, args.require_approved)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 1 if result["status"] == "BLOCKED" else 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
