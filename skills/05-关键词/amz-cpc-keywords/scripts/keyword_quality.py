#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations
import argparse,json,re
from collections import Counter
from pathlib import Path

PROFILES=Path(__file__).resolve().parent.parent/'references'/'keyword-profiles.json'

def load_profiles(): return json.loads(PROFILES.read_text(encoding='utf-8'))

def _tokens(k): return [x for x in re.findall(r'[a-z0-9]+',str(k or '').lower()) if x]

def _profile(profile: str) -> tuple[str, dict, bool]:
    profiles=load_profiles()
    if profile in profiles:
        return profile, profiles[profile], True
    return 'generic', profiles['generic'], False


def classify_keyword(keyword: str, profile: str='generic', search_volume: int|float|None=None) -> str:
    profiles=load_profiles(); _, p, _ = _profile(profile)
    text=' '.join(_tokens(keyword))
    if any(' '.join(_tokens(term)) in text for term in p.get('pain_terms',[])): return '痛点词'
    if any(' '.join(_tokens(term)) in text for term in p.get('scene_terms',[])): return '场景词'
    if any(' '.join(_tokens(term)) in text for term in p.get('category_terms',[])) and len(_tokens(keyword))<=3: return '核心词'
    if len(_tokens(keyword))>=3: return '长尾词'
    if search_volume is not None and float(search_volume)>=10000: return '核心词'
    return '长尾词'

def validate_word_bank(items: list[dict], profile: str='generic', min_per_category: int=200) -> dict:
    effective_profile, _, configured = _profile(profile)
    counts=Counter()
    rows=[]
    seen=set()
    duplicates_removed=0
    warnings=[]
    if not configured:
        warnings.append(f'未配置词表 profile={profile}，已降级使用 generic；报告必须标注')
    if not isinstance(items, list):
        return {'profile':profile,'effective_profile':effective_profile,'profile_configured':configured,'counts':{},'missing':{},'status':'BLOCKED','warnings':['items_must_be_list'],'rows':[],'duplicates_removed':0}
    for item in items:
        if not isinstance(item, dict):
            continue
        kw=str(item.get('keyword') or item.get('Keyword') or '').strip()
        if not kw:
            continue
        key=' '.join(kw.lower().split())
        if key in seen:
            duplicates_removed += 1
            continue
        seen.add(key)
        vol=item.get('search_volume_30d',item.get('search_volume',item.get('MonthlySearchVolume')))
        cat=classify_keyword(kw,effective_profile,vol); counts[cat]+=1; rows.append({'keyword':kw,'category':cat,'search_volume':vol})
    missing={c:max(0,min_per_category-counts.get(c,0)) for c in ['核心词','长尾词','场景词','痛点词']}
    warnings.extend(f'{c} 词数不足：{counts.get(c,0)}/{min_per_category}' for c,v in missing.items() if v)
    return {'profile':profile,'effective_profile':effective_profile,'profile_configured':configured,'counts':dict(counts),'missing':missing,'status':'DEGRADED' if warnings else 'READY','warnings':warnings,'rows':rows,'duplicates_removed':duplicates_removed}

def main():
 p=argparse.ArgumentParser(); p.add_argument('--input',type=Path,required=True); p.add_argument('--profile',default='generic'); p.add_argument('--min-per-category',type=int,default=200); p.add_argument('--output',type=Path); a=p.parse_args(); data=json.loads(a.input.read_text(encoding='utf-8')); rows=data.get('items',data) if isinstance(data,dict) else data; r=validate_word_bank(rows,a.profile,a.min_per_category); payload=json.dumps(r,ensure_ascii=False,indent=2); (a.output.parent.mkdir(parents=True,exist_ok=True),a.output.write_text(payload+'\n',encoding='utf-8')) if a.output else print(payload); return 0 if r['status']=='READY' else 2
if __name__=='__main__': raise SystemExit(main())
