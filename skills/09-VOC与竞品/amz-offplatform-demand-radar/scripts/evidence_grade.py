#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A/B/C/D demand-evidence grading for overseas off-platform research.

This module intentionally keeps the semantic classification deterministic and
auditable. It does not call an LLM. Importers may provide explicit labels; when
labels are absent, conservative English/Chinese rule-based inference is used and
the result is marked as rule-based.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit, urlunsplit

PLATFORM_FAMILIES = {
    "reddit": "discussion",
    "forum": "discussion",
    "quora": "discussion",
    "youtube": "video",
    "tiktok": "video",
    "instagram": "video",
    "google_trends": "trend",
}
TIER1_DISCUSSION = {"reddit", "forum", "quora"}
ACTIVE_DEMAND_TYPES = {"active_request", "personal_experience", "workaround"}
VALID_BEHAVIOR = {"strong", "medium", "weak"}
VALID_DEMAND_TYPES = {
    "active_request", "personal_experience", "complaint", "workaround",
    "scene", "commercial", "other",
}

COMMERCIAL_PATTERNS = (
    r"\b(shop now|buy now|link in bio|affiliate|commission|promo code|use code|sponsored|#ad)\b",
    r"\b(amazon\.com/dp/|amzn\.to/)\b",
)
STRONG_PATTERNS = (
    r"\b(is there anything|need help|help me|can't find|cannot find|struggling|frustrated|"
    r"hate|tired of|wish there was|doesn't work|does not work|broken|leak(?:ed|ing)?|"
    r"any recommendations|looking for)\b",
    r"(有没有|求助|找不到|太难用|受不了|希望有|坏掉|漏水|推荐)",
)
MEDIUM_PATTERNS = (
    r"\b(trouble|annoying|difficult|mess|hard to|keeps? falling|spills?|clutter|"
    r"awkward|inconvenient|problem)\b",
    r"(麻烦|难用|不方便|容易洒|难看|问题)",
)
WORKAROUND_PATTERNS = (
    r"\b(i use|i made|i just|diy|workaround|hack|taped?|tied?|improvise)\b",
    r"(我用|自己改|临时|凑合|绑|贴|自制)",
)
ACTIVE_REQUEST_PATTERNS = (
    r"\b(is there anything|need help|help me|looking for|any recommendations|can't find|cannot find)\b",
    r"(求助|有没有|找不到|推荐)",
)
QUESTION_PATTERNS = (
    r"\?\s*$", r"\b(is there|how do i|does anyone|any recommendations|what should i|where can i|can anyone)\b",
    r"(怎么|如何|有没有|谁能|哪里买|求推荐)",
)
OBJECTION_PATTERNS = (
    r"\b(too expensive|not worth|don't want|doesn't fit|does not fit|won't work|will not work|too bulky|too heavy|not compatible|trust issue)\b",
    r"(太贵|不值|不合适|装不上|不兼容|太重|不信任)",
)
BUYING_INTENT_PATTERNS = (
    r"\b(where to buy|where can i buy|link|price|looking to buy|ready to buy|recommend a|recommendations for)\b",
    r"(哪里买|求链接|价格|想买|求推荐)",
)
ALTERNATIVE_PATTERNS = (
    r"\b(instead|alternative|switched to|use a|try a|swap(?:ped)? to)\b",
    r"(替代|换成|改用|平替)",
)
PRAISE_PATTERNS = (
    r"\b(love it|works well|great|excellent|perfect|recommend it)\b",
    r"(好用|很好|推荐|满意)",
)


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def canonical_url(value: Any) -> str:
    text = _clean(value)
    if not text:
        return ""
    try:
        parts = urlsplit(text)
        if not parts.scheme:
            return text
        host = parts.netloc.lower()
        path = re.sub(r"/+$", "", parts.path)
        return urlunsplit((parts.scheme.lower(), host, path, "", ""))
    except Exception:
        return text


def parse_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _clean(value)
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10] if fmt == "%Y-%m-%d" else text[:8] if fmt == "%Y%m%d" else text[:10], fmt).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def platform_family(platform: str) -> str:
    value = _clean(platform).lower()
    return PLATFORM_FAMILIES.get(value, "other")


def _matches(text: str, patterns: Iterable[str]) -> bool:
    lowered = text.lower()
    return any(re.search(pattern, lowered, re.I) for pattern in patterns)


def infer_commercial(text: str) -> bool:
    return _matches(text, COMMERCIAL_PATTERNS)


def infer_behavior(text: str) -> str:
    if _matches(text, STRONG_PATTERNS):
        return "strong"
    if _matches(text, MEDIUM_PATTERNS):
        return "medium"
    return "weak"


