#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scripted quality gate for full-chain handover artifacts.

The gate is intentionally conservative: absent evidence, inconsistent status,
or a profit field without a semantics label is a FAIL.  It does not invent a
score and it does not turn a missing artifact into a pass.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import status_store  # noqa: E402


def _load(path: Path | None) -> Any:
    if path is None:
        return None
    return json.loads(path.expanduser().read_text(encoding="utf-8"))


def evaluate_quality(
    *,
    status: dict | None = None,
    profit: dict | None = None,
    listing: dict | None = None,
    schema: dict | None = None,
    evidence: dict | None = None,
) -> dict[str, Any]:
    gates: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, severity: str = "FAIL") -> None:
        gates.append({"gate": name, "status": "PASS" if ok else severity, "detail": detail})

    if status is None:
        add("status_present", False, "缺少 status.json")
    else:
        summary = status.get("summary") or status_store.recompute_summary(status).get("summary", {})
        unverified = summary.get("unverified_stages", [])
        add("status_completeness", not summary.get("blocked_stages") and not unverified, f"blocked={summary.get('blocked_stages', [])}; unverified={len(unverified)}")
        bad_pass = [
            s for s in status_store.STAGES
            if status.get("stages", {}).get(s, {}).get("state") == "PASS"
            and not status.get("stages", {}).get(s, {}).get("evidence_path")
        ]
        add("evidence_for_pass", not bad_pass, f"PASS without evidence={bad_pass}")
        consistent = bool(summary.get("can_claim_go")) == (not summary.get("blocked_stages") and not unverified)
        add("decision_consistency", consistent, f"amazon_validation_status={summary.get('amazon_validation_status')}; can_claim_go={summary.get('can_claim_go')}")

    if profit is not None:
        semantics = profit.get("profit_semantics") or {}
        label = profit.get("sorftime_profit_label")
        add("profit_semantics", bool(semantics) and label == "AMAZON_FEE_CONTRIBUTION_NOT_NET_PROFIT", "必须标注四层口径，API profit 只能是平台费后贡献")
    else:
        add("profit_semantics", False, "缺少利润计算产物", "WARN")

    if listing is not None:
        dimensions = listing.get("dimensions") or []
        gates_data = listing.get("gates") or []
        add("listing_8_dimensions", len(dimensions) == 8, f"dimensions={len(dimensions)}")
        add("listing_5_gates", len(gates_data) == 5 and not listing.get("failed_gates"), f"gates={len(gates_data)}; failed={listing.get('failed_gates', [])}")
    else:
        add("listing_quality", False, "缺少 Listing 评分产物", "WARN")

    if schema is not None:
        source = str(schema.get("source") or schema.get("schema_source") or "")
        tools = schema.get("tools") or []
        add("schema_source", bool(tools) and source not in {"", "hardcoded", "fallback"}, f"source={source}; tools={len(tools)}")
    else:
        add("schema_source", False, "缺少上游 Schema 快照", "WARN")

    if evidence is not None:
        rows = evidence.get("items") if isinstance(evidence, dict) else evidence
        add("evidence_not_empty", bool(rows), "证据台账为空，不得输出结论")
    else:
        add("evidence_present", False, "缺少证据台账", "WARN")

    failed = [g["gate"] for g in gates if g["status"] == "FAIL"]
    warned = [g["gate"] for g in gates if g["status"] == "WARN"]
    overall = "BLOCKED" if failed else ("DEGRADED" if warned else "READY")
    return {"schema_version": "amz-quality-gate-v1", "overall": overall, "gates": gates, "failed_gates": failed, "warned_gates": warned}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run deterministic full-chain quality gates")
    parser.add_argument("--status", type=Path)
    parser.add_argument("--profit", type=Path)
    parser.add_argument("--listing", type=Path)
    parser.add_argument("--schema", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = evaluate_quality(
        status=_load(args.status), profit=_load(args.profit), listing=_load(args.listing),
        schema=_load(args.schema), evidence=_load(args.evidence),
    )
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
        print(args.output)
    else:
        print(text)
    return 0 if result["overall"] == "READY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
