#!/usr/bin/env python3
"""Resolve Amazon referral fee from a captured official fee schedule snapshot."""
from __future__ import annotations
import argparse,json,re
from pathlib import Path

def _norm(v): return ' '.join(str(v or '').lower().split())
def validate_snapshot(snapshot:dict)->list[str]:
 errors=[]
 if snapshot.get('marketplace')!='US': errors.append('marketplace must be US')
 if not str(snapshot.get('source_url','')).startswith('https://sellercentral.amazon.com/'): errors.append('official source_url required')
 if not re.fullmatch(r'[0-9a-f]{64}',str(snapshot.get('text_sha256',''))): errors.append('text_sha256 invalid')
 if not isinstance(snapshot.get('rules'),dict) or not snapshot['rules']: errors.append('rules required')
 return errors

def resolve_referral_fee(price:float,category_path:list[str]|None,title:str,snapshot:dict)->dict:
 errors=validate_snapshot(snapshot)
 if errors: return {'status':'BLOCKED','errors':errors}
 haystack=_norm(' '.join(category_path or [])+' '+str(title or ''))
 candidates=[]
 for name,rule in snapshot['rules'].items():
  score=sum(1 for pattern in rule.get('patterns',[]) if _norm(pattern) and _norm(pattern) in haystack)
  if score: candidates.append((score,name,rule))
 if not candidates:
  return {'status':'UNKNOWN_CATEGORY','errors':['No fee category matched'],'expected_fee':None,'rate':None}
 _,name,rule=sorted(candidates,key=lambda x:(-x[0],x[1]))[0]
 rate=float(rule.get('rate',0)); minimum=float(rule.get('minimum_fee',0) or 0); threshold=rule.get('threshold')
 if threshold is not None and price>float(threshold):
  fee=float(threshold)*rate+(price-float(threshold))*float(rule.get('above_threshold_rate',rate))
 else:
  fee=price*rate
 fee=max(fee,minimum)
 return {'status':'RESOLVED','category':name,'rate':rate,'minimum_fee':minimum,'threshold':threshold,'expected_fee':round(fee,2),'source_url':snapshot.get('source_url'),'captured_at':snapshot.get('captured_at'),'text_sha256':snapshot.get('text_sha256')}

def main(argv=None)->int:
 p=argparse.ArgumentParser(description='Resolve referral fee from official snapshot'); p.add_argument('--snapshot',type=Path,required=True); p.add_argument('--price',type=float,required=True); p.add_argument('--category',nargs='*',default=[]); p.add_argument('--title',default=''); p.add_argument('--output',type=Path,required=True); a=p.parse_args(argv); snap=json.loads(a.snapshot.read_text()); r=resolve_referral_fee(a.price,a.category,a.title,snap); a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n'); print(a.output); return 0 if r['status']=='RESOLVED' else 2
if __name__=='__main__': raise SystemExit(main())
