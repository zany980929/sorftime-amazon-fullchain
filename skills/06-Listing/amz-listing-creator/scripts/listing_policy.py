#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Official Amazon Listing policy snapshot validation and Listing audit."""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _parse_time(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def validate_snapshot(snapshot: dict, max_age_hours: int = 168, as_of: datetime | None = None) -> list[str]:
    errors: list[str] = []
    if not isinstance(snapshot, dict) or not snapshot:
        return ["missing official policy snapshot"]
    as_of = (as_of or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if not str(snapshot.get("marketplace", "")).strip():
        errors.append("marketplace is required")
    captured = _parse_time(str(snapshot.get("captured_at", "")))
    if captured is None:
        errors.append("captured_at is missing or invalid")
    else:
        if captured > as_of + timedelta(minutes=5):
            errors.append("captured_at is in the future")
        if as_of - captured > timedelta(hours=max_age_hours):
            errors.append(f"snapshot is stale: older than {max_age_hours} hours")
    sources = snapshot.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("sources must contain at least one official page")
    else:
        for index, source in enumerate(sources):
            if not str(source.get("url", "")).startswith(("https://", "http://")):
                errors.append(f"sources[{index}] url is required")
            if not str(source.get("title", "")).strip():
                errors.append(f"sources[{index}] title is required")
            if len(str(source.get("text", "")).strip()) < 20:
                errors.append(f"sources[{index}] official text is too short")
            digest = str(source.get("sha256", ""))
            if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                errors.append(f"sources[{index}] sha256 is invalid")
    rules = snapshot.get("rules")
    if not isinstance(rules, dict) or not rules:
        errors.append("rules are required")
    return errors


def _violation(code: str, message: str, rule: str):
    return {"code": code, "message": message, "rule": rule}


def audit_listing(snapshot: dict, listing: dict, max_age_hours: int = 168, as_of: datetime | None = None) -> dict:
    snapshot_errors = validate_snapshot(snapshot, max_age_hours, as_of)
    if snapshot_errors:
        stale = any("stale" in error for error in snapshot_errors)
        return {
            "status": "DRAFT_POLICY_STALE" if stale else "DRAFT_POLICY_UNVERIFIED",
            "snapshot_errors": snapshot_errors,
            "violations": [],
            "warnings": [],
            "source_urls": [source.get("url") for source in snapshot.get("sources", []) if isinstance(source, dict)],
            "checked_rules": {},
        }

    rules = snapshot.get("rules", {})
    title_rules = rules.get("title", {})
    bullet_rules = rules.get("bullets", {})
    description_rules = rules.get("description", {})
    image_rules = rules.get("images", {})
    claim_rules = rules.get("claims", {})
    title = str(listing.get("title", ""))
    bullets = [str(item) for item in listing.get("bullets", [])]
    description = str(listing.get("description", ""))
    claims = [str(item) for item in listing.get("claims", [])]
    violations: list[dict] = []
    warnings: list[dict] = []

    max_title = title_rules.get("max_chars")
    if max_title is not None and len(title) > int(max_title):
        violations.append(_violation("title_too_long", f"title has {len(title)} characters; max {max_title}", "title.max_chars"))
    for pattern in title_rules.get("forbidden_patterns", []):
        if pattern.lower() in title.lower():
            violations.append(_violation("forbidden_title_pattern", f"title contains {pattern}", "title.forbidden_patterns"))

    min_bullets = bullet_rules.get("min_count")
    max_bullets = bullet_rules.get("max_count")
    if min_bullets is not None and len(bullets) < int(min_bullets):
        violations.append(_violation("too_few_bullets", f"bullets={len(bullets)}; min {min_bullets}", "bullets.min_count"))
    if max_bullets is not None and len(bullets) > int(max_bullets):
        violations.append(_violation("too_many_bullets", f"bullets={len(bullets)}; max {max_bullets}", "bullets.max_count"))
    max_bullet_chars = bullet_rules.get("max_chars_each")
    if max_bullet_chars is not None:
        for index, bullet in enumerate(bullets):
            if len(bullet) > int(max_bullet_chars):
                violations.append(_violation("bullet_too_long", f"bullet {index + 1} has {len(bullet)} characters", "bullets.max_chars_each"))

    max_description = description_rules.get("max_chars")
    if max_description is not None and len(description) > int(max_description):
        violations.append(_violation("description_too_long", f"description has {len(description)} characters", "description.max_chars"))

    min_images = image_rules.get("min_count")
    if min_images is not None and int(listing.get("image_count", 0)) < int(min_images):
        violations.append(_violation("too_few_images", f"images={listing.get('image_count', 0)}; min {min_images}", "images.min_count"))
    expected_background = image_rules.get("main_background")
    if expected_background and listing.get("main_image_background") != expected_background:
        violations.append(_violation("invalid_main_background", "main image background does not match official rule", "images.main_background"))

    haystack = "\n".join([title, *bullets, description, *claims]).lower()
    for pattern in claim_rules.get("forbidden_patterns", []):
        if pattern.lower() in haystack:
            violations.append(_violation("forbidden_claim", f"listing contains prohibited claim: {pattern}", "claims.forbidden_patterns"))

    return {
        "status": "DRAFT_POLICY_VIOLATION" if violations else "FINAL_POLICY_VERIFIED",
        "marketplace": snapshot.get("marketplace"),
        "category": snapshot.get("category"),
        "snapshot_captured_at": snapshot.get("captured_at"),
        "source_urls": [source.get("url") for source in snapshot.get("sources", [])],
        "violations": violations,
        "warnings": warnings,
        "checked_rules": rules,
    }


def policy_status(audit: dict) -> str:
    return str(audit.get("status", "DRAFT_POLICY_UNVERIFIED"))


def render_policy_report(audit: dict) -> str:
    sources = "".join(f"<li><a href='{url}'>{url}</a></li>" for url in audit.get("source_urls", []))
    violations = "".join(f"<li><b>{item.get('code')}</b>: {item.get('message')}</li>" for item in audit.get("violations", []))
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Listing Policy Audit</title>
<style>body{{font:15px/1.6 -apple-system,BlinkMacSystemFont,sans-serif;max-width:1000px;margin:30px auto;padding:0 20px}}.status{{font-size:22px;font-weight:800}}code{{background:#f2eee8;padding:2px 5px}}</style>
<h1>Amazon Listing 官方政策审计</h1><p class="status">{policy_status(audit)}</p>
<p>市场：{audit.get('marketplace','')} · 类目：{audit.get('category','')} · 快照：{audit.get('snapshot_captured_at','')}</p>
<h2>官方来源</h2><ul>{sources}</ul><h2>违规</h2><ul>{violations or '<li>无</li>'}</ul></html>"""


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Amazon official Listing policy gate")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate-snapshot")
    validate.add_argument("--input", type=Path, required=True)
    validate.add_argument("--marketplace", default="US")
    validate.add_argument("--max-age-hours", type=int, default=168)
    audit = sub.add_parser("audit")
    audit.add_argument("--snapshot", type=Path, required=True)
    audit.add_argument("--listing", type=Path, required=True)
    audit.add_argument("--max-age-hours", type=int, default=168)
    audit.add_argument("--output", type=Path)
    report = sub.add_parser("report")
    report.add_argument("--audit", type=Path, required=True)
    report.add_argument("--html", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "validate-snapshot":
        data = json.loads(args.input.read_text(encoding="utf-8"))
        errors = validate_snapshot(data, args.max_age_hours)
        if data.get("marketplace") != args.marketplace:
            errors.append(f"marketplace mismatch: expected {args.marketplace}")
        print(json.dumps({"errors": errors}, ensure_ascii=False))
        return 1 if errors else 0
    if args.command == "audit":
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        listing = json.loads(args.listing.read_text(encoding="utf-8"))
        result = audit_listing(snapshot, listing, args.max_age_hours)
        target = args.output or Path("listing_policy_audit.json")
        _write_json(target, result)
        print(str(target))
        return 0 if result["status"] == "FINAL_POLICY_VERIFIED" else 2
    if args.command == "report":
        data = json.loads(args.audit.read_text(encoding="utf-8"))
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(render_policy_report(data), encoding="utf-8")
        print(str(args.html))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
