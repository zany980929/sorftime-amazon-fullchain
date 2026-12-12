#!/usr/bin/env python3
"""Optional live MCP smoke test; safe to skip when no Key is configured."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live Sorftime tool smoke test")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--keyword", default="magnetic tiles")
    args = parser.parse_args(argv)
    from utils.schema_store import load_latest
    tools = load_latest()
    names = {t.get("name") for t in tools if isinstance(t, dict)}
    if not {"get_time", "product_search"} <= names:
        print("FAIL: server-derived schema missing get_time/product_search", file=sys.stderr)
        return 2
    print(f"schema_tools={len(tools)}")
    if args.offline:
        print("OFFLINE: schema contract passed")
        return 0
    from utils.mcp_client import call_tool_json
    time_result = call_tool_json("get_time", {})
    search_result = call_tool_json("product_search", {"amz_site": "US", "keyword": args.keyword})
    items = search_result.get("data", search_result) if isinstance(search_result, dict) else search_result
    print(json.dumps({"get_time": bool(time_result), "product_search_items": len(items) if isinstance(items, list) else 0}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
