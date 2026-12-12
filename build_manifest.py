#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild manifest.json and CHECKSUMS.sha256 for the Amazon seller package."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXCLUDE_PARTS = {"__pycache__", ".git", ".venv", ".pytest_cache"}
EXCLUDE_NAMES = {".DS_Store", "CHECKSUMS.sha256"}
EXCLUDE_SUFFIXES = {".pyc", ".log"}
EXCLUDE_MARKERS = (".bak", " 2")


def included(path: Path) -> bool:
    if any(part in EXCLUDE_PARTS for part in path.parts):
        return False
    if path.name in EXCLUDE_NAMES or path.suffix in EXCLUDE_SUFFIXES:
        return False
    return not any(marker in path.name for marker in EXCLUDE_MARKERS)


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tree_digest(skill_dir: Path):
    files = []
    for path in sorted((p for p in skill_dir.rglob("*") if p.is_file() and included(p)), key=lambda p: p.relative_to(skill_dir).as_posix()):
        rel = path.relative_to(skill_dir).as_posix()
        files.append({"path": rel, "sha256": digest_bytes(path.read_bytes())})
    material = "\n".join(f"{x['path']}\0{x['sha256']}" for x in files).encode()
    return digest_bytes(material), files


def main() -> int:
    skills = {}
    for skill_md in sorted((ROOT / "skills").rglob("SKILL.md"), key=lambda p: p.as_posix()):
        skill_dir = skill_md.parent
        digest, files = tree_digest(skill_dir)
        skills[skill_dir.name] = {
            "path": skill_dir.relative_to(ROOT).as_posix(),
            "tree_sha256": digest,
            "file_count": len(files),
            "files": files,
        }
    artifacts = {}
    for path in sorted((p for p in ROOT.rglob("*") if p.is_file() and included(p)), key=lambda p: p.relative_to(ROOT).as_posix()):
        if path in {ROOT / "manifest.json", ROOT / "CHECKSUMS.sha256"}:
            continue
        artifacts[path.relative_to(ROOT).as_posix()] = digest_bytes(path.read_bytes())
    manifest = {
        "manifest_version": 3,
        "package_version": "2026-12-05-R6.5.3",
        "skills": skills,
        "artifacts": artifacts,
    }
    (ROOT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# Sorftime zany · Amazon 卖家全链路 Skill R6.5.3", "# Verify: python3 verify_package.py"]
    for path in sorted((p for p in ROOT.rglob("*") if p.is_file() and included(p)), key=lambda p: p.relative_to(ROOT).as_posix()):
        if path == ROOT / "CHECKSUMS.sha256":
            continue
        lines.append(f"{digest_bytes(path.read_bytes())}\t{path.relative_to(ROOT).as_posix()}")
    (ROOT / "CHECKSUMS.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"skills": len(skills), "artifacts": len(artifacts), "checksum_lines": len(lines) - 2}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
