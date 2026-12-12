#!/usr/bin/env python3
"""Compare the packaged server snapshot with the current local schema-store."""
from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from utils.schema_store import load_latest, packaged_snapshot_path


def names(tools):
    return {t.get("name") for t in tools if isinstance(t, dict)}


def main() -> int:
    current = load_latest()
    packaged_path = packaged_snapshot_path()
    if not current:
        print(f"ERROR: no local schema; run {ROOT/'scripts/schema_sync.py'} sync", file=sys.stderr)
        return 2
    packaged = json.loads(packaged_path.read_text(encoding="utf-8")).get("tools", [])
    added, removed = sorted(names(current) - names(packaged)), sorted(names(packaged) - names(current))
    print(json.dumps({"current": len(current), "packaged": len(packaged), "added": added, "removed": removed}, ensure_ascii=False, indent=2))
    return 0 if not added and not removed else 1


if __name__ == "__main__":
    raise SystemExit(main())
