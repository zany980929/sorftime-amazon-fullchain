#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Amazon Search Term Report calibration and evidence coverage.

This module separates three claims that must never be conflated:
1. a rule exists;
2. a rule can be evaluated with the supplied report/context;
3. a rule has been calibrated against expected decisions.

Only the third claim may be called calibration. A missing STR is BLOCKED and
must never be replaced with Sorftime keyword search volume.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CATALOG_PATH = ROOT / "references" / "ad-rules.json"
OPTIMIZER_PATH = HERE / "search_term_optimizer.py"
BUCKETS = ("negative_exact", "negative_phrase", "exact_harvest", "hero_scale", "left_alone")
NUMERIC_FIELDS = ("impressions", "clicks", "orders", "spend", "sales")
ALIASES = {
    "searchterm": "search_term", "customersearchterm": "search_term", "query": "search_term",
    "term": "search_term", "matchtype": "match_type",
    "impressions": "impressions", "impression": "impressions",
    "clicks": "clicks", "click": "clicks",
    "orders": "orders", "order": "orders", "purchases": "orders", "7daytotalorders": "orders",
    "spend": "spend", "cost": "spend",
    "sales": "sales", "7daytotalsales": "sales", "attributedsales7d": "sales",
    "campaign": "campaign", "campaignname": "campaign", "campaignnamec": "campaign",
    "adgroup": "ad_group", "adgroupname": "ad_group", "adgroupnamec": "ad_group",
    "existingexact": "existing_exact",
}