def infer_demand_type(text: str) -> str:
    if _matches(text, ACTIVE_REQUEST_PATTERNS):
        return "active_request"
    if _matches(text, WORKAROUND_PATTERNS):
        return "workaround"
    if _matches(text, MEDIUM_PATTERNS + STRONG_PATTERNS):
        return "complaint"
    if re.search(r"\b(i have|my |we have|i bought|i use)\b", text, re.I):
        return "personal_experience"
    return "other"


def infer_signal_type(text: str, is_commercial: bool = False) -> str:
    if is_commercial:
        return "noise"
    if _matches(text, QUESTION_PATTERNS):
        return "question"
    if _matches(text, OBJECTION_PATTERNS):
        return "objection"
    if _matches(text, WORKAROUND_PATTERNS):
        return "workaround"
    if _matches(text, BUYING_INTENT_PATTERNS):
        return "buying_intent"
    if _matches(text, ALTERNATIVE_PATTERNS):
        return "alternative"
    if _matches(text, STRONG_PATTERNS + MEDIUM_PATTERNS):
        return "complaint"
    if _matches(text, PRAISE_PATTERNS):
        return "praise"
    return "other"


def _bool_or(value: Any, fallback: bool) -> bool:
    if value is None or value == "":
        return fallback
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "是"}


def normalize_expression(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    platform = _clean(item.get("platform") or "unknown").lower()
    title = _clean(item.get("title"))
    body = _clean(item.get("body") or item.get("text") or item.get("content") or item.get("description") or title)
    text_for_rules = f"{title} {body}".strip()
    source_url = canonical_url(item.get("source_url") or item.get("url") or item.get("permalink"))
    expression_id = _clean(item.get("expression_id") or item.get("id") or item.get("comment_id") or item.get("post_id"))
    explicit_root = _clean(item.get("root_discussion_id") or item.get("post_id"))
    root_id = explicit_root or source_url or expression_id
    author_id = _clean(item.get("author_id") or item.get("author") or item.get("consumer_name"))
    published = parse_date(item.get("published_at") or item.get("created_at") or item.get("review_date"))
    if not expression_id:
        material = "\0".join([platform, source_url, author_id, body, published.isoformat() if published else ""])
        expression_id = hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]
    is_commercial = _bool_or(item.get("is_commercial"), infer_commercial(text_for_rules))
    behavior = _clean(item.get("behavior_strength")).lower()
    if behavior not in VALID_BEHAVIOR:
        behavior = infer_behavior(text_for_rules)
    demand_type = _clean(item.get("demand_type")).lower()
    if demand_type not in VALID_DEMAND_TYPES:
        demand_type = "commercial" if is_commercial else infer_demand_type(text_for_rules)
    matched = item.get("matched_queries") or []
    if isinstance(matched, str):
        matched = [matched]
    source_url_missing = bool(item.get("source_url_missing")) if "source_url_missing" in item else not bool(source_url)
    author_missing = bool(item.get("author_missing")) if "author_missing" in item else not bool(author_id)
    root_missing = bool(item.get("root_discussion_missing")) if "root_discussion_missing" in item else not bool(explicit_root or source_url)
    published_missing = bool(item.get("published_at_missing")) if "published_at_missing" in item else published is None
    verification_status = _clean(item.get("verification_status"))
    if not verification_status:
        verification_status = "verifiable" if (source_url and author_id and (explicit_root or source_url)) else ("partial" if (source_url or author_id) else "unverifiable")
    normalized = {
        **item,
        "expression_id": expression_id,
        "lead_id": _clean(item.get("lead_id") or "unassigned"),
        "lead_name": _clean(item.get("lead_name") or item.get("title") or "未命名需求"),
        "platform": platform,
        "platform_family": platform_family(platform),
        "source_url": source_url,
        "title": title,
        "body": body,
        "author_id": author_id,
        "root_discussion_id": root_id,
        "published_at": published.isoformat() if published else None,
        "behavior_strength": behavior,
        "demand_type": demand_type,
        "signal_type": (_clean(item.get("signal_type")).lower() or ("noise" if is_commercial else infer_signal_type(text_for_rules, is_commercial))),
        "is_commercial": is_commercial,
        "is_relevant": _bool_or(item.get("is_relevant"), True),
        "source_url_missing": source_url_missing,
        "author_missing": author_missing,
        "root_discussion_missing": root_missing,
        "published_at_missing": published_missing,
        "verification_status": verification_status,
        "url_reachable": item.get("url_reachable"),
        "language": _clean(item.get("language")),
        "matched_queries": [str(x) for x in matched if str(x).strip()],
        "observed_at": _clean(item.get("observed_at") or datetime.now(timezone.utc).isoformat()),
    }
    material = "\0".join([
        normalized["platform"], normalized["source_url"], normalized["expression_id"],
        normalized["author_id"], normalized["body"], normalized["published_at"] or "",
    ])
    normalized["evidence_hash"] = hashlib.sha256(material.encode("utf-8")).hexdigest()
    return normalized


