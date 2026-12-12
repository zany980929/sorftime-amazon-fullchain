#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Repeatable Listing 8-dimension score + five quality gates (P2-17).

Input: one listing JSON (see ``references/listing-score.example.json``).
Output: per-dimension scores, total /100, grade and five machine-readable gates.

Dimensions (100 points total):
    Title /15, Bullet Points /15, Images /15, A+ Content /10,
    Description /10, Pricing /10, Reviews /15, SEO Coverage /10.

Five quality gates (all must PASS before a listing may be marked FINAL):
    policy_snapshot_gate  官方政策快照 168h 内且 FINAL_POLICY_VERIFIED
    compliance_gate       listing_compliance / profile 审计未 FAIL
    keyword_coverage_gate 目标关键词覆盖率 >= 80%
    structure_gate        标题/五点/描述/后台词结构完整、无占位
    score_gate            总分 >= 75 且无单项 < 50%

When ``--no-image-mode`` is set (or ``images.available=false``), the Images
dimension is ``NOT_SCORED`` instead of 0: the total is normalised over the
scored dimensions so a missing image capability does not fake a low score.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "amz-listing-score-v1"
DIMENSIONS = [
    ("title", "Title", 15),
    ("bullets", "Bullet Points", 15),
    ("images", "Images", 15),
    ("a_plus", "A+ Content", 10),
    ("description", "Description", 10),
    ("pricing", "Pricing", 10),
    ("reviews", "Reviews", 15),
    ("seo", "SEO Coverage", 10),
]
PROMO_WORDS = ("best seller", "bestseller", "#1", "number one", "free shipping", "amazon's choice", "100% safe")
PLACEHOLDER_RE = re.compile(r"^(n/?a|tbd|todo|placeholder|lorem|待补|待填|xxx+|\d+)$", re.I)
WORD_RE = re.compile(r"[a-z0-9]+", re.I)


def _norm(value: Any) -> str:
    return " ".join(str(value or "").lower().split())


def _tokens(text: str) -> list[str]:
    return WORD_RE.findall(_norm(text))


def _contains_phrase(haystack: str, phrase: str) -> bool:
    phrase = _norm(phrase)
    if not phrase:
        return False
    if phrase in haystack:
        return True
    # tolerate singular/plural and hyphen/space differences
    compact_hay = re.sub(r"[\s\-]+", "", haystack)
    compact_phrase = re.sub(r"[\s\-]+", "", phrase)
    return bool(compact_phrase) and compact_phrase in compact_hay


def _bullet_text(listing: dict) -> list[str]:
    raw = listing.get("bullets") or listing.get("bullet_points") or []
    if isinstance(raw, str):
        raw = [raw]
    return [str(x) for x in raw if str(x).strip()]


def _target_keywords(listing: dict) -> list[str]:
    words = listing.get("target_keywords") or listing.get("keywords") or []
    if isinstance(words, str):
        words = re.split(r"[,;\n]", words)
    return [str(w).strip() for w in words if str(w).strip()]


def _images(listing: dict) -> dict:
    images = listing.get("images")
    return images if isinstance(images, dict) else {}


def _score_title(listing: dict) -> tuple[int, list[str]]:
    title = str(listing.get("title") or "").strip()
    notes: list[str] = []
    if not title:
        return 0, ["标题为空"]
    score = 2
    primary = str(listing.get("primary_keyword") or "").strip()
    targets = _target_keywords(listing)
    norm_title = _norm(title)
    if primary and _contains_phrase(norm_title, primary):
        score += 3
        notes.append("核心词已前置/命中")
    elif any(_contains_phrase(norm_title, kw) for kw in targets):
        score += 2
        notes.append("含目标词，但未确认核心词前 80 字符")
    else:
        notes.append("标题未命中任何目标关键词")
    brand = str(listing.get("brand") or "").strip()
    if brand and brand.lower() in norm_title:
        score += 2
        notes.append("含品牌")
    length = len(title)
    if length <= 200:
        score += 3
    else:
        notes.append(f"标题 {length} 字符 > 200")
    subtitle = str(listing.get("subtitle") or "").strip()
    main_length = len(title.split("|")[0].split("—")[0].strip()) if subtitle else length
    if main_length <= 75:
        score += 3
    elif main_length <= 100:
        score += 1
        notes.append(f"主标题 {main_length} 字符 > 75（两段式新规）")
    else:
        notes.append(f"主标题 {main_length} 字符过长")
    first80 = _norm(title[:80])
    if primary and _contains_phrase(first80, primary):
        score += 2
    return min(score, 15), notes


