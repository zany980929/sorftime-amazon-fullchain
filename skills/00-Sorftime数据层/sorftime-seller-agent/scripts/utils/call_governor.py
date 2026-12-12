#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Credit-aware cache, deduplication and concurrency governor for Sorftime calls.

The governor is deliberately data-first:
- identical successful requests are cached;
- the same in-flight fingerprint is never executed twice concurrently;
- a configured credit budget is checked before the call;
- actual RequestConsumed overrides the estimate when available;
- failed/error payloads are never cached as successful data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


TOOL_CREDIT_ESTIMATES = {
    "patent_search_from_image": 450,
    "patent_search_from_keyword": 60,
    "patent_request": 150,
    "category_name_search": 1,
    "category_report": 5,
    "category_products": 5,
    "category_trend": 5,
    "product_search": 5,
    "product_search_from_name": 2,
    "product_detail": 1,
    "product_trend": 2,
    "similar_product_feature": 2,
    "potential_product": 5,
    "keyword_detail": 1,
    "keyword_extends": 5,
    "keyword_search_results": 5,
    "product_traffic_terms": 1,
    "ali1688_product_search": 5,
    "ali1688_product_search_from_name": 2,
    "ali1688_product_search_from_image": 2,
    "ali1688_product_request": 1,
    "ali1688_product_variations": 1,
}


def estimate_tool_credits(tool_name: str, arguments: dict | None = None) -> float | None:
    if tool_name == "sorftime_raw_call" and isinstance(arguments, dict):
        inner = str(arguments.get("tool_name") or "")
        return TOOL_CREDIT_ESTIMATES.get(inner)
    value = TOOL_CREDIT_ESTIMATES.get(tool_name)
    return None if value is None else float(value)


def request_fingerprint(tool_name: str, arguments: dict, domain: int = 1, channel: str = "mcp") -> str:
    material = _canonical({"tool": tool_name, "arguments": arguments, "domain": int(domain), "channel": channel})
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _normalize_payload(payload: Any) -> Any:
    if isinstance(payload, str):
        try:
            return json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValueError(f"result is not valid JSON: {exc}") from exc
    if not isinstance(payload, (dict, list)):
        raise ValueError("result must be a JSON object or array")
    return payload


