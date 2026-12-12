"""
Schema 存储管理
- 从 Sorftime MCP 服务端拉取的 tools/list 结果持久化
- 版本化管理（按时间戳），支持回滚
- 为 bridge、matrix、fixtures 提供统一数据接口
"""

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .env_config import load_env
from .platform_utils import get_cache_dir

load_env()

# 存储根目录
SCHEMA_DIR = get_cache_dir() / "schema-store"
LATEST_FILE = SCHEMA_DIR / "latest.json"
SKILL_ROOT = Path(__file__).resolve().parent.parent.parent
PACKAGED_FILE = SKILL_ROOT / "references" / "schema-snapshot-20261204.json"


def _ensure_dir():
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)


def _version_path() -> Path:
    """生成带时间戳的版本文件路径"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return SCHEMA_DIR / f"schema-{timestamp}.json"


def packaged_snapshot_path() -> Path:
    return PACKAGED_FILE


def _schema_digest(tools: list[dict]) -> str:
    material = json.dumps(tools, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def save(tools: list[dict], source: str = "unknown") -> Path:
    """Save server-derived schemas with a stable digest and timestamp."""
    _ensure_dir()
    payload = {
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "tool_count": len(tools),
        "source": source,
        "schema_sha256": _schema_digest(tools),
        "tools": tools,
    }

    # 写版本文件
    vpath = _version_path()
    with open(vpath, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    # 更新 latest.json（软链接/复制）
    with open(LATEST_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    return vpath


def _read_payload(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def load_latest() -> list[dict]:
    """Load cache first; fall back only to a server-derived packaged snapshot."""
    data = _read_payload(LATEST_FILE)
    if not data:
        data = _read_payload(PACKAGED_FILE)
    return data.get("tools", []) if isinstance(data.get("tools", []), list) else []


def load_metadata() -> dict:
    data = _read_payload(LATEST_FILE) or _read_payload(PACKAGED_FILE)
    return {k: data.get(k) for k in ("saved_at", "tool_count", "source", "schema_sha256")}


def schema_age_hours() -> float | None:
    saved_at = load_metadata().get("saved_at")
    if not saved_at:
        return None
    try:
        stamp = datetime.fromisoformat(str(saved_at).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds() / 3600)
    except Exception:
        return None


def ensure_fresh(max_age_hours: float = 168) -> list[dict]:
    """Return fresh schema, fetching upstream when cache/snapshot is stale.

    No source-code or hardcoded fallback is allowed: if the server sync fails,
    callers must stop instead of issuing a potentially unfiltered query.
    """
    tools = load_latest()
    age = schema_age_hours()
    if tools and age is not None and age <= max_age_hours:
        return tools
    try:
        import schema_sync
        schema_sync.sync()
    except Exception as exc:
        raise RuntimeError(f"SCHEMA_SYNC_REQUIRED: unable to refresh tools/list: {exc}") from exc
    tools = load_latest()
    if not tools:
        raise RuntimeError("SCHEMA_SYNC_REQUIRED: no server-derived schema available")
    return tools


def load_version(timestamp: str) -> list[dict]:
    """加载指定时间戳版本的 Schema"""
    vpath = SCHEMA_DIR / f"schema-{timestamp}.json"
    if not vpath.exists():
        raise FileNotFoundError(f"Schema 版本不存在: {vpath}")
    with open(vpath, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("tools", [])


def list_versions() -> list[str]:
    """列出所有可用的版本时间戳（从新到旧）"""
    _ensure_dir()
    versions = []
    for f in SCHEMA_DIR.glob("schema-*.json"):
        # 提取时间戳部分
        stamp = f.stem.replace("schema-", "")
        versions.append(stamp)
    return sorted(versions, reverse=True)


def rollback_to(timestamp: str) -> Path:
    """
    回滚到指定版本：将指定版本复制为 latest
    """
    vpath = SCHEMA_DIR / f"schema-{timestamp}.json"
    if not vpath.exists():
        raise FileNotFoundError(f"Schema 版本不存在: {vpath}")

    # 备份当前 latest
    if LATEST_FILE.exists():
        backup = SCHEMA_DIR / f"latest-backup-{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        shutil.copy2(LATEST_FILE, backup)

    shutil.copy2(vpath, LATEST_FILE)
    return LATEST_FILE


def get_tool_schema(tool_name: str) -> dict | None:
    """获取指定工具的 Schema"""
    for tool in load_latest():
        if tool.get("name") == tool_name:
            return tool
    return None


def get_tool_names() -> set[str]:
    """获取当前已知所有工具名"""
    return {t.get("name", "") for t in load_latest() if t.get("name")}
