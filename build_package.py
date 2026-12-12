#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the UTF-8 R6.5.3 seller ZIP without caches or nested archives."""
from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXCLUDE_PARTS = {"__pycache__", ".git", ".venv", ".pytest_cache"}
EXCLUDE_NAMES = {".DS_Store"}
EXCLUDE_SUFFIXES = {".pyc", ".log"}
EXCLUDE_MARKERS = (".bak", " 2")


def included(path: Path) -> bool:
    if any(part in EXCLUDE_PARTS for part in path.parts):
        return False
    if path.name in EXCLUDE_NAMES or path.suffix in EXCLUDE_SUFFIXES:
        return False
    return not any(marker in path.name for marker in EXCLUDE_MARKERS)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    files = [p for p in ROOT.rglob("*") if p.is_file() and included(p)]
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(files):
            z.write(path, path.relative_to(ROOT).as_posix())
    print(f"output={output} files={len(files)} bytes={output.stat().st_size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
