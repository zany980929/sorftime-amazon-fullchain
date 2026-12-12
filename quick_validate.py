#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dependency-free frontmatter validator for every bundled SKILL.md."""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def validate_skill(skill_dir: Path) -> list[str]:
    path = skill_dir / "SKILL.md"
    if not path.exists():
        return ["missing SKILL.md"]
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---\n"):
        return ["missing opening frontmatter"]
    end = text.find("\n---", 4)
    if end < 0:
        return ["missing closing frontmatter"]
    block = text[4:end]
    errors = []
    name_match = re.search(r"(?m)^name:\s*(.+?)\s*$", block)
    desc_match = re.search(r"(?m)^description:\s*(.+?)\s*$", block)
    if not name_match or not name_match.group(1).strip():
        errors.append("missing name")
    elif not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name_match.group(1).strip()):
        errors.append("invalid name")
    if not desc_match or len(desc_match.group(1).strip()) < 20:
        errors.append("missing or too-short description")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate bundled SKILL.md frontmatter")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.expanduser().resolve()
    skills = sorted({p.parent for p in (root / "skills").rglob("SKILL.md")}, key=lambda p: p.as_posix())
    results = []
    for skill in skills:
        errors = validate_skill(skill)
        results.append({"skill": skill.name, "path": skill.relative_to(root).as_posix(), "status": "PASS" if not errors else "FAIL", "errors": errors})
    passed = sum(x["status"] == "PASS" for x in results)
    payload = {"schema_version": "quick-validate-v1", "skills": results, "passed": passed, "failed": len(results) - passed, "total": len(results)}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for row in results:
            print(f"[{row['status']}] {row['skill']}" + (f" — {row['errors']}" if row["errors"] else ""))
        print(f"VALIDATION: {passed}/{len(results)} passed")
    return 0 if passed == len(results) and results else 1


if __name__ == "__main__":
    raise SystemExit(main())
