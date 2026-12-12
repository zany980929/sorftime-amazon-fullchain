#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unified Sorftime patent caller: MCP / HTTP API / CLI.

MCP uses snake_case tool names and lowercase params.
HTTP API and sorftime-cli use PascalCase endpoints and PascalCase params.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

TOOL_ENDPOINT = {
    "patent_search_from_keyword": "PatentSearchFromKeyword",
    "patent_search_from_image": "PatentSearchFromImage",
    "patent_request": "PatentRequest",
}
PARAM_MAP = {
    "keyword": "Keyword",
    "image": "Image",
    "query_mode": "QueryMode",
    "country": "Country",
    "legal_status": "LegalStatus",
    "patent_type": "PatentType",
    "product_keyword": "ProductKeyword",
    "applicant": "Applicant",
    "publication_no": "PublicationNo",
    "application_no": "ApplicationNo",
    "class_type": "ClassType",
    "class_no": "ClassNo",
    "loc_class_no": "LocClassNo",
    "page_index": "PageIndex",
}


def to_pascal_params(params: Dict[str, Any]) -> Dict[str, Any]:
    return {PARAM_MAP.get(key, key[:1].upper() + key[1:] if key else key): value for key, value in params.items()}


def extract_json(text: str) -> Any:
    clean = re.sub(r"\x1b\[[0-9;]*[mK]", "", text).replace("\r", "")
    decoder = json.JSONDecoder()
    for match in re.finditer(r"[\[{]", clean):
        try:
            value, _ = decoder.raw_decode(clean[match.start():])
            return value
        except json.JSONDecodeError:
            continue
    raise ValueError("响应中没有合法 JSON")


def seller_agent_scripts() -> Path:
    script = Path(__file__).resolve()
    # Source layout has a category directory; installed layout is flattened.
    for parent in script.parents:
        for candidate in (
            parent / "sorftime-seller-agent" / "scripts",
            parent / "00-Sorftime数据层" / "sorftime-seller-agent" / "scripts",
        ):
            if (candidate / "utils" / "mcp_client.py").exists():
                return candidate
    raise RuntimeError("MCP 通道不可用：未找到 sorftime-seller-agent/scripts/utils/mcp_client.py")


def call_mcp(tool: str, params: Dict[str, Any]) -> Any:
    scripts = seller_agent_scripts()
    if not (scripts / "utils" / "mcp_client.py").exists():
        raise RuntimeError(f"MCP 通道不可用：未找到 {scripts / 'utils' / 'mcp_client.py'}")
    sys.path.insert(0, str(scripts))
    from utils.mcp_client import call_tool_json
    return call_tool_json("sorftime_raw_call", {"tool_name": tool, "arguments": params})


def _resolve_sorftime_cli() -> str | None:
    found = shutil.which("sorftime")
    if found:
        return found
    candidates = [Path("/usr/local/bin/sorftime"), Path("/opt/homebrew/bin/sorftime")]
    nvm = Path.home() / ".nvm" / "versions" / "node"
    if nvm.exists():
        candidates.extend(sorted(nvm.glob("*/bin/sorftime"), reverse=True))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def call_cli(tool: str, params: Dict[str, Any], domain: int, timeout: int) -> Any:
    endpoint = TOOL_ENDPOINT[tool]
    executable = _resolve_sorftime_cli()
    if not executable:
        raise RuntimeError("[LOCAL_CLI_UNAVAILABLE] sorftime CLI executable not found before upstream call")
    cmd = [
        executable, "api", endpoint,
        json.dumps(to_pascal_params(params), ensure_ascii=False, separators=(",", ":")),
        "--domain", str(domain),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[-1600:])
    return extract_json(proc.stdout)


def _account_sk() -> str:
    env_key = os.getenv("SORFTIME_ACCOUNT_SK", "").strip()
    if env_key:
        return env_key
    config = Path.home() / ".sorftime" / "config.json"
    data = json.loads(config.read_text(encoding="utf-8"))
    current = data.get("currentProfile")
    profiles = {item.get("name"): item for item in data.get("profiles", [])}
    profile = profiles.get(current) or (data.get("profiles") or [None])[0]
    if not profile or not profile.get("accountSK"):
        raise RuntimeError("未找到 Sorftime Account-SK，请先运行 sorftime add/use")
    return str(profile["accountSK"])


