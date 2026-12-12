#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Batch 1688 quote and specification gate.

A low price is only comparable after the candidate passes the SKU spec gate.
The output preserves currency, MOQ and the exact questions that must be sent
back to the supplier before the price can enter a profit model.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SUPPLIER_MATCH_PATH = HERE / "supplier_match.py"
FIELD_LABELS = {
    "capacity_oz": "容量(oz)",
    "dimensions_cm": "尺寸(cm)",
    "pack_count": "包装数量",
    "lid_included": "是否含盖",
    "microwave_safe": "是否可微波",
    "freezer_safe": "是否可冷冻",
    "dishwasher_safe": "是否可洗碗机清洗",
    "food_contact_docs": "食品接触材料文件",
    "material": "材料",
    "age_range": "适用年龄",
    "small_parts_hazard": "小零件风险",
    "assembly_required": "是否需组装",
    "package_type": "包装形式",
    "container_color": "容器颜色",
    "lid_color": "盖子颜色",
}


def _load_supplier_match():
    spec = importlib.util.spec_from_file_location("quote_batch_supplier_match", SUPPLIER_MATCH_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(str(value).replace(",", "").replace("¥", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _positive_int(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None and number > 0 and number.is_integer() else None


def _quote(candidate: dict, spec_candidate: dict) -> dict:
    quote = candidate.get("quote") if isinstance(candidate.get("quote"), dict) else {}
    def pick(name: str):
        return quote.get(name, candidate.get(name, spec_candidate.get(name)))
    return {
        "price": _number(pick("price") if pick("price") is not None else pick("wholesale_price")),
        "currency": str(pick("currency") or "").strip().upper(),
        "moq": _positive_int(pick("moq") if pick("moq") is not None else pick("min_order_quantity")),
        "price_valid_until": str(pick("price_valid_until") or "").strip(),
        "tier": str(pick("tier") or "").strip(),
    }


def _questions(checks: list[dict]) -> list[str]:
    questions = []
    seen = set()
    for check in checks:
        field = check.get("field", "")
        status = check.get("status")
        if status == "PASS" or field in seen:
            continue
        label = FIELD_LABELS.get(field, field)
        if field == "dimensions_cm":
            q = "请确认尺寸：长×宽×高各是多少 cm？现报尺寸与目标不一致。"
        elif field in {"capacity_oz", "pack_count"}:
            q = f"请确认{label}，并提供可验证的规格图/包装图。"
        elif field in {"food_contact_docs", "microwave_safe", "freezer_safe", "dishwasher_safe", "lid_included"}:
            q = f"请确认{label}，提供检测文件或明确的结构/材质证明。"
        else:
            q = f"请确认{label}，当前报价信息为 {status}。"
        questions.append(q); seen.add(field)
    return questions


def compare_candidate(target: dict, candidate: dict, tolerance_cm: float, tolerance_oz: float, profile: str) -> dict:
    spec = candidate.get("spec") if isinstance(candidate.get("spec"), dict) else candidate
    sm = _load_supplier_match()
    spec_result = sm.compare(target, spec, tolerance_cm, tolerance_oz, profile)
    quote = _quote(candidate, spec)
    quote_complete = bool(quote["price"] is not None and quote["price"] > 0 and quote["currency"] and quote["moq"])
    if not quote_complete:
        quote_status = "QUOTE_INCOMPLETE"
    elif not spec_result.get("qualified_for_profit_calc"):
        quote_status = "SPEC_NOT_QUALIFIED"
    else:
        quote_status = "COMPLETE"
    questions = _questions(spec_result.get("checks") or [])
    if not quote["price"] or quote["price"] <= 0:
        questions.append("请提供含税单价、币种、MOQ 和报价有效期。")
    if not quote["currency"]:
        questions.append("请注明报价币种（CNY/USD）及是否含税。")
    if not quote["moq"]:
        questions.append("请确认 MOQ 和阶梯价。")
    return {
        "candidate_id": str(candidate.get("candidate_id") or candidate.get("product_id") or candidate.get("id") or ""),
        "spec_status": spec_result.get("conclusion"),
        "quote_status": quote_status,
        "price_comparable": bool(quote_complete and spec_result.get("qualified_for_profit_calc")),
        "qualified_for_profit_calc": bool(quote_complete and spec_result.get("qualified_for_profit_calc")),
        "quote": quote,
        "spec": spec_result,
        "supplier_questions": list(dict.fromkeys(questions)),
        "note": "报价低价不等于可进入利润模型；规格、报价、MOQ 和文件必须同时闭合。",
    }


def batch_compare(target: dict, candidates: list[dict], tolerance_cm: float = 0.5,
                  tolerance_oz: float = 0.1, profile: str = "general") -> dict:
    rows = [compare_candidate(target, c, tolerance_cm, tolerance_oz, profile) for c in candidates if isinstance(c, dict)]
    qualified = [x for x in rows if x["qualified_for_profit_calc"]]
    ranked = sorted(qualified, key=lambda x: (x["quote"]["price"], x["quote"]["moq"]))
    for index, row in enumerate(ranked, 1):
        row["price_rank"] = index
    return {
        "schema_version": "amz-supplier-quote-batch-v1",
        "profile": profile,
        "summary": {
            "candidates": len(rows),
            "qualified": len(qualified),
            "spec_not_qualified": sum(x["spec_status"] == "NOT_QUALIFIED" for x in rows),
            "quote_incomplete": sum(x["quote_status"] == "QUOTE_INCOMPLETE" for x in rows),
            "price_comparable": sum(x["price_comparable"] for x in rows),
        },
        "candidates": rows,
        "ranked_qualified": [x["candidate_id"] for x in ranked],
        "hard_gate": "只有 qualified_for_profit_calc=true 的候选才允许进入利润测算和 Go/No-Go 成本。",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Batch compare 1688 candidates with target SKU")
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tolerance-cm", type=float, default=0.5)
    parser.add_argument("--tolerance-oz", type=float, default=0.1)
    parser.add_argument("--profile", default="general")
    args = parser.parse_args(argv)
    target = json.loads(args.target.read_text(encoding="utf-8"))
    payload = json.loads(args.candidates.read_text(encoding="utf-8"))
    candidates = payload.get("candidates", payload) if isinstance(payload, dict) else payload
    result = batch_compare(target, candidates, args.tolerance_cm, args.tolerance_oz, args.profile)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