def _score_bullets(listing: dict) -> tuple[int, list[str]]:
    bullets = _bullet_text(listing)
    notes: list[str] = []
    if not bullets:
        return 0, ["缺少五点描述"]
    score = 0
    if len(bullets) >= 5:
        score += 4
    elif len(bullets) >= 3:
        score += 2
        notes.append(f"只有 {len(bullets)} 条要点，建议 5 条")
    else:
        notes.append(f"只有 {len(bullets)} 条要点")
    good_length = sum(1 for b in bullets if 20 <= len(b) <= 500)
    if good_length == len(bullets):
        score += 3
    elif good_length >= max(1, len(bullets) - 1):
        score += 2
        notes.append("部分要点长度不在 20-500 字符")
    else:
        notes.append("多条要点长度不在 20-500 字符")
    targets = _target_keywords(listing)
    embedded = sum(1 for b in bullets if any(_contains_phrase(_norm(b), kw) for kw in targets))
    if targets and embedded >= min(3, len(bullets)):
        score += 3
    elif embedded:
        score += 1
        notes.append(f"仅 {embedded} 条要点嵌入目标关键词")
    benefit_first = sum(1 for b in bullets if re.match(r"\s*[A-Z][A-Z0-9 ,'&+/-]{5,}(?:—|:|-|–)", b))
    if benefit_first >= 3:
        score += 2
    elif benefit_first:
        score += 1
        notes.append(f"仅 {benefit_first} 条利益前置格式")
    if len(set(_norm(b) for b in bullets)) == len(bullets):
        score += 1
    else:
        notes.append("要点存在完全重复")
    text = " ".join(bullets).lower()
    promo = [w for w in PROMO_WORDS if w in text]
    if not promo:
        score += 2
    else:
        notes.append("要点含促销/绝对化词：" + ", ".join(promo))
    return min(score, 15), notes


def _score_images(listing: dict) -> tuple[int | None, list[str], bool]:
    images = _images(listing)
    if images.get("available") is False:
        return None, ["images.available=false：进入无图模式，图片维度不评分"], True
    count = int(images.get("count") or listing.get("image_count") or 0)
    score = 0
    notes: list[str] = []
    if count >= 7:
        score += 6
    elif count >= 5:
        score += 4
        notes.append(f"图片 {count} 张，建议 7 张以上")
    elif count >= 1:
        score += 2
        notes.append(f"图片仅 {count} 张")
    else:
        notes.append("没有商品图片")
    if images.get("white_background") is True:
        score += 3
    else:
        notes.append("主图白底未确认")
    if images.get("infographic") is True:
        score += 2
    else:
        notes.append("缺信息图")
    if images.get("lifestyle") is True:
        score += 2
    else:
        notes.append("缺场景图")
    if images.get("size_reference") is True:
        score += 1
    else:
        notes.append("缺尺寸参考图")
    if images.get("video") is True:
        score += 1
    else:
        notes.append("无视频")
    return min(score, 15), notes, False


def _score_a_plus(listing: dict) -> tuple[int, list[str]]:
    a_plus = listing.get("a_plus") if isinstance(listing.get("a_plus"), dict) else {}
    notes: list[str] = []
    if not a_plus.get("present"):
        return 0, ["无 A+ 内容"]
    score = 4
    for field, label in (("brand_story", "品牌故事"), ("comparison_table", "对比表"), ("scenario_images", "场景图")):
        if a_plus.get(field) is True:
            score += 2
        else:
            notes.append(f"A+ 缺{label}")
    return min(score, 10), notes


def _score_description(listing: dict) -> tuple[int, list[str]]:
    description = str(listing.get("description") or "").strip()
    notes: list[str] = []
    if not description:
        return 0, ["描述为空"]
    score = 2
    if len(description) >= 800:
        score += 2
    elif len(description) >= 300:
        score += 1
        notes.append("描述偏短（<800 字符）")
    else:
        notes.append("描述过短（<300 字符）")
    if "?" in description or "？" in description:
        score += 2
    else:
        notes.append("描述缺问题引入")
    targets = _target_keywords(listing)
    covered = sum(1 for kw in targets if _contains_phrase(_norm(description), kw))
    if targets and covered >= 2:
        score += 2
    elif covered:
        score += 1
        notes.append("描述覆盖关键词偏少")
    if re.search(r"(shop now|order now|add to cart|buy now|立即|点击|下单)", description, re.I):
        score += 2
    else:
        notes.append("描述缺行动号召")
    return min(score, 10), notes