def dedupe_expressions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    output: list[dict[str, Any]] = []
    for row in rows:
        item = normalize_expression(row)
        key = f"{item['platform']}|{item['expression_id']}"
        if not item["expression_id"]:
            key = item["evidence_hash"]
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output


def _unique(values: Iterable[str]) -> set[str]:
    return {v for v in values if v}


def grade_lead(rows: list[dict[str, Any]], as_of: date | None = None, audit_status: str = "rule_based") -> dict[str, Any]:
    as_of = as_of or date.today()
    audit_status = _clean(audit_status).lower() or "rule_based"
    items = dedupe_expressions(rows)
    commercial = [x for x in items if x["is_commercial"]]
    valid = [x for x in items if not x["is_commercial"] and x["is_relevant"]]
    total = len(valid)
    authors = _unique(x["author_id"] for x in valid)
    roots = _unique(x["root_discussion_id"] for x in valid)
    active_authors = _unique(x["author_id"] for x in valid if x["demand_type"] in ACTIVE_DEMAND_TYPES)
    strong = sum(1 for x in valid if x["behavior_strength"] == "strong")
    medium = sum(1 for x in valid if x["behavior_strength"] == "medium")
    platforms = sorted({x["platform"] for x in valid})
    source_backed = [x for x in valid if x.get("source_url") and x.get("author_id")]
    discussion_platforms = sorted({x["platform"] for x in source_backed if x["platform_family"] == "discussion"})
    non_discussion_platforms = sorted({x["platform"] for x in source_backed if x["platform_family"] != "discussion"})
    cross_source = (len(discussion_platforms) >= 2) or (bool(discussion_platforms) and bool(non_discussion_platforms))
    root_counts = Counter(x["root_discussion_id"] for x in valid)
    max_root_count = max(root_counts.values(), default=0)
    max_root_pct = round(max_root_count / total * 100, 2) if total else 0.0
    commercial_pct = round(len(commercial) / len(items) * 100, 2) if items else 0.0
    unknown_authors = sum(1 for x in valid if not x["author_id"])
    unknown_author_pct = round(unknown_authors / total * 100, 2) if total else 0.0
    dates = [parse_date(x["published_at"]) for x in valid]
    known_dates = [d for d in dates if d]
    within_30 = sum(1 for d in known_dates if 0 <= (as_of - d).days <= 30)
    within_90 = sum(1 for d in known_dates if 0 <= (as_of - d).days <= 90)
    within_180 = sum(1 for d in known_dates if 0 <= (as_of - d).days <= 180)
    within_360 = sum(1 for d in known_dates if 0 <= (as_of - d).days <= 360)
    missing_url_pct = round(sum(1 for x in valid if x.get("source_url_missing")) / total * 100, 2) if total else 0.0
    missing_author_pct = round(sum(1 for x in valid if x.get("author_missing")) / total * 100, 2) if total else 0.0
    missing_root_pct = round(sum(1 for x in valid if x.get("root_discussion_missing")) / total * 100, 2) if total else 0.0
    missing_published_pct = round(sum(1 for x in valid if x.get("published_at_missing")) / total * 100, 2) if total else 0.0
    unverifiable_pct = round(sum(1 for x in valid if x.get("verification_status") == "unverifiable") / total * 100, 2) if total else 0.0
    unreachable_pct = round(sum(1 for x in valid if x.get("url_reachable") is False) / total * 100, 2) if total else 0.0
    signal_type_counts = dict(Counter(x.get("signal_type", "other") for x in valid))
    evidence_integrity = {
        "missing_url_pct": missing_url_pct,
        "missing_author_pct": missing_author_pct,
        "missing_root_pct": missing_root_pct,
        "missing_published_at_pct": missing_published_pct,
        "unverifiable_pct": unverifiable_pct,
        "unreachable_url_pct": unreachable_pct,
    }
    metrics = {
        "total_expressions": len(items),
        "valid_expressions": total,
        "commercial_expressions": len(commercial),
        "commercial_content_pct": commercial_pct,
        "independent_authors": len(authors),
        "independent_root_discussions": len(roots),
        "active_demand_authors": len(active_authors),
        "strong_expressions": strong,
        "medium_expressions": medium,
        "max_root_post_contribution_pct": max_root_pct,
        "platforms": platforms,
        "discussion_platforms": discussion_platforms,
        "non_discussion_platforms": non_discussion_platforms,
        "platform_count": len(platforms),
        "cross_source_confirmed": cross_source,
        "unknown_author_pct": unknown_author_pct,
        "time_window_30d": within_30,
        "time_window_90d": within_90,
        "time_window_180d": within_180,
        "time_window_360d": within_360,
        "earliest_published_at": min(known_dates).isoformat() if known_dates else None,
        "latest_published_at": max(known_dates).isoformat() if known_dates else None,
        "signal_type_counts": signal_type_counts,
        "evidence_integrity": evidence_integrity,
    }
    reasons: list[str] = []
    downgrades: list[str] = []
    if total == 0:
        reasons.append("insufficient_evidence:no_valid_expressions")
        return {"grade": "D", "metrics": metrics, "reasons": reasons, "downgrades": downgrades, "audit_status": audit_status}

    a_core_ok = (
        total >= 15 and len(authors) >= 15 and len(roots) >= 5
        and len(active_authors) >= 5 and len({p for p in platforms if p in TIER1_DISCUSSION}) >= 2
        and max_root_pct <= 30 and strong >= 3 and within_180 >= 10
        and commercial_pct <= 10
    )
    a_ok = a_core_ok and audit_status == "approved"
    b_ok = (
        total >= 8 and len(authors) >= 5 and len(roots) >= 3
        and len(active_authors) >= 3 and max_root_pct <= 50
        and (strong >= 2 or medium >= 5) and within_180 >= 5
        and commercial_pct <= 20
    )
    c_ok = (
        len(active_authors) >= 3 and len(roots) >= 3
        and (strong + medium) >= 1 and within_360 >= 1
    )
    if a_ok:
        grade = "A"
    elif b_ok:
        grade = "B"
    elif c_ok:
        grade = "C"
    else:
        grade = "D"

    if total and unknown_author_pct > 50:
        if grade in {"A", "B", "C"}:
            grade = "C" if grade != "C" else "D"
            downgrades.append("author_independence_insufficient")
        reasons.append("author_independence_insufficient:>50% expressions have no author id")
    if a_core_ok and audit_status != "approved":
        if grade == "A":
            grade = "B"
        downgrades.append("double_audit_not_approved")
        reasons.append("audit_not_approved_for_A: cap at B until relevance/classification audit passes")
    if commercial_pct > 20 and grade in {"A", "B"}:
        grade = "C"
        downgrades.append("commercial_content_over_20pct")
        reasons.append("commercial_content_over_20pct")
    if max_root_pct > 50 and grade in {"A", "B", "C"}:
        grade = "D"
        downgrades.append("single_root_discussion_dominates")
        reasons.append("single_root_discussion_dominates:max_root_contribution_gt_50pct")
    integrity_reasons: list[str] = []
    if missing_url_pct > 20:
        integrity_reasons.append("source_url_integrity_insufficient")
    if missing_root_pct > 20:
        integrity_reasons.append("root_discussion_integrity_insufficient")
    if integrity_reasons and grade in {"A", "B", "C"}:
        grade = {"A": "B", "B": "C", "C": "D"}[grade]
        downgrades.extend(integrity_reasons)
        reasons.extend(integrity_reasons)
    if unverifiable_pct > 50 and grade in {"A", "B", "C"}:
        grade = "D"
        downgrades.append("unverifiable_source_majority")
        reasons.append("unverifiable_source_majority:>50pct")
    if unreachable_pct > 20 and grade in {"A", "B", "C"}:
        grade = {"A": "B", "B": "C", "C": "D"}[grade]
        downgrades.append("unreachable_url_integrity_insufficient")
        reasons.append("unreachable_url_integrity_insufficient:>20pct")
    if total == 0 or (grade == "D" and not reasons):
        reasons.append("insufficient_evidence")
    if grade in {"A", "B", "C"}:
        reasons.append("thresholds_passed" if not downgrades else "thresholds_passed_after_downgrade")
    return {
        "grade": grade,
        "metrics": metrics,
        "reasons": reasons,
        "downgrades": downgrades,
        "audit_status": audit_status,
        "cross_source_confirmed": cross_source,
        "decision_gate": "deep_amazon_and_1688" if grade in {"A", "B"} and cross_source else "light_amazon_check" if grade == "B" else "observe_and_sample" if grade == "C" else "archive_only",
    }


def _load_rows(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return data["items"]
    if isinstance(data, dict) and isinstance(data.get("expressions"), list):
        return data["expressions"]
    raise ValueError("input JSON must be a list or contain items/expressions")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grade off-platform demand evidence A/B/C/D")
    parser.add_argument("--input", type=Path, required=True, help="normalized expressions JSON")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--as-of", default=date.today().isoformat())
    parser.add_argument("--audit-status", default="rule_based", choices=["rule_based", "approved", "pending", "rejected"])
    args = parser.parse_args(argv)
    as_of = parse_date(args.as_of)
    if not as_of:
        print(f"invalid --as-of: {args.as_of}", file=sys.stderr)
        return 2
    try:
        result = grade_lead(_load_rows(args.input), as_of=as_of, audit_status=args.audit_status)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