def payload_is_success(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return True
    if payload.get("error") is True or str(payload.get("status", "")).lower() in {"server_error", "error", "failed"}:
        return False
    code = payload.get("Code", payload.get("code"))
    if code is not None:
        try:
            if int(code) != 0:
                return False
        except (TypeError, ValueError):
            return False
    return True


def _consumed_credits(payload: Any) -> float | None:
    if isinstance(payload, dict):
        for key in ("RequestConsumed", "request_consumed", "credits", "credit_cost"):
            value = _number(payload.get(key))
            if value is not None and value >= 0:
                return value
    return None


def _actual_credits(payload: Any, estimated: float) -> float:
    consumed = _consumed_credits(payload)
    return float(estimated) if consumed is None else consumed


class CallGovernor:
    def __init__(self, db_path: str | Path, *, max_credits: float | None = None,
                 max_concurrency: int = 4, wait_timeout: float = 2.0, default_ttl: int = 21600,
                 lease_seconds: float = 180.0, clock: Callable[[], float] | None = None):
        self.db_path = Path(db_path).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_credits = None if max_credits is None else max(0.0, float(max_credits))
        self.max_concurrency = max(1, int(max_concurrency))
        self.wait_timeout = max(0.0, float(wait_timeout))
        self.default_ttl = max(0, int(default_ttl))
        self.lease_seconds = max(1.0, float(lease_seconds))
        self.clock = clock or time.time
        self._local = threading.local()
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=30000")
        return conn

    def _init_db(self) -> None:
        conn = self._conn()
        for attempt in range(20):
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower() or attempt == 19:
                    conn.close()
                    raise
                time.sleep(0.05)
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cache (
              fingerprint TEXT PRIMARY KEY,
              result_json TEXT NOT NULL,
              created_at REAL NOT NULL,
              expires_at REAL NOT NULL,
              source_channel TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS requests (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              fingerprint TEXT NOT NULL,
              tool_name TEXT NOT NULL,
              arguments_json TEXT NOT NULL,
              domain INTEGER NOT NULL,
              channel TEXT NOT NULL,
              status TEXT NOT NULL,
              lease_until REAL NOT NULL,
              estimated_credits REAL NOT NULL,
              actual_credits REAL,
              cost_status TEXT,
              charged_credits REAL,
              created_at REAL NOT NULL,
              updated_at REAL NOT NULL,
              error TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_requests_fingerprint ON requests(fingerprint, status);
            CREATE INDEX IF NOT EXISTS idx_requests_created ON requests(created_at);
            """
        )
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(requests)").fetchall()}
        if "cost_status" not in columns:
            conn.execute("ALTER TABLE requests ADD COLUMN cost_status TEXT")
        if "charged_credits" not in columns:
            conn.execute("ALTER TABLE requests ADD COLUMN charged_credits REAL")
        # Conservative migration for old ledgers: failed attempts with unknown
        # cost retain the original estimate instead of becoming free calls.
        conn.execute("UPDATE requests SET cost_status='UNKNOWN',charged_credits=estimated_credits WHERE status IN ('FAILED','STALE') AND charged_credits IS NULL")
        conn.execute("UPDATE requests SET cost_status='KNOWN',charged_credits=COALESCE(actual_credits,estimated_credits) WHERE status='SUCCESS' AND charged_credits IS NULL")
        conn.execute("UPDATE requests SET cost_status='RESERVED',charged_credits=estimated_credits WHERE status='IN_FLIGHT' AND charged_credits IS NULL")
        conn.close()

    def _cache_get(self, fingerprint: str) -> tuple[Any, float] | None:
        now = self.clock()
        conn = self._conn()
        row = conn.execute(
            "SELECT result_json, expires_at FROM cache WHERE fingerprint=? AND expires_at>?",
            (fingerprint, now),
        ).fetchone()
        conn.close()
        if not row:
            return None
        try:
            return json.loads(row["result_json"]), row["expires_at"]
        except json.JSONDecodeError:
            return None

    def _cache_set(self, fingerprint: str, payload: Any, ttl: int, channel: str) -> None:
        now = self.clock()
        conn = self._conn()
        conn.execute(
            "INSERT OR REPLACE INTO cache(fingerprint,result_json,created_at,expires_at,source_channel) VALUES(?,?,?,?,?)",
            (fingerprint, json.dumps(payload, ensure_ascii=False, separators=(",", ":")), now, now + ttl, channel),
        )
        conn.close()

    def _today_start(self, now_timestamp: float | None = None) -> float:
        timestamp = self.clock() if now_timestamp is None else float(now_timestamp)
        current = datetime.fromtimestamp(timestamp, timezone.utc)
        return datetime(current.year, current.month, current.day, tzinfo=timezone.utc).timestamp()

    def _spend_conn(self, conn: sqlite3.Connection, now_timestamp: float | None = None) -> float:
        row = conn.execute(
            """
            SELECT COALESCE(SUM(
              CASE
                WHEN status IN ('IN_FLIGHT','STALE') THEN COALESCE(charged_credits,estimated_credits)
                WHEN cost_status='UNKNOWN' THEN COALESCE(charged_credits,estimated_credits)
                ELSE COALESCE(charged_credits,actual_credits,0)
              END
            ),0) AS spend FROM requests WHERE created_at>=?
            """,
            (self._today_start(now_timestamp),),
        ).fetchone()
        return float(row["spend"] or 0)

    def daily_spend(self) -> float:
        conn = self._conn()
        value = self._spend_conn(conn)
        conn.close()
        return round(value, 4)

    def ledger_summary(self, limit: int = 100) -> dict:
        conn = self._conn()
        spend = self._spend_conn(conn)
        by_status = {
            row["status"]: row["n"]
            for row in conn.execute(
                "SELECT status,COUNT(*) AS n FROM requests WHERE created_at>=? GROUP BY status ORDER BY status",
                (self._today_start(),),
            ).fetchall()
        }
        unknown = conn.execute(
            "SELECT COUNT(*) AS n FROM requests WHERE created_at>=? AND cost_status='UNKNOWN'",
            (self._today_start(),),
        ).fetchone()["n"]
        rows = conn.execute(
            """SELECT id,tool_name,domain,channel,status,cost_status,estimated_credits,
               actual_credits,charged_credits,created_at,updated_at,error
               FROM requests ORDER BY id DESC LIMIT ?""",
            (max(1, int(limit)),),
        ).fetchall()
        conn.close()
        return {
            "database": str(self.db_path),
            "daily_spend": round(spend, 4),
            "budget": self.max_credits,
            "by_status": by_status,
            "unknown_cost_rows": int(unknown or 0),
            "recent_requests": [dict(row) for row in rows],
        }

    def _claim(self, fingerprint: str, tool_name: str, arguments: dict, domain: int,
               channel: str, estimated: float) -> tuple[str, str | None, Any | None]:
        now = self.clock()
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE requests SET status='STALE',updated_at=? WHERE status='IN_FLIGHT' AND lease_until<?", (now, now))
            active = conn.execute(
                "SELECT COUNT(*) AS n FROM requests WHERE status='IN_FLIGHT' AND lease_until>=?", (now,)
            ).fetchone()["n"]
            pending = conn.execute(
                "SELECT id FROM requests WHERE fingerprint=? AND status='IN_FLIGHT' AND lease_until>=? ORDER BY id DESC LIMIT 1",
                (fingerprint, now),
            ).fetchone()
            if pending:
                conn.execute("COMMIT")
                return "DUPLICATE_WAIT", None, None
            if active >= self.max_concurrency:
                conn.execute("COMMIT")
                return "BLOCKED_CONCURRENCY", "并发上限已到达，未发起新调用", None
            spend = self._spend_conn(conn)
            if self.max_credits is not None and spend + estimated > self.max_credits:
                conn.execute("COMMIT")
                return "BLOCKED_BUDGET", f"估算预算 {estimated:g} 将超过上限 {self.max_credits:g}；当前已用/占用 {spend:g}", None
            cur = conn.execute(
                """INSERT INTO requests(fingerprint,tool_name,arguments_json,domain,channel,status,lease_until,
                   estimated_credits,actual_credits,cost_status,charged_credits,created_at,updated_at,error)
                   VALUES(?,?,?,?,?,'IN_FLIGHT',?,?,NULL,'RESERVED',?,?,?,NULL)""",
                (fingerprint, tool_name, _canonical(arguments), int(domain), channel, now + self.lease_seconds,
                 estimated, estimated, now, now),
            )
            request_id = int(cur.lastrowid)
            conn.execute("COMMIT")
            return "CLAIMED", None, request_id
        except Exception:
            try: conn.execute("ROLLBACK")
            except Exception: pass
            raise
        finally:
            conn.close()

    def _wait_for_cache(self, fingerprint: str, timeout: float) -> tuple[Any, float] | None:
        deadline = self.clock() + timeout
        while self.clock() <= deadline:
            cached = self._cache_get(fingerprint)
            if cached:
                return cached
            time.sleep(0.05)
        return None

    def _finish(self, request_id: int, status: str, actual: float | None, error: str | None,
                cost_status: str, charged_credits: float) -> None:
        conn = self._conn()
        conn.execute(
            "UPDATE requests SET status=?,actual_credits=?,cost_status=?,charged_credits=?,updated_at=?,error=? WHERE id=?",
            (status, actual, cost_status, charged_credits, self.clock(), error, request_id),
        )
        conn.close()

    def execute(self, tool_name: str, arguments: dict, domain: int, estimated_credits: float,
                ttl: int | None, call: Callable[[], Any], *, channel: str = "mcp") -> dict:
        fingerprint = request_fingerprint(tool_name, arguments, domain, channel)
        ttl = self.default_ttl if ttl is None else max(0, int(ttl))
        cached = self._cache_get(fingerprint)
        if cached:
            payload, expires_at = cached
            return {
                "status": "CACHED", "fingerprint": fingerprint, "channel": channel,
                "data": payload, "estimated_credits": 0.0, "actual_credits": 0.0,
                "source": "cache", "cache_expires_at": expires_at,
            }
        estimated = max(0.0, float(estimated_credits))
        claim, message, request_id = self._claim(fingerprint, tool_name, arguments, domain, channel, estimated)
        if claim == "DUPLICATE_WAIT":
            cached = self._wait_for_cache(fingerprint, self.wait_timeout)
            if cached:
                payload, expires_at = cached
                return {
                    "status": "CACHED", "fingerprint": fingerprint, "channel": channel,
                    "data": payload, "estimated_credits": 0.0, "actual_credits": 0.0,
                    "source": "deduplicated_inflight", "cache_expires_at": expires_at,
                }
            return {"status": "DUPLICATE_WAIT_TIMEOUT", "fingerprint": fingerprint, "channel": channel,
                    "data": None, "estimated_credits": 0.0, "actual_credits": 0.0,
                    "message": "相同请求仍在执行，等待超时；未重复发起调用"}
        if claim != "CLAIMED":
            return {"status": claim, "fingerprint": fingerprint, "channel": channel, "data": None,
                    "estimated_credits": estimated, "actual_credits": 0.0, "message": message}
        assert request_id is not None
        payload = None
        try:
            payload = _normalize_payload(call())
            if not payload_is_success(payload):
                raise RuntimeError(f"upstream error payload: {_canonical(payload)[:600]}")
            actual = _actual_credits(payload, estimated)
            self._finish(request_id, "SUCCESS", actual, None, "KNOWN", actual)
            self._cache_set(fingerprint, payload, ttl, channel)
            return {
                "status": "OK", "fingerprint": fingerprint, "channel": channel, "data": payload,
                "estimated_credits": estimated, "actual_credits": actual, "reserved_credits": 0.0,
                "cost_status": "KNOWN", "source": "live",
            }
        except Exception as exc:
            consumed = _consumed_credits(payload)
            message = f"{type(exc).__name__}: {exc}"[:1200]
            if consumed is not None:
                self._finish(request_id, "FAILED", consumed, message, "KNOWN", consumed)
                return {
                    "status": "FAILED", "fingerprint": fingerprint, "channel": channel, "data": None,
                    "estimated_credits": estimated, "actual_credits": consumed, "reserved_credits": 0.0,
                    "cost_status": "KNOWN", "message": message,
                }
            # Timeout / server_error / non-JSON may still have consumed credits
            # upstream. Keep the estimate charged until a cost report reconciles it.
            self._finish(request_id, "FAILED_COST_UNKNOWN", None, message, "UNKNOWN", estimated)
            return {
                "status": "FAILED_COST_UNKNOWN", "fingerprint": fingerprint, "channel": channel, "data": None,
                "estimated_credits": estimated, "actual_credits": None, "reserved_credits": estimated,
                "cost_status": "UNKNOWN", "message": message,
            }


def _leaf_differences(left: Any, right: Any, path: str = "$") -> list[dict]:
    if type(left) is not type(right):
        return [{"path": path, "left": left, "right": right, "reason": "type_mismatch"}]
    if isinstance(left, dict):
        out = []
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right:
                out.append({"path": f"{path}.{key}", "left": left.get(key), "right": right.get(key), "reason": "missing_key"})
            else:
                out.extend(_leaf_differences(left[key], right[key], f"{path}.{key}"))
        return out
    if isinstance(left, list):
        if len(left) != len(right):
            return [{"path": path, "left": len(left), "right": len(right), "reason": "length_mismatch"}]
        out = []
        for index, (a, b) in enumerate(zip(left, right)):
            out.extend(_leaf_differences(a, b, f"{path}[{index}]"))
        return out
    if left != right:
        return [{"path": path, "left": left, "right": right, "reason": "value_mismatch"}]
    return []


def compare_channel_payloads(mcp_payload: Any, cli_payload: Any) -> dict:
    if not payload_is_success(mcp_payload) or not payload_is_success(cli_payload):
        return {"status": "DATA_UNAVAILABLE", "differences": [], "note": "至少一个通道返回错误；不能判断一致性",
                "volatile_fields_ignored": []}
    ignored = {
        "RequestLeft", "RequestConsumed", "RequestCount",
        "request_left", "request_consumed", "request_count",
        "DataUpdatedAt", "data_updated_at", "UpdatedAt", "updated_at",
        "UpdateTime", "update_time", "CreatedAt", "created_at",
        "SourceShape", "source_shape", "Channel", "channel",
    }
    # URLs are transport artifacts (signed links/CDN hosts), not business facts.
    # Compare list length/presence instead of exact URLs.
    volatile_url_fields = {"Photos", "photos", "Images", "images", "Pdf", "PDF", "PdfUrl", "pdf_url", "Image", "image", "Thumbnail", "thumbnail"}
    volatile_seen: set[str] = set()

    def clean(value: Any) -> Any:
        if isinstance(value, dict):
            out = {}
            for key, item in value.items():
                if key in ignored:
                    volatile_seen.add(key)
                    continue
                if key in volatile_url_fields:
                    volatile_seen.add(key)
                    if isinstance(item, list):
                        out[key] = {"__array_count__": len(item)}
                    else:
                        out[key] = {"__present__": bool(item)}
                    continue
                out[key] = clean(item)
            return out
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value

    differences = _leaf_differences(clean(mcp_payload), clean(cli_payload))
    optional_url_fields = {"Pdf", "PDF", "PdfUrl", "pdf_url", "Image", "image", "Thumbnail", "thumbnail"}
    warnings = []
    core_differences = []
    for diff in differences:
        path = str(diff.get("path") or "")
        if diff.get("reason") == "missing_key" and any(f".{field}" in path for field in optional_url_fields):
            warnings.append(diff)
        else:
            core_differences.append(diff)
    status = "MATCH" if not core_differences and not warnings else ("MATCH_WITH_WARNINGS" if not core_differences else "MISMATCH")
    return {
        "status": status,
        "differences": core_differences[:200],
        "difference_count": len(core_differences),
        "warnings": warnings[:200],
        "warning_count": len(warnings),
        "ignored_operational_fields": sorted(ignored),
        "volatile_fields_ignored": sorted(volatile_seen),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sorftime call governor diagnostics")
    sub = parser.add_subparsers(dest="command", required=True)
    p_ledger = sub.add_parser("ledger")
    p_ledger.add_argument("--db", type=Path, required=True)
    p_compare = sub.add_parser("compare")
    p_compare.add_argument("--mcp", type=Path, required=True)
    p_compare.add_argument("--cli", type=Path, required=True)
    p_compare.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "ledger":
        g = CallGovernor(args.db)
        print(json.dumps(g.ledger_summary(), ensure_ascii=False, indent=2))
        return 0
    mcp = json.loads(args.mcp.read_text(encoding="utf-8"))
    cli = json.loads(args.cli.read_text(encoding="utf-8"))
    result = compare_channel_payloads(mcp, cli)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True); args.output.write_text(text, encoding="utf-8"); print(args.output)
    else:
        print(text)
    return 0 if result["status"] == "MATCH" else 2


if __name__ == "__main__":
    raise SystemExit(main())