def _score_pricing(listing: dict) -> tuple[int, list[str]]:
    pricing = listing.get("pricing") if isinstance(listing.get("pricing"), dict) else {}
    price = pricing.get("price")
    if price is None:
        price = listing.get("price")
    notes: list[str] = []
    try:
        price = float(price)
    except (TypeError, ValueError):
        return 0, ["缺少价格"]
    score = 3
    median = pricing.get("category_median_price")
    if median is not None:
        try:
            median = float(median)
        except (TypeError, ValueError):
            median = None
    if median and median > 0:
        ratio = price / median
        if 0.75 <= ratio <= 1.05:
            score += 4
        elif 0.6 <= ratio <= 1.3:
            score += 2
            notes.append(f"价格 ${price:.2f} 偏离类目中位 ${median:.2f}")
        else:
            notes.append(f"价格 ${price:.2f} 明显偏离类目中位 ${median:.2f}")
    if pricing.get("coupon_or_deal") is True:
        score += 3
    else:
        notes.append("无 Coupon/Deal")
    return min(score, 10), notes


def _score_reviews(listing: dict) -> tuple[int, list[str]]:
    reviews = listing.get("reviews") if isinstance(listing.get("reviews"), dict) else {}
    notes: list[str] = []
    try:
        rating = float(reviews.get("rating"))
    except (TypeError, ValueError):
        rating = None
    try:
        count = int(reviews.get("review_count") or 0)
    except (TypeError, ValueError):
        count = 0
    score = 0
    if rating is not None:
        if rating >= 4.5:
            score += 6
        elif rating >= 4.0:
            score += 4
        else:
            notes.append(f"评分 {rating} < 4.0")
    else:
        notes.append("缺少评分")
    if count >= 100:
        score += 5
    elif count >= 30:
        score += 3
        notes.append(f"评论 {count} 条，建议 100+")
    elif count >= 10:
        score += 1
        notes.append(f"评论仅 {count} 条")
    else:
        notes.append(f"评论仅 {count} 条")
    if reviews.get("recent_positive") is True:
        score += 4
    else:
        notes.append("近期评论正面性未确认")
    return min(score, 15), notes


