#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VOC review collection with a same-node neighbour-sample fallback.

The VOC pipeline used to have only two states: success or an empty report.  A
single ASIN with zero collected reviews produced an empty VOC section that was
indistinguishable from a broken endpoint.  This collector makes the difference
machine-readable and falls back to the same Amazon node's highest-review
neighbour samples before giving up:

* ``READY``                      – the requested sample has reviews.
* ``DEGRADED_NEIGHBOR_SAMPLES``  – the sample has no usable reviews, so the
                                   same-nodeId Top-N neighbours by review count
                                   were used; ``degraded_from`` names the
                                   original sample and the reason.
* ``NO_DATA``                    – neither the sample nor the neighbours
                                   produced reviews; ``data_status`` explains
                                   whether the sample or the endpoint was empty.

``data_status`` is one of::

    NO_REVIEWS_FOR_SAMPLE   the endpoint worked but this ASIN has no reviews
    ENDPOINT_NO_DATA        the endpoint itself returned no usable data
    READY                   reviews were returned

Everything is offline-testable: callers can inject a ``runner`` (a function
with the same ``(endpoint, params, domain) -> payload`` contract as the
Sorftime CLI wrapper) and tests never touch the network.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
from sorftime_cli_fallback import _run_cli  # noqa: E402

NO_REVIEWS_FOR_SAMPLE = "NO_REVIEWS_FOR_SAMPLE"
ENDPOINT_NO_DATA = "ENDPOINT_NO_DATA"
READY = "READY"

STATUS_READY = "READY"
STATUS_DEGRADED_NEIGHBOR = "DEGRADED_NEIGHBOR_SAMPLES"
STATUS_NO_DATA = "NO_DATA"

Runner = Callable[[str, dict[str, Any], int], dict[str, Any]]


def _seller_agent_scripts() -> Path | None:
    for parent in Path(__file__).resolve().parents:
        for candidate in (
            parent / "sorftime-seller-agent" / "scripts",
            parent / "00-Sorftime数据层" / "sorftime-seller-agent" / "scripts",
        ):
            if (candidate / "utils" / "mcp_client.py").exists():
                return candidate
    return None


def _run_mcp(endpoint: str, params: dict[str, Any], domain: int = 1) -> dict[str, Any]:
    """Use the same server-derived MCP schema when the CLI is unavailable."""
    scripts = _seller_agent_scripts()
    if scripts is None:
        raise EndpointNoData("mcp_schema_client_not_found")
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    from utils.mcp_client import call_tool_json
    if endpoint == "ProductReviewsQuery":
        tool = "product_reviews"
        mapped = {"asin": params.get("asin"), "page": int(params.get("pageIndex") or 1), "amz_site": "US"}
        if params.get("star"):
            mapped["review_type"] = "Negative"
    elif endpoint == "CategoryProducts":
        tool = "category_products"
        mapped = {"node_id": str(params.get("nodeId") or params.get("node_id") or ""), "amz_site": "US"}
    else:
        raise EndpointNoData(f"unsupported_mcp_endpoint:{endpoint}")
    return call_tool_json(tool, {k: v for k, v in mapped.items() if v not in (None, "")})


def _run_default(endpoint: str, params: dict[str, Any], domain: int = 1) -> dict[str, Any]:
    """Prefer CLI; fall back to MCP on missing CLI or CLI transport failure."""
    try:
        return _run_cli(endpoint, params, domain=domain)
    except (FileNotFoundError, RuntimeError) as cli_exc:
        try:
            return _run_mcp(endpoint, params, domain=domain)
        except Exception as mcp_exc:
            cli_text = " ".join(str(cli_exc).split())[-500:]
            mcp_text = " ".join(str(mcp_exc).split())[-800:]
            raise EndpointNoData(f"cli_and_mcp_unavailable:{cli_text};mcp:{mcp_text}") from mcp_exc


