#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dynamic skill routing and hard-stop policy for Amazon tasks.

Routing prevents "19 skills always run". Simple tasks get one skill; composed
tasks get only adjacent capabilities; selection/fullchain tasks are staged and
stop before downstream credit spend when a hard gate fails.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DEFAULT_POLICY_PATH = HERE.parent / "references" / "routing-policy.json"


def load_policy(path: Path | None = None) -> dict:
    return json.loads((path or DEFAULT_POLICY_PATH).read_text(encoding="utf-8"))


def _gate_stage(gate: str, policy: dict) -> str | None:
    text = str(gate or "").upper()
    for stage, prefixes in (policy.get("hard_gate_prefixes") or {}).items():
        if any(text == p.upper() or text.startswith(p.upper()) for p in prefixes):
            return str(stage)
    return None


def _stage_key(stage: str) -> tuple[int, int]:
    parts = str(stage).split(".")
    return (int(parts[0][1:]) if parts[0].startswith("G") and parts[0][1:].isdigit() else 99,
            int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0)


def route_request(request: dict, policy: dict | None = None) -> dict:
    policy = policy or load_policy()
    task_type = str(request.get("task_type") or "unknown").strip().lower()
    profiles = policy.get("profiles") or {}
    profile_name = task_type if task_type in profiles else policy.get("default_profile", "minimal")
    profile = profiles.get(profile_name) or profiles["minimal"]
    skills = [dict(x) for x in profile.get("skills") or []]
    estimated = float(profile.get("estimated_credits") or 0)
    budget = request.get("budget_credits")
    budget_value = None if budget in (None, "") else float(budget)
    failed = [str(x) for x in request.get("failed_gates") or [] if str(x).strip()]
    gate_hits = [(gate, _gate_stage(gate, policy)) for gate in failed]
    gate_hits = [(gate, stage) for gate, stage in gate_hits if stage]

    result = {
        "schema_version": "amz-routing-decision-v1",
        "task_type": task_type,
        "profile": profile_name,
        "mode": profile.get("mode", "COMPOSED"),
        "estimated_credits": estimated,
        "budget_credits": budget_value,
        "all_skills_invoked": False,
        "selected_skills": [x["name"] for x in skills],
        "skills": skills,
        "stages": sorted({x["stage"] for x in skills}, key=_stage_key),
        "unselected_package_skills": 19 - len(skills),
        "can_continue": True,
        "hard_stop_policy": "任一硬闸门失败时停止该阶段及后续高成本调用；不得为了跑完全链路而跳过闸门。",
    }

    if budget_value is not None and budget_value < estimated:
        result.update({
            "status": "BLOCKED_BUDGET",
            "can_continue": False,
            "selected_skills": [],
            "skills": [],
            "stages": [],
            "message": f"路由估算 {estimated:g} Credits，高于可用预算 {budget_value:g}；未发起任何调用。",
        })
        return result

    if gate_hits:
        gate, stage = sorted(gate_hits, key=lambda x: _stage_key(x[1]))[0]
        cutoff = _stage_key(stage)
        remaining = [x for x in skills if _stage_key(x["stage"]) <= cutoff]
        downstream = [x for x in skills if _stage_key(x["stage"]) > cutoff]
        result.update({
            "status": "STOPPED_BY_GATE",
            "can_continue": False,
            "selected_skills": [x["name"] for x in remaining],
            "skills": remaining,
            "stages": sorted({x["stage"] for x in remaining}, key=_stage_key),
            "remaining_skills": [x["name"] for x in remaining],
            "blocked_skills": [x["name"] for x in downstream],
            "stop": {
                "gate": stage,
                "failed_gate": gate,
                "reason": f"{gate} 触发硬闸门；{stage} 之后的供应链、利润、Listing、广告与监控动作停止。",
            },
        })
        return result

    if profile_name == "minimal" and task_type not in profiles:
        result.update({
            "status": "CAUTION_MINIMAL_ROUTE",
            "message": "未知任务类型，只使用最小只读数据路由；先澄清目标再扩展 Skill。",
        })
    else:
        result.update({"status": "READY", "message": "路由通过；按阶段执行，每阶段出口仍需 evidence。"})
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Route an Amazon task to only relevant skills")
    parser.add_argument("--input", type=Path, required=True, help="request JSON")
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    request = json.loads(args.input.read_text(encoding="utf-8"))
    result = route_request(request, load_policy(args.policy) if args.policy else None)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True); args.output.write_text(text, encoding="utf-8"); print(args.output)
    else:
        print(text)
    return 0 if result["status"] in {"READY", "CAUTION_MINIMAL_ROUTE"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