def _score_seo(listing: dict) -> tuple[int, list[str], dict]:
    targets = _target_keywords(listing)
    title = _norm(listing.get("title"))
    subtitle = _norm(listing.get("subtitle"))
    bullets = _norm(" ".join(_bullet_text(listing)))
    description = _norm(listing.get("description"))
    backend = _norm(listing.get("backend_keywords"))
    haystack = " ".join([title, subtitle, bullets, description])
    coverage_rows = []
    hit = 0
    for kw in targets:
        in_title = _contains_phrase(title, kw)
        in_bullets = _contains_phrase(bullets, kw)
        in_desc = _contains_phrase(description, kw)
        if in_title or in_bullets or in_desc:
            hit += 1
        coverage_rows.append(
            {"keyword": kw, "in_title": in_title, "in_bullets": in_bullets, "in_description": in_desc, "covered": in_title or in_bullets or in_desc}
        )
    coverage = (hit / len(targets)) if targets else 0.0
    notes: list[str] = []
    score = 0
    if coverage >= 0.8:
        score += 6
    elif coverage >= 0.6:
        score += 4
        notes.append(f"关键词覆盖率 {coverage:.0%} < 80%")
    elif coverage >= 0.4:
        score += 2
        notes.append(f"关键词覆盖率 {coverage:.0%} < 60%")
    else:
        notes.append(f"关键词覆盖率 {coverage:.0%} 过低")
    long_tail = [kw for kw in targets if len(_tokens(kw)) >= 3]
    long_tail_hit = sum(1 for kw in long_tail if _contains_phrase(haystack, kw) or _contains_phrase(backend, kw))
    if long_tail and long_tail_hit >= max(1, len(long_tail) // 2):
        score += 2
    elif long_tail:
        notes.append("长尾词覆盖不足")
    if backend and not _contains_phrase(backend, str(listing.get("brand") or "")):
        score += 2
    else:
        notes.append("后台关键词为空或含品牌词")
    return min(score, 10), notes, {"coverage": round(coverage, 4), "total_keywords": len(targets), "covered": hit, "rows": coverage_rows}


def _structure_gate(listing: dict) -> dict:
    problems: list[str] = []
    warnings: list[str] = []
    title = str(listing.get("title") or "").strip()
    bullets = _bullet_text(listing)
    description = str(listing.get("description") or "").strip()
    if not title:
        problems.append("标题为空")
    if len(bullets) < 5:
        problems.append(f"五点仅 {len(bullets)} 条")
    for index, bullet in enumerate(bullets, start=1):
        text = bullet.strip()
        if len(text) < 20 or PLACEHOLDER_RE.match(text):
            problems.append(f"第 {index} 条要点缺失/占位")
    if not description:
        problems.append("描述为空")
    if not _target_keywords(listing):
        warnings.append("未提供目标关键词，SEO 覆盖率按 0 处理")
    if not listing.get("backend_keywords"):
        warnings.append("后台关键词为空")
    status = "FAIL" if problems else ("WARN" if warnings else "PASS")
    return {"gate": "structure_gate", "status": status, "problems": problems, "warnings": warnings}


def _policy_gate(listing: dict) -> dict:
    policy = listing.get("policy") if isinstance(listing.get("policy"), dict) else {}
    status = str(policy.get("snapshot_status") or listing.get("listing_policy_status") or "").upper()
    age = policy.get("age_hours")
    problems: list[str] = []
    if status != "FINAL_POLICY_VERIFIED":
        problems.append(f"政策快照状态为 {status or 'UNKNOWN'}，不是 FINAL_POLICY_VERIFIED")
    try:
        if age is not None and float(age) > 168:
            problems.append(f"政策快照 {age} 小时 > 168 小时")
    except (TypeError, ValueError):
        pass
    return {
        "gate": "policy_snapshot_gate",
        "status": "FAIL" if problems else "PASS",
        "problems": problems,
        "warnings": [],
        "note": "无浏览器/抓取工具时只能 DRAFT_POLICY_UNVERIFIED；不得把模型记忆当官方快照",
    }


def _compliance_gate(listing: dict) -> dict:
    compliance = listing.get("compliance") if isinstance(listing.get("compliance"), dict) else {}
    status = str(compliance.get("status") or "").upper()
    problems: list[str] = []
    warnings: list[str] = []
    if status == "FAIL" or status == "BLOCKED":
        problems.append("listing_compliance 审计 FAIL/BLOCKED")
    elif status == "PASS_WITH_WARNINGS":
        warnings.append("listing_compliance 有警告，需人工确认")
    elif status != "PASS":
        warnings.append("未提供 listing_compliance 审计结果")
    return {"gate": "compliance_gate", "status": "FAIL" if problems else ("WARN" if warnings else "PASS"), "problems": problems, "warnings": warnings}


def _keyword_gate(coverage: dict) -> dict:
    target = coverage.get("coverage", 0.0)
    problems: list[str] = []
    warnings: list[str] = []
    if not coverage.get("total_keywords"):
        warnings.append("无目标关键词，覆盖率不可计算")
    if target < 0.6:
        problems.append(f"关键词覆盖率 {target:.0%} < 60%")
    elif target < 0.8:
        warnings.append(f"关键词覆盖率 {target:.0%} < 80%")
    return {
        "gate": "keyword_coverage_gate",
        "status": "FAIL" if problems else ("WARN" if warnings else "PASS"),
        "problems": problems,
        "warnings": warnings,
        "coverage": target,
    }


def _score_gate(dimensions: list[dict], total: int) -> dict:
    problems: list[str] = []
    warnings: list[str] = []
    if total < 60:
        problems.append(f"总分 {total} < 60")
    elif total < 75:
        warnings.append(f"总分 {total} < 75")
    for dim in dimensions:
        if dim.get("status") == "NOT_SCORED":
            continue
        ratio = dim["score"] / dim["max"] if dim["max"] else 0
        if ratio < 0.5:
            problems.append(f"{dim['name']} {dim['score']}/{dim['max']} < 50%")
    return {
        "gate": "score_gate",
        "status": "FAIL" if problems else ("WARN" if warnings else "PASS"),
        "problems": problems,
        "warnings": warnings,
        "total": total,
    }


def score_listing(listing: dict, *, no_image_mode: bool = False) -> dict:
    if not isinstance(listing, dict):
        raise ValueError("listing 必须是 JSON 对象")
    raw_scores: dict[str, tuple[int | None, list[str]]] = {}
    raw_scores["title"] = _score_title(listing)
    raw_scores["bullets"] = _score_bullets(listing)
    image_score, image_notes, images_not_scored = _score_images(listing)
    if no_image_mode:
        image_score, images_not_scored = None, True
        image_notes = image_notes + ["--no-image-mode：图片维度 NOT_SCORED"]
    raw_scores["images"] = (image_score, image_notes)
    raw_scores["a_plus"] = _score_a_plus(listing)
    raw_scores["description"] = _score_description(listing)
    raw_scores["pricing"] = _score_pricing(listing)
    raw_scores["reviews"] = _score_reviews(listing)
    seo_score, seo_notes, seo_detail = _score_seo(listing)
    raw_scores["seo"] = (seo_score, seo_notes)

    dimensions = []
    scored_max = 0
    scored_sum = 0
    for key, label, maximum in DIMENSIONS:
        score, notes = raw_scores[key]
        not_scored = score is None
        entry = {
            "dimension": key,
            "name": label,
            "score": score,
            "max": maximum,
            "status": "NOT_SCORED" if not_scored else "SCORED",
            "notes": notes,
        }
        if not not_scored:
            scored_sum += score
            scored_max += maximum
        dimensions.append(entry)
    total = round(scored_sum / scored_max * 100) if scored_max else 0
    if total >= 90:
        grade = "Excellent"
    elif total >= 75:
        grade = "Good"
    elif total >= 60:
        grade = "Average"
    else:
        grade = "Needs work"

    gates = [
        _policy_gate(listing),
        _compliance_gate(listing),
        _keyword_gate(seo_detail),
        _structure_gate(listing),
        _score_gate(dimensions, total),
    ]
    failed = [g["gate"] for g in gates if g["status"] == "FAIL"]
    warned = [g["gate"] for g in gates if g["status"] == "WARN"]
    if failed:
        listing_status = "BLOCKED"
    elif warned:
        listing_status = "DRAFT_NEEDS_REVIEW"
    else:
        listing_status = "FINAL_READY"
    can_mark_final = listing_status == "FINAL_READY" and total >= 75
    return {
        "schema_version": SCHEMA_VERSION,
        "listing_id": listing.get("listing_id") or listing.get("asin") or None,
        "marketplace": listing.get("marketplace") or "US",
        "scoring_mode": "no_image" if any(d["status"] == "NOT_SCORED" for d in dimensions) else "full",
        "dimensions": dimensions,
        "total": total,
        "max_scored": scored_max,
        "grade": grade,
        "gates": gates,
        "failed_gates": failed,
        "warned_gates": warned,
        "listing_status": listing_status,
        "can_mark_final": can_mark_final,
        "keyword_coverage": seo_detail,
        "notes": [
            "评分来自确定性规则；不替代人工评审。",
            "无图模式下列表图片维度为 NOT_SCORED，总分按已评分维度归一化。",
        ],
    }


def summarize_human(result: dict) -> str:
    lines = [
        f"listing_id={result.get('listing_id')} marketplace={result.get('marketplace')} scoring_mode={result.get('scoring_mode')}",
        f"total={result['total']}/100 grade={result['grade']} listing_status={result['listing_status']} can_mark_final={result['can_mark_final']}",
    ]
    for dim in result["dimensions"]:
        if dim["status"] == "NOT_SCORED":
            lines.append(f"{dim['name']:<14} NOT_SCORED")
        else:
            lines.append(f"{dim['name']:<14} {dim['score']:>2}/{dim['max']:<2} " + ("; ".join(dim["notes"][:2]) if dim["notes"] else ""))
    for gate in result["gates"]:
        detail = "; ".join(gate.get("problems", []) + gate.get("warnings", []))
        lines.append(f"gate {gate['gate']:<24} {gate['status']:<5} {detail}")
    lines.append(f"keyword_coverage={result['keyword_coverage']['coverage']:.0%} ({result['keyword_coverage']['covered']}/{result['keyword_coverage']['total_keywords']})")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Listing 8 维度评分 + 五维质量门（确定性、可重复）")
    parser.add_argument("--input", type=Path, required=True, help="listing JSON")
    parser.add_argument("--output", type=Path, help="评分结果 JSON")
    parser.add_argument("--no-image-mode", action="store_true", help="无图模式：图片维度 NOT_SCORED")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--fail-under", type=int, default=None, help="总分低于该值时退出码 2")
    args = parser.parse_args(argv)
    path = args.input.expanduser()
    if not path.exists():
        print(f"ERROR: 输入文件不存在：{path}", file=sys.stderr)
        return 2
    try:
        listing = json.loads(path.read_text(encoding="utf-8"))
        result = score_listing(listing, no_image_mode=args.no_image_mode)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.expanduser().parent.mkdir(parents=True, exist_ok=True)
        args.output.expanduser().write_text(text + "\n", encoding="utf-8")
        print(args.output.expanduser())
    if args.json:
        print(text)
    else:
        print(summarize_human(result))
    if args.fail_under is not None and result["total"] < args.fail_under:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
