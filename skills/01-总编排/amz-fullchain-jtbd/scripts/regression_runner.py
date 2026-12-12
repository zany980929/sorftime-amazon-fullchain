#!/usr/bin/env python3
"""Run data-quality invariants over a product regression set."""
from __future__ import annotations
import argparse,json
from pathlib import Path

def check_product_case(case:dict)->dict:
 required=['asin','title','price','fba_fee','ratings','ratings_count','category_path','rank','image_count']
 missing=[k for k in required if case.get(k) in (None,'',[])]
 failures=[]
 if missing: failures.extend([f'missing:{k}' for k in missing])
 if not missing:
  if float(case['price'])<=0: failures.append('price_nonpositive')
  if float(case['fba_fee'])<0: failures.append('fba_fee_negative')
  if not 0<=float(case['ratings'])<=5: failures.append('rating_out_of_range')
  if int(case['ratings_count'])<0: failures.append('review_count_negative')
  if int(case['rank'])<=0: failures.append('rank_nonpositive')
  if int(case['image_count'])<1: failures.append('missing_image')
 return {'asin':case.get('asin'),'status':'PASS' if not failures else 'FAIL','missing_fields':missing,'failures':failures}

def run_regression(cases:list[dict])->dict:
 results=[check_product_case(case) for case in cases]
 return {'total':len(results),'passed':sum(r['status']=='PASS' for r in results),'failed':sum(r['status']=='FAIL' for r in results),'results':results}

def main(argv=None)->int:
 p=argparse.ArgumentParser(description='Product regression runner'); p.add_argument('--input',type=Path,required=True); p.add_argument('--output',type=Path,required=True); a=p.parse_args(argv); cases=json.loads(a.input.read_text()); result=run_regression(cases); a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n'); print(a.output); return 0 if result['failed']==0 else 2
if __name__=='__main__': raise SystemExit(main())
