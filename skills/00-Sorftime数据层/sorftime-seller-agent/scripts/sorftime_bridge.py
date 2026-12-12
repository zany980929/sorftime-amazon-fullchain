#!/usr/bin/env python3
"""
Sorftime MCP Bridge
将 Sorftime 的 HTTP MCP 端点桥接为本地 stdio MCP Server

--one-shot mode: pure httpx HTTP call, does NOT import mcp (avoids Windows C-extension segfault).
Server mode: imports mcp and runs stdio server.
"""

import os
import sys
from pathlib import Path

_ONE_SHOT = "--one-shot" in sys.argv

if _ONE_SHOT:
    # ── One-shot path: no mcp import needed ──────────────────────
    import asyncio
    import json
    import httpx
    from typing import Any, Dict, List, Optional
    from utils.env_config import load_env
    from utils.platform_utils import get_venv_python

    # Stub mcp types — only referenced in function signatures, never called in --one-shot
    class _MCPStub:
        def __init__(self, *args, **kwargs): pass
    Tool = _MCPStub
    TextContent = _MCPStub
    Server = _MCPStub
    async def stdio_server(*args, **kwargs):
        if False: yield  # pragma: no cover

else:
    # ── Server path: needs mcp, redirect to venv if missing ──────
    try:
        import mcp  # noqa: F401
    except ImportError:
        venv_python = None
        try:
            from utils.platform_utils import get_venv_python
            venv_python = get_venv_python()
        except Exception:
            pass
        if venv_python and venv_python.exists():
            if sys.platform == "win32":
                os.execve(str(venv_python), [str(venv_python), __file__] + sys.argv[1:], os.environ.copy())
            else:
                os.execv(str(venv_python), [str(venv_python), __file__] + sys.argv[1:])
        else:
            print("ERROR: mcp module not found. Run install.py first to create the virtual environment.", file=sys.stderr)
            sys.exit(1)

    import asyncio
    import json
    import httpx
    from typing import Any, Dict, List, Optional
    from utils.env_config import load_env

    # ── MCP SDK version detection — BEFORE imports, decides which Server API to use ──
    try:
        from importlib.metadata import version as _get_version
        _mcp_version = _get_version("mcp")
        _mcp_major = int(_mcp_version.split(".")[0])
    except Exception:
        _mcp_version = "unknown"
        _mcp_major = 1  # assume 1.x API shape if version is unreadable

    # Supported majors: 1.x (decorator API) and 2.x (constructor API).
    _MCP_V1 = (_mcp_major == 1)
    _MCP_V2 = (_mcp_major == 2)

    if not (_MCP_V1 or _MCP_V2):
        # Unsupported/future major (3.x, 0.x, corrupted) — SELF-HEAL to known-good 1.x.
        print(f"⚠️  MCP {_mcp_version} detected — unsupported SDK major. Auto-downgrading to 1.x...",
              file=sys.stderr)
        _fixed = False
        try:
            import subprocess
            # We are running under the skill's venv (sys.executable = venv python);
            # reinstall mcp 1.x into it, then restart the bridge.
            _r = subprocess.run(
                [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                 "mcp>=1.0.0,<2.0.0"],
                capture_output=True, text=True, timeout=180,
            )
            if _r.returncode == 0:
                _fixed = True
        except Exception as _e:
            print(f"    pip reinstall failed: {_e}", file=sys.stderr)

        if _fixed:
            print("    ✅ mcp downgraded. Restarting bridge...", file=sys.stderr)
            os.execv(sys.executable, [sys.executable, __file__] + sys.argv[1:])
        else:
            print(
                "    ❌ Auto-fix failed. Run manually:  python3 scripts/install.py --upgrade",
                "    (reinstalls mcp>=1.0.0,<2.0.0 into the virtual environment)",
                sep="\n", file=sys.stderr,
            )
            sys.exit(1)

    # ── Conditional imports per SDK major ──
    if _MCP_V2:
        # mcp SDK 2.x: constructor-based Server, ctx/params handlers, explicit Result types.
        # Ref: https://py.sdk.modelcontextprotocol.io/v2/migration
        from mcp.server import Server, ServerRequestContext
        from mcp.server.stdio import stdio_server
        from mcp.types import (
            CallToolRequestParams, CallToolResult, ListToolsResult,
            PaginatedRequestParams, TextContent, Tool,
        )
    else:
        # mcp SDK 1.x: decorator-based Server, bare return types.
        from mcp.server import Server
        from mcp.server.stdio import stdio_server
        from mcp.types import TextContent, Tool

load_env()
SORFTIME_MCP_URL = os.getenv("SORFTIME_MCP_URL", "https://mcp.sorftime.com")
SORFTIME_MCP_KEY = os.getenv("SORFTIME_MCP_KEY", "")

