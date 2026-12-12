#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Preflight source health for the overseas demand radar."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
from import_sources import import_auto  # noqa: E402
from url_probe import apply_probe_results  # noqa: E402


def _input_health(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = {"path": str(path), "exists": path.exists(), "status": "INVALID", "rows": 0}
    if not path.exists():
        result["error"] = "missing_file"
        return result
    try:
        rows = import_auto(path)
    except Exception as exc:
        result["error"] = f"import_failed:{type(exc).__name__}:{exc}"
        return result
    result["rows"] = len(rows)
    if not rows:
        result["error"] = "empty_dataset"
        return result
    verifiable = [r for r in rows if r.get("source_url") and r.get("author_id")]
    with_url = [r for r in rows if r.get("source_url")]
    verifiable_ratio = round(len(verifiable) / len(rows), 3) if rows else 0.0
    search_only = all(r.get("collection_type") == "search_result" for r in rows)
    platforms = sorted({str(r.get("platform") or "unknown") for r in rows})
    result.update({
        "verifiable_rows": len(verifiable),
        "verifiable_ratio": verifiable_ratio,
        "rows_with_url": len(with_url),
        "search_result_only": search_only,
        "platforms": platforms,
        "status": "READY" if len(verifiable) >= 2 and verifiable_ratio >= 0.2 else "DEGRADED",
    })
    if search_only:
        result["limitation"] = "search_results_are_discovery_leads_not_independent_evidence"
    elif not verifiable:
        result["limitation"] = "dataset_has_rows_but_not_enough_verifiable_author_url_evidence"
    return result


def check_source_health(inputs: list[Path], network: bool = False) -> dict[str, Any]:
    input_results = [_input_health(Path(p)) for p in inputs]
    if network:
        for item in input_results:
            if item.get("status") in {"READY", "DEGRADED"}:
                try:
                    rows = apply_probe_results(import_auto(Path(item["path"])), limit=20)
                    item["checked_urls"] = min(20, len(rows))
                    item["unreachable_urls"] = sum(1 for x in rows if x.get("url_reachable") is False)
                    if item["unreachable_urls"]:
                        item["status"] = "DEGRADED"
                        item["limitation"] = "one_or_more_sampled_urls_unreachable"
                except Exception as exc:
                    item["status"] = "DEGRADED"
                    item["limitation"] = f"url_probe_failed:{type(exc).__name__}"
    valid = [x for x in input_results if x.get("status") in {"READY", "DEGRADED"}]
    invalid = [x for x in input_results if x.get("status") == "INVALID"]
    if not inputs or not valid:
        overall = "BLOCKED"
    elif invalid or any(x.get("status") == "DEGRADED" for x in valid):
        overall = "DEGRADED"
    else:
        overall = "READY"
    channels = {
        "sorftime_cli": bool(shutil.which("sorftime")),
        "brave_api_key": bool(os.environ.get("BRAVE_API_KEY")),
        "scrapecreators_api_key": bool(os.environ.get("SCRAPECREATORS_API_KEY")),
        "last30days_cli": bool(shutil.which("last30days")),
        "video_platforms": "link_or_export_only" if not os.environ.get("SCRAPECREATORS_API_KEY") else "scrapecreators_available",
        "network_checked": bool(network),
    }
    reasons: list[str] = []
    if overall == "BLOCKED":
        reasons.append("no_valid_input_dataset")
    if any(x.get("search_result_only") for x in valid):
        reasons.append("search_result_only_requires_detail_or_author_evidence")
    if any(x.get("status") == "DEGRADED" for x in valid):
        reasons.append("insufficient_verifiable_source_ratio")
    if any(x.get("status") == "INVALID" for x in input_results):
        reasons.append("one_or_more_inputs_invalid")
    return {
        "overall": overall,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "inputs": input_results,
        "channels": channels,
        "reasons": reasons,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check overseas demand-radar source health")
    parser.add_argument("--input", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--network", action="store_true", help="mark that a network check was requested")
    args = parser.parse_args(argv)
    result = check_source_health(args.input, network=args.network)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0 if result["overall"] != "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
