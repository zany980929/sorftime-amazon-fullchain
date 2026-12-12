#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Entity-constrained patent keyword search + semantic relevance filter (P2-19).

Problem: a combined query such as ``magnetic tiles`` may surface software/GUI
patents.  This module

1. emits constrained queries that carry the product entity, category terms and
   LOC/CPC anchors (see ``references/patent-entity-constraints.json``);
2. filters raw ``patent_search_from_keyword`` results by entity term, category
   and LOC hits, and penalises software/GUI vocabulary;
3. marks anything it cannot reliably classify as ``manual_review`` instead of
   silently dropping it.

The filter only decides "same product semantic domain / not", never
infringement.  ``manual_review_required`` is true whenever classification is
uncertain.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = SCRIPT_DIR.parent / "references" / "patent-entity-constraints.json"
SCHEMA_VERSION = "amz-patent-filter-v1"
QUERY_SCHEMA_VERSION = "amz-patent-queries-v1"
STATUSES = ("in_scope", "out_of_scope", "manual_review")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def slugify(value: str) -> str:
    value = (value or "").strip().lower()
    value = re.sub(r"[\s_/]+", "-", value)
    value = re.sub(r"[^0-9a-z\u4e00-\u9fff\-]", "", value)
    return value.strip("-")


def normalize(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def normalize_class(value: Any) -> str:
    return re.sub(r"[\s/\-,.;]+", "", str(value or "")).upper()


def load_config(path: Path | None = None) -> dict:
    path = Path(path) if path else DEFAULT_CONFIG
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "entities" not in data:
        raise ValueError(f"{path} 不是合法实体约束配置")
    return data


def resolve_entity(config: dict, entity: str) -> tuple[str, dict, bool]:
    """Resolve by key, alias, or slug.  Unknown entities fall back to generic."""
    raw = (entity or "").strip()
    key = slugify(raw)
    entities = config.get("entities", {})
    if key in entities:
        return key, entities[key], True
    for name, spec in entities.items():
        aliases = {normalize(a) for a in [name, spec.get("label", ""), *(spec.get("aliases") or [])]}
        if normalize(raw) in aliases:
            return name, spec, True
    # Also match when the supplied entity is a substring of an alias (e.g. "nativity")
    for name, spec in entities.items():
        for alias in [name, spec.get("label", ""), *(spec.get("aliases") or [])]:
            a = normalize(alias)
            if a and (a in normalize(raw) or normalize(raw) in a):
                return name, spec, True
    generic = dict(config.get("generic") or {})
    generic["_requested_entity"] = raw
    return "generic", generic, False


# ---------------------------------------------------------------------------
# query builder
# ---------------------------------------------------------------------------
def emit_queries(
    entity: str,
    *,
    config: dict | None = None,
    extra_keywords: list[str] | None = None,
    countries: list[str] | None = None,
    patent_types: list[int] | None = None,
    legal_status: list[int] | None = None,
    entity_terms: list[str] | None = None,
) -> dict:
    config = config or load_config()
    key, spec, configured = resolve_entity(config, entity)
    terms = list(entity_terms or [])
    templates = list(spec.get("query_templates") or [])
    if not templates:
        templates = [entity]
    # Prepend explicit entity terms so the entity itself anchors every query.
    seed_terms = [t for t in (spec.get("entity_terms") or [])[:2] if t]
    queries = []
    for index, base in enumerate(templates + list(extra_keywords or []), start=1):
        keyword = base
        if seed_terms and not any(term in normalize(keyword) for term in seed_terms):
            keyword = f"{seed_terms[0]} {keyword}"
        keyword = re.sub(r"\s+", " ", keyword).strip()
        if not keyword:
            continue
        if terms and not any(t in normalize(keyword) for t in terms):
            keyword = f"{terms[0]} {keyword}"
        queries.append(
            {
                "query_id": f"Q{index}",
                "keyword": keyword,
                "country": countries or ["US"],
                "patent_type": patent_types or [4],
                "legal_status": legal_status or [2, 3],
                "page_index": 1,
                "entity_anchor": seed_terms[0] if seed_terms else None,
                "entity_key": key,
                "entity_configured": configured,
            }
        )
    return {
        "schema_version": QUERY_SCHEMA_VERSION,
        "entity": {
            "requested": entity,
            "resolved_key": key,
            "label": spec.get("label", key),
            "configured": configured,
        },
        "constraints": {
            "entity_terms": spec.get("entity_terms") or [],
            "category_terms": spec.get("category_terms") or [],
            "loc_classes": spec.get("loc_classes") or [],
            "cpc_classes": spec.get("cpc_classes") or [],
            "exclusion_terms": spec.get("exclusion_terms") or [],
        },
        "note": "这些查询把实体/类目/LOC 作为锚点；过滤阶段仍会剔除软件/GUI 类语义漂移项。未配置实体时全部命中需人工复核。",
        "queries": queries,
    }


# ---------------------------------------------------------------------------
# result extraction / filtering
# ---------------------------------------------------------------------------
def extract_results(payload: Any) -> list[dict]:
    """Accept common Sorftime/patent response shapes."""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("Data", "data", "Products", "Results", "results", "Items", "items", "List", "list"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = extract_results(value)
            if nested:
                return nested
    # single patent detail object
    if any(k in payload for k in ("PublicationNo", "publication_no", "Title", "title")):
        return [payload]
    return []


def _get(item: dict, *names: str) -> Any:
    lower = {str(k).lower(): v for k, v in item.items()}
    for name in names:
        if name in item and item[name] not in (None, ""):
            return item[name]
        value = lower.get(name.lower())
        if value not in (None, ""):
            return value
    return None


def _haystack(item: dict) -> str:
    parts = [
        _get(item, "Title", "title", "PatentName", "patent_name", "Name", "name"),
        _get(item, "SubTitle", "subtitle"),
        _get(item, "Abstract", "abstract", "Summary", "summary", "Description", "description"),
        _get(item, "Category", "category", "ProductCategory", "product_category", "ClassType", "class_type"),
        _get(item, "Applicant", "applicant", "Assignee", "assignee"),
    ]
    return normalize(" ".join(str(p) for p in parts if p))


def _class_values(item: dict) -> list[str]:
    raw: list[Any] = []
    for name in ("LocClass", "loc_class", "LocClassNo", "loc_class_no", "LOC", "loc", "IpcClass", "ipc", "IPC", "CpcClass", "cpc", "CPC"):
        value = _get(item, name)
        if value is None:
            continue
        if isinstance(value, list):
            raw.extend(value)
        else:
            raw.extend(re.split(r"[,;|]", str(value)))
    return [normalize_class(v) for v in raw if normalize_class(v)]


def _class_matches(item: dict, prefixes: list[str]) -> list[str]:
    wanted = [normalize_class(p) for p in prefixes if normalize_class(p)]
    hits = []
    for actual in _class_values(item):
        for prefix in wanted:
            if actual.startswith(prefix) or prefix.startswith(actual):
                hits.append(actual)
                break
    return sorted(set(hits))


def _term_hits(haystack: str, terms: list[str]) -> list[str]:
    hits = []
    for term in terms or []:
        t = normalize(term)
        if t and t in haystack:
            hits.append(term)
    return hits


def score_result(item: dict, spec: dict, defaults: dict, configured: bool) -> dict:
    haystack = _haystack(item)
    title = normalize(_get(item, "Title", "title", "PatentName", "patent_name", "Name", "name"))
    entity_hits = _term_hits(haystack, spec.get("entity_terms") or [])
    category_hits = _term_hits(haystack, spec.get("category_terms") or [])
    exclusion_hits = _term_hits(haystack, spec.get("exclusion_terms") or [])
    loc_hits = _class_matches(item, spec.get("loc_classes") or [])
    cpc_hits = _class_matches(item, spec.get("cpc_classes") or [])
    class_fields_present = bool(_class_values(item))

    score = min(len(entity_hits) * 2, 6) + min(len(category_hits) * 2, 4) + (3 if loc_hits or cpc_hits else 0)
    penalty = min(len(exclusion_hits) * int(defaults.get("exclusion_penalty", 3)), 6)
    score -= penalty

    reasons: list[str] = []
    if exclusion_hits:
        reasons.append("软件/GUI 类排除词命中：" + ", ".join(exclusion_hits[:4]))
    if entity_hits:
        reasons.append("实体词命中：" + ", ".join(entity_hits[:4]))
    if category_hits:
        reasons.append("类目命中：" + ", ".join(category_hits[:3]))
    if loc_hits or cpc_hits:
        reasons.append("分类命中：" + ", ".join((loc_hits + cpc_hits)[:3]))

    min_score = int(defaults.get("min_relevance_score", 4))
    manual_score = int(defaults.get("manual_review_score", 2))
    manual_required = bool(defaults.get("require_manual_review_when_unclassified", True))

    if not title and not haystack:
        status = "manual_review"
        reasons.append("缺少标题/摘要/分类字段，无法判断语义域")
    elif configured and entity_hits and not exclusion_hits and score >= min_score:
        status = "in_scope"
    elif exclusion_hits and not entity_hits:
        status = "out_of_scope"
    elif configured and not entity_hits and not category_hits and not loc_hits and not cpc_hits and title:
        status = "out_of_scope"
        reasons.append("标题/摘要中没有任何实体、类目或 LOC 命中")
    elif score >= min_score and not exclusion_hits:
        status = "in_scope"
    elif score >= manual_score:
        status = "manual_review"
        reasons.append("相关性不足但存在部分信号，需人工判断")
    elif manual_required and configured and title and not exclusion_hits and entity_hits:
        status = "manual_review"
        reasons.append("仅实体词弱命中，分类信息不足，需人工复核")
    elif not configured:
        status = "manual_review"
        reasons.append("实体未配置约束，无可靠过滤规则，需人工复核")
    else:
        status = "out_of_scope"

    return {
        "status": status,
        "score": score,
        "entity_hits": entity_hits,
        "category_hits": category_hits,
        "exclusion_hits": exclusion_hits,
        "loc_hits": loc_hits,
        "cpc_hits": cpc_hits,
        "class_fields_present": class_fields_present,
        "reasons": reasons,
    }


def filter_results(
    payload: Any,
    entity: str,
    *,
    config: dict | None = None,
    min_score: int | None = None,
    input_path: Path | None = None,
) -> dict:
    config = config or load_config()
    key, spec, configured = resolve_entity(config, entity)
    defaults = dict(config.get("defaults") or {})
    if min_score is not None:
        defaults["min_relevance_score"] = min_score
    records = extract_results(payload)
    results = []
    counts = {"total": len(records), "in_scope": 0, "out_of_scope": 0, "manual_review": 0, "software_drift": 0}
    for index, item in enumerate(records, start=1):
        scored = score_result(item, spec, defaults, configured)
        status = scored["status"]
        counts[status] += 1
        if "software" in " ".join(scored["exclusion_hits"]).lower() or "gui" in " ".join(scored["exclusion_hits"]).lower() or "user interface" in " ".join(scored["exclusion_hits"]).lower():
            counts["software_drift"] += 1
        results.append(
            {
                "index": index,
                "publication_no": _get(item, "PublicationNo", "publication_no", "PublicationNumber", "publication_number", "Id", "id"),
                "title": _get(item, "Title", "title", "PatentName", "patent_name", "Name", "name"),
                "applicant": _get(item, "Applicant", "applicant", "Assignee", "assignee"),
                "legal_status": _get(item, "LegalStatus", "legal_status", "Status", "status"),
                "status": status,
                **scored,
            }
        )
    in_scope = [r for r in results if r["status"] == "in_scope"]
    manual = [r for r in results if r["status"] == "manual_review"]
    if not records:
        risk_status = "INSUFFICIENT_DATA"
        risk_reason = "专利接口没有返回可解析结果；空结果不等于无侵权风险"
    elif in_scope:
        risk_status = "NEEDS_MANUAL_REVIEW"
        risk_reason = f"{len(in_scope)} 件命中同一产品语义域；需人工比对权利要求/外观，不得直接判侵权"
    elif manual:
        risk_status = "NEEDS_MANUAL_REVIEW"
        risk_reason = f"{len(manual)} 件无法可靠分类，需人工复核"
    else:
        risk_status = "NO_RELEVANT_RESULTS"
        risk_reason = "本轮约束检索未发现同域结果；检索范围有限，不能写成无侵权风险"
    result = {
        "schema_version": SCHEMA_VERSION,
        "entity": {"requested": entity, "resolved_key": key, "label": spec.get("label", key), "configured": configured},
        "constraints": {
            "entity_terms": spec.get("entity_terms") or [],
            "category_terms": spec.get("category_terms") or [],
            "loc_classes": spec.get("loc_classes") or [],
            "cpc_classes": spec.get("cpc_classes") or [],
            "exclusion_terms": spec.get("exclusion_terms") or [],
        },
        "input_path": str(input_path) if input_path else None,
        "input_sha256": hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "counts": counts,
        "manual_review_required": bool(manual or in_scope or not configured or not records),
        "risk_status": risk_status,
        "risk_reason": risk_reason,
        "disclaimer": "本过滤只判断检索结果是否属于同一产品语义域，不是侵权判定，也不替代律师 FTO。",
        "results": results,
    }
    return result


def summarize_human(result: dict) -> str:
    counts = result["counts"]
    lines = [
        f"entity={result['entity']['resolved_key']} configured={result['entity']['configured']}",
        f"total={counts['total']} in_scope={counts['in_scope']} out_of_scope={counts['out_of_scope']} manual_review={counts['manual_review']} software_drift={counts['software_drift']}",
        f"risk_status={result['risk_status']} manual_review_required={result['manual_review_required']}",
    ]
    for item in result["results"][:10]:
        lines.append(f"{item['index']:>2} {item['status']:<12} score={item['score']:<3} {(item.get('publication_no') or '-')} | {(item.get('title') or '')[:70]}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="专利组合词实体约束检索与语义相关性过滤（P2-19）")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    sub = parser.add_subparsers(dest="command", required=True)

    p_filter = sub.add_parser("filter", help="过滤 patent_search_from_keyword 返回结果")
    p_filter.add_argument("--input", type=Path, required=True)
    p_filter.add_argument("--entity", required=True)
    p_filter.add_argument("--output", type=Path)
    p_filter.add_argument("--min-score", type=int)
    p_filter.add_argument("--json", action="store_true")

    p_queries = sub.add_parser("emit-queries", help="生成带实体/LOC 约束的检索查询")
    p_queries.add_argument("--entity", required=True)
    p_queries.add_argument("--keyword", action="append", default=[], help="附加核心词（可重复）")
    p_queries.add_argument("--country", action="append", default=[])
    p_queries.add_argument("--patent-type", action="append", type=int, default=[])
    p_queries.add_argument("--legal-status", action="append", type=int, default=[])
    p_queries.add_argument("--output", type=Path)
    p_queries.add_argument("--json", action="store_true")

    p_list = sub.add_parser("list-entities", help="列出已配置实体")
    p_list.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    config = load_config(args.config.expanduser())

    if args.command == "list-entities":
        entities = {name: {"label": spec.get("label"), "aliases": spec.get("aliases", [])} for name, spec in config.get("entities", {}).items()}
        if args.json:
            print(json.dumps(entities, ensure_ascii=False, indent=2))
        else:
            for name, spec in entities.items():
                print(f"{name:<28} {spec['label']}  aliases={', '.join(spec['aliases'][:3])}")
        return 0

    if args.command == "emit-queries":
        payload = emit_queries(
            args.entity,
            config=config,
            extra_keywords=args.keyword,
            countries=args.country or None,
            patent_types=args.patent_type or None,
            legal_status=args.legal_status or None,
        )
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        if args.output:
            args.output.expanduser().parent.mkdir(parents=True, exist_ok=True)
            args.output.expanduser().write_text(text + "\n", encoding="utf-8")
            print(args.output.expanduser())
        else:
            print(text)
        return 0

    if args.command == "filter":
        path = args.input.expanduser()
        if not path.exists():
            print(f"ERROR: 输入文件不存在：{path}", file=sys.stderr)
            return 2
        payload = json.loads(path.read_text(encoding="utf-8"))
        result = filter_results(payload, args.entity, config=config, min_score=args.min_score, input_path=path)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            args.output.expanduser().parent.mkdir(parents=True, exist_ok=True)
            args.output.expanduser().write_text(text + "\n", encoding="utf-8")
            print(args.output.expanduser())
        if args.json:
            print(text)
        else:
            print(summarize_human(result))
        # An empty / unclassifiable result is not a clean pass: exit 0 but risk_status
        # stays INSUFFICIENT_DATA or NEEDS_MANUAL_REVIEW for the caller to read.
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