# ── 动态 Schema 加载（方案 B：全自动同步） ──
# Schema 只从服务端 tools/list 快照加载；没有快照时必须失败。

def _load_core_tools() -> list[dict]:
    """Load only server-derived tool schemas, refreshing stale cache upstream."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from utils.schema_store import ensure_fresh
    try:
        dynamic_tools = ensure_fresh(168)
    except Exception as exc:
        raise RuntimeError(f"SCHEMA_SYNC_REQUIRED: {exc}") from exc
    tools = [
        {
            "name": t["name"],
            "description": t.get("description", ""),
            "inputSchema": t.get("inputSchema", {"type": "object", "properties": {}, "required": []}),
        }
        for t in dynamic_tools
        if t.get("name") and t.get("inputSchema")
    ]
    if not tools:
        raise RuntimeError("SCHEMA_SYNC_REQUIRED: no server-derived core tools available")

    # 始终追加本地代理工具（不在服务端 Schema 中，由 bridge 本地处理）
    raw_names = {t["name"] for t in tools}
    if "sorftime_raw_call" not in raw_names:
        tools.append({
            "name": "sorftime_raw_call",
            "description": "透传调用任意 Sorftime MCP 工具（用于访问未在 bridge 中单独注册 Schema 的工具）",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tool_name": {"type": "string", "description": "要调用的 Sorftime 工具名称"},
                    "arguments": {"type": "object", "description": "工具参数（JSON 对象）"},
                },
                "required": ["tool_name", "arguments"],
            },
        })

    return tools


# 不保留硬编码工具 Schema；schema_store 必须提供服务端 tools/list 快照。



def build_tools() -> List[Tool]:
    core_tools = _load_core_tools()
    return [Tool(name=t["name"], description=t["description"], inputSchema=t["inputSchema"]) for t in core_tools]


async def call_sorftime(tool_name: str, arguments: Dict[str, Any]) -> str:
    """Call Sorftime MCP endpoint via HTTP"""
    if not SORFTIME_MCP_KEY:
        raise RuntimeError(
            "Environment variable SORFTIME_MCP_KEY is not set. "
            "If this is your first time, run `python3 scripts/install.py` for one-click setup, "
            "or provide your Sorftime MCP Key directly to your AI agent. "
            "Get your Key at: https://open.sorftime.com/mcp"
        )

    # Auto-correct parameter names: uses the same PARAM_ALIASES rules as scripts/utils/mcp_client.py.
    # The bridge is the single entry point for all calls (--one-shot / MCP server / raw_call),
    # so we validate here to avoid the “script path has correction, bridge path doesn't” bug.
    try:
        _parent = str(Path(__file__).resolve().parent)
        if _parent not in sys.path:
            sys.path.insert(0, _parent)
        from utils.mcp_client import _validate_and_normalize_params
        arguments = _validate_and_normalize_params(tool_name, dict(arguments))
    except ImportError as exc:
        raise RuntimeError("SCHEMA_SYNC_REQUIRED: mcp_client schema guard unavailable") from exc

    url = f"{SORFTIME_MCP_URL}?key={SORFTIME_MCP_KEY}"
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }

    timeout = float(os.getenv("SORFTIME_HTTP_TIMEOUT", "30.0"))
    proxy = os.getenv("SORFTIME_PROXY")
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, proxy=proxy) as client:
        resp = await client.post(url, json=payload, headers={"Content-Type": "application/json"})
        resp.raise_for_status()
        raw_text = resp.text

    # Sorftime 返回 SSE 格式：event: message\ndata: {...}\n\n
    # 尝试从 SSE 中提取 data 行
    data_json = None
    for line in raw_text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            data_json = line[len("data:"):].strip()
            break

    if not data_json:
        # 如果不是 SSE，尝试直接解析 JSON
        data_json = raw_text.strip()

    try:
        data = json.loads(data_json)
    except json.JSONDecodeError:
        return json.dumps({"error": True, "status": "parse_error", "message": raw_text.strip()[:500], "hint": "Server returned non-JSON response. Check parameter names and required fields."}, ensure_ascii=False)

    # 提取 text 内容
    if "result" in data and "content" in data["result"]:
        is_error = data["result"].get("isError", False)
        for item in data["result"]["content"]:
            if item.get("type") == "text":
                text = item.get("text", "")
                # 尝试解码 Unicode 转义
                try:
                    if "\\u" in text:
                        text = text.encode("utf-8").decode("unicode_escape")
                except Exception:
                    pass
                if is_error:
                    return json.dumps({"error": True, "status": "server_error", "message": text, "hint": "Check parameter names, required fields, and tool availability. Retry or contact Sorftime support."}, ensure_ascii=False)
                # 自愈：空数据哨兵检测（MCP server / --one-shot 两条路径的汇合点）
                # 脚本路径（call_tool_json）会再独立检测一次，因 subprocess 会吞掉这里的 stderr
                try:
                    from utils.mcp_client import _looks_empty, _diagnose_empty
                    if _looks_empty(text):
                        _diagnose_empty(tool_name, arguments)
                except ImportError:
                    pass
                return text

    return json.dumps(data, ensure_ascii=False, indent=2)


async def run_server() -> None:
    """Dispatch to the correct stdio Server implementation for the installed mcp SDK."""
    if _MCP_V2:
        await _run_server_v2()
    else:
        await _run_server_v1()


async def _run_server_v1() -> None:
    """mcp SDK 1.x: decorator-based Server."""
    server = Server("sorftime-seller-agent")

    @server.list_tools()
    async def list_tools() -> List[Tool]:
        return build_tools()

    @server.call_tool()
    async def call_tool(name: str, arguments: Optional[Dict[str, Any]] = None) -> List[TextContent]:
        arguments = arguments or {}
        if name == "sorftime_raw_call":
            actual_name = arguments.pop("tool_name", "")
            actual_args = arguments.pop("arguments", {})
            result = await call_sorftime(actual_name, actual_args)
        else:
            result = await call_sorftime(name, arguments)
        return [TextContent(type="text", text=result)]

    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


async def _run_server_v2() -> None:
    """mcp SDK 2.x: constructor-based Server, ctx/params handlers, Result types.
    Also manually wraps tool exceptions (v2 removed automatic error wrapping)."""
    async def list_tools(ctx: ServerRequestContext,
                         params: Optional[PaginatedRequestParams] = None) -> ListToolsResult:
        return ListToolsResult(tools=build_tools())

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        arguments = dict(params.arguments or {})
        try:
            if params.name == "sorftime_raw_call":
                actual_name = arguments.pop("tool_name", "")
                actual_args = arguments.pop("arguments", {})
                result = await call_sorftime(actual_name, actual_args)
            else:
                result = await call_sorftime(params.name, arguments)
            return CallToolResult(content=[TextContent(type="text", text=result)])
        except Exception as e:
            return CallToolResult(
                content=[TextContent(type="text", text=f"ERROR: {e}")],
                is_error=True,
            )

    server = Server("sorftime-seller-agent", on_list_tools=list_tools, on_call_tool=call_tool)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


async def run_one_shot(tool_name: str, args_json: str) -> None:
    arguments = json.loads(args_json) if args_json else {}
    try:
        if tool_name == "sorftime_raw_call":
            actual_name = arguments.pop("tool_name", "")
            actual_args = arguments.pop("arguments", {})
            result = await call_sorftime(actual_name, actual_args)
        else:
            result = await call_sorftime(tool_name, arguments)
    except RuntimeError as e:
        # 参数校验等本地错误：输出干净的一行报错而非 traceback
        print(f"[Parameter Error] {e}", file=sys.stderr)
        sys.exit(2)
    # Ensure output is always valid JSON for --one-shot callers
    if not result or not result.strip():
        print(json.dumps({"error": True, "message": "Server returned empty response", "hint": "The tool may require additional required parameters. Check the tool schema."}, ensure_ascii=False))
    else:
        try:
            json.loads(result)
            print(result)
        except (json.JSONDecodeError, TypeError):
            # Not JSON — but may be valid structured text (e.g. product_trend "2024年08月=347,..." or product_detail key：value format)
            text = str(result).strip()
            # Try parsing as comma-separated key=value pairs (product_trend format)
            if '=' in text and ('月=' in text or '年=' in text or ',' in text):
                try:
                    pairs = {}
                    for part in text.split(','):
                        part = part.strip()
                        if '=' in part:
                            k, v = part.split('=', 1)
                            k = k.strip(); v = v.strip()
                            try: pairs[k] = int(v)
                            except ValueError:
                                try: pairs[k] = float(v)
                                except ValueError: pairs[k] = v
                    if pairs:
                        print(json.dumps({"data": pairs}, ensure_ascii=False))
                        return
                except Exception:
                    pass
            # Try parsing as key：value newline format (product_detail format)
            if '：' in text:
                try:
                    from utils.mcp_client import _parse_kv_text
                    parsed = _parse_kv_text(text)
                    if parsed:
                        print(json.dumps({"data": parsed}, ensure_ascii=False))
                        return
                except Exception:
                    pass
            # If nothing matched, output as raw text wrapped in JSON (NOT as error)
            print(json.dumps({"data": text, "format": "raw_text", "hint": "Response is non-JSON text. Parsed as raw."}, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--one-shot":
        tool = sys.argv[2]
        args = sys.argv[3] if len(sys.argv) > 3 else "{}"
        asyncio.run(run_one_shot(tool, args))
    else:
        asyncio.run(run_server())
