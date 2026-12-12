#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Job Map validation and Opportunity Score calculation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _int_1_10(value: Any) -> bool:
    return isinstance(value, int) and 1 <= value <= 10


def validate_job_map(job_map: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(job_map, dict):
        return ["job_map must be an object"]
    if not str(job_map.get("job_statement") or "").strip():
        errors.append("job_statement is required")
    steps = job_map.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("steps must be a non-empty list")
        return errors
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            errors.append(f"steps[{i}] must be an object")
            continue
        if not str(step.get("name") or "").strip():
            errors.append(f"steps[{i}].name is required")
        outcomes = step.get("outcomes")
        if not isinstance(outcomes, list) or not outcomes:
            errors.append(f"steps[{i}].outcomes must be a non-empty list")
            continue
        for j, outcome in enumerate(outcomes):
            prefix = f"steps[{i}].outcomes[{j}]"
            if not isinstance(outcome, dict):
                errors.append(f"{prefix} must be an object")
                continue
            if not str(outcome.get("statement") or "").strip():
                errors.append(f"{prefix}.statement is required")
            if "importance" not in outcome or not _int_1_10(outcome.get("importance")):
                errors.append(f"{prefix}.importance must be 1..10")
            if "satisfaction" not in outcome or not _int_1_10(outcome.get("satisfaction")):
                errors.append(f"{prefix}.satisfaction must be 1..10")
    return errors


def score_outcome(importance: int, satisfaction: int) -> dict[str, Any]:
    if not _int_1_10(importance):
        raise ValueError("importance must be 1..10")
    if not _int_1_10(satisfaction):
        raise ValueError("satisfaction must be 1..10")
    gap = max(importance - satisfaction, 0)
    score = importance + gap
    classification = "critical" if score >= 15 else "significant" if score >= 10 else "low"
    return {
        "importance": importance,
        "satisfaction": satisfaction,
        "underserved_gap": gap,
        "opportunity_score": score,
        "classification": classification,
    }


def score_opportunities(job_map: dict[str, Any]) -> list[dict[str, Any]]:
    errors = validate_job_map(job_map)
    if errors:
        raise ValueError("; ".join(errors))
    results: list[dict[str, Any]] = []
    for step in job_map["steps"]:
        for outcome in step["outcomes"]:
            scored = score_outcome(outcome["importance"], outcome["satisfaction"])
            results.append({
                "job_statement": job_map["job_statement"],
                "step_name": step["name"],
                "outcome_statement": outcome["statement"],
                **scored,
            })
    results.sort(key=lambda x: (x["opportunity_score"], x["underserved_gap"]), reverse=True)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score Job Map outcomes")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    data = json.loads(args.input.read_text(encoding="utf-8"))
    errors = validate_job_map(data)
    if errors:
        print(json.dumps({"errors": errors}, ensure_ascii=False, indent=2))
        return 1
    results = score_opportunities(data)
    payload = json.dumps(results, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
