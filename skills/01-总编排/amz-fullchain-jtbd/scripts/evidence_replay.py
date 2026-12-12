#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Replay real evidence through existing gates and emit one case verdict.

Replay is read-only. It never calls Sorftime or spends credits. Inputs are the
actual exported API/backend files; each file is hash-recorded so a report can be
audited later.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CATEGORY_DIRS = ("00-Sorftime数据层", "01-总编排", "02-市场分析", "03-选品", "04-供应链与利润", "05-关键词", "06-Listing", "07-图片与A+", "08-广告", "09-VOC与竞品", "10-专利风控")


def _module(skill_name: str, relative: str):
    """Find a sibling skill in source (category dirs) or installed flat layout."""
    for parent in HERE.parents:
        candidates = [parent / skill_name / relative]
        for category in CATEGORY_DIRS:
            candidates.append(parent / category / skill_name / relative)
        for candidate in candidates:
            if candidate.exists():
                spec = importlib.util.spec_from_file_location(f"replay_{skill_name}_{candidate.stem}", candidate)
                module = importlib.util.module_from_spec(spec)
                assert spec.loader is not None
                spec.loader.exec_module(module)
                return module
    raise RuntimeError(f"cannot locate {skill_name}/{relative}")


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _maybe_json(text: Any) -> Any:
    if not isinstance(text, str):
        return text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        for match in re.finditer(r"[\[{]", text):
            try:
                return json.loads(text[match.start():])
            except json.JSONDecodeError:
                continue
    raise ValueError("stdout/wrapper does not contain valid JSON")


def _unwrap_data(payload: Any) -> Any:
    if isinstance(payload, dict) and "stdout" in payload:
        payload = _maybe_json(payload.get("stdout"))
    if isinstance(payload, dict):
        if payload.get("Code") not in (None, 0, "0"):
            raise ValueError(f"upstream Code={payload.get('Code')} Message={payload.get('Message')}")
        return payload.get("Data", payload.get("data", payload))
    return payload


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve(base: Path, value: str | None) -> Path | None:
    if not value:
        return None
    path = Path(value)
    return path if path.is_absolute() else base / path


def _replay_ad(section: dict, base: Path) -> dict:
    ad_cal = _module("amz-ad-planning", "scripts/ad_calibration.py")
    input_path = _resolve(base, section.get("input"))
    str_path = _resolve(base, section.get("str"))
    if not input_path or not input_path.exists():
        return {"status":"BLOCKED","data_status":"DATA_UNAVAILABLE","message":"缺少广告输入文件"}
    payload = _read(input_path)
    if str_path:
        report = ad_cal.parse_report(str_path)
        rows = report["rows"]
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = payload.get("search_term_rows") or []
    context = payload if isinstance(payload, dict) else {}
    result = ad_cal.calibrate(rows, {}, context.get("target_acos", 0.25), context.get("baseline_cvr", 0.05), context=context)
    status = result.get("status")
    mapped = "BLOCKED" if status == "BLOCKED" else ("DEGRADED" if status == "DEGRADED" else ("CAUTION" if status == "UNLABELED" else "PASS"))
    return {"status":mapped,"calibration_status":status,"data_status":result.get("data_status"),"rows":result.get("summary",{}).get("rows",len(rows)),"can_generate_bid_actions":result.get("can_generate_bid_actions"),"claim_boundary":result.get("claim_boundary")}


def _replay_supply(section: dict, base: Path) -> dict:
    quote_batch = _module("amz-supply-chain", "scripts/quote_batch.py")
    target_path = _resolve(base, section.get("target"))
    if not target_path or not target_path.exists():
        return {"status":"BLOCKED","message":"缺少目标 SKU 规格文件"}
    target = _read(target_path)
    candidates = []
    candidates_path = _resolve(base, section.get("candidates"))
    if candidates_path and candidates_path.exists():
        payload = _read(candidates_path)
        candidates = payload.get("candidates", payload) if isinstance(payload, dict) else payload
    elif section.get("detail_raw") and section.get("variations_raw"):
        detail_path = _resolve(base, section.get("detail_raw")); variations_path = _resolve(base, section.get("variations_raw"))
        if not detail_path or not variations_path or not detail_path.exists() or not variations_path.exists():
            return {"status":"BLOCKED","message":"1688 detail/variations 原始响应缺失"}
        detail = _unwrap_data(_read(detail_path))
        variations = _unwrap_data(_read(variations_path))
        first = variations[0] if isinstance(variations, list) and variations else {}
        dims = [first.get("width"), first.get("height"), first.get("length")]
        candidates = [{
            "candidate_id": str(detail.get("product_id") or ""),
            "price": first.get("offer_price", first.get("price", detail.get("price"))),
            "currency": "CNY",
            "moq": detail.get("min_order_quantity"),
            "spec": {
                "dimensions_cm": dims,
                "pack_count": section.get("pack_count"),
                "material": section.get("material"),
                "package_type": section.get("package_type"),
            },
        }]
    else:
        return {"status":"BLOCKED","message":"缺少 1688 候选或原始 detail/variations 响应"}
    result = quote_batch.batch_compare(target, candidates, profile=section.get("profile", "general"))
    summary = result.get("summary", {})
    if summary.get("qualified", 0) > 0:
        status = "QUALIFIED"
    else:
        status = "NOT_QUALIFIED"
    first = result.get("candidates", [{}])[0] if result.get("candidates") else {}
    return {
        "status":status,
        "summary":summary,
        "ranked_qualified":result.get("ranked_qualified",[]),
        "supplier_questions":first.get("supplier_questions",[]),
        "candidate":first.get("candidate_id"),
        "quote_status":first.get("quote_status"),
        "spec_status":first.get("spec_status"),
    }


