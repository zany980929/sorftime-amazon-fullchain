#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Live/offline ASIN regression for the R6 overseas demand radar.

Only product and review summaries are emitted. Reviewer names, profile URLs and
individual review text are deliberately excluded from the persisted summary.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

CallRunner = Callable[[str, dict[str, Any]], dict[str, Any]]


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _first(data: dict[str, Any], *names: str, default: Any = None) -> Any:
    for name in names:
        if name in data and data[name] is not None:
            return data[name]
    return default


def _call_sorftime(endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
    command = ["sorftime", "api", endpoint, json.dumps(params, ensure_ascii=False, separators=(",", ":")), "--domain", "1"]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"sorftime {endpoint} failed: rc={proc.returncode} stderr={proc.stderr[-1000:]}")
    text = proc.stdout.strip()
    if not text:
        raise RuntimeError(f"sorftime {endpoint} returned empty stdout")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"sorftime {endpoint} returned non-JSON output: {text[:500]}") from exc


def _live_runner(endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
    return _call_sorftime(endpoint, params)


def _parse_product(asin: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    if payload.get("Code", payload.get("code")) != 0:
        return None
    data = payload.get("Data") or payload.get("data")
    if not isinstance(data, dict):
        return None
    actual_asin = _clean(data.get("Asin") or data.get("ASIN") or data.get("asin"))
    if actual_asin and actual_asin.upper() != asin.upper():
        return None
    title = _clean(data.get("Title") or data.get("title"))
    if not title:
        return None
    return {
        "asin": actual_asin or asin,
        "title": title,
        "brand": _clean(data.get("Brand") or data.get("brand")),
        "price": data.get("SalesPrice") or data.get("Price") or data.get("price"),
        "rating": data.get("Ratings") or data.get("Star") or data.get("rating"),
        "review_count": _first(data, "ReviewsCount", "ReviewCount", "RatingsCount", "ReviewQuantity", default=None),
        "category": data.get("Category"),
        "bsr": data.get("BsrCategory"),
    }


def _parse_reviews(payload: dict[str, Any], observed_at: str) -> dict[str, Any]:
    items = payload.get("Data") or payload.get("data") or []
    if not isinstance(items, list):
        items = []
    stars: list[int] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            stars.append(int(item.get("Star") or item.get("star") or 0))
        except (TypeError, ValueError):
            continue
    # Hash the raw review payload but never persist review text/names.
    return {
        "review_count": len(items),
        "negative_count": sum(1 for x in stars if 0 < x <= 3),
        "positive_count": sum(1 for x in stars if x >= 4),
        "average_star": round(sum(stars) / len(stars), 2) if stars else None,
        "request_consumed": payload.get("RequestConsumed") or payload.get("requestConsumed"),
        "payload_sha256": _sha(payload),
        "observed_at": observed_at,
    }


def run_asin_regression(
    asin: str,
    live: bool = False,
    product_payload: dict[str, Any] | None = None,
    review_payload: dict[str, Any] | None = None,
    runner: CallRunner | None = None,
) -> dict[str, Any]:
    asin = _clean(asin).upper()
    if not asin:
        raise ValueError("asin is required")
    runner = runner or _live_runner
    observed_at = datetime.now(timezone.utc).isoformat()
    product_consumed = None
    review_consumed = None
    if product_payload is None:
        if not live:
            return {"asin": asin, "status": "BLOCKED", "observed_at": observed_at, "error": "product_fixture_missing"}
        try:
            product_payload = runner("ProductRequest", {"asin": asin})
        except Exception as exc:
            return {"asin": asin, "status": "BLOCKED", "observed_at": observed_at, "error": f"product_request_failed:{type(exc).__name__}:{exc}"}
    product_consumed = product_payload.get("RequestConsumed") or product_payload.get("requestConsumed")
    product = _parse_product(asin, product_payload)
    if not product:
        return {"asin": asin, "status": "BLOCKED", "observed_at": observed_at, "error": "product_data_missing_or_invalid", "request_consumed": product_consumed}
    if review_payload is None:
        if not live:
            return {"asin": asin, "status": "PARTIAL", "observed_at": observed_at, "product": product, "error": "review_fixture_missing", "request_consumed": product_consumed}
        try:
            review_payload = runner("ProductReviewsQuery", {"asin": asin, "pageIndex": 1})
        except Exception as exc:
            return {"asin": asin, "status": "PARTIAL", "observed_at": observed_at, "product": product, "error": f"reviews_request_failed:{type(exc).__name__}:{exc}", "request_consumed": product_consumed}
    if review_payload.get("Code", review_payload.get("code")) != 0:
        return {"asin": asin, "status": "PARTIAL", "observed_at": observed_at, "product": product, "error": "reviews_data_missing_or_invalid", "request_consumed": product_consumed}
    review_summary = _parse_reviews(review_payload, observed_at)
    review_consumed = review_summary.get("request_consumed")
    return {
        "asin": asin,
        "status": "PASS",
        "observed_at": observed_at,
        "request_consumed": (product_consumed or 0) + (review_consumed or 0),
        "product": product,
        "review_summary": review_summary,
        "evidence": {
            "product_payload_sha256": _sha(product_payload),
            "review_payload_sha256": review_summary["payload_sha256"],
        },
    }


def compare_rounds(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    if len(rounds) < 2:
        return {"status": "INSUFFICIENT_ROUNDS", "changed_fields": []}
    baseline = rounds[0].get("product") or {}
    changed: set[str] = set()
    for item in rounds[1:]:
        product = item.get("product") or {}
        for field in ("title", "brand", "price"):
            if product.get(field) != baseline.get(field):
                changed.add(field)
    if changed:
        return {"status": "DRIFT", "changed_fields": sorted(changed)}
    return {"status": "STABLE", "changed_fields": []}


def render_regression_report(payload: dict[str, Any]) -> str:
    import html
    rows: list[str] = []
    for asin, data in (payload.get("asins") or {}).items():
        runs = data.get("runs") or []
        latest = runs[-1] if runs else {}
        product = latest.get("product") or {}
        review = latest.get("review_summary") or {}
        comparison = data.get("comparison") or {}
        rows.append(
            "<tr>"
            f"<td><b>{html.escape(asin)}</b><br><span>{html.escape(product.get('title',''))}</span></td>"
            f"<td>{html.escape(str(latest.get('status','')))}</td>"
            f"<td>{html.escape(str(comparison.get('status','')))}</td>"
            f"<td>{html.escape(str(latest.get('request_consumed','')))}</td>"
            f"<td>review_count={html.escape(str(review.get('review_count','')))}<br>negative={html.escape(str(review.get('negative_count','')))}<br>positive={html.escape(str(review.get('positive_count','')))}</td>"
            f"<td><code>{html.escape(str((latest.get('evidence') or {}).get('review_payload_sha256',''))[:16])}</code></td>"
            "</tr>"
        )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>R6 ASIN 回归</title><style>body{{font:15px/1.7 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;background:#f7f4ee;color:#172237;margin:0}}main{{max-width:1100px;margin:auto;padding:28px}}.hero{{background:#15243b;color:white;border-radius:18px;padding:24px}}table{{width:100%;border-collapse:collapse;background:#fffdf8;margin-top:18px}}th,td{{border-bottom:1px solid #ddd3c5;padding:10px;text-align:left;vertical-align:top}}th{{background:#ece5da}}code{{word-break:break-all}}.note{{color:#657184;font-size:13px}}</style></head><body><main><section class="hero"><h1>R6.1 真实 ASIN 回归</h1><p>只展示产品摘要、评论计数和证据哈希；不输出评论者姓名、主页或单条评论正文。</p><p class="note">observed_at: {html.escape(str(payload.get('observed_at','')))} · live: {html.escape(str(payload.get('live','')))} · rounds: {html.escape(str(payload.get('rounds','')))}</p></section><table><thead><tr><th>ASIN / 产品</th><th>本轮状态</th><th>跨轮比较</th><th>RequestConsumed</th><th>评论摘要</th><th>review hash</th></tr></thead><tbody>{''.join(rows)}</tbody></table></main></body></html>"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run two ASIN regression checks for the demand radar")
    parser.add_argument("--asin", action="append", required=True)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--product-fixture", type=Path)
    parser.add_argument("--review-fixture", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, help="write per-ASIN summary.json and report.html")
    args = parser.parse_args(argv)
    all_results: dict[str, Any] = {
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "live": bool(args.live),
        "rounds": args.rounds,
        "asins": {},
    }
    product_payload = json.loads(args.product_fixture.read_text(encoding="utf-8")) if args.product_fixture else None
    review_payload = json.loads(args.review_fixture.read_text(encoding="utf-8")) if args.review_fixture else None
    for asin in args.asin:
        runs = []
        for _ in range(max(1, args.rounds)):
            runs.append(run_asin_regression(asin, live=args.live, product_payload=product_payload, review_payload=review_payload))
        all_results["asins"][asin.upper()] = {"runs": runs, "comparison": compare_rounds(runs)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(all_results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.report_dir:
        args.report_dir.mkdir(parents=True, exist_ok=True)
        (args.report_dir / "summary.json").write_text(json.dumps(all_results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (args.report_dir / "report.html").write_text(render_regression_report(all_results), encoding="utf-8")
        for asin, data in all_results["asins"].items():
            target = args.report_dir / asin
            target.mkdir(parents=True, exist_ok=True)
            single = {"observed_at": all_results["observed_at"], "live": all_results["live"], "rounds": all_results["rounds"], "asins": {asin: data}}
            (target / "summary.json").write_text(json.dumps(single, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            (target / "report.html").write_text(render_regression_report(single), encoding="utf-8")
    print(json.dumps({k: {"status": v["comparison"]["status"], "runs": len(v["runs"])} for k, v in all_results["asins"].items()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
