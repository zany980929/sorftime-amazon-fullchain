#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations
import argparse,json
from pathlib import Path
from urllib.request import Request,urlopen

def probe_url(url: str, timeout: float=5.0) -> bool:
    if not url or not str(url).startswith(('http://','https://')): return False
    for method in ('HEAD','GET'):
        try:
            req=Request(str(url),method=method,headers={'User-Agent':'Mozilla/5.0 demand-radar/1.0'})
            with urlopen(req,timeout=timeout) as response:
                return 200 <= int(getattr(response,'status',0)) < 400
        except Exception:
            continue
    return False

def apply_probe_results(rows: list[dict], probe_func=probe_url, limit: int=20) -> list[dict]:
    checked=0; seen={}
    out=[]
    for original in rows:
        row=dict(original); url=row.get('source_url') or row.get('url')
        if url and checked < limit:
            if url not in seen: seen[url]=probe_func(url)
            row['url_reachable']=seen[url]; checked += 1
        elif url:
            row['url_reachable']=seen.get(url, False)
        else:
            row['url_reachable']=False
        if row.get('url_reachable') is False:
            row['verification_status']='unverifiable' if not row.get('author_id') else 'partial'
        out.append(row)
    return out

def main():
    p=argparse.ArgumentParser(); p.add_argument('--input',type=Path,required=True); p.add_argument('--output',type=Path); p.add_argument('--limit',type=int,default=20); a=p.parse_args(); data=json.loads(a.input.read_text(encoding='utf-8')); rows=data.get('items',data) if isinstance(data,dict) else data; result=apply_probe_results(rows,limit=a.limit); payload=json.dumps(result,ensure_ascii=False,indent=2); (a.output.parent.mkdir(parents=True,exist_ok=True),a.output.write_text(payload+'\n',encoding='utf-8')) if a.output else print(payload)
if __name__=='__main__': main()
