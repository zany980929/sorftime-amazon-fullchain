"""
MCP client helper: call sorftime-mcp-bridge in --one-shot mode
Stable, direct, no mcporter registration needed
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

_SKILL_ROOT = Path(__file__).resolve().parent.parent.parent
BRIDGE_SCRIPT = _SKILL_ROOT / "scripts" / "sorftime_bridge.py"

sys.path.insert(0, str(_SKILL_ROOT / "scripts"))
from utils.env_config import has_key, load_env
from utils.platform_utils import get_venv_python, get_cache_dir
from utils.cache import TTL_PRESETS
from utils.call_governor import CallGovernor, estimate_tool_credits

VENV_PYTHON = get_venv_python()

load_env()

# Tools known to be out of current MCP coverage (for graceful degradation)
UNSUPPORTED_TOOLS = {
    "tiktok_product_search",
    "shopee_category_report",
    "temu_category_report",
}

# Deprecated/renamed tools, with automatic remapping
DEPRECATED_TOOL_MAP = {
    "keyword_search": "keyword_search_results",
    "product_keywords": "competitor_product_keywords",
}

GAPS_LOG = get_cache_dir() / "unsupported-requests.log"

# ── Parameter alias mapping: same business concept, different param names across tools ──
# When a caller uses an alias, auto-correct to the correct parameter name in that tool's Schema.
# Format: {alias: [possible correct param names]}, matched against Schema for confirmation.
PARAM_ALIASES = {
    # Search term / keyword
    "search_name":     ["keyword", "category_name", "product_name", "search_name"],
    "keyword":         ["search_name", "category_name", "product_name", "keyword"],
    "category_name":   ["keyword", "search_name", "product_name", "category_name"],
    "product_name":    ["keyword", "search_name", "category_name", "product_name"],
    # Site
    "site":            ["amz_site", "keyword_support_site", "site"],
    "amz_site":        ["site", "keyword_support_site", "amz_site"],
    "keyword_support_site": ["amz_site", "site", "keyword_support_site"],
    # Category ID
    "node_id":         ["top_node", "category_id", "node_id"],
    "category_id":     ["node_id", "top_node", "category_id"],
    "top_node":        ["node_id", "category_id", "top_node"],
    # Product ID
    "asin":            ["product_id", "product_name", "asin"],
    "product_id":      ["asin", "product_name", "product_id"],
    # Trend / time
    "product_trend_type": ["type", "product_trend_type"],
    "trend_type":      ["type", "product_trend_type", "trend_type"],
    "date":            ["search_time", "start_date", "date"],
    # Shopee/TEMU/TikTok: unified "name"
    "product_name":    ["keyword", "search_name", "category_name", "name", "product_name"],
    "category_name":   ["keyword", "search_name", "product_name", "name", "category_name"],
    # TikTok category search uses bare "name" — common mismatch target
    "name":            ["search_name", "category_name", "keyword", "product_name", "name"],
    "search_name":     ["keyword", "category_name", "product_name", "name", "search_name"],
}

# Tool-specific aliases. Upstream product_search accepts keyword and *_range_* fields,
# while potential_product keeps the legacy *_min/_max names.
TOOL_PARAM_ALIASES = {
    "product_search": {
        "search_name": "keyword",
        "price_min": "price_range_min",
        "price_max": "price_range_max",
        "month_sales_volume_min": "month_sale_volume_range_min",
        "month_sales_volume_max": "month_sale_volume_range_max",
        "ratings_min": "star_range_min",
        "ratings_max": "star_range_max",
        "ratings_count_min": "comment_count_range_min",
        "ratings_count_max": "comment_count_range_max",
        "subcategory_sales_volume_rank_min": "sub_category_rank_range_min",
        "subcategory_sales_volume_rank_max": "sub_category_rank_range_max",
        "variation_count_min": "variation_count_range_min",
        "variation_count_max": "variation_count_range_max",
        "seasonal_popular_product": "peak_selling_season",
        "property_name": "attribute_name",
    },
}

# ── 参数值语义陷阱（自愈机制核心）──
# 顽疾：某些工具参数名正确，但参数值的"语义/格式"与业务直觉相反（如 author_id 实际收 handle、
# shop_id 实际收店铺名），服务端静默返回空数据（不报错），导致 agent 误判为"真的没数据"。
# 本表记录已知的"参数值语义错位"，用于空数据时的诊断自愈提示。
# 每发现一个新陷阱，补充一行。格式：tool_name -> {param_name: 语义提示}
PARAM_VALUE_TRAPS = {
    "tiktok_author": {
        "author_id": "实际接受作者 handle（用户名，如 xmw_us），非数字 ID；可从 tiktok_product_video_author 的 author_name 获取",
    },
    "temu_shop_request": {
        "shop_id": "实际接受店铺名 store_name（如 Zooye Family Cleaning），非数字 ID；可从 temu_product_search 的 store_name 获取",
    },
    "ali1688_product_search_from_image": {
        "image_url": "需要真实 web 图片 URL（<1MB）；可从 ali1688_similar_product 的 photo 字段获取",
    },
}

# 空数据哨兵字符串（服务端静默返回"无数据"时的典型文案）
_EMPTY_MARKERS = (
    "no data available", "no relevant data", "no product found",
    "please specify", "please enter", "not found",
)


def _looks_empty(data) -> bool:
    """检测响应是否为'空数据'哨兵（服务端静默无数据，而非正常空结果）

    同时支持原始文本（str）与解析后的 JSON（dict），供 call_tool_json（脚本路径）
    与 call_sorftime（MCP server / one-shot 汇合点）两处复用。
    """
    if isinstance(data, str):
        low = data.lower()
        return any(m in low for m in _EMPTY_MARKERS)
    if isinstance(data, dict):
        for key in ("data", "message", "msg"):
            v = data.get(key)
            if isinstance(v, str):
                low = v.lower()
                if any(m in low for m in _EMPTY_MARKERS):
                    return True
    return False


# Lazily loaded tool Schema cache
_SCHEMA_CACHE: dict = None


def _load_schemas() -> dict:
    """Load only server-derived schemas; sync upstream when stale or missing."""
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is not None:
        return _SCHEMA_CACHE
    try:
        from utils.schema_store import ensure_fresh
        tools = ensure_fresh(168)
    except Exception as exc:
        raise RuntimeError(f"SCHEMA_SYNC_REQUIRED: {exc}") from exc
    schemas = {}
    for tool in tools:
        name = tool.get("name", "")
        if name and "inputSchema" in tool:
            schemas[name] = tool["inputSchema"]
    if not schemas:
        raise RuntimeError("SCHEMA_SYNC_REQUIRED: server schema contains no usable inputSchema")
    _SCHEMA_CACHE = schemas
    return schemas

def _canonicalize_tool_params(tool_name: str, arguments: dict) -> dict:
    """Migrate parameters that changed names on the Sorftime server.

    Server schema changed product_trend from `product_trend_type` to `type`.
    Keep accepting the legacy name, but always send the current server name.
    """
    args = dict(arguments)
    if tool_name in {"product_trend", "tiktok_product_trend"}:
        if "type" not in args:
            for legacy in ("product_trend_type", "trend_type"):
                if legacy in args:
                    args["type"] = args.pop(legacy)
                    break
        else:
            args.pop("product_trend_type", None)
            args.pop("trend_type", None)
    return args


def _validate_and_normalize_params(tool_name: str, arguments: dict) -> dict:
    """Validate parameter names, auto-correct known aliases.

    Returns normalized arguments, or raises RuntimeError if parameters are uncorrectable.
    """
    arguments = _canonicalize_tool_params(tool_name, arguments)
    # ``sorftime_raw_call`` is a local bridge proxy, not a server tool. Validate
    # its inner tool against the same server schema before forwarding it.
    if tool_name == "sorftime_raw_call":
        actual = arguments.get("tool_name")
        inner = arguments.get("arguments")
        if not isinstance(actual, str) or not actual.strip() or not isinstance(inner, dict):
            raise RuntimeError("sorftime_raw_call requires string tool_name and object arguments")
        return {"tool_name": actual.strip(), "arguments": _validate_and_normalize_params(actual.strip(), inner)}
    schemas = _load_schemas()
    schema = schemas.get(tool_name)

    if not schema:
        raise RuntimeError(
            f"SCHEMA_TOOL_UNKNOWN: tool={tool_name!r} is not present in the server-derived schema"
        )

    valid_params = set(schema.get("properties", {}).keys())
    required_params = set(schema.get("required", []))
    # Server migration compatibility: old local schema may still advertise
    # product_trend_type while the live server expects `type`.
    if tool_name in {"product_trend", "tiktok_product_trend"}:
        valid_params.add("type")
        valid_params.discard("product_trend_type")
        valid_params.discard("trend_type")

    normalized = {}
    warnings = []

    for key, value in arguments.items():
        if key in valid_params:
            normalized[key] = value
            continue

        # Parameter name not in Schema → attempt correction
        corrected = TOOL_PARAM_ALIASES.get(tool_name, {}).get(key)
        if not corrected:
            aliases = PARAM_ALIASES.get(key, [])
            corrected = next((candidate for candidate in aliases if candidate in valid_params and candidate != key), None)

        if corrected:
            warnings.append(f"Parameter '{key}' → auto-corrected to '{corrected}'")
            normalized[corrected] = value
        else:
            # Strict mode: never send unknown parameters. The server may silently ignore them,
            # which would turn a filtered query into an all-market query.
            raise RuntimeError(
                f"Unknown parameter '{key}' for {tool_name}. "
                f"Available params: {sorted(valid_params)}"
            )

    # Check required parameters
    missing = required_params - set(normalized.keys())
    if missing:
        raise RuntimeError(
            f"Missing required parameters for {tool_name}: {sorted(missing)}. "
            f"Required: {sorted(required_params)}, provided: {sorted(normalized.keys())}"
        )

    # Auto-fix "Unknow" site default (server-side typo — server rejects it)
    if "site" in normalized and normalized["site"] in ("Unknow", "", None):
        normalized["site"] = "US"
        warnings.append("Parameter 'site': 'Unknow' default → auto-set to 'US'")

    if warnings:
        import sys as _sys
        print(f"⚠️  [{tool_name}] Parameter warnings:", file=_sys.stderr)
        for w in warnings:
            print(f"    {w}", file=_sys.stderr)

    return normalized


def _log_gap(tool_name: str, reason: str, arguments: dict):
    """Log requests outside current script design scope, for future capability gap analysis"""
    GAPS_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = json.dumps({
        "timestamp": datetime.now().isoformat(),
        "tool": tool_name,
        "reason": reason,
        "arguments": arguments,
    }, ensure_ascii=False)
    with GAPS_LOG.open("a", encoding="utf-8") as f:
        f.write(entry + "\n")


def _diagnose_empty(tool_name: str, arguments: dict) -> None:
    """空数据自愈诊断：查参数值语义陷阱表，命中则 stderr 提示 + gap 日志。

    不污染返回值（仅 stderr + 日志），让调用方保持干净数据的同时，agent 能
    从 stderr 看到"这可能是传参值错误"的精确提示，从而自我纠正。
    """
    traps = PARAM_VALUE_TRAPS.get(tool_name)
    if not traps:
        return
    hints = []
    for pname, hint in traps.items():
        val = arguments.get(pname)
        if val is None or str(val).strip() in ("", "test", "123456789", "1234567890"):
            hints.append(f"    · {pname} 传了 {val!r}，但 {hint}")
    if not hints:
        return
    msg = (
        f"[Sorftime 自愈诊断] {tool_name} 返回空数据，疑似参数值语义错误（非'真的没数据'）：\n"
        + "\n".join(hints)
    )
    print(msg, file=sys.stderr)
    _log_gap(tool_name, "empty_data_param_semantics", arguments)


def call_tool(tool_name: str, arguments: dict) -> str:
    """Call a Sorftime MCP tool, return raw text string"""
    # 0. Key pre-check — give onboarding guidance when Key is missing
    if not has_key():
        raise RuntimeError(
            "[SORFTIME_ONBOARDING_REQUIRED] "
            "Sorftime MCP Key not configured.\n"
            "Get it at: https://open.sorftime.com/mcp\n"
            "Config command: python3 scripts/install.py --unattended --key <your-key>\n"
            "Or tell your agent: 'Help me configure Sorftime'."
        )

    # 1. Deprecated tool auto-remapping
    if tool_name in DEPRECATED_TOOL_MAP:
        mapped = DEPRECATED_TOOL_MAP[tool_name]
        _log_gap(tool_name, f"auto_remap_to_{mapped}", arguments)
        tool_name = mapped

    # 2. Out-of-scope tool interception and degradation
    if tool_name in UNSUPPORTED_TOOLS:
        _log_gap(tool_name, "unsupported_tool", arguments)
        raise RuntimeError(
            f"Sorftime MCP does not currently provide '{tool_name}' tool. "
            f"Alternative: try passthrough via `sorftime_raw_call`, or contact the tech team to assess integration priority."
        )

    # 1.5 Parameter name validation and auto-correction
    arguments = _validate_and_normalize_params(tool_name, arguments)

    python = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable
    args_json = json.dumps(arguments, ensure_ascii=False)
    cmd = [python, str(BRIDGE_SCRIPT), "--one-shot", tool_name, args_json]
    env = os.environ.copy()
    result = subprocess.run(cmd, capture_output=True, text=True, env=env, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        err = result.stderr or "Unknown error"
        # Onboarding guard: throw machine-readable error when Key is not set
        if "SORFTIME_MCP_KEY" in err and ("not set" in err.lower() or "未设置" in err):
            raise RuntimeError(
                "[SORFTIME_ONBOARDING_REQUIRED] "
                "Sorftime MCP Key not configured. "
                "Provide your Key to the agent (get it at: https://open.sorftime.com/mcp), "
                "or say 'Help me configure Sorftime'."
            )
        # Log unknown errors for drift analysis
        if "Unknown tool" in err or "not found" in err.lower():
            _log_gap(tool_name, "unknown_tool_error", arguments)
        raise RuntimeError(f"Call to {tool_name} failed: {err}")
    return result.stdout.strip()


def _parse_kv_text(raw: str) -> dict:
    """Parse Chinese key-value text returned by some Sorftime tools (e.g. product_detail)"""
    result = {}
    current_key = None
    current_value = []
    for line in raw.splitlines():
        line = line.rstrip()
        if not line:
            continue
        if '：' in line:
            if current_key is not None:
                result[current_key] = '\n'.join(current_value).strip()
            parts = line.split('：', 1)
            current_key = parts[0].strip()
            current_value = [parts[1].strip()]
        else:
            if current_key is not None:
                current_value.append(line.strip())
    if current_key is not None:
        result[current_key] = '\n'.join(current_value).strip()

    # Try to parse values as JSON (e.g. attributes field)
    for k, v in list(result.items()):
        if v.startswith('{') or v.startswith('['):
            try:
                result[k] = json.loads(v)
            except json.JSONDecodeError:
                pass
    return result


def _parse_response(raw: str, tool_name: str):
    """从原始响应文本解析出 JSON 对象（处理多种返回格式）"""
    # Sorftime response text usually contains a description line + \n + JSON
    # Try direct parse first
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Find first [ or { position
    for i, ch in enumerate(raw):
        if ch in ("[", "{"):
            try:
                return json.loads(raw[i:])
            except json.JSONDecodeError:
                continue
    # Some tools return Chinese key-value text (e.g. product_detail) — newline-separated 'key：value'
    if '：' in raw:
        parsed = _parse_kv_text(raw)
        if parsed:
            return parsed
    # product_trend returns comma-separated 'key=value' pairs (e.g. "2024年08月=347,2024年09月=155,...")
    if '=' in raw and ',' in raw:
        pairs = {}
        for part in raw.split(','):
            part = part.strip()
            if '=' in part:
                k, v = part.split('=', 1)
                k = k.strip(); v = v.strip()
                try: pairs[k] = int(v)
                except ValueError:
                    try: pairs[k] = float(v)
                    except ValueError: pairs[k] = v
        if pairs:
            return pairs
    raise RuntimeError(f"Cannot parse JSON from {tool_name} response. Raw response:\n{raw[:500]}")


def _extract_result_items(parsed):
    if isinstance(parsed, list):
        return parsed
    if not isinstance(parsed, dict):
        return []
    data = parsed.get("data", parsed.get("products", parsed))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("products", "items", "data"):
            value = data.get(key)
            if isinstance(value, list):
                return value
    for key in ("products", "items"):
        value = parsed.get(key)
        if isinstance(value, list):
            return value
    return []


def _tokenize_relevance(text: str) -> set[str]:
    stop = {"the", "a", "an", "for", "and", "with", "of", "to", "in", "on", "by", "from", "best", "seller", "product", "set"}
    return {x for x in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(x) > 1 and x not in stop}


def _validate_product_search_relevance(arguments: dict, parsed) -> None:
    keyword = str(arguments.get("keyword") or arguments.get("search_name") or "").strip()
    if not keyword or keyword.lower() in {"best seller", "best sellers"}:
        return
    items = _extract_result_items(parsed)
    if not items:
        raise RuntimeError(f"DATA_UNAVAILABLE: product_search returned no products for keyword={keyword!r}")
    query_tokens = _tokenize_relevance(keyword)
    if not query_tokens:
        return
    hits = 0
    checked = 0
    for item in items[:20]:
        if not isinstance(item, dict):
            continue
        checked += 1
        title = " ".join(str(item.get(k, "")) for k in ("title", "sub_title", "brand", "category", "sub_category"))
        if query_tokens & _tokenize_relevance(title):
            hits += 1
    if checked and hits / checked < 0.2:
        raise RuntimeError(f"DATA_UNAVAILABLE: product_search relevance guard failed for keyword={keyword!r}; {hits}/{checked} results matched title/category tokens")


def _validate_potential_product(arguments: dict, parsed) -> None:
    items = _extract_result_items(parsed)
    if not items:
        raise RuntimeError("DATA_UNAVAILABLE: potential_product returned no products")
    valid = []
    for item in items:
        if not isinstance(item, dict):
            continue
        score = item.get("potential_index", item.get("potential_score", item.get("score")))
        try:
            score_num = float(score)
        except (TypeError, ValueError):
            continue
        if score not in (-99, -9999) and score_num not in (-99, -9999):
            valid.append(item)
    if not valid:
        raise RuntimeError("DATA_UNAVAILABLE: potential_product response has no potential_index/potential_score fields")


def _validate_response_contract(tool_name: str, arguments: dict, parsed):
    """Reject silent dimension fallbacks, irrelevant results and missing key fields."""
    if tool_name in {"product_trend", "tiktok_product_trend"}:
        expected = arguments.get("type") or arguments.get("product_trend_type") or arguments.get("trend_type")
        payload = parsed.get("data", parsed) if isinstance(parsed, dict) else parsed
        actual = payload.get("type") if isinstance(payload, dict) else None
        if expected and actual and str(actual) != str(expected):
            raise RuntimeError(
                f"Data contract violation for {tool_name}: requested type={expected!r}, "
                f"server returned type={actual!r}. Refusing to pass this result downstream."
            )
    if tool_name == "product_search":
        _validate_product_search_relevance(arguments, parsed)
    if tool_name == "potential_product":
        _validate_potential_product(arguments, parsed)
    return parsed


def _env_number(name: str, default=None):
    value = os.getenv(name, "").strip()
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        raise RuntimeError(f"{name} must be numeric, got {value!r}")


def _governor() -> CallGovernor:
    budget = _env_number("SORFTIME_DAILY_CREDIT_BUDGET", _env_number("SORFTIME_CREDIT_BUDGET", None))
    max_concurrency = int(_env_number("SORFTIME_MAX_CONCURRENCY", 4) or 4)
    wait_timeout = float(_env_number("SORFTIME_GOVERNOR_WAIT_SECONDS", 2) or 2)
    db_path = Path(os.getenv("SORFTIME_GOVERNOR_DB", str(get_cache_dir() / "call_governor.db")))
    return CallGovernor(db_path, max_credits=budget, max_concurrency=max_concurrency, wait_timeout=wait_timeout)


def _direct_call_json(tool_name: str, normalized: dict, original_arguments: dict):
    raw = call_tool(tool_name, normalized)
    parsed = _parse_response(raw, tool_name)
    # 自愈：空数据哨兵检测 → 诊断提示（不污染返回值，仅 stderr + gap 日志）
    if _looks_empty(parsed):
        _diagnose_empty(tool_name, original_arguments)
    return _validate_response_contract(tool_name, normalized, parsed)


def call_tool_json(tool_name: str, arguments: dict, *, domain: int = 1):
    """Call a Sorftime MCP tool under cache, dedupe, concurrency and credit gates."""
    normalized = _validate_and_normalize_params(tool_name, arguments)
    explicit = _env_number("SORFTIME_ESTIMATED_CREDITS", None)
    estimated = explicit if explicit is not None else estimate_tool_credits(tool_name, normalized)
    budget = _env_number("SORFTIME_DAILY_CREDIT_BUDGET", _env_number("SORFTIME_CREDIT_BUDGET", None))
    if estimated is None:
        if budget is not None:
            raise RuntimeError(
                "[GOVERNOR_COST_UNKNOWN] Tool cost estimate is unavailable while a credit budget is enabled. "
                "Set SORFTIME_ESTIMATED_CREDITS after checking the current price list."
            )
        estimated = 1.0
    ttl = TTL_PRESETS.get(tool_name, 21600)
    governed = _governor().execute(
        tool_name, normalized, int(domain), float(estimated), ttl,
        lambda: _direct_call_json(tool_name, normalized, arguments), channel="mcp",
    )
    if governed["status"] not in {"OK", "CACHED"}:
        raise RuntimeError(f"[GOVERNOR_{governed['status']}] {governed.get('message') or governed['status']}")
    if governed["status"] == "CACHED" and os.getenv("SORFTIME_GOVERNOR_DEBUG") == "1":
        print(f"[Sorftime governor] cache hit tool={tool_name} source={governed.get('source')}", file=sys.stderr)
    return governed["data"]
