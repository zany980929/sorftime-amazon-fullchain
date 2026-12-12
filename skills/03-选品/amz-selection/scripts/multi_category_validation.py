#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Category coverage and supplied-case validation for the action/product chain."""
from __future__ import annotations
import argparse,importlib.util,json
from pathlib import Path
from typing import Any

HERE=Path(__file__).resolve().parent
SKILL=HERE.parent
ROOT=SKILL.parents[1]

def _load(name,path):
 spec=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(spec); assert spec.loader; spec.loader.exec_module(m); return m

category_pack=_load('category_pack_validation',HERE/'category_pack.py')
action_graph=_load('action_graph_validation',HERE/'action_graph.py')

def _load_json(path):
 if not path: return None
 p=Path(path)
 try: return json.loads(p.read_text(encoding='utf-8'))
 except Exception: return None

def validate_registry() -> dict:
 result=category_pack.validate_all(30)
 for key in category_pack.load_registry()['categories']:
  graph=category_pack.build_action_graph(key,30)
  errors=action_graph.validate_graph(graph)
  if errors:
   result['status']='BLOCKED'
   result['failed']=result.get('failed',0)+1
   result.setdefault('graph_errors',[]).append({'category':key,'errors':errors})
 result['schema_version']='amz-multi-category-coverage-v1'
 result['graph_contract']='PASS' if result.get('status')=='READY' else 'BLOCKED'
 return result

def validate_cases(cases: list[dict]) -> dict:
 rows=[]
 for case in cases:
  category=category_pack.resolve_category(case.get('category',''))
  pack=category_pack.build_category_pack(case.get('category',''),30)
  product=_load_json(case.get('product_detail'))
  graph=_load_json(case.get('action_graph'))
  graph_errors=action_graph.validate_graph(graph) if isinstance(graph,dict) else ['missing action_graph']
  product_ok=isinstance(product,dict) and bool(product.get('data') or product.get('asin') or product.get('title'))
  if product_ok and not graph_errors:
   status='PASS'
  elif product_ok:
   status='DEGRADED'
  else:
   status='BLOCKED'
  rows.append({'case_id':case.get('case_id'),'category':category['key'],'route':category['route'],'asin':case.get('asin'),'action_count':len(pack['actions']),'product_data':product_ok,'action_graph_errors':graph_errors,'status':status,'limits':'PASS only covers input data/action contract; not a commercial go'})
 return {'schema_version':'amz-multi-category-validation-v1','summary':{'total':len(rows),'pass':sum(x['status']=='PASS' for x in rows),'degraded':sum(x['status']=='DEGRADED' for x in rows),'blocked':sum(x['status']=='BLOCKED' for x in rows)},'cases':rows}

def main(argv=None)->int:
 p=argparse.ArgumentParser(); p.add_argument('--cases',type=Path); p.add_argument('--output',type=Path); p.add_argument('--registry-only',action='store_true'); a=p.parse_args()
 result=validate_registry() if a.registry_only else validate_cases(json.loads(a.cases.read_text()) if a.cases else [])
 text=json.dumps(result,ensure_ascii=False,indent=2)
 if a.output: a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(text+'\n',encoding='utf-8'); print(a.output)
 else: print(text)
 return 0 if result.get('status')!='BLOCKED' else 2
if __name__=='__main__': raise SystemExit(main())
