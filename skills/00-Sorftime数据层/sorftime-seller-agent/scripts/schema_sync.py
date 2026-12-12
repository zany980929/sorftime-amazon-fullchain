#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fetch the live Sorftime tools/list schema and save a versioned snapshot."""
from __future__ import annotations
import argparse, asyncio, hashlib, json, os, sys
from datetime import datetime, timezone
from pathlib import Path
import httpx

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'scripts'))
from utils.env_config import get_key
from utils.schema_store import save, packaged_snapshot_path
from utils.platform_utils import get_cache_dir

DEFAULT_URL=os.getenv('SORFTIME_MCP_URL','https://mcp.sorftime.com')

def _parse_sse(text: str) -> dict:
    for line in text.splitlines():
        if line.strip().startswith('data:'):
            return json.loads(line.strip()[5:].strip())
    return json.loads(text)

async def _fetch() -> list[dict]:
    key=get_key()
    if not key:
        raise RuntimeError('SORFTIME_MCP_KEY is not configured')
    payload={'jsonrpc':'2.0','id':1,'method':'tools/list','params':{}}
    async with httpx.AsyncClient(timeout=60,follow_redirects=True) as client:
        response=await client.post(DEFAULT_URL+'?key='+key,json=payload,headers={'Content-Type':'application/json'})
        response.raise_for_status()
        data=_parse_sse(response.text)
    tools=data.get('result',{}).get('tools',[])
    if not tools:
        raise RuntimeError('tools/list returned no tools')
    return tools

def sync() -> Path:
    tools=asyncio.run(_fetch())
    return save(tools, source='https://mcp.sorftime.com tools/list')

def save_packaged(path: Path | None = None) -> Path:
    tools=asyncio.run(_fetch())
    target=path or packaged_snapshot_path()
    payload={
        'saved_at':datetime.now(timezone.utc).isoformat(),
        'source':'https://mcp.sorftime.com tools/list',
        'tool_count':len(tools),
        'schema_sha256':hashlib.sha256(json.dumps(tools,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
        'tools':tools,
    }
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return target

def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument('command',nargs='?',default='sync',choices=['sync','save-package'])
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    path=sync() if args.command=='sync' else save_packaged(args.output)
    print(json.dumps({'path':str(path),'tool_count':json.loads(path.read_text(encoding='utf-8')).get('tool_count')},ensure_ascii=False))
    return 0

if __name__=='__main__': raise SystemExit(main())
