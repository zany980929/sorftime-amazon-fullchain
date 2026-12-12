#!/usr/bin/env python3
"""Run the seller-agent offline gate: compile, schema contract and unit tests."""
from __future__ import annotations
import compileall
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ok = compileall.compile_dir(str(ROOT / "scripts"), quiet=1)
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "tests"), "-p", "test_*.py", "-v"],
        cwd=str(ROOT), capture_output=True, text=True,
    )
    print(f"[{'PASS' if proc.returncode == 0 else 'FAIL'}] tests")
    if proc.returncode:
        print((proc.stdout + "\n" + proc.stderr)[-1600:])
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
