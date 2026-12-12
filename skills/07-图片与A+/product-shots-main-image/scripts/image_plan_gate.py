#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations
import argparse,json,re
from pathlib import Path
PROFILES=Path(__file__).resolve().parent.parent/'references'/'image-category-profiles.json'
def load_profiles(): return json.loads(PROFILES.read_text(encoding='utf-8'))
def resolve_category(text: str) -> tuple[str,dict]:
 profiles=load_profiles(); low=str(text or '').lower()
 for name,p in profiles.items():
  if name!='general' and any(x.lower() in low for x in p.get('patterns',[])): return name,p
 return 'general',profiles['general']
def variation_required(variation_count, profile: dict) -> bool:
 try: count=int(variation_count)
 except Exception: count=0
 return count>1 and bool(profile.get('variant_module_default',True))
def validate_image_plan(plan: dict) -> list[str]:
 errors=[]; cat,profile=resolve_category(' '.join(str(x) for x in plan.get('category_path',[]))+' '+str(plan.get('title','')))
 count=plan.get('variation_count',0); modules=plan.get('modules',[]) or []
 if 'Variants' in modules and not variation_required(count,profile): errors.append('variants_module_not_required_for_single_or_missing_variant')
 if not modules: errors.append('modules_required')
 if count in (0,'0',None) and 'Variants' in modules: errors.append('single_variant_mode_must_skip_variants')
 return errors
def main():
 p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path);a=p.parse_args();d=json.loads(a.input.read_text(encoding='utf-8'));errors=validate_image_plan(d);payload={'status':'BLOCKED' if errors else 'READY','errors':errors,'category':resolve_category(' '.join(d.get('category_path',[]))+' '+d.get('title',''))[0]};out=json.dumps(payload,ensure_ascii=False,indent=2);(a.output.parent.mkdir(parents=True,exist_ok=True),a.output.write_text(out+'\n',encoding='utf-8')) if a.output else print(out);return 0 if not errors else 2
if __name__=='__main__':raise SystemExit(main())