class EndpointNoData(RuntimeError):
    """The endpoint itself returned no usable data (not a sample-level empty)."""


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _first(row: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return default


def _as_int(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _extract_payload_data(payload: Any) -> Any:
    if payload is None:
        raise EndpointNoData("endpoint_returned_none")
    if not isinstance(payload, dict):
        raise EndpointNoData(f"endpoint_returned_{type(payload).__name__}_not_object")
    code = payload.get("Code", payload.get("code"))
    if code not in (None, 0, "0"):
        message = payload.get("Message") or payload.get("message") or ""
        raise EndpointNoData(f"api_error_code_{code}:{message}")
    if "Data" in payload:
        return payload.get("Data")
    if "data" in payload:
        return payload.get("data")
    raise EndpointNoData("endpoint_missing_data_field")


def _normalize_review(row: dict[str, Any]) -> dict[str, Any]:
    """Normalize both PascalCase API rows and already-normalized fixtures."""
    return {
        "review_id": _first(row, "review_id", "reviewId", "ReviewId", "ReviewID", "id"),
        "variant_asin": _first(row, "variant_asin", "Asin", "ASIN", "asin"),
        "title": _clean(_first(row, "title", "Title")),
        "content": _clean(_first(row, "content", "Content", "review_text", "text", "body")),
        "review_date": _first(row, "review_date", "ReviewsDate", "ReviewDate", "date"),
        "star_rating": _first(row, "star_rating", "Star", "StarRating"),
        "verified_purchase": _first(row, "verified_purchase", "IsVP"),
        "helpful_votes": _first(row, "helpful_votes", "Helpful"),
        "review_link": _first(row, "review_link", "ReviewsLink"),
        "author": _clean(_first(row, "author", "ConsumerName", "consumer_name")),
        "source": "sorftime_product_reviews_query",
    }


def _extract_reviews(payload: Any) -> list[dict[str, Any]]:
    data = _extract_payload_data(payload)
    if data is None:
        raise EndpointNoData("endpoint_data_null")
    if isinstance(data, dict):
        for key in ("Reviews", "reviews", "Items", "items", "Rows", "rows"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            if not data:
                raise EndpointNoData("endpoint_data_empty_object")
    if isinstance(data, str):
        # `product_reviews` returns this human-readable sentinel for a valid
        # sample with zero reviews. It is not an endpoint outage.
        if "no reviews" in data.lower():
            return []
        raise EndpointNoData(f"endpoint_data_{type(data).__name__}_not_list")
    if not isinstance(data, list):
        raise EndpointNoData(f"endpoint_data_{type(data).__name__}_not_list")
    rows = [row for row in data if isinstance(row, dict)]
    return [_normalize_review(row) for row in rows if _clean(_first(row, "content", "Content", "review_text", "text", "body", "title", "Title"))]


def _extract_products(payload: Any) -> list[dict[str, Any]]:
    data = _extract_payload_data(payload)
    if isinstance(data, dict):
        data = data.get("Products") or data.get("products") or data.get("Items") or []
    if not isinstance(data, list):
        raise EndpointNoData(f"category_products_{type(data).__name__}_not_list")
    products: list[dict[str, Any]] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        asin = _clean(_first(row, "Asin", "ASIN", "asin"))
        if not asin:
            continue
        products.append({
            "asin": asin,
            "title": _clean(_first(row, "Title", "title")),
            "brand": _clean(_first(row, "Brand", "brand")),
            "ratings_count": _as_int(_first(row, "RatingsCount", "ratings_count", "rating_count", "ReviewCount", "review_count", default=0)),
            "variation_count": _as_int(_first(row, "VariationASINCount", "variation_count", "VariationCount", default=0)),
        })
    return products


def fetch_reviews(asin: str, domain: int = 1, runner: Runner | None = None) -> list[dict[str, Any]]:
    run = runner or _run_default
    try:
        payload = run("ProductReviewsQuery", {"asin": asin, "pageIndex": 1}, domain)
    except EndpointNoData:
        raise
    except Exception as exc:  # CLI/network failure is endpoint-level, not sample-level
        raise EndpointNoData(f"review_query_failed:{type(exc).__name__}:{exc}") from exc
    return _extract_reviews(payload)


def fetch_category_products(node_id: str, domain: int = 1, runner: Runner | None = None) -> list[dict[str, Any]]:
    run = runner or _run_default
    try:
        payload = run("CategoryProducts", {"nodeId": str(node_id), "page": 1}, domain)
    except EndpointNoData:
        raise
    except Exception as exc:
        raise EndpointNoData(f"category_products_failed:{type(exc).__name__}:{exc}") from exc
    return _extract_products(payload)


def select_neighbor_samples(products: list[dict[str, Any]], sample_asin: str, limit: int = 3) -> list[dict[str, Any]]:
    """Pick the same-node candidates with the most reviews, excluding the sample."""
    candidates = [p for p in products if p.get("asin") and p["asin"] != sample_asin and p.get("ratings_count", 0) > 0]
    candidates.sort(key=lambda p: (-p.get("ratings_count", 0), p.get("asin", "")))
    return candidates[: max(0, limit)]


def collect_voc(
    asin: str,
    node_id: str | None = None,
    domain: int = 1,
    neighbor_limit: int = 3,
    runner: Runner | None = None,
    products: list[dict[str, Any]] | None = None,
    reviews_by_asin: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Collect reviews for ``asin`` with the same-node neighbour fallback.

    ``products`` / ``reviews_by_asin`` let a caller (or a test / offline demo)
    inject cached Sorftime data.  When they are omitted the Sorftime CLI is
    used through ``runner``.
    """
    sample_asin = _clean(asin)
    node = _clean(node_id) or None
    result: dict[str, Any] = {
        "status": STATUS_NO_DATA,
        "data_status": ENDPOINT_NO_DATA,
        "degraded_from": None,
        "sample_asin": sample_asin,
        "node_id": node,
        "review_count": 0,
        "reviews": [],
        "neighbor_samples": [],
        "source": "sorftime_product_reviews_query",
        "limitations": [],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    if not sample_asin:
        result["status"] = STATUS_NO_DATA
        result["data_status"] = ENDPOINT_NO_DATA
        result["limitations"].append("missing_sample_asin")
        return result

    sample_status = READY
    sample_error = ""
    sample_reviews: list[dict[str, Any]] = []
    if reviews_by_asin is not None and sample_asin in reviews_by_asin:
        sample_reviews = list(reviews_by_asin.get(sample_asin) or [])
    else:
        try:
            sample_reviews = fetch_reviews(sample_asin, domain=domain, runner=runner)
        except EndpointNoData as exc:
            sample_status = ENDPOINT_NO_DATA
            sample_error = str(exc)
    if not sample_reviews and sample_status == READY:
        sample_status = NO_REVIEWS_FOR_SAMPLE
        sample_error = "sample_returned_zero_reviews"

    if sample_reviews:
        result.update({
            "status": STATUS_READY,
            "data_status": READY,
            "review_count": len(sample_reviews),
            "reviews": sample_reviews,
        })
        return result

    result["data_status"] = sample_status
    result["degraded_from"] = {
        "asin": sample_asin,
        "data_status": sample_status,
        "reason": sample_error or sample_status.lower(),
        "neighbor_limit": neighbor_limit,
    }
    result["limitations"].append("sample_no_reviews" if sample_status == NO_REVIEWS_FOR_SAMPLE else "sample_endpoint_no_data")

    if not node:
        result["status"] = STATUS_NO_DATA
        result["limitations"].append("no_node_id_for_neighbor_fallback")
        return result

    if products is None:
        try:
            products = fetch_category_products(node, domain=domain, runner=runner)
        except EndpointNoData as exc:
            result["status"] = STATUS_NO_DATA
            result["data_status"] = ENDPOINT_NO_DATA
            result["degraded_from"]["neighbor_error"] = str(exc)
            result["limitations"].append("neighbor_category_products_failed")
            return result
    neighbors = select_neighbor_samples(products, sample_asin, neighbor_limit)
    result["degraded_from"]["neighbor_asins"] = [p["asin"] for p in neighbors]
    if not neighbors:
        result["status"] = STATUS_NO_DATA
        result["limitations"].append("no_neighbor_samples_with_reviews")
        return result

    collected: list[dict[str, Any]] = []
    neighbor_records: list[dict[str, Any]] = []
    endpoint_failures = 0
    for product in neighbors:
        neighbor_asin = product["asin"]
        try:
            if reviews_by_asin is not None and neighbor_asin in reviews_by_asin:
                rows = list(reviews_by_asin.get(neighbor_asin) or [])
            else:
                rows = fetch_reviews(neighbor_asin, domain=domain, runner=runner)
            neighbor_records.append({
                "asin": neighbor_asin,
                "ratings_count": product.get("ratings_count", 0),
                "reviews": len(rows),
                "data_status": READY if rows else NO_REVIEWS_FOR_SAMPLE,
            })
            for row in rows:
                collected.append({**row, "neighbor_asin": neighbor_asin})
        except EndpointNoData as exc:
            endpoint_failures += 1
            neighbor_records.append({
                "asin": neighbor_asin,
                "ratings_count": product.get("ratings_count", 0),
                "reviews": 0,
                "data_status": ENDPOINT_NO_DATA,
                "error": str(exc),
            })
    result["neighbor_samples"] = neighbor_records
    if collected:
        result.update({
            "status": STATUS_DEGRADED_NEIGHBOR,
            "review_count": len(collected),
            "reviews": collected,
            "source": "sorftime_category_products_neighbor_reviews",
        })
        result["degraded_from"]["neighbor_reviews_used"] = len({row["neighbor_asin"] for row in collected})
        result["limitations"].append("neighbour_sample_substitution_not_same_asin")
        return result
    result["status"] = STATUS_NO_DATA
    result["degraded_from"]["endpoint_failures"] = endpoint_failures
    if endpoint_failures == len(neighbors) or sample_status == ENDPOINT_NO_DATA:
        # Do not claim "this sample has no reviews" when the endpoint failed.
        result["data_status"] = ENDPOINT_NO_DATA
    else:
        result["data_status"] = NO_REVIEWS_FOR_SAMPLE
    result["limitations"].append("no_reviews_in_neighbor_samples")
    return result


def report_markdown(result: dict[str, Any]) -> str:
    """Render the machine-readable VOC state for the VOC report template."""
    status = _clean(result.get("status"))
    data_status = _clean(result.get("data_status"))
    lines = [
        "## VOC 样本状态",
        "",
        f"- 样本 ASIN：`{_clean(result.get('sample_asin'))}`",
        f"- nodeId：`{_clean(result.get('node_id')) or '未提供'}`",
        f"- status：`{status}`",
        f"- data_status：`{data_status}`",
        f"- 评论数：{result.get('review_count', 0)}",
        f"- 数据来源：{_clean(result.get('source'))}",
    ]
    degraded = result.get("degraded_from") or {}
    if degraded:
        lines += ["", "### 降级来源", ""]
        lines.append(f"- 原样本：`{_clean(degraded.get('asin'))}`（{_clean(degraded.get('data_status'))}）")
        lines.append(f"- 原因：{_clean(degraded.get('reason'))}")
        neighbor_asins = degraded.get("neighbor_asins") or []
        lines.append(f"- 邻居样本 ASIN：{', '.join('`' + str(x) + '`' for x in neighbor_asins) if neighbor_asins else '无（无法降级）'}")
    neighbors = result.get("neighbor_samples") or []
    if neighbors:
        lines += ["", "### 邻居样本明细（同类目参考，不并入目标 ASIN 统计）", "", "| ASIN | RatingsCount | 取得评论数 | data_status |", "|---|---|---|---|"]
        for item in neighbors:
            lines.append(f"| {item.get('asin')} | {item.get('ratings_count', 0)} | {item.get('reviews', 0)} | {item.get('data_status')} |")
    limitations = result.get("limitations") or []
    if limitations:
        lines += ["", "### 限制", ""] + [f"- {item}" for item in limitations]
    if status == STATUS_NO_DATA:
        lines += ["", "> 缺数据：不得写成“没有需求/没有痛点”，需补样或扩大采集后再下结论。"]
    elif status == STATUS_DEGRADED_NEIGHBOR:
        lines += ["", "> 已用同 nodeId 邻居样本降级；邻居评论只作同类目参考，不代表目标 ASIN 的 VOC。"]
    return "\n".join(lines) + "\n"


def _load_fixture(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect VOC reviews with same-node neighbour fallback")
    parser.add_argument("--asin", required=True)
    parser.add_argument("--node-id")
    parser.add_argument("--domain", type=int, default=1)
    parser.add_argument("--neighbor-limit", type=int, default=3)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--markdown", type=Path, help="render the VOC status block for the report template")
    parser.add_argument("--products-fixture", type=Path, help="offline CategoryProducts payload/list")
    parser.add_argument("--reviews-fixture", type=Path, help="offline JSON: {asin: reviews|payload} or list for the sample")
    args = parser.parse_args(argv)
    products = None
    reviews_by_asin = None
    if args.products_fixture:
        payload = _load_fixture(args.products_fixture)
        products = _extract_products(payload) if isinstance(payload, dict) else [
            {**_normalize_fixture_product(row)} for row in payload if isinstance(row, dict)
        ]
    if args.reviews_fixture:
        payload = _load_fixture(args.reviews_fixture)
        values = {k: v for k, v in payload.items() if not str(k).startswith("_")} if isinstance(payload, dict) else payload
        asin_map = isinstance(values, dict) and all(isinstance(v, (list, dict)) for v in values.values()) and not any(k in values for k in ("Data", "data"))
        if asin_map:
            reviews_by_asin = {}
            for asin, value in values.items():
                rows = _extract_reviews(value) if isinstance(value, dict) else [_normalize_review(row) for row in value if isinstance(row, dict)]
                reviews_by_asin[asin] = rows
        else:
            rows = _extract_reviews(payload) if isinstance(payload, dict) else [_normalize_review(row) for row in payload]
            reviews_by_asin = {args.asin: rows}
    result = collect_voc(
        args.asin,
        node_id=args.node_id,
        domain=args.domain,
        neighbor_limit=args.neighbor_limit,
        products=products,
        reviews_by_asin=reviews_by_asin,
    )
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(report_markdown(result), encoding="utf-8")
    return 0 if result["status"] in {STATUS_READY, STATUS_DEGRADED_NEIGHBOR} else 1


def _normalize_fixture_product(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "asin": _clean(_first(row, "Asin", "ASIN", "asin")),
        "title": _clean(_first(row, "Title", "title")),
        "brand": _clean(_first(row, "Brand", "brand")),
        "ratings_count": _as_int(_first(row, "RatingsCount", "ratings_count", default=0)),
        "variation_count": _as_int(_first(row, "VariationASINCount", "variation_count", default=0)),
    }


if __name__ == "__main__":
    raise SystemExit(main())
