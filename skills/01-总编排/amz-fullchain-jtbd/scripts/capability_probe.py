#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Probe runtime capabilities and emit a machine-readable capability status.

The probe never treats a missing optional capability as success.  It maps each
capability to the degradation mode declared in ``capability-matrix.json`` so a
seller report can say exactly what was skipped or substituted.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "references" / "capability-matrix.json"


def _matrix() -> dict:
    return json.loads(MATRIX.read_text(encoding="utf-8"))


def _has_key() -> bool:
    if os.environ.get("SORFTIME_MCP_KEY", "").strip():
        return True
    env = Path.home() / ".sorftime" / "env"
    try:
        return bool(env.exists() and env.read_text(encoding="utf-8", errors="ignore").strip())
    except OSError:
        return False


def _has_image_key() -> bool:
    names = ("OMNIMAAS_API_KEY", "PRODUCT_SHOTS_IMAGEN_API_KEY", "PRODUCT_SHOTS_IMAGEGEN_API_KEY",
             "RENDER_API_KEY", "CANVASFLOW_IMAGEN_API_KEY", "CANVASFLOW_IMAGEGEN_API_KEY")
    return any(os.environ.get(name, "").strip() for name in names)


def _has_pdf_parser() -> bool:
    return importlib.util.find_spec("pypdf") is not None or importlib.util.find_spec("PyPDF2") is not None


def _probe(key: str, run_dir: Path) -> bool:
    if key == "sorftime_mcp":
        return _has_key()
    if key == "sorftime_cli":
        return shutil.which("sorftime") is not None
    if key == "patent_api":
        return _has_key() or shutil.which("sorftime") is not None
    if key == "browser":
        return any(shutil.which(x) for x in ("google-chrome", "chromium", "playwright"))
    if key == "image_gen":
        return _has_image_key() or (Path.home() / ".codex" / "scripts" / "gen-image.sh").exists()
    if key == "pdf_parser":
        return _has_pdf_parser()
    if key == "run_dir_write":
        try:
            run_dir.mkdir(parents=True, exist_ok=True)
            probe = run_dir / ".capability-write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return True
        except OSError:
            return False
    return False


def probe_capabilities(run_dir: Path) -> dict[str, Any]:
    matrix = _matrix()
    capabilities: dict[str, Any] = {}
    for key, spec in matrix.get("capabilities", {}).items():
        available = _probe(key, run_dir)
        capabilities[key] = {
            "label": spec.get("label", key),
            "required": bool(spec.get("required", False)),
            "available": available,
            "state": "READY" if available else ("BLOCKED" if spec.get("required") else spec.get("missing_state", "DEGRADED")),
            "degrade_mode": spec.get("degrade_mode"),
            "affects_stages": spec.get("affects_stages", []),
            "note": spec.get("note", ""),
        }
    modes = sorted({v["degrade_mode"] for v in capabilities.values() if v["degrade_mode"] and not v["available"]})
    return {
        "schema_version": "amz-capability-status-v1",
        "run_dir": str(run_dir),
        "capabilities": capabilities,
        "degrade_modes": modes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Probe Amazon full-chain capabilities")
    parser.add_argument("--run-dir", type=Path, default=Path("./amz-run"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = probe_capabilities(args.run_dir)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    if args.json or not args.output:
        print(text)
    else:
        print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