def call_api(tool: str, params: Dict[str, Any], domain: int, timeout: int) -> Any:
    endpoint = TOOL_ENDPOINT[tool]
    url = f"https://cli.sorftime.com/api/{endpoint}?domain={domain}"
    body = json.dumps(to_pascal_params(params), ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"BasicAuth {_account_sk()}",
            "Browser": "Cli",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _response_code(payload: Any) -> int | None:
    if not isinstance(payload, dict):
        return None
    for key in ("Code", "code", "status_code", "status"):
        value = payload.get(key)
        if isinstance(value, bool):
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def _response_text(payload: Any) -> str:
    if isinstance(payload, dict):
        return " ".join(str(payload.get(key) or "") for key in ("Message", "message", "error", "Error", "detail", "Detail")).strip()
    return str(payload or "")


def is_retryable_response(payload: Any) -> bool:
    """Only transient server/rate conditions may trigger a channel fallback."""
    code = _response_code(payload)
    text = _response_text(payload).lower()
    if code in {408, 429} or (code is not None and 500 <= code <= 599):
        return True
    return any(token in text for token in ("server_error", "timeout", "timed out", "temporarily unavailable", "bad gateway", "service unavailable", "gateway timeout"))


def is_fatal_error_text(payload: Any) -> bool:
    code = _response_code(payload)
    text = _response_text(payload).lower()
    if code in {401, 402, 403}:
        return True
    return any(token in text for token in ("unauthorized", "forbidden", "invalid account", "insufficient request", "quota", "额度不足", "认证失败", "无权限", "governor_blocked_budget", "governor_blocked_concurrency", "governor_duplicate_wait_timeout", "local_cli_unavailable"))


def _result_is_success(payload: Any, tool: str = "") -> bool:
    if payload is None:
        return False
    if isinstance(payload, dict):
        code = _response_code(payload)
        if code is not None and code != 0:
            return False
        if _response_text(payload).strip() and is_retryable_response(payload):
            return False
        if tool == "patent_request":
            detail = payload.get("Data", payload.get("data"))
            if detail in (None, "", [], {}):
                return False
    return True


PATENT_REQUEST_FIELD_MAP = {
    "title": "Title", "publication_no": "PublicationNo", "patent_type": "PatentType",
    "country": "Country", "inventor": "Inventor", "applicant": "Applicant",
    "loc_class_no": "LocClassNo", "ipc_class_no": "IpcClassNo",
    "cpc_class_no": "CpcClassNo", "gbc_class_no": "GbcClassNo",
    "legal_status": "LegalStatus", "application_date": "ApplicationDate",
    "publication_date": "PublicationDate", "estimated_expiry_date": "EstimatedExpiryDate",
    "photos": "Photos", "pdf_url": "PdfUrl", "data_updated_at": "DataUpdatedAt",
}


def canonicalize_patent_response(tool: str, payload: Any) -> Any:
    """Normalize MCP snake_case detail to the API/CLI PascalCase Data shape."""
    if tool != "patent_request" or not isinstance(payload, dict):
        return payload
    if payload.get("error") is True or _response_code(payload) not in (None, 0):
        return payload
    source_shape = None
    data = None
    if isinstance(payload.get("Data"), dict):
        data = dict(payload["Data"]); source_shape = "api_pascal"
    elif isinstance(payload.get("data"), dict):
        data = dict(payload["data"]); source_shape = "mcp_snake"
    if data is None:
        return payload
    normalized = {}
    for key, value in data.items():
        normalized[PATENT_REQUEST_FIELD_MAP.get(key, key)] = value
    return {
        "RequestLeft": payload.get("RequestLeft"),
        "RequestConsumed": payload.get("RequestConsumed"),
        "Code": 0,
        "Message": payload.get("Message") or "Success",
        "Data": normalized,
        "SourceShape": source_shape,
    }


def _governor_module():
    scripts = seller_agent_scripts()
    path = scripts / "utils" / "call_governor.py"
    if not path.exists():
        raise RuntimeError(f"专利调用治理不可用：未找到 {path}")
    spec = importlib.util.spec_from_file_location("patent_call_governor", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def build_runtime_governor():
    module = _governor_module()
    def env_number(name: str, default=None):
        raw = os.getenv(name, "").strip()
        if not raw:
            return default
        try:
            return float(raw)
        except ValueError as exc:
            raise RuntimeError(f"{name} must be numeric, got {raw!r}") from exc
    budget = env_number("SORFTIME_DAILY_CREDIT_BUDGET", env_number("SORFTIME_CREDIT_BUDGET", None))
    max_concurrency = int(env_number("SORFTIME_MAX_CONCURRENCY", 1) or 1)
    wait_timeout = float(env_number("SORFTIME_GOVERNOR_WAIT_SECONDS", 2) or 2)
    default_db = Path.home() / ".sorftime-cache" / "patent_governor.db"
    db_path = Path(os.getenv("SORFTIME_PATENT_GOVERNOR_DB", str(default_db)))
    return module.CallGovernor(db_path, max_credits=budget, max_concurrency=max_concurrency, wait_timeout=wait_timeout)


def make_governed_callers(governor, callers: Optional[Dict[str, Any]] = None, default_domain: int = 1) -> Dict[str, Any]:
    """Wrap all patent channels with the same credit/cache/concurrency ledger."""
    base = callers or {"mcp": call_mcp, "api": call_api, "cli": call_cli}
    module = _governor_module()
    wrapped: Dict[str, Any] = {}

    def execute(channel: str, caller, tool: str, params: Dict[str, Any], domain: int, timeout: int):
        if channel == "cli" and _resolve_sorftime_cli() is None:
            raise RuntimeError("[LOCAL_CLI_UNAVAILABLE] sorftime CLI executable not found before upstream call")
        estimated = module.estimate_tool_credits(tool, params)
        if estimated is None:
            raise RuntimeError("[GOVERNOR_COST_UNKNOWN] patent tool cost estimate unavailable")
        if channel == "mcp":
            call = lambda: caller(tool, params)
        else:
            call = lambda: caller(tool, params, domain, timeout)
        result = governor.execute(tool, params, domain, estimated, 0, call, channel=channel)
        if result.get("status") not in {"OK", "CACHED"}:
            raise RuntimeError(f"[GOVERNOR_{result.get('status')}] {result.get('message') or result.get('status')}")
        return result.get("data")

    if "mcp" in base:
        wrapped["mcp"] = lambda tool, params: execute("mcp", base["mcp"], tool, params, default_domain, 0)
    if "api" in base:
        wrapped["api"] = lambda tool, params, domain, timeout: execute("api", base["api"], tool, params, domain, timeout)
    if "cli" in base:
        wrapped["cli"] = lambda tool, params, domain, timeout: execute("cli", base["cli"], tool, params, domain, timeout)
    return wrapped


def call_with_fallback(tool: str, params: Dict[str, Any], domain: int, timeout: int,
                       channels: list[str], retries: int = 0, callers: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Try channels in order. Transient failures degrade; auth/quota failures stop.

    The returned audit is deliberately explicit. A total failure is DEGRADED /
    DATA_UNAVAILABLE, never “no patent risk”.
    """
    callers = callers or {"mcp": call_mcp, "api": call_api, "cli": call_cli}
    attempts: list[dict] = []
    seen: set[str] = set()
    for channel in channels:
        if channel in seen or channel not in callers:
            continue
        seen.add(channel)
        for attempt_no in range(max(0, int(retries)) + 1):
            started = time.time()
            try:
                caller = callers[channel]
                if channel == "mcp":
                    payload = caller(tool, params)
                else:
                    payload = caller(tool, params, domain, timeout)
                elapsed = round((time.time() - started) * 1000, 1)
                if _result_is_success(payload, tool):
                    attempts.append({"channel": channel, "attempt": attempt_no + 1, "status": "SUCCESS", "elapsed_ms": elapsed, "error": None})
                    return {"status": "OK", "data_status": "OBSERVED_API_RESPONSE", "channel_used": channel, "data": payload, "attempts": attempts}
                error_text = _response_text(payload) or (f"empty response for {tool}" if tool == "patent_request" else f"response Code={_response_code(payload)}")
                fatal = is_fatal_error_text(payload)
                retryable = is_retryable_response(payload)
                attempts.append({"channel": channel, "attempt": attempt_no + 1, "status": "FATAL_ERROR" if fatal else ("RETRYABLE_ERROR" if retryable else "ERROR"), "elapsed_ms": elapsed, "error": error_text[:500], "response_code": _response_code(payload)})
                if fatal:
                    return {"status": "BLOCKED", "data_status": "DATA_UNAVAILABLE", "channel_used": None, "data": None, "attempts": attempts, "message": "认证/额度/权限错误，已停止重试；请检查 Sorftime 账户。不得解释为无风险。"}
                if not retryable:
                    break
            except Exception as exc:
                elapsed = round((time.time() - started) * 1000, 1)
                text = f"{type(exc).__name__}: {exc}"
                fatal = is_fatal_error_text({"Message": text})
                retryable = is_retryable_response({"Message": text}) or isinstance(exc, (TimeoutError, ConnectionError))
                attempts.append({"channel": channel, "attempt": attempt_no + 1, "status": "FATAL_ERROR" if fatal else ("RETRYABLE_ERROR" if retryable else "ERROR"), "elapsed_ms": elapsed, "error": text[:500], "response_code": None})
                if fatal:
                    return {"status": "BLOCKED", "data_status": "DATA_UNAVAILABLE", "channel_used": None, "data": None, "attempts": attempts, "message": "认证/额度/权限错误，已停止重试；请检查 Sorftime 账户。不得解释为无风险。"}
                if not retryable:
                    break
    return {"status": "DEGRADED", "data_status": "DATA_UNAVAILABLE", "channel_used": None, "data": None, "attempts": attempts, "message": "所有专利调用通道均失败；详情不可用，不得解释为无风险，也不得编造专利详情。"}


def auto_channel() -> str:
    try:
        scripts = seller_agent_scripts()
    except RuntimeError:
        scripts = None
    if scripts and (Path.home() / ".sorftime" / "env").exists():
        return "mcp"
    if (Path.home() / ".sorftime" / "config.json").exists():
        return "api"
    return "cli"


def main() -> int:
    p = argparse.ArgumentParser(description="Sorftime patent unified caller")
    p.add_argument("--channel", choices=["auto", "mcp", "api", "cli"], default="auto")
    p.add_argument("--tool", required=True, choices=sorted(TOOL_ENDPOINT))
    p.add_argument("--params", default="{}", help="snake_case JSON object")
    p.add_argument("--domain", type=int, default=1)
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--output", type=Path)
    p.add_argument("--audit-output", type=Path, help="保存每个通道的尝试、耗时、状态和错误")
    p.add_argument("--retries", type=int, default=0, help="单通道可重试错误的额外次数")
    p.add_argument("--entity", help="产品实体；关键词检索后做实体/类目/LOC 语义过滤")
    p.add_argument("--filter-output", type=Path, help="保存语义过滤后的 JSON")
    args = p.parse_args()
    params = json.loads(args.params)
    if not isinstance(params, dict):
        raise ValueError("--params 必须是 JSON 对象")
    preferred = auto_channel()
    if args.channel == "auto":
        channels = [preferred] + [x for x in ("mcp", "api", "cli") if x != preferred]
    else:
        channels = [args.channel]
    governor = build_runtime_governor()
    governed_callers = make_governed_callers(governor, default_domain=args.domain)
    call_result = call_with_fallback(args.tool, params, args.domain, args.timeout, channels, args.retries, governed_callers)
    audit = {k: v for k, v in call_result.items() if k != "data"}
    audit["ledger"] = governor.ledger_summary()
    if args.audit_output:
        args.audit_output.parent.mkdir(parents=True, exist_ok=True)
        args.audit_output.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if call_result["status"] != "OK":
        failed_text = json.dumps(call_result, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(failed_text + "\n", encoding="utf-8")
            print(f"saved={args.output.resolve()} status={call_result['status']}")
        else:
            print(failed_text)
        return 3 if call_result["status"] == "DEGRADED" else 4
    result = canonicalize_patent_response(args.tool, call_result["data"])
    channel = call_result["channel_used"]
    # A keyword search is only a first-stage recall. When an entity is
    # supplied, filter software/GUI drift and unrelated classes before the
    # result can reach a risk conclusion.
    if args.entity and args.tool == "patent_search_from_keyword":
        import patent_constraints
        result = patent_constraints.filter_results(result, args.entity)
        if args.filter_output:
            args.filter_output.parent.mkdir(parents=True, exist_ok=True)
            args.filter_output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
        print(f"saved={args.output.resolve()} channel={channel} tool={args.tool}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