def _norm_header(value: Any) -> str:
    text = re.sub(r"[^a-z0-9%]+", "", str(value or "").strip().lower())
    return ALIASES.get(text, text)


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip().replace(",", "").replace("$", "").replace("€", "").replace("£", "")
    text = text.replace("%", "")
    if not text:
        return 0.0
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _truth(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y", "是", "existing"}


def _read_optimizer():
    spec = importlib.util.spec_from_file_location("ad_calibration_search_term_optimizer", OPTIMIZER_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def normalize_rows(rows: list[dict]) -> dict:
    """Normalize Amazon export aliases, reject invalid values, and merge duplicate terms."""
    quality = {
        "input_rows": len(rows),
        "valid_rows": 0,
        "invalid_rows": 0,
        "duplicate_groups_merged": 0,
        "missing_by_field": {},
        "zero_click_rows": 0,
        "notes": [],
    }
    merged: dict[tuple[str, str, str], dict] = {}
    missing = Counter()
    for raw in rows:
        if not isinstance(raw, dict):
            quality["invalid_rows"] += 1
            continue
        normalized = {_norm_header(k): v for k, v in raw.items()}
        term = str(normalized.get("search_term") or "").strip()
        if not term:
            quality["invalid_rows"] += 1
            continue
        parsed: dict[str, Any] = {
            "search_term": term,
            "campaign": str(normalized.get("campaign") or "").strip(),
            "ad_group": str(normalized.get("ad_group") or "").strip(),
            "match_type": str(normalized.get("match_type") or "").strip(),
            "existing_exact": _truth(normalized.get("existing_exact")),
        }
        invalid = False
        for field in NUMERIC_FIELDS:
            if field not in normalized or str(normalized.get(field, "")).strip() == "":
                missing[field] += 1
            value = _finite(normalized.get(field))
            if value is None or value < 0:
                invalid = True
                break
            if field in {"impressions", "clicks", "orders"} and not float(value).is_integer():
                invalid = True
                break
            parsed[field] = int(value) if field in {"impressions", "clicks", "orders"} else value
        if invalid:
            quality["invalid_rows"] += 1
            continue
        if parsed["clicks"] > parsed["impressions"]:
            quality["invalid_rows"] += 1
            continue
        key = (parsed["campaign"].lower(), parsed["ad_group"].lower(), term.lower())
        if key in merged:
            quality["duplicate_groups_merged"] += 1
            target = merged[key]
            for field in NUMERIC_FIELDS:
                target[field] += parsed[field]
            target["existing_exact"] = bool(target["existing_exact"] or parsed["existing_exact"])
            target["match_type"] = target["match_type"] or parsed["match_type"]
        else:
            merged[key] = parsed
    out = sorted(merged.values(), key=lambda x: (x["campaign"], x["ad_group"], x["search_term"]))
    quality["valid_rows"] = len(out)
    quality["missing_by_field"] = dict(sorted(missing.items()))
    quality["zero_click_rows"] = sum(x["clicks"] == 0 for x in out)
    if quality["invalid_rows"]:
        quality["notes"].append("非法数值行已剔除，未截断、未补零后继续使用")
    if quality["duplicate_groups_merged"]:
        quality["notes"].append("同一 campaign/ad group/search term 的行已求和合并")
    if not quality["missing_by_field"]:
        quality["completeness"] = 1.0 if out else 0.0
    else:
        total = max(1, quality["input_rows"] * len(NUMERIC_FIELDS))
        quality["completeness"] = round(1 - sum(missing.values()) / total, 4)
    return {"rows": out, "quality": quality}


def parse_report(path: Path) -> dict:
    if path.suffix.lower() == ".json":
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(payload, dict):
            rows = payload.get("rows") or payload.get("search_term_rows") or payload.get("data") or []
        elif isinstance(payload, list):
            rows = payload
        else:
            rows = []
    elif path.suffix.lower() in {".csv", ".tsv"}:
        text = path.read_text(encoding="utf-8-sig")
        delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
        rows = list(csv.DictReader(io.StringIO(text), delimiter=delimiter))
    else:
        raise ValueError("仅支持 .csv / .tsv / .json Search Term Report")
    return normalize_rows(rows)


def load_labels(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    if path.suffix.lower() == ".json":
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(payload, dict):
            return {str(k).strip().lower(): str(v).strip() for k, v in payload.items()}
        rows = payload
    else:
        rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
    labels = {}
    for row in rows:
        term = str(row.get("search_term") or row.get("customer_search_term") or "").strip().lower()
        expected = str(row.get("expected_bucket") or row.get("bucket") or "").strip()
        if term and expected in BUCKETS:
            labels[term] = expected
    return labels


def actual_buckets(optimization: dict) -> dict[str, str]:
    result: dict[str, str] = {}
    for bucket in ("negative_exact", "exact_harvest", "hero_scale", "left_alone"):
        for row in optimization.get(bucket) or []:
            result[str(row.get("search_term", "")).strip().lower()] = bucket
    for phrase in optimization.get("negative_phrases") or []:
        for term in phrase.get("terms") or []:
            result[str(term).strip().lower()] = "negative_phrase"
    return result


def _label_metrics(labels: dict[str, str], actual: dict[str, str]) -> dict:
    if not labels:
        return {"status": "NOT_PROVIDED", "accuracy": None, "macro_recall": None, "confusion": []}
    rows, per_label = [], defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    correct = 0
    for term, expected in sorted(labels.items()):
        predicted = actual.get(term, "left_alone")
        ok = predicted == expected
        correct += int(ok)
        if ok:
            per_label[expected]["tp"] += 1
        else:
            per_label[expected]["fn"] += 1
            per_label[predicted]["fp"] += 1
        rows.append({"search_term": term, "expected": expected, "actual": predicted, "correct": ok})
    recalls = []
    for bucket in BUCKETS:
        metric = per_label[bucket]
        denominator = metric["tp"] + metric["fn"]
        if denominator:
            recalls.append(metric["tp"] / denominator)
    accuracy = round(correct / len(labels), 4)
    macro_recall = round(sum(recalls) / len(recalls), 4) if recalls else 0.0
    return {
        "status": "CALIBRATED" if accuracy >= 0.8 else "DEGRADED",
        "labelled_rows": len(labels),
        "accuracy": accuracy,
        "macro_recall": macro_recall,
        "by_bucket": {k: dict(v) for k, v in sorted(per_label.items())},
        "confusion": rows,
    }


def _coverage_value_available(required: str, context: dict, has_str: bool) -> bool:
    if required == "search_term_rows":
        return has_str
    if required == "keyword_snapshots":
        return isinstance(context.get("keyword_snapshots"), list) and bool(context.get("keyword_snapshots"))
    if required.startswith("keyword."):
        return isinstance(context.get("keyword_snapshots"), list) and bool(context.get("keyword_snapshots"))
    value = context.get(required)
    return value not in (None, "", [], {})


def rule_evidence_coverage(catalog: dict, context: dict, has_str: bool) -> dict:
    groups: dict[str, dict] = {}
    ready = blocked = 0
    blocked_ids = []
    for rule in catalog.get("rules") or []:
        group = str(rule.get("group") or "UNKNOWN")
        item = groups.setdefault(group, {"total": 0, "evidence_ready": 0, "blocked": 0})
        item["total"] += 1
        requires = [str(x) for x in rule.get("requires") or []]
        available = bool(requires) and all(_coverage_value_available(x, context, has_str) for x in requires)
        if available:
            ready += 1; item["evidence_ready"] += 1
        else:
            blocked += 1; item["blocked"] += 1; blocked_ids.append(rule.get("rule_id"))
    total = ready + blocked
    return {
        "rules_total": total,
        "evidence_ready": ready,
        "blocked": blocked,
        "readiness_pct": round(100 * ready / total, 2) if total else 0.0,
        "by_group": groups,
        "blocked_rule_ids": blocked_ids,
        "definition": "evidence_ready 仅表示输入字段足以评估规则，不表示规则已被真实结果校准",
    }


def calibrate(rows: list[dict], labels: dict[str, str] | None = None, target_acos: float = 0.25,
              baseline_cvr: float = 0.05, min_clicks_negative: int = 10, min_root_clicks: int = 25,
              context: dict | None = None, catalog: dict | None = None) -> dict:
    context = dict(context or {})
    context.setdefault("as_of", context.get("as_of"))
    context.setdefault("target_acos", target_acos)
    context.setdefault("baseline_cvr", baseline_cvr)
    normalized = normalize_rows(rows)
    valid_rows = normalized["rows"]
    catalog = catalog or json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    coverage = rule_evidence_coverage(catalog, context, bool(valid_rows))
    if not valid_rows:
        return {
            "schema_version": "amz-ad-calibration-v1",
            "status": "BLOCKED",
            "data_status": "DATA_UNAVAILABLE",
            "can_generate_bid_actions": False,
            "claim_boundary": "没有真实 Search Term Report；关键词搜索量不能代替搜索词报告。90 条广告规则不能被声称已校准。",
            "quality": normalized["quality"],
            "summary": {"rows": 0},
            "labels": {"status": "NOT_PROVIDED", "accuracy": None, "macro_recall": None, "confusion": []},
            "rule_evidence_coverage": coverage,
            "optimizer": {},
        }
    optimizer = _read_optimizer()
    optimization = optimizer.optimize_search_terms(
        valid_rows, target_acos, baseline_cvr, min_clicks_negative, min_root_clicks
    )
    actual = actual_buckets(optimization)
    label_result = _label_metrics(labels or {}, actual)
    if not labels:
        status = "UNLABELED"
    else:
        status = label_result["status"]
    has_rank = isinstance(context.get("keyword_snapshots"), list) and bool(context.get("keyword_snapshots"))
    return {
        "schema_version": "amz-ad-calibration-v1",
        "status": status,
        "data_status": "OBSERVED_STR_LOADED",
        "can_generate_bid_actions": bool(has_rank and any(x.get("clicks", 0) >= 10 for x in valid_rows)),
        "claim_boundary": "本次仅校准可由 STR 验证的词动作；90 条规则中依赖自然位、库存、预算、广告位或 Listing 的规则仍需分别取证，不能声称 90 条全部已真实校准。",
        "summary": {
            "rows": len(valid_rows),
            "campaigns": len({x["campaign"] for x in valid_rows if x["campaign"]}),
            "ad_groups": len({x["ad_group"] for x in valid_rows if x["ad_group"]}),
            "clicks": sum(x["clicks"] for x in valid_rows),
            "orders": sum(x["orders"] for x in valid_rows),
            "spend": round(sum(x["spend"] for x in valid_rows), 2),
            "sales": round(sum(x["sales"] for x in valid_rows), 2),
            "target_acos": target_acos,
            "baseline_cvr": baseline_cvr,
        },
        "quality": normalized["quality"],
        "labels": label_result,
        "rule_evidence_coverage": coverage,
        "optimizer": optimization,
        "recommended_next_step": "先补齐 keyword_snapshots/placements/库存/盈亏平衡，再用 ad_decision_engine.py 生成动作；本报告不直接改广告。",
    }


def write_bulk_csv(result: dict, path: Path) -> None:
    optimizer = _read_optimizer()
    optimizer.write_bulk_csv(result.get("optimizer") or {}, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Amazon Search Term Report calibration and rule evidence coverage")
    parser.add_argument("--str", type=Path, required=True, help="Seller Central Search Term Report CSV/TSV/JSON")
    parser.add_argument("--labels", type=Path, help="可选：search_term,expected_bucket 回归标签")
    parser.add_argument("--context", type=Path, help="可选：自然位/预算/库存/广告位 JSON")
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--target-acos", type=float, default=0.25)
    parser.add_argument("--baseline-cvr", type=float, default=0.05)
    parser.add_argument("--min-clicks-negative", type=int, default=10)
    parser.add_argument("--min-root-clicks", type=int, default=25)
    parser.add_argument("--bulk-csv", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    report = parse_report(args.str)
    context = json.loads(args.context.read_text(encoding="utf-8")) if args.context else {}
    catalog = json.loads(args.catalog.read_text(encoding="utf-8")) if args.catalog else json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    result = calibrate(report["rows"], load_labels(args.labels), args.target_acos, args.baseline_cvr,
                       args.min_clicks_negative, args.min_root_clicks, context, catalog)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.bulk_csv and result.get("optimizer"):
        write_bulk_csv(result, args.bulk_csv)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
