#!/usr/bin/env python3
"""Compatibility entry point for server-schema sync.

Canonical implementation lives in ``schema_sync.py``. This file keeps older
documentation and automation commands working without a second schema source.
"""
from __future__ import annotations
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from schema_sync import sync  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync the live Sorftime tools/list schema")
    parser.add_argument("--force", action="store_true", help="accepted for backward compatibility")
    args = parser.parse_args(argv)
    path = sync()
    print(f"schema_saved={path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
