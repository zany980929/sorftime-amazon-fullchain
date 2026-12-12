#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Query planning and watchlist helpers for overseas demand-radar research."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
from evidence_grade import canonical_url  # noqa: E402


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for item in items:
        item = _clean(item)
        if item and item.lower() not in seen:
            seen.add(item.lower())
            output.append(item)
    return output


def build_query_plan(research_goal: str, market: str = "US", scene_terms: list[str] | None = None, pain_terms: list[str] | None = None) -> dict[str, Any]:
    goal = _clean(research_goal)
    if not goal:
        raise ValueError("research_goal is required")
    scenes = _dedupe([_clean(x) for x in (scene_terms or []) if _clean(x)])
    pains = _dedupe([_clean(x) for x in (pain_terms or []) if _clean(x)])
    scene = scenes[0] if scenes else "daily use"
    pain = pains[0] if pains else "problem"
    candidates = [
        {"query": f'site:reddit.com "{goal}" {pain}', "platform_hint": "reddit", "query_type": "pain_discovery"},
        {"query": f'site:reddit.com "{goal}" {scene} problem', "platform_hint": "reddit", "query_type": "scene_problem"},
        {"query": f'"{goal}" {pain} recommendations', "platform_hint": "brave", "query_type": "purchase_intent"},
        {"query": f'site:youtube.com "{goal}" {scene}', "platform_hint": "youtube", "query_type": "visual_scene"},
        {"query": f'site:tiktok.com "{goal}" {scene}', "platform_hint": "tiktok", "query_type": "visual_workaround"},
        {"query": f'site:instagram.com "{goal}" {scene}', "platform_hint": "instagram", "query_type": "visual_scene"},
        {"query": f'"{goal}" {pain} workaround', "platform_hint": "brave", "query_type": "compensation"},
        {"query": f'"{goal}" {scene} alternatives', "platform_hint": "brave", "query_type": "existing_solutions"},
    ]
    # Prefer query diversity and keep a manageable seller-facing plan.
    queries = candidates[:8]
    return {"research_goal": goal, "market": _clean(market) or "US", "scene_terms": scenes, "pain_terms": pains, "queries": queries}


def _merge_key(row: dict[str, Any]) -> str:
    url = canonical_url(row.get("source_url") or row.get("url"))
    if url:
        return url
    ident = _clean(row.get("expression_id") or row.get("id") or row.get("comment_id") or row.get("post_id"))
    return f"{_clean(row.get('platform'))}|{ident or _clean(row.get('title'))}"


def merge_source_batches(batches: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for batch in batches:
        for raw in batch:
            if not isinstance(raw, dict):
                continue
            row = dict(raw)
            key = _merge_key(row)
            queries = list(row.get("matched_queries") or [])
            if isinstance(row.get("query"), str):
                queries.append(row["query"])
            if key not in merged:
                row["matched_queries"] = _dedupe([str(x) for x in queries])
                merged[key] = row
                order.append(key)
            else:
                merged[key]["matched_queries"] = _dedupe([*(merged[key].get("matched_queries") or []), *queries])
    return [merged[key] for key in order]


def _load_watchlist(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"updated_at": None, "leads": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"updated_at": None, "leads": []}
    if not isinstance(data, dict) or not isinstance(data.get("leads"), list):
        return {"updated_at": None, "leads": []}
    return data


def update_watchlist(path: Path, lead: dict[str, Any], max_items: int = 50) -> dict[str, Any]:
    lead_id = _clean(lead.get("lead_id") or lead.get("id"))
    if not lead_id:
        raise ValueError("lead_id is required")
    now = datetime.now(timezone.utc).isoformat()
    data = _load_watchlist(path)
    incoming = dict(lead)
    incoming["lead_id"] = lead_id
    incoming["last_seen"] = now
    existing_index = next((i for i, x in enumerate(data["leads"]) if x.get("lead_id") == lead_id), None)
    if existing_index is None:
        data["leads"].append(incoming)
    else:
        data["leads"][existing_index].update(incoming)
    # Keep most recently touched records first, while preserving deterministic input on ties.
    data["leads"].sort(key=lambda x: x.get("last_seen", ""), reverse=True)
    data["leads"] = data["leads"][:max_items]
    data["updated_at"] = now
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build an overseas social-demand query plan")
    parser.add_argument("--goal", required=True)
    parser.add_argument("--market", default="US")
    parser.add_argument("--scene", action="append", default=[])
    parser.add_argument("--pain", action="append", default=[])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    plan = build_query_plan(args.goal, args.market, args.scene, args.pain)
    payload = json.dumps(plan, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
