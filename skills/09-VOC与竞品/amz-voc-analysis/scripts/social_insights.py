#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Auditable Reddit/Quora social research primitives for Amazon VOC analysis.

The module supports two source adapters:
1. Sorftime Reddit/Quora search + detail endpoints.
2. JSON exports from Social-Media-Scraper-style public Reddit DOM collection.

It intentionally keeps the workflow read-only. It never posts, votes, messages,
bypasses access controls, or sends listing/account write actions.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SEARCH_POINTS = 25
DETAIL_POINTS = 5
DOMAINS = {"reddit": 801, "quora": 802}
ACTIONS = {
    "reddit": {
        "search": ("RedditPostSearch", "SearchName"),
        "post": ("RedditPostRequest", "RedditId"),
        "comments": ("RedditCommentRequest", "RedditId"),
    },
    "quora": {
        "search": ("QuoraQuestionSearch", "SearchName"),
        "question": ("QuoraQuestionRequest", "QuoraId"),
        "answers": ("QuoraAnswerRequest", "QuoraId"),
    },
}
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
    "get", "gets", "got", "has", "have", "how", "i", "in", "is", "it", "its",
    "my", "of", "on", "or", "so", "that", "the", "their", "this", "to", "was",
    "we", "what", "when", "where", "which", "with", "you", "your",
}
POSITIVE_WORDS = {
    "love", "great", "excellent", "amazing", "perfect", "works", "worked", "good",
    "worth", "recommend", "happy", "helpful", "convenient", "reliable", "solid",
    "improved", "best", "favorite", "enjoy", "keeps", "retains",
}
NEGATIVE_WORDS = {
    "hate", "bad", "terrible", "awful", "broken", "broke", "fails", "failed",
    "failure", "unreliable", "inconsistent", "disappointing", "refund", "returned",
    "problem", "issue", "stops", "stopped", "dies", "dead", "short", "annoying",
    "frustrating", "expensive", "overpriced", "leak", "leaks", "burn", "unsafe",
}
WISH_PATTERNS = (
    "i wish", "wish it", "would be better", "should have", "needs a", "needs more",
    "hope they", "waiting for", "if only", "missing", "would like",
)
WORKAROUND_PATTERNS = (
    "i use", "i used", "workaround", "had to", "instead", "tried", "fix", "fixed",
    "put a", "wrap", "timer", "manually",
)
PURCHASE_STRONG = ("shut up and take my money", "would definitely buy", "buy it now", "worth every penny")
PURCHASE_POSITIVE = ("worth it", "recommend", "would buy", "buy again", "purchased", "bought")
PURCHASE_NEGATIVE = ("wouldn't buy", "would not buy", "return", "refund", "waste of money", "not worth")
ASPECT_LEXICON = {
    "battery": ("battery", "batteries", "power"),
    "charging": ("charge", "charger", "charging", "recharge", "coaster"),
    "temperature": ("temperature", "heat", "heated", "heating", "warm", "hot", "cold"),
    "reliability": ("reliable", "reliability", "works", "worked", "fails", "stopped", "inconsistent", "broken"),
    "app_connectivity": ("app", "bluetooth", "firmware", "connect", "connection", "pair"),
    "cleaning": ("clean", "cleaning", "wash", "dishwasher", "stain"),
    "value": ("price", "expensive", "worth", "money", "cost", "value"),
    "portability": ("portable", "travel", "cordless", "move", "desk", "coaster"),
    "size": ("ounce", "oz", "size", "capacity", "large", "small"),
    "safety": ("fire", "burn", "safe", "safety", "thermal", "overheat", "water"),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _data(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    value = payload.get("Data", payload.get("data", []))
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def _pick(item: dict, *names: str, default=None):
    for name in names:
        if name in item and item[name] is not None:
            return item[name]
    return default


def _unique_strings(values: Iterable[Any]) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        output.append(text)
    return output


def _normalize_common(item: dict, platform: str, content_type: str, query: str) -> dict:
    subreddit = str(_pick(item, "Subreddit", "subreddit", default="")).strip().lstrip("r/")
    post_id = str(_pick(item, "post_id", "postId", "PostId", default="")).strip()
    item_id = str(_pick(item, "id", "RedditId", "reddit_id", "QuoraId", "quora_id", default="")).strip()
    if platform == "reddit" and content_type == "post" and item_id and not item_id.startswith("t3_"):
        item_id = f"t3_{item_id}"
    return {
        "platform": platform,
        "content_type": content_type,
        "id": item_id,
        "parent_id": str(_pick(item, "parent_id", "parentCommentId", "ParentCommentId", default="")).strip(),
        "post_id": post_id,
        "subreddit": subreddit,
        "flair": str(_pick(item, "flair", "Flair", default="")).strip(),
        "query": query,
        "matched_queries": [query] if query else [],
        "query_types": [],
        "title": str(_pick(item, "title", "Title", default="")).strip(),
        "text": str(_pick(item, "text", "Summary", "Content", "body", "Body", "summary", "content", default="")).strip(),
        "author": str(_pick(item, "author", "Author", default="")).strip(),
        "published_at": str(_pick(item, "published_at", "PublishedTime", "published_time", "createdAt", default="")).strip(),
        "score": _pick(item, "score", "LikeCount", "like_count", default=0),
        "comment_count": _pick(item, "comment_count", "commentCount", "ReplyCount", "reply_count", default=0),
        "answer_count": _pick(item, "answer_count", "AnswerCount", "answer_count", default=0),
        "view_count": _pick(item, "view_count", "ViewCount", "view_count", default=0),
        "url": str(_pick(item, "url", "Url", "permalink", default="")).strip(),
        "depth": _pick(item, "depth", default=0),
        "is_submitter": bool(_pick(item, "isSubmitter", "is_submitter", default=False)),
        "is_stickied": bool(_pick(item, "isStickied", "is_stickied", default=False)),
        "is_deleted": bool(_pick(item, "isDeleted", "is_deleted", default=False)),
        "media_urls": list(_pick(item, "mediaUrls", "media_urls", default=[]) or []),
        "source_name": str(_pick(item, "source_name", default="")).strip(),
    }


def normalize_reddit(payload: Any, query: str) -> list[dict]:
    return [_normalize_common(item, "reddit", "post", query) for item in _data(payload)]


def normalize_quora(payload: Any, query: str) -> list[dict]:
    return [_normalize_common(item, "quora", "question", query) for item in _data(payload)]


def _normalize_reddit_id(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text if text.startswith("t3_") else f"t3_{text}"


def _normalize_comment_id(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text if text.startswith("t1_") else f"t1_{text}"


def normalize_imported_social(payload: Any, source_name: str = "") -> list[dict]:
    """Normalize Social-Media-Scraper JSON exports and generic normalized lists.

    Supported extension shape: {"task": {...}, "posts": [{"comments": [...]}, ...]}.
    Only public post/comment fields are imported. API keys and task settings are ignored.
    """
    if isinstance(payload, list):
        output: list[dict] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            if str(item.get("platform", "")).lower() in DOMAINS:
                normalized = dict(item)
                normalized.setdefault("matched_queries", [normalized.get("query", "")] if normalized.get("query") else [])
                normalized.setdefault("query_types", [])
                normalized.setdefault("source_name", source_name)
                output.append(normalized)
            elif "postId" in item or "post_id" in item:
                output.extend(normalize_imported_social({"posts": [item]}, source_name))
        return output
    if not isinstance(payload, dict):
        return []
    if isinstance(payload.get("items"), list) and str(payload.get("channel", "")) == "sorftime-social":
        return normalize_imported_social(payload["items"], source_name)
    posts = payload.get("posts")
    if not isinstance(posts, list):
        return []
    task = payload.get("task") if isinstance(payload.get("task"), dict) else {}
    query = ""
    if isinstance(task.get("parameters"), dict):
        keywords = task["parameters"].get("keywords") or []
        query = ", ".join(str(value) for value in keywords if str(value).strip())
    output: list[dict] = []
    for post in posts:
        if not isinstance(post, dict):
            continue
        post_id = _normalize_reddit_id(_pick(post, "postId", "post_id", "id", default=""))
        post_item = {
            "platform": "reddit",
            "content_type": "post",
            "id": post_id,
            "parent_id": "",
            "post_id": post_id,
            "subreddit": str(_pick(post, "subreddit", "Subreddit", default="")).lstrip("r/"),
            "flair": str(_pick(post, "flair", "Flair", default="")),
            "query": query,
            "matched_queries": [query] if query else [],
            "query_types": [],
            "title": str(_pick(post, "title", "Title", default="")),
            "text": str(_pick(post, "body", "text", "Text", default="")),
            "author": str(_pick(post, "author", "Author", default="") or ""),
            "published_at": str(_pick(post, "createdAt", "published_at", "PublishedTime", default="")),
            "score": _pick(post, "score", "LikeCount", default=0),
            "comment_count": _pick(post, "commentCount", "comment_count", "ReplyCount", default=0),
            "answer_count": 0,
            "view_count": _pick(post, "viewCount", "view_count", default=0),
            "url": str(_pick(post, "url", "Url", default="")),
            "depth": 0,
            "is_submitter": False,
            "is_stickied": False,
            "is_deleted": False,
            "media_urls": [],
            "source_name": source_name,
        }
        output.append(post_item)
        comments = post.get("comments") or []
        if not isinstance(comments, list):
            continue
        for comment in comments:
            if not isinstance(comment, dict):
                continue
            body = str(_pick(comment, "body", "text", "Content", default=""))
            parent_raw = _pick(comment, "parentCommentId", "parent_id", default="")
            output.append({
                "platform": "reddit",
                "content_type": "comment",
                "id": _normalize_comment_id(_pick(comment, "commentId", "comment_id", "id", default="")),
                "parent_id": _normalize_comment_id(parent_raw) if parent_raw else "",
                "post_id": post_id,
                "subreddit": post_item["subreddit"],
                "flair": "",
                "query": query,
                "matched_queries": [query] if query else [],
                "query_types": [],
                "title": "",
                "text": body,
                "author": str(_pick(comment, "author", "Author", default="") or ""),
                "published_at": str(_pick(comment, "createdAt", "published_at", default="")),
                "score": _pick(comment, "score", "LikeCount", default=0),
                "comment_count": 0,
                "answer_count": 0,
                "view_count": 0,
                "url": str(_pick(comment, "permalink", "url", "Url", default="")),
                "depth": _pick(comment, "depth", default=0),
                "is_submitter": bool(_pick(comment, "isSubmitter", "is_submitter", default=False)),
                "is_stickied": bool(_pick(comment, "isStickied", "is_stickied", default=False)),
                "is_deleted": bool(_pick(comment, "isDeleted", "is_deleted", default=False)),
                "media_urls": list(_pick(comment, "mediaUrls", "media_urls", default=[]) or []),
                "source_name": source_name,
            })
    return output


def normalize_imported_social_csv(content: str, source_name: str = "") -> list[dict]:
    """Normalize the extension's one-row-per-comment CSV export."""
    posts: dict[str, dict] = {}
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    for row in reader:
        post_id = str(row.get("post_id", "") or "").strip()
        if not post_id:
            continue
        if post_id not in posts:
            posts[post_id] = {
                "postId": post_id,
                "subreddit": row.get("subreddit", ""),
                "title": row.get("post_title", ""),
                "body": row.get("post_body", ""),
                "author": row.get("post_author", ""),
                "createdAt": row.get("post_created_at", ""),
                "score": _to_int(row.get("post_score")),
                "commentCount": _to_int(row.get("post_comment_count")),
                "url": row.get("post_url", ""),
                "flair": row.get("post_flair", ""),
                "comments": [],
            }
        comment_id = str(row.get("comment_id", "") or "").strip()
        if comment_id:
            posts[post_id]["comments"].append({
                "commentId": comment_id,
                "parentCommentId": row.get("parent_comment_id") or None,
                "depth": _to_int(row.get("depth")),
                "author": row.get("comment_author") or None,
                "body": row.get("comment_body", ""),
                "createdAt": row.get("comment_created_at", ""),
                "score": _to_int(row.get("comment_score")),
                "permalink": row.get("comment_permalink", ""),
                "sort": row.get("comment_sort", ""),
                "position": _to_int(row.get("comment_position")),
                "isSubmitter": _to_bool(row.get("is_submitter")),
                "isStickied": _to_bool(row.get("is_stickied")),
                "isDeleted": _to_bool(row.get("is_deleted")),
                "mediaUrls": [value for value in str(row.get("media_urls", "")).split("|") if value],
            })
    return normalize_imported_social({"posts": list(posts.values())}, source_name=source_name)


def _to_int(value: Any) -> int:
    try:
        return int(float(str(value or "0").replace(",", "")))
    except (TypeError, ValueError):
        return 0


def _to_bool(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def validate_social_items(items: Iterable[dict]) -> list[str]:
    errors: list[str] = []
    for index, item in enumerate(items):
        platform = item.get("platform")
        item_id = str(item.get("id", ""))
        if platform == "reddit" and not item_id.startswith(("t3_", "t1_")):
            errors.append(f"item[{index}] RedditId must start with t3_ or t1_")
        elif platform == "quora" and not item_id.isdigit():
            errors.append(f"item[{index}] QuoraId must be numeric")
        elif platform not in {"reddit", "quora"}:
            errors.append(f"item[{index}] unsupported platform")
        if not str(item.get("text", "")).strip() and not str(item.get("title", "")).strip():
            errors.append(f"item[{index}] has no title or text")
    return errors


def dedupe_items(items: Iterable[dict], platform: str = "") -> list[dict]:
    seen: set[tuple[str, str]] = set()
    output: list[dict] = []
    for item in items:
        item_platform = str(item.get("platform") or platform)
        item_id = str(item.get("id", ""))
        key = (item_platform, item_id)
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output


def estimate_points(
    platforms: list[str],
    queries_per_platform: int,
    details_per_platform: int,
    comment_pages_per_detail: int = 0,
    answer_pages_per_detail: int = 0,
) -> dict:
    invalid = [platform for platform in platforms if platform not in {"reddit", "quora"}]
    if invalid:
        raise ValueError(f"unsupported platform(s): {invalid}")
    search_calls = len(platforms) * queries_per_platform
    detail_calls = len(platforms) * details_per_platform
    discussion_calls = 0
    if "reddit" in platforms:
        discussion_calls += details_per_platform * comment_pages_per_detail
    if "quora" in platforms:
        discussion_calls += details_per_platform * answer_pages_per_detail
    total = (search_calls * SEARCH_POINTS) + ((detail_calls + discussion_calls) * DETAIL_POINTS)
    mode = "smoke" if search_calls <= 2 and details_per_platform <= 1 and discussion_calls == 0 else "standard"
    return {
        "search_calls": search_calls,
        "detail_calls": detail_calls,
        "discussion_calls": discussion_calls,
        "search_points": search_calls * SEARCH_POINTS,
        "detail_points": detail_calls * DETAIL_POINTS,
        "discussion_points": discussion_calls * DETAIL_POINTS,
        "total_points": total,
        "mode": mode,
    }


def locate_sorftime() -> str:
    configured = os.environ.get("SORFTIME_BIN", "").strip()
    if configured and os.path.isfile(configured) and os.access(configured, os.X_OK):
        return configured
    found = shutil.which("sorftime")
    if found:
        return found
    raise RuntimeError("sorftime CLI not found")


def parse_json(text: str) -> Any:
    clean = re.sub(r"\x1b\[[0-9;]*[mK]", "", text).replace("\r", "")
    decoder = json.JSONDecoder()
    for match in re.finditer(r"[\[{]", clean):
        try:
            value, _ = decoder.raw_decode(clean[match.start():])
            return value
        except json.JSONDecodeError:
            continue
    raise ValueError("No valid JSON in Sorftime response")


def build_request(platform: str, action: str, query: str = "", item_id: str = "", page: int = 1):
    if platform not in DOMAINS:
        raise ValueError("platform must be reddit or quora")
    if action not in ACTIONS[platform]:
        raise ValueError(f"invalid action for {platform}: {action}")
    endpoint, id_key = ACTIONS[platform][action]
    if action == "search":
        if not query.strip():
            raise ValueError("query is required for search")
        params: dict[str, Any] = {"SearchName": query.strip()}
        if page and page > 1:
            params["Page"] = page
    else:
        if not item_id.strip():
            raise ValueError("item_id is required for detail/discussion")
        item_id = item_id.strip()
        if platform == "reddit" and not item_id.startswith("t3_"):
            raise ValueError("RedditId must start with t3_")
        if platform == "quora" and not item_id.isdigit():
            raise ValueError("QuoraId must be numeric")
        params = {id_key: item_id}
        if action in {"comments", "answers"} and page:
            params["Page"] = page
    return endpoint, DOMAINS[platform], params


def call_cli(endpoint: str, domain: int, params: dict, timeout: int = 120) -> Any:
    binary = locate_sorftime()
    cmd = [
        binary,
        "api",
        endpoint,
        json.dumps(params, ensure_ascii=False, separators=(",", ":")),
        "--domain",
        str(domain),
    ]
    env = dict(os.environ)
    env.pop("NODE_OPTIONS", None)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if proc.returncode != 0:
        raise RuntimeError(combined.strip()[-2000:])
    return parse_json(combined)


def call_mcp(tool: str, params: dict) -> Any | None:
    """Return MCP payload when a compatible bridge is available, else None."""
    key = os.environ.get("SORFTIME_MCP_KEY", "").strip()
    if not key:
        return None
    bridge = None
    configured_root = os.environ.get("SORFTIME_SELLER_AGENT_ROOT", "").strip()
    if configured_root:
        candidate = Path(configured_root) / "scripts" / "utils" / "mcp_client.py"
        if candidate.exists():
            bridge = candidate
    if bridge is None:
        for parent in Path(__file__).resolve().parents:
            candidate = parent / "sorftime-seller-agent" / "scripts" / "utils" / "mcp_client.py"
            if candidate.exists():
                bridge = candidate
                break
    if bridge is None:
        return None
    code = (
        "import sys,json; "
        "sys.path.insert(0, sys.argv[1]); "
        "from utils.mcp_client import call_tool; "
        "print(call_tool(sys.argv[2], json.loads(sys.argv[3])))"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code, str(bridge.parent.parent), tool, json.dumps(params, ensure_ascii=False)],
            capture_output=True,
            text=True,
            timeout=90,
            env=os.environ.copy(),
        )
        if proc.returncode != 0:
            return None
        return parse_json(proc.stdout)
    except Exception:
        return None


def search_platform(platform: str, query: str, page: int = 1, channel: str = "auto") -> list[dict]:
    endpoint, domain, params = build_request(platform, "search", query=query, page=page)
    payload = None
    if channel in {"auto", "mcp"}:
        tool = "reddit_post_search" if platform == "reddit" else "quora_question_search"
        payload = call_mcp(tool, {"search_name": query, "page": page})
    if payload is None:
        payload = call_cli(endpoint, domain, params)
    return normalize_reddit(payload, query) if platform == "reddit" else normalize_quora(payload, query)


def fetch_details(
    platform: str,
    ids: list[str],
    channel: str = "auto",
    discussion_page: int = 1,
) -> list[dict]:
    detail_action = "post" if platform == "reddit" else "question"
    discussion_action = "comments" if platform == "reddit" else "answers"
    results: list[dict] = []
    for item_id in ids:
        detail_endpoint, detail_domain, detail_params = build_request(platform, detail_action, item_id=item_id)
        detail_payload = call_cli(detail_endpoint, detail_domain, detail_params)
        detail = normalize_reddit(detail_payload, "") if platform == "reddit" else normalize_quora(detail_payload, "")
        discussion_endpoint, discussion_domain, discussion_params = build_request(
            platform, discussion_action, item_id=item_id, page=discussion_page
        )
        discussion_payload = call_cli(discussion_endpoint, discussion_domain, discussion_params)
        discussion = (
            normalize_reddit(discussion_payload, "")
            if platform == "reddit"
            else normalize_quora(discussion_payload, "")
        )
        results.append({"id": item_id, "platform": platform, "detail": detail, "discussion": discussion})
    return results


def _tokens(text: str) -> list[str]:
    return [token for token in re.findall(r"[a-z0-9]+", text.lower()) if token not in STOPWORDS and len(token) > 2]


def filter_relevance(item: dict, scenario_terms: list[str]) -> tuple[bool, list[str]]:
    text = f"{item.get('title', '')} {item.get('text', '')}".lower()
    reasons = []
    for term in scenario_terms:
        normalized = term.lower().strip()
        if normalized and normalized in text:
            reasons.append(normalized)
    return len(set(reasons)) >= 2, list(dict.fromkeys(reasons))


def score_item_relevance(
    item: dict,
    product_terms: list[str],
    scenario_terms: list[str],
    noise_terms: list[str] | None = None,
) -> dict:
    text = " ".join(
        str(item.get(field, "") or "")
        for field in ("title", "text", "subreddit", "flair")
    ).lower()
    product_hits = _unique_strings(term.lower() for term in product_terms if term and term.lower() in text)
    scenario_hits = _unique_strings(term.lower() for term in scenario_terms if term and term.lower() in text)
    noise_hits = _unique_strings(term.lower() for term in (noise_terms or []) if term and term.lower() in text)
    try:
        engagement = float(item.get("score") or 0) + float(item.get("comment_count") or 0) * 2
    except (TypeError, ValueError):
        engagement = 0
    engagement_bonus = min(2.0, math.log1p(max(0.0, engagement)) / 3.0)
    raw_score = len(product_hits) * 4 + len(scenario_hits) * 2 + engagement_bonus - len(noise_hits) * 4
    relevant = bool(product_hits) and bool(scenario_hits) and not noise_hits
    if not product_terms:
        query_tokens = set(_tokens(" ".join(item.get("matched_queries", []) or [])))
        text_tokens = set(_tokens(text))
        relevant = len(query_tokens & text_tokens) >= 2 and not noise_hits
    return {
        "relevant": relevant,
        "score": round(raw_score, 2),
        "product_hits": product_hits,
        "scenario_hits": scenario_hits,
        "noise_hits": noise_hits,
        "reasons": _unique_strings(product_hits + scenario_hits),
    }


def merge_social_batches(
    batches: Iterable[dict],
    product_terms: list[str],
    scenario_terms: list[str],
    noise_terms: list[str] | None = None,
) -> list[dict]:
    merged: dict[tuple[str, str], dict] = {}
    order: list[tuple[str, str]] = []
    for batch in batches:
        query = str(batch.get("query", "")).strip()
        query_type = str(batch.get("query_type", "")).strip()
        for original in batch.get("items", []) or []:
            item = dict(original)
            key = (str(item.get("platform", "")), str(item.get("id", "")))
            if not key[0] or not key[1]:
                continue
            if key not in merged:
                item["matched_queries"] = _unique_strings(item.get("matched_queries", []) + ([query] if query else []))
                item["query_types"] = _unique_strings(item.get("query_types", []) + ([query_type] if query_type else []))
                merged[key] = item
                order.append(key)
            else:
                current = merged[key]
                current["matched_queries"] = _unique_strings(
                    current.get("matched_queries", []) + item.get("matched_queries", []) + ([query] if query else [])
                )
                current["query_types"] = _unique_strings(
                    current.get("query_types", []) + item.get("query_types", []) + ([query_type] if query_type else [])
                )
                if not current.get("text") and item.get("text"):
                    current["text"] = item["text"]
                if not current.get("title") and item.get("title"):
                    current["title"] = item["title"]
                if not current.get("subreddit") and item.get("subreddit"):
                    current["subreddit"] = item["subreddit"]
    output: list[dict] = []
    for key in order:
        item = merged[key]
        relevance = score_item_relevance(item, product_terms, scenario_terms, noise_terms)
        item["relevance"] = relevance["relevant"]
        item["relevance_score"] = relevance["score"]
        item["relevance_reasons"] = relevance["reasons"]
        item["noise_reasons"] = relevance["noise_hits"]
        output.append(item)
    return output


def diversify_by_source(items: Iterable[dict], limit: int, max_per_source: int = 3) -> list[dict]:
    """Round-robin by subreddit/platform source after relevance ranking."""
    if limit <= 0:
        return []
    groups: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        source = str(item.get("subreddit") or item.get("platform") or "unknown").strip().lower()
        groups[source].append(item)
    for source in groups:
        groups[source].sort(
            key=lambda item: (
                float(item.get("relevance_score") or 0),
                float(item.get("score") or 0) + float(item.get("comment_count") or 0) * 2,
                str(item.get("published_at") or ""),
            ),
            reverse=True,
        )
    sources = sorted(groups, key=lambda source: float(groups[source][0].get("relevance_score") or 0), reverse=True)
    positions = {source: 0 for source in sources}
    counts = Counter()
    output: list[dict] = []
    while len(output) < limit:
        emitted = False
        for source in sources:
            if len(output) >= limit:
                break
            if counts[source] >= max_per_source:
                continue
            position = positions[source]
            if position >= len(groups[source]):
                continue
            output.append(groups[source][position])
            positions[source] += 1
            counts[source] += 1
            emitted = True
        if not emitted:
            break
    return output


def analyze_social_text(item: dict) -> dict:
    text = f"{item.get('title', '')} {item.get('text', '')}".lower()
    tokens = set(re.findall(r"[a-z0-9']+", text))
    positive = sorted(tokens & POSITIVE_WORDS)
    negative = sorted(tokens & NEGATIVE_WORDS)
    positive_aspects: list[str] = []
    negative_aspects: list[str] = []
    clauses = [clause.strip() for clause in re.split(r"[,\.!?;]+", text) if clause.strip()]
    negative_phrases = (
        "lasts one hour", "only lasts", "stops working", "doesn't work", "does not work",
        "not reliable", "unreliable", "too short", "dies too fast", "battery dies",
    )
    positive_phrases = ("works great", "keeps hot", "love the", "long battery", "holds temperature")
    for aspect, keywords in ASPECT_LEXICON.items():
        positive_seen = False
        negative_seen = False
        for clause in clauses:
            if not any(keyword in clause for keyword in keywords):
                continue
            clause_tokens = set(re.findall(r"[a-z0-9']+", clause))
            if clause_tokens & NEGATIVE_WORDS or any(phrase in clause for phrase in negative_phrases):
                negative_seen = True
            if clause_tokens & POSITIVE_WORDS or any(phrase in clause for phrase in positive_phrases):
                positive_seen = True
        if positive_seen:
            positive_aspects.append(aspect)
        if negative_seen:
            negative_aspects.append(aspect)
    if positive and negative:
        sentiment = "mixed"
    elif positive:
        sentiment = "positive"
    elif negative:
        sentiment = "negative"
    else:
        sentiment = "neutral"
    if any(pattern in text for pattern in PURCHASE_STRONG):
        purchase_intent = "strong"
    elif any(pattern in text for pattern in PURCHASE_NEGATIVE):
        purchase_intent = "negative"
    elif any(pattern in text for pattern in PURCHASE_POSITIVE):
        purchase_intent = "positive"
    else:
        purchase_intent = "neutral"
    return {
        "sentiment": sentiment,
        "positive_terms": positive,
        "negative_terms": negative,
        "positive_aspects": _unique_strings(positive_aspects),
        "negative_aspects": _unique_strings(negative_aspects),
        "wishes": [pattern for pattern in WISH_PATTERNS if pattern in text],
        "workarounds": [pattern for pattern in WORKAROUND_PATTERNS if pattern in text],
        "purchase_intent": purchase_intent,
    }


def cluster_terms(items: Iterable[dict], top_n: int = 20) -> list[dict]:
    counter: Counter[str] = Counter()
    for item in items:
        counter.update(_tokens(f"{item.get('title', '')} {item.get('text', '')}"))
    return [{"term": term, "count": count} for term, count in counter.most_common(top_n)]


def _quotes(items: list[dict], predicate, limit: int = 12) -> list[dict]:
    selected = [item for item in items if predicate(item) and (item.get("text") or item.get("title"))]
    selected.sort(key=lambda item: (float(item.get("relevance_score") or 0), float(item.get("score") or 0)), reverse=True)
    return [
        {
            "platform": item.get("platform"),
            "id": item.get("id"),
            "post_id": item.get("post_id"),
            "subreddit": item.get("subreddit"),
            "title": item.get("title"),
            "quote": item.get("text") or item.get("title"),
            "url": item.get("url"),
            "score": item.get("score", 0),
            "sentiment": (item.get("analysis") or {}).get("sentiment"),
        }
        for item in selected[:limit]
    ]


def build_social_insights(items: list[dict], scenario: str) -> dict:
    enriched: list[dict] = []
    for original in items:
        item = dict(original)
        analysis = analyze_social_text(item)
        item["analysis"] = analysis
        enriched.append(item)
    eligible = [item for item in enriched if item.get("relevance", True)]
    platform_counts = Counter(item.get("platform", "unknown") for item in eligible)
    content_counts = Counter(item.get("content_type", "unknown") for item in eligible)
    subreddit_counts = Counter(item.get("subreddit") for item in eligible if item.get("subreddit"))
    sentiment_counts = Counter((item.get("analysis") or {}).get("sentiment", "neutral") for item in eligible)
    positive_aspects = Counter(aspect for item in eligible for aspect in (item.get("analysis") or {}).get("positive_aspects", []))
    negative_aspects = Counter(aspect for item in eligible for aspect in (item.get("analysis") or {}).get("negative_aspects", []))
    wish_counts = Counter(wish for item in eligible for wish in (item.get("analysis") or {}).get("wishes", []))
    purchase_counts = Counter((item.get("analysis") or {}).get("purchase_intent", "neutral") for item in eligible)
    limitations: list[str] = []
    if len(eligible) < 5:
        limitations.append("有效样本少于 5 条，只能作为线索，不能当作普遍趋势")
    if len(platform_counts) < 2:
        limitations.append("缺少跨平台对照，只有单平台信号")
    if platform_counts.get("quora", 0) and not any(item.get("relevant", True) for item in eligible if item.get("platform") == "quora"):
        limitations.append("Quora 结果相关性不足")
    if not any(item.get("content_type") == "comment" or item.get("content_type") == "answer" for item in eligible):
        limitations.append("尚未采集评论/回答正文，痛点深度不足")
    if len(platform_counts) >= 2 and len(eligible) >= 10:
        quality_status = "MULTI_SOURCE_SIGNAL"
    elif len(eligible) >= 5:
        quality_status = "SINGLE_SOURCE_SIGNAL"
    else:
        quality_status = "INSUFFICIENT"
    return {
        "scenario": scenario,
        "captured_at": _now_iso(),
        "sample": {
            "total": len(enriched),
            "relevant": len(eligible),
            "reddit": platform_counts.get("reddit", 0),
            "quora": platform_counts.get("quora", 0),
            "posts": content_counts.get("post", 0),
            "comments_or_answers": content_counts.get("comment", 0) + content_counts.get("answer", 0),
        },
        "quality_status": quality_status,
        "sentiment_distribution": dict(sentiment_counts),
        "top_positive_aspects": [{"aspect": aspect, "mentions": count} for aspect, count in positive_aspects.most_common(10)],
        "top_negative_aspects": [{"aspect": aspect, "mentions": count} for aspect, count in negative_aspects.most_common(10)],
        "top_wishes": [{"phrase": phrase, "mentions": count} for phrase, count in wish_counts.most_common(10)],
        "purchase_intent": dict(purchase_counts),
        "top_subreddits": [{"subreddit": source, "mentions": count} for source, count in subreddit_counts.most_common(10)],
        "top_terms": cluster_terms(eligible),
        "positive_quotes": _quotes(eligible, lambda item: (item.get("analysis") or {}).get("sentiment") in {"positive", "mixed"}),
        "negative_quotes": _quotes(eligible, lambda item: (item.get("analysis") or {}).get("sentiment") in {"negative", "mixed"}),
        "wish_quotes": _quotes(eligible, lambda item: bool((item.get("analysis") or {}).get("wishes"))),
        "quotes": _quotes(eligible, lambda item: True, limit=20),
        "items": enriched,
        "limitations": limitations or ["社媒只代表讨论样本，不代表 Amazon 市场规模"],
    }


def write_social_evidence(items: list[dict], target: Path, run_id: str | None = None) -> str:
    payload = json.dumps(items, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    record = {
        "captured_at": _now_iso(),
        "channel": "sorftime-social",
        "evidence_type": "observed" if items else "missing",
        "payload_sha256": digest,
        "run_id": run_id or f"social-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}",
        "item_count": len(items),
        "items": items,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return digest


def _csv_safe(value: Any) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@")):
        text = "'" + text
    return text


def write_social_csv(items: list[dict], target: Path) -> None:
    headers = [
        "platform", "content_type", "id", "parent_id", "post_id", "subreddit", "title", "text",
        "author", "published_at", "score", "comment_count", "answer_count", "view_count", "url",
        "matched_queries", "query_types", "relevance", "relevance_score", "relevance_reasons",
        "sentiment", "positive_aspects", "negative_aspects", "wishes", "workarounds", "purchase_intent", "source_name",
    ]
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for item in items:
            analysis = item.get("analysis") or analyze_social_text(item)
            row = dict(item)
            row.update({
                "matched_queries": "|".join(str(value) for value in item.get("matched_queries", [])),
                "query_types": "|".join(str(value) for value in item.get("query_types", [])),
                "relevance_reasons": "|".join(str(value) for value in item.get("relevance_reasons", [])),
                "sentiment": analysis.get("sentiment", "neutral"),
                "positive_aspects": "|".join(analysis.get("positive_aspects", [])),
                "negative_aspects": "|".join(analysis.get("negative_aspects", [])),
                "wishes": "|".join(analysis.get("wishes", [])),
                "workarounds": "|".join(analysis.get("workarounds", [])),
                "purchase_intent": analysis.get("purchase_intent", "neutral"),
            })
            writer.writerow({key: _csv_safe(row.get(key, "")) for key in headers})


def render_social_report(insight: dict) -> str:
    quotes = insight.get("negative_quotes") or insight.get("quotes", [])
    rows = "".join(
        f"<tr><td>{quote.get('platform','')}</td><td>{quote.get('subreddit','') or quote.get('title','')}</td><td>{quote.get('quote','')}</td><td>{quote.get('sentiment','')}</td></tr>"
        for quote in quotes
    )
    limitations = "".join(f"<li>{item}</li>" for item in insight.get("limitations", []))
    aspects = "".join(f"<li><b>{item.get('aspect','')}</b>: {item.get('mentions',0)}</li>" for item in insight.get("top_negative_aspects", []))
    wishes = "".join(f"<li><b>{item.get('phrase','')}</b>: {item.get('mentions',0)}</li>" for item in insight.get("top_wishes", []))
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Social Insights</title>
<style>body{{font:15px/1.6 -apple-system,BlinkMacSystemFont,sans-serif;max-width:1100px;margin:30px auto;padding:0 20px;background:#f7f3eb;color:#15243b}}section{{background:#fffdf8;border:1px solid #ddd4c7;border-radius:14px;padding:20px;margin:16px 0}}.metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}}.metric{{background:#f2ede4;border-radius:10px;padding:12px}}.metric b{{display:block;font-size:26px}}table{{width:100%;border-collapse:collapse}}td,th{{border-bottom:1px solid #e2d9cc;padding:8px;text-align:left;vertical-align:top}}code{{background:#eee7dc;padding:2px 5px;border-radius:4px}}@media(max-width:700px){{.metrics{{grid-template-columns:1fr 1fr}}}}</style>
<h1>{insight.get('scenario','')} · Reddit / Quora 洞察</h1>
<div class="metrics"><div class="metric"><b>{insight.get('sample',{}).get('total',0)}</b><span>抓取条目</span></div><div class="metric"><b>{insight.get('sample',{}).get('relevant',0)}</b><span>有效样本</span></div><div class="metric"><b>{insight.get('sample',{}).get('reddit',0)}</b><span>Reddit</span></div><div class="metric"><b>{insight.get('sample',{}).get('quora',0)}</b><span>Quora</span></div></div>
<section><h2>结论质量</h2><p><code>{insight.get('quality_status','INSUFFICIENT')}</code></p><h3>负向方面</h3><ul>{aspects or '<li>暂无</li>'}</ul><h3>用户愿望</h3><ul>{wishes or '<li>暂无</li>'}</ul><h3>限制</h3><ul>{limitations}</ul></section>
<section><h2>代表原话</h2><table><thead><tr><th>平台</th><th>来源</th><th>原话</th><th>情感</th></tr></thead><tbody>{rows}</tbody></table></section>
<p>本报告只做只读社媒研究，不代表 Amazon 市场规模，也不会自动发帖、回复或执行账户写操作。</p></html>"""


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _plan_queries(plan: dict, platform: str) -> list[dict]:
    raw = (plan.get("queries") or {}).get(platform, [])
    if isinstance(raw, str):
        raw = [raw]
    output: list[dict] = []
    for entry in raw:
        if isinstance(entry, str):
            output.append({"query": entry, "type": "general"})
        elif isinstance(entry, dict) and str(entry.get("query", "")).strip():
            output.append({
                "query": str(entry["query"]).strip(),
                "type": str(entry.get("type", "general")).strip() or "general",
            })
    return output


def plan_estimate(plan: dict) -> dict:
    platforms = [str(value) for value in plan.get("platforms", []) if str(value) in DOMAINS]
    if not platforms:
        raise ValueError("plan.platforms must contain reddit and/or quora")
    queries = {platform: _plan_queries(plan, platform) for platform in platforms}
    details = int(plan.get("details_per_platform", 0) or 0)
    discussion = int(plan.get("discussion_pages", 0) or 0)
    total_queries = sum(len(values) for values in queries.values())
    estimate = estimate_points(
        platforms=platforms,
        queries_per_platform=max((len(values) for values in queries.values()), default=0),
        details_per_platform=details,
        comment_pages_per_detail=discussion if "reddit" in platforms else 0,
        answer_pages_per_detail=discussion if "quora" in platforms else 0,
    )
    estimate["queries_by_platform"] = {platform: len(values) for platform, values in queries.items()}
    estimate["actual_search_calls"] = total_queries
    estimate["actual_search_points"] = total_queries * SEARCH_POINTS
    estimate["estimated_total_points"] = (
        estimate["actual_search_points"]
        + estimate["detail_points"]
        + estimate["discussion_points"]
    )
    return estimate


def _checkpoint_path(path: Path | None, output: Path) -> Path:
    return path if path else output.with_suffix(output.suffix + ".checkpoint.json")


def research_social(
    plan: dict,
    channel: str = "auto",
    checkpoint_path: Path | None = None,
    resume: bool = False,
    skip_details: bool = False,
) -> dict:
    scenario = str(plan.get("scenario", "")).strip()
    if not scenario:
        raise ValueError("plan.scenario is required")
    platforms = [str(value) for value in plan.get("platforms", []) if str(value) in DOMAINS]
    if not platforms:
        raise ValueError("plan.platforms must contain reddit and/or quora")
    product_terms = [str(value) for value in plan.get("product_terms", []) if str(value).strip()]
    scenario_terms = [str(value) for value in plan.get("scenario_terms", []) if str(value).strip()]
    noise_terms = [str(value) for value in plan.get("noise_terms", []) if str(value).strip()]
    max_results = int(plan.get("max_results", 40) or 40)
    max_per_source = int(plan.get("max_per_source", 3) or 3)
    details_per_platform = int(plan.get("details_per_platform", 0) or 0)
    discussion_pages = int(plan.get("discussion_pages", 0) or 0)
    run_id = str(plan.get("run_id") or f"social-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}")
    checkpoint = {
        "run_id": run_id,
        "scenario": scenario,
        "completed_searches": [],
        "batches": [],
        "imported_items": [],
    }
    if resume and checkpoint_path and checkpoint_path.exists():
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        run_id = str(checkpoint.get("run_id") or run_id)
    completed = set(str(key) for key in checkpoint.get("completed_searches", []))
    batches: list[dict] = list(checkpoint.get("batches", []))
    for platform in platforms:
        for entry in _plan_queries(plan, platform):
            query, query_type = entry["query"], entry["type"]
            key = f"{platform}\t{query}\t{query_type}"
            if key in completed:
                continue
            items = search_platform(platform, query, 1, channel)
            batches.append({"platform": platform, "query": query, "query_type": query_type, "items": items})
            completed.add(key)
            checkpoint["completed_searches"] = sorted(completed)
            checkpoint["batches"] = batches
            if checkpoint_path:
                _write_json(checkpoint_path, checkpoint)
    imported: list[dict] = list(checkpoint.get("imported_items", []))
    for path_value in plan.get("import_files", []) or []:
        path = Path(path_value)
        if not path.exists():
            continue
        if path.suffix.lower() == ".csv":
            imported.extend(normalize_imported_social_csv(path.read_text(encoding="utf-8-sig"), source_name=path.name))
        else:
            imported.extend(normalize_imported_social(json.loads(path.read_text(encoding="utf-8")), source_name=path.name))
    if imported:
        batches.append({"platform": "import", "query": "imported-json", "query_type": "import", "items": imported})
    merged = merge_social_batches(batches, product_terms, scenario_terms, noise_terms)
    relevant = [item for item in merged if item.get("relevance", True)]
    selected = diversify_by_source(relevant, max_results, max_per_source)
    detail_records: list[dict] = []
    if not skip_details and details_per_platform > 0:
        for platform in platforms:
            candidates = [item for item in selected if item.get("platform") == platform and item.get("content_type") in {"post", "question"}]
            ids = [str(item["id"]) for item in candidates[:details_per_platform]]
            if ids:
                detail_records.extend(fetch_details(platform, ids, channel, discussion_pages or 1))
    discussion_items: list[dict] = []
    for record in detail_records:
        for group in ("detail", "discussion"):
            for item in record.get(group, []) or []:
                normalized = dict(item)
                normalized.setdefault("relevance", True)
                normalized.setdefault("relevance_score", 0)
                normalized.setdefault("matched_queries", [])
                normalized.setdefault("query_types", [])
                normalized.setdefault("source_name", "sorftime-detail")
                discussion_items.append(normalized)
    selected_ids = {str(item.get("id", "")) for item in selected}
    selected_post_ids = {
        str(item.get("post_id") or item.get("id", ""))
        for item in selected
        if item.get("content_type") in {"post", "question"}
    }
    existing_keys = {(str(item.get("platform", "")), str(item.get("id", ""))) for item in merged}
    for item in discussion_items:
        key = (str(item.get("platform", "")), str(item.get("id", "")))
        if key in existing_keys:
            continue
        parent_post_id = str(item.get("post_id") or "")
        item["relevance"] = str(item.get("id", "")) in selected_ids or parent_post_id in selected_post_ids
        if not item.get("relevance"):
            continue
        existing_keys.add(key)
        merged.append(item)
    insight = build_social_insights(merged, scenario)
    insight["relevant_selected"] = selected
    insight["detail_records"] = detail_records
    insight["discussion_items"] = discussion_items
    insight["plan"] = plan
    insight["run_id"] = run_id
    insight["estimate"] = plan_estimate(plan)
    insight["checkpoint_path"] = str(checkpoint_path) if checkpoint_path else ""
    return insight


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auditable Reddit/Quora social insights")
    sub = parser.add_subparsers(dest="command", required=True)

    search = sub.add_parser("search")
    search.add_argument("--platform", choices=["reddit", "quora"], required=True)
    search.add_argument("--query", required=True)
    search.add_argument("--page", type=int, default=1)
    search.add_argument("--channel", choices=["auto", "mcp", "cli"], default="auto")
    search.add_argument("--scenario-terms", nargs="*", default=[])
    search.add_argument("--output", type=Path, required=True)
    search.add_argument("--ledger", type=Path, required=True)

    fetch = sub.add_parser("fetch")
    fetch.add_argument("--platform", choices=["reddit", "quora"], required=True)
    fetch.add_argument("--ids", nargs="+", required=True)
    fetch.add_argument("--channel", choices=["auto", "mcp", "cli"], default="auto")
    fetch.add_argument("--discussion-page", type=int, default=1)
    fetch.add_argument("--output", type=Path, required=True)
    fetch.add_argument("--ledger", type=Path, required=True)

    analyze = sub.add_parser("analyze")
    analyze.add_argument("--inputs", nargs="+", type=Path, required=True)
    analyze.add_argument("--scenario", required=True)
    analyze.add_argument("--scenario-terms", nargs="*", default=[])
    analyze.add_argument("--output", type=Path, required=True)
    analyze.add_argument("--html", type=Path)
    analyze.add_argument("--csv", type=Path)
    analyze.add_argument("--ledger", type=Path)

    report = sub.add_parser("report")
    report.add_argument("--input", type=Path, required=True)
    report.add_argument("--html", type=Path, required=True)

    estimate = sub.add_parser("estimate")
    estimate.add_argument("--platforms", required=True)
    estimate.add_argument("--queries", type=int, required=True)
    estimate.add_argument("--details", type=int, required=True)
    estimate.add_argument("--comments", type=int, default=0)
    estimate.add_argument("--answers", type=int, default=0)
    estimate.add_argument("--max-points", type=int)

    research = sub.add_parser("research")
    research.add_argument("--plan", type=Path, required=True)
    research.add_argument("--output", type=Path, required=True)
    research.add_argument("--ledger", type=Path, required=True)
    research.add_argument("--channel", choices=["auto", "mcp", "cli"], default="auto")
    research.add_argument("--checkpoint", type=Path)
    research.add_argument("--resume", action="store_true")
    research.add_argument("--skip-details", action="store_true")
    research.add_argument("--csv", type=Path)
    research.add_argument("--html", type=Path)
    research.add_argument("--dry-run", action="store_true")
    research.add_argument("--max-points", type=int)

    args = parser.parse_args(argv)
    if args.command == "search":
        items = search_platform(args.platform, args.query, args.page, args.channel)
        if args.scenario_terms:
            for item in items:
                relevant, reasons = filter_relevance(item, args.scenario_terms)
                item["relevance"] = relevant
                item["relevance_reasons"] = reasons
        _write_json(args.output, items)
        write_social_evidence(items, args.ledger)
        print(json.dumps({"items": len(items), "output": str(args.output)}, ensure_ascii=False))
        return 0
    if args.command == "fetch":
        items = fetch_details(args.platform, args.ids, args.channel, args.discussion_page)
        _write_json(args.output, items)
        flattened = [entry for group in items for entry in group.get("detail", []) + group.get("discussion", [])]
        write_social_evidence(flattened, args.ledger)
        print(json.dumps({"items": len(items), "output": str(args.output)}, ensure_ascii=False))
        return 0
    if args.command == "analyze":
        items: list[dict] = []
        for path in args.inputs:
            if path.suffix.lower() == ".csv":
                items.extend(normalize_imported_social_csv(path.read_text(encoding="utf-8-sig"), source_name=path.name))
                continue
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and "posts" in loaded:
                items.extend(normalize_imported_social(loaded, source_name=path.name))
            elif isinstance(loaded, dict) and "detail" in loaded:
                items.extend(loaded.get("detail", []))
                items.extend(loaded.get("discussion", []))
            elif isinstance(loaded, list):
                items.extend(loaded)
        if args.scenario_terms:
            for item in items:
                relevant, reasons = filter_relevance(item, args.scenario_terms)
                item["relevance"] = relevant
                item["relevance_reasons"] = reasons
            items = [item for item in items if item.get("relevance")]
        insight = build_social_insights(dedupe_items(items), args.scenario)
        _write_json(args.output, insight)
        if args.csv:
            write_social_csv(insight["items"], args.csv)
        if args.html:
            args.html.parent.mkdir(parents=True, exist_ok=True)
            args.html.write_text(render_social_report(insight), encoding="utf-8")
        if args.ledger:
            write_social_evidence(items, args.ledger)
        print(json.dumps({"items": len(items), "output": str(args.output)}, ensure_ascii=False))
        return 0
    if args.command == "report":
        insight = json.loads(args.input.read_text(encoding="utf-8"))
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(render_social_report(insight), encoding="utf-8")
        print(str(args.html))
        return 0
    if args.command == "estimate":
        platforms = [part.strip() for part in args.platforms.split(",") if part.strip()]
        result = estimate_points(
            platforms, args.queries, args.details, args.comments, args.answers
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if args.max_points is not None and result["total_points"] > args.max_points else 0
    if args.command == "research":
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        estimate = plan_estimate(plan)
        if args.dry_run:
            print(json.dumps(estimate, ensure_ascii=False, indent=2))
            return 0 if args.max_points is None or estimate["estimated_total_points"] <= args.max_points else 2
        if args.max_points is not None and estimate["estimated_total_points"] > args.max_points:
            print(json.dumps(estimate, ensure_ascii=False, indent=2))
            return 2
        checkpoint = _checkpoint_path(args.checkpoint, args.output)
        insight = research_social(plan, args.channel, checkpoint, args.resume, args.skip_details)
        _write_json(args.output, insight)
        write_social_csv(insight["items"], args.csv) if args.csv else None
        if args.html:
            args.html.parent.mkdir(parents=True, exist_ok=True)
            args.html.write_text(render_social_report(insight), encoding="utf-8")
        write_social_evidence(insight["items"], args.ledger, run_id=insight["run_id"])
        print(json.dumps({
            "items": len(insight["items"]),
            "relevant": insight["sample"]["relevant"],
            "quality_status": insight["quality_status"],
            "output": str(args.output),
        }, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
