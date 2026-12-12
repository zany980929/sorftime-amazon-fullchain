#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Import overseas off-platform evidence from Brave, Reddit exports and CSV/JSON.

The Reddit collector remains an external tool. This module only consumes its
CSV/JSON exports and never bundles or copies the GPL-3.0 collector source.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
from evidence_grade import canonical_url, normalize_expression  # noqa: E402


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def detect_platform(value: str = "", url: str = "") -> str:
    text = f"{value} {url}".lower()
    if "reddit.com" in text or text.startswith("reddit"):
        return "reddit"
    if "youtube.com" in text or "youtu.be" in text or text.startswith("youtube"):
        return "youtube"
    if "tiktok.com" in text or text.startswith("tiktok"):
        return "tiktok"
    if "instagram.com" in text or text.startswith("instagram"):
        return "instagram"
    if "quora.com" in text or text.startswith("quora"):
        return "quora"
    if any(x in text for x in ("forum", "community", "board", "garagejournal", "houzz")):
        return "forum"
    return "forum" if url else "unknown"


def _merge_url_rows(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for raw in rows:
        item = dict(raw)
        url = canonical_url(item.get("source_url") or item.get("url"))
        key = url or f"{item.get('platform','')}|{item.get('title','')}|{item.get('body','')}"
        if key not in merged:
            merged[key] = item
            order.append(key)
            continue
        existing = merged[key]
        queries = list(existing.get("matched_queries") or [])
        for query in item.get("matched_queries") or []:
            if query not in queries:
                queries.append(query)
        existing["matched_queries"] = queries
        # Keep the richer description/body, but preserve the first URL identity.
        if len(_clean(item.get("body") or item.get("description"))) > len(_clean(existing.get("body") or existing.get("description"))):
            existing["body"] = item.get("body") or item.get("description")
    return [merged[key] for key in order]


def import_brave_xlsx(path: Path) -> list[dict[str, Any]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl is required to import Brave xlsx exports") from exc
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb["all_query_returns"] if "all_query_returns" in wb.sheetnames else wb.active
    iterator = ws.iter_rows(values_only=True)
    try:
        headers = [str(x or "").strip() for x in next(iterator)]
    except StopIteration:
        return []
    rows: list[dict[str, Any]] = []
    for values in iterator:
        record = dict(zip(headers, values))
        if not any(record.values()):
            continue
        url = _clean(record.get("url") or record.get("source_url"))
        platform = detect_platform(_clean(record.get("platform")), url)
        rows.append({
            "platform": platform,
            "source_url": url,
            "title": _clean(record.get("title")),
            "body": _clean(record.get("description") or record.get("body")),
            "author_id": "",
            "root_discussion_id": url,
            "published_at": _clean(record.get("published_at")),
            "matched_queries": [_clean(record.get("query"))] if _clean(record.get("query")) else [],
            "lead_id": _clean(record.get("lead_key") or record.get("lead_id") or "unassigned"),
            "lead_name": _clean(record.get("lead_name") or record.get("title") or "未命名需求"),
            "collection_type": "search_result",
        })
    return [normalize_expression(x) for x in _merge_url_rows(rows)]


def _walk_comments(comments: list[dict[str, Any]], post: dict[str, Any], post_url: str, output: list[dict[str, Any]]) -> None:
    for comment in comments:
        if not isinstance(comment, dict):
            continue
        body = _clean(comment.get("body") or comment.get("content") or comment.get("text"))
        if body:
            output.append({
                "platform": "reddit",
                "source_url": _clean(comment.get("permalink") or comment.get("url") or post_url),
                "title": _clean(post.get("title")),
                "body": body,
                "author_id": _clean(comment.get("author") or comment.get("comment_author")),
                "root_discussion_id": _clean(post.get("postId") or post.get("post_id") or post_url),
                "expression_id": _clean(comment.get("commentId") or comment.get("comment_id") or comment.get("id")),
                "parent_discussion_id": _clean(comment.get("parentCommentId") or comment.get("parent_comment_id")),
                "depth": comment.get("depth"),
                "published_at": _clean(comment.get("createdAt") or comment.get("created_at") or comment.get("comment_created_at")),
                "matched_queries": post.get("matched_queries") or post.get("matchedQueries") or [],
                "lead_id": _clean(post.get("lead_id") or post.get("researchGoal") or "unassigned"),
                "lead_name": _clean(post.get("title") or "未命名需求"),
                "collection_type": "reddit_comment",
            })
        replies = comment.get("replies") or comment.get("children") or []
        if isinstance(replies, dict):
            replies = replies.get("data", {}).get("children", [])
        if isinstance(replies, list):
            _walk_comments(replies, post, post_url, output)


def _import_reddit_json(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    posts = payload.get("posts", payload if isinstance(payload, list) else [])
    output: list[dict[str, Any]] = []
    for post in posts:
        if not isinstance(post, dict):
            continue
        post_id = _clean(post.get("postId") or post.get("post_id") or post.get("id"))
        url = _clean(post.get("url") or post.get("permalink"))
        title = _clean(post.get("title") or post.get("post_title"))
        body = _clean(post.get("body") or post.get("post_body"))
        if title or body:
            output.append({
                "platform": "reddit",
                "source_url": url,
                "title": title,
                "body": "\n".join(x for x in (title, body) if x),
                "author_id": _clean(post.get("author") or post.get("post_author")),
                "root_discussion_id": post_id or url,
                "expression_id": post_id,
                "published_at": _clean(post.get("createdAt") or post.get("created_at") or post.get("post_created_at")),
                "matched_queries": post.get("matched_queries") or post.get("matchedQueries") or [],
                "lead_id": _clean(post.get("lead_id") or "unassigned"),
                "lead_name": title or "未命名需求",
                "collection_type": "reddit_post",
            })
        comments = post.get("comments") or post.get("staticComments") or post.get("commentTree") or []
        if isinstance(comments, dict):
            comments = comments.get("data", {}).get("children", [])
        if isinstance(comments, list):
            _walk_comments(comments, post, url, output)
    return [normalize_expression(x) for x in _merge_url_rows(output)]


def _import_reddit_csv(path: Path) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            body = _clean(row.get("comment_body") or row.get("post_body") or row.get("body"))
            if not body:
                continue
            output.append({
                "platform": "reddit",
                "source_url": _clean(row.get("comment_permalink") or row.get("post_url") or row.get("url")),
                "title": _clean(row.get("post_title") or row.get("title")),
                "body": body,
                "author_id": _clean(row.get("comment_author") or row.get("post_author") or row.get("author")),
                "root_discussion_id": _clean(row.get("post_id") or row.get("root_discussion_id") or row.get("post_url")),
                "expression_id": _clean(row.get("comment_id") or row.get("post_id") or row.get("id")),
                "parent_discussion_id": _clean(row.get("parent_comment_id") or row.get("parent_discussion_id")),
                "depth": row.get("depth"),
                "published_at": _clean(row.get("comment_created_at") or row.get("post_created_at") or row.get("created_at")),
                "lead_id": _clean(row.get("lead_id") or "unassigned"),
                "lead_name": _clean(row.get("lead_name") or row.get("post_title") or "未命名需求"),
                "collection_type": "reddit_comment",
            })
    return [normalize_expression(x) for x in _merge_url_rows(output)]


def import_reddit_export(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".csv":
        return _import_reddit_csv(path)
    return _import_reddit_json(path)


def _normalize_generic_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        url = _clean(row.get("source_url") or row.get("url") or row.get("permalink"))
        platform = detect_platform(_clean(row.get("platform")), url)
        item = dict(row)
        item["platform"] = platform
        item["source_url"] = url
        item["root_discussion_id"] = _clean(row.get("root_discussion_id") or row.get("post_id") or url)
        normalized.append(normalize_expression(item))
    return _merge_url_rows(normalized)


def import_generic_json(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        rows = payload.get("items") or payload.get("expressions") or payload.get("posts") or []
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = []
    return _normalize_generic_rows(rows)


def import_generic_csv(path: Path) -> list[dict[str, Any]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = [dict(row) for row in csv.DictReader(f)]
    return _normalize_generic_rows(rows)


def import_auto(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        return import_brave_xlsx(path)
    if suffix in {".json", ".csv"}:
        # Prefer the Reddit adapter when its identifiers are present.
        if suffix == ".json":
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and isinstance(payload.get("posts"), list):
                    return import_reddit_export(path)
            except Exception:
                pass
            return import_generic_json(path)
        with path.open(newline="", encoding="utf-8-sig") as f:
            headers = next(csv.reader(f), [])
        if any(x in headers for x in ("post_id", "comment_id", "comment_body", "post_title")):
            return import_reddit_export(path)
        return import_generic_csv(path)
    raise ValueError(f"unsupported input type: {path.suffix}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import Brave / Reddit / generic evidence into normalized JSON")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        rows = import_auto(args.input)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"items": len(rows), "output": str(args.output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