def _replay_patent(section: dict, base: Path) -> dict:
    paths = [_resolve(base, x) for x in section.get("responses") or []]
    if not paths:
        return {"status":"BLOCKED","message":"缺少专利响应文件"}
    details = []
    successes = 0
    for path in paths:
        if not path or not path.exists():
            details.append({"file":str(path),"status":"MISSING"})
            continue
        payload = _read(path)
        try:
            if isinstance(payload, dict) and (payload.get("error") is True or str(payload.get("status") or "").lower() in {"server_error", "error", "failed"}):
                raise ValueError(payload.get("message") or payload.get("status") or "patent response error")
            data = _unwrap_data(payload)
        except Exception as exc:
            details.append({"file":path.name,"status":"DEGRADED","error":str(exc)})
            continue
        if data in (None, "", [], {}):
            details.append({"file":path.name,"status":"DEGRADED","error":"empty patent detail"})
        else:
            successes += 1
            details.append({"file":path.name,"status":"PASS","publication_no":data.get("PublicationNo") if isinstance(data,dict) else None})
    if successes == len(paths):
        status = "PASS"
    elif successes:
        status = "DEGRADED"
    else:
        status = "DEGRADED"
    return {"status":status,"success_count":successes,"total":len(paths),"details":details,"message":"接口失败或详情为空时不得解释为无风险" if status != "PASS" else "专利详情响应可进入人工风险复核"}


def _replay_profit(section: dict, base: Path) -> dict:
    path = _resolve(base, section.get("input"))
    if not path or not path.exists():
        return {"status":"BLOCKED","message":"缺少利润结果文件"}
    payload = _read(path)
    decision = str(payload.get("decision_status") or "").upper()
    quality = payload.get("data_quality") or {}
    estimated = sorted(k for k, v in quality.items() if str(v).upper() in {"ESTIMATED", "ASSUMED", "NOT_USED", "UNKNOWN"})
    if decision.startswith("BLOCKED"):
        return {"status":"BLOCKED","message":"利润结果被阻断","estimated_fields":estimated}
    if decision.startswith("PROVISIONAL") or estimated:
        return {"status":"PROVISIONAL","message":"利润结果含估算字段，只能用于情景测算","estimated_fields":estimated}
    if not decision and not quality:
        return {"status":"BLOCKED","message":"利润结果缺少 decision_status 与 data_quality"}
    return {"status":"PASS","message":"利润输入已验证","estimated_fields":estimated}


def replay_manifest(manifest: dict, base_dir: Path | str) -> dict:
    base = Path(base_dir).expanduser().resolve()
    sections_out = {}
    hashes = {}
    for name, section in (manifest.get("sections") or {}).items():
        if not isinstance(section, dict):
            sections_out[name] = {"status":"BLOCKED","message":"section must be an object"}
            continue
        for key in ("input", "str", "target", "candidates", "detail_raw", "variations_raw"):
            path = _resolve(base, section.get(key))
            if path and path.exists() and path.is_file():
                hashes[str(path.relative_to(base))] = _hash_file(path)
        for value in section.get("responses") or []:
            path = _resolve(base, value)
            if path and path.exists() and path.is_file():
                hashes[str(path.relative_to(base))] = _hash_file(path)
        try:
            if name == "ad":
                result = _replay_ad(section, base)
            elif name == "supply":
                result = _replay_supply(section, base)
            elif name == "patent":
                result = _replay_patent(section, base)
            elif name == "profit":
                result = _replay_profit(section, base)
            else:
                result = {"status":"BLOCKED","message":f"unsupported replay section: {name}"}
        except Exception as exc:
            result = {"status":"BLOCKED","message":f"{type(exc).__name__}: {exc}"}
        sections_out[name] = result
    required = [str(x) for x in manifest.get("required_sections") or []]
    required_statuses = {name: (sections_out.get(name) or {}).get("status", "BLOCKED") for name in required}
    if any(status == "BLOCKED" for status in required_statuses.values()) or any(name not in sections_out for name in required):
        overall = "BLOCKED"
    else:
        caution_statuses = {"CAUTION", "DEGRADED", "PROVISIONAL", "NOT_QUALIFIED", "BLOCKED"}
        if any((section.get("status") in caution_statuses) for section in sections_out.values()):
            overall = "CAUTION"
        elif any((section.get("status") == "UNLABELED") for section in sections_out.values()):
            overall = "CAUTION"
        else:
            overall = "READY"
    can_claim_go = bool(overall == "READY" and required and all(v in {"PASS", "QUALIFIED", "CALIBRATED"} for v in required_statuses.values()))
    return {
        "schema_version": "amz-evidence-replay-v1",
        "case_id": manifest.get("case_id"),
        "status": overall,
        "can_claim_go": can_claim_go,
        "required_sections": required,
        "required_statuses": required_statuses,
        "sections": sections_out,
        "source_hashes": dict(sorted(hashes.items())),
        "claim_boundary": "回放只验证已有证据能否支撑当前结论；不代表已发起新的真实 API 调用，也不把 OFFLINE PASS 当成商业 GO。",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay real Amazon evidence through gates")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--base-dir", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    manifest = _read(args.manifest)
    result = replay_manifest(manifest, args.base_dir or args.manifest.parent)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)
    return 0 if result["status"] in {"READY", "CAUTION"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
