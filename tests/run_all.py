#!/usr/bin/env python3
"""Run every offline test file and shipped sample contract in this package."""
from __future__ import annotations
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def main() -> int:
    test_files = sorted(ROOT.rglob('tests/test_*.py'))
    test_dirs = sorted({test.parent for test in test_files})
    failures = []
    for test_dir in test_dirs:
        proc = subprocess.run(
            [PY, '-m', 'unittest', 'discover', '-s', str(test_dir), '-p', 'test_*.py', '-v'],
            cwd=str(ROOT), capture_output=True, text=True, timeout=300,
        )
        status = 'PASS' if proc.returncode == 0 else 'FAIL'
        print(f'[{status}] {test_dir.relative_to(ROOT)}')
        if proc.returncode:
            failures.append(str(test_dir.relative_to(ROOT)))
            print((proc.stdout + '\n' + proc.stderr)[-1800:])
    samples = subprocess.run([PY, str(ROOT/'tests/run_samples.py')], cwd=str(ROOT), capture_output=True, text=True, timeout=240)
    print(f"[{'PASS' if samples.returncode == 0 else 'FAIL'}] tests/run_samples.py")
    if samples.returncode:
        failures.append('tests/run_samples.py')
        print((samples.stdout + '\n' + samples.stderr)[-1800:])
    print(f'\nTOTAL test files={len(test_files)} test_dirs={len(test_dirs)} sample_suite=1 failures={len(failures)}')
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
