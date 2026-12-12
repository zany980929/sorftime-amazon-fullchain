#!/usr/bin/env python3
"""Search Term Report optimizer with deterministic bucket rules."""
from __future__ import annotations
import argparse,csv,io,json,math,re
from collections import Counter,defaultdict
from pathlib import Path
from typing import Any

STOP={'a','an','and','for','the','to','with','of','in','on','by'}

def _num(v,default=0.0)->float:
    try: return float(str(v).replace(',','').replace('$','').replace('%','').strip())
    except: return default

def _truth(v)->bool: return str(v).strip().lower() in {'1','true','yes','y'}
def _tokens(text:str)->list[str]: return [x for x in re.findall(r'[a-z0-9]+',text.lower()) if x not in STOP]
def _root(text:str)->str:
    t=_tokens(text); return ' '.join(t[:2]) if len(t)>=2 else (t[0] if t else text.lower())

def _normalize(rows:list[dict])->list[dict]:
    out=[]
    for r in rows:
        term=str(r.get('search_term') or r.get('term') or '').strip()
        if not term: continue
        out.append({'search_term':term,'impressions':int(_num(r.get('impressions'))),'clicks':int(_num(r.get('clicks'))),'orders':int(_num(r.get('orders'))),'spend':_num(r.get('spend')),'sales':_num(r.get('sales')),'existing_exact':_truth(r.get('existing_exact')),'campaign':str(r.get('campaign','')),'ad_group':str(r.get('ad_group',''))})
    return out

def optimize_search_terms(rows:list[dict],target_acos:float,baseline_cvr:float,min_clicks_negative:int=10,min_root_clicks:int=25)->dict:
    items=_normalize(rows)
    for r in items:
        r['acos']=r['spend']/r['sales'] if r['sales']>0 else None
        r['cvr']=r['orders']/r['clicks'] if r['clicks']>0 else None
    clusters=defaultdict(list)
    for r in items:
        clusters[_root(r['search_term'])].append(r)
    negative_phrases=[]
    for root,group in clusters.items():
        clicks=sum(x['clicks'] for x in group); orders=sum(x['orders'] for x in group)
        if clicks>=min_root_clicks and orders<=1:
            negative_phrases.append({'root':root,'clicks':clicks,'orders':orders,'terms':[x['search_term'] for x in group]})
    phrase_terms={t for g in negative_phrases for t in g['terms']}
    negative_exact=[]; already=set()
    for r in items:
        if r['search_term'] not in phrase_terms and r['clicks']>=min_clicks_negative and r['orders']==0:
            negative_exact.append(r); already.add(r['search_term'])
    exact_harvest=[]; hero_scale=[]
    for r in items:
        if r['search_term'] in already or r['search_term'] in phrase_terms: continue
        acos=r['acos']
        if r['orders']>=2 and acos is not None and acos<target_acos and not r['existing_exact']:
            exact_harvest.append(r); continue
        if r['impressions']>=1000 and r['cvr'] is not None and r['cvr']>=baseline_cvr*1.5 and acos is not None and acos<target_acos:
            hero_scale.append(r)
    summary={'rows':len(items),'negative_exact':len(negative_exact),'negative_phrase':len(negative_phrases),'exact_harvest':len(exact_harvest),'hero_scale':len(hero_scale),'wasted_spend':round(sum(x['spend'] for x in negative_exact),2),'target_acos':target_acos,'baseline_cvr':baseline_cvr}
    cross=set()
    if exact_harvest or hero_scale:
        cross.update({'marketing_budget','listing_compliance','customer_question_mining'})
    if negative_phrases or negative_exact: cross.add('listing_compliance')
    return {'summary':summary,'negative_exact':negative_exact,'negative_phrases':negative_phrases,'exact_harvest':exact_harvest,'hero_scale':hero_scale,'left_alone':[r for r in items if r['search_term'] not in already and r['search_term'] not in phrase_terms and r not in exact_harvest and r not in hero_scale],'cross_module_actions':sorted(cross),'evidence_status':'PROVISIONAL' if items else 'BLOCKED'}

def parse_input(path:Path)->list[dict]:
    if path.suffix.lower()=='.json': return json.loads(path.read_text(encoding='utf-8'))
    text=path.read_text(encoding='utf-8-sig'); return list(csv.DictReader(io.StringIO(text)))

def write_bulk_csv(result:dict,path:Path)->None:
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f); w.writerow(['bucket','search_term','root','impressions','clicks','orders','spend','sales','acos','cvr','recommendation'])
        for row in result['negative_exact']: w.writerow(['negative_exact',row['search_term'],'','','','','','','','','Add Negative Exact'])
        for row in result['negative_phrases']: w.writerow(['negative_phrase','|'.join(row['terms']),row['root'],row['clicks'],row['orders'],'','','','','','Add root as Negative Phrase'])
        for row in result['exact_harvest']: w.writerow(['exact_harvest',row['search_term'],'','','','','','',row['acos'] or '',row['cvr'] or '','Create exact-match campaign'])
        for row in result['hero_scale']: w.writerow(['hero_scale',row['search_term'],'','','','','','',row['acos'] or '',row['cvr'] or '','Increase bid +20% and monitor'])

def main(argv=None)->int:
    p=argparse.ArgumentParser(description='Search Term Report optimizer'); p.add_argument('--input',type=Path,required=True); p.add_argument('--target-acos',type=float,required=True); p.add_argument('--baseline-cvr',type=float,required=True); p.add_argument('--min-clicks-negative',type=int,default=10); p.add_argument('--min-root-clicks',type=int,default=25); p.add_argument('--output',type=Path,required=True); p.add_argument('--bulk-csv',type=Path)
    a=p.parse_args(argv); r=optimize_search_terms(parse_input(a.input),a.target_acos,a.baseline_cvr,a.min_clicks_negative,a.min_root_clicks); a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if a.bulk_csv: write_bulk_csv(r,a.bulk_csv)
    print(a.output); return 0
if __name__=='__main__': raise SystemExit(main())
