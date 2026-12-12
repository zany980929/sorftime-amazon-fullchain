#!/usr/bin/env python3
"""Amazon listing compliance auditor layered on the official policy snapshot."""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path
from typing import Any

SCRIPT_DIR=Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path: sys.path.insert(0,str(SCRIPT_DIR))
from listing_policy import validate_snapshot

DEFAULT_PROHIBITED_PATTERNS=[
    'free shipping','best seller','bestseller','amazon\'s choice','fda approved','cure disease',
    'treat disease','money back guarantee','100% safe','no risk','#1 best','phone number',
]
DEFAULT_REQUIRED_ATTRIBUTES=['brand','model_number','dimensions','material']
RISK_TERMS={
    'battery':['battery','rechargeable','lithium'],
    'electronics':['electronic','wifi','bluetooth','touch screen','display','charger'],
    'food_contact':['food contact','cup','mug','bottle','plate'],
}

def _norm(v:Any)->str: return ' '.join(str(v or '').lower().split())
def _unique(values):
    out=[]; seen=set()
    for v in values:
        s=str(v or '').strip()
        if s and s not in seen: seen.add(s); out.append(s)
    return out

def _contains_url_or_contact(text:str)->list[str]:
    hits=[]
    if re.search(r'https?://|www\.',text,re.I): hits.append('url')
    if re.search(r'[\w.+-]+@[\w.-]+\.[a-z]{2,}',text,re.I): hits.append('email')
    if re.search(r'\+?\d[\d\s().-]{7,}\d',text): hits.append('phone')
    return hits

def audit_listing_compliance(listing:dict,snapshot:dict,profile:dict|None=None,max_age_hours:int=168)->dict:
    profile=profile or {}
    errors=validate_snapshot(snapshot,max_age_hours)
    if errors:
        return {'status':'BLOCKED','violations':[],'warnings':[],'snapshot_errors':errors,'route':'amz-listing-creator'}
    title=str(listing.get('title',''))
    bullets=[str(x) for x in listing.get('bullets',[])]
    description=str(listing.get('description',''))
    claims=[str(x) for x in listing.get('claims',[])]
    attributes=listing.get('attributes') if isinstance(listing.get('attributes'),dict) else {}
    text='\n'.join([title,*bullets,description,*claims,*[str(v) for v in attributes.values()]])
    lower=_norm(text)
    rules=snapshot.get('rules') or {}
    prohibited=_unique([*(rules.get('claims',{}).get('forbidden_patterns',[]) or []),*DEFAULT_PROHIBITED_PATTERNS,
                        *(profile.get('forbidden_claims',[]) or [])])
    violations=[]; warnings=[]
    for pattern in prohibited:
        if _norm(pattern) and _norm(pattern) in lower:
            violations.append({'code':'prohibited_claim','message':f'Listing contains prohibited or unsupported claim: {pattern}','rule':'claims.forbidden_patterns'})
    contact_hits=_contains_url_or_contact(text)
    if contact_hits:
        violations.append({'code':'prohibited_content','message':'Listing contains URL/contact information: '+', '.join(contact_hits),'rule':'G200390640'})
    max_title=int(rules.get('title',{}).get('max_chars',75) or 75)
    if len(title)>max_title:
        violations.append({'code':'title_too_long','message':f'Title has {len(title)} chars; max {max_title}','rule':'title.max_chars'})
    max_bullet=int(rules.get('bullets',{}).get('max_chars_each',125) or 125)
    for index,bullet in enumerate(bullets,1):
        if len(bullet)>max_bullet:
            violations.append({'code':'bullet_too_long','message':f'Bullet {index} has {len(bullet)} chars; max {max_bullet}','rule':'bullets.max_chars_each'})
        if len(bullet.strip())<10 or not re.search(r'[A-Za-z]',bullet):
            violations.append({'code':'bullet_content_insufficient','message':f'Bullet {index} is placeholder or has insufficient descriptive content','rule':'bullets.content_quality'})
    required=_unique((profile.get('required_attributes') or DEFAULT_REQUIRED_ATTRIBUTES))
    for attr in required:
        value=attributes.get(attr)
        if value is None or str(value).strip()=='':
            violations.append({'code':'missing_attribute','message':f'Required attribute missing: {attr}','rule':'listing_profile.required_attributes'})
    image_count=int(listing.get('image_count',0) or 0)
    recommended=int(rules.get('images',{}).get('recommended_count',6) or 6)
    if image_count<1:
        violations.append({'code':'missing_main_image','message':'No main image supplied','rule':'images.min_count'})
    elif image_count<recommended:
        warnings.append({'code':'image_count_below_recommended','message':f'{image_count} images supplied; Amazon recommends at least {recommended}','rule':'images.recommended_count'})
    if len(bullets)<5:
        warnings.append({'code':'fewer_than_five_bullets','message':f'{len(bullets)} bullets supplied; five is the normal conversion baseline','rule':'conversion_checklist'})
    if listing.get('main_image_background') not in (None,'white'):
        violations.append({'code':'invalid_main_background','message':'Main image is not marked as white background','rule':'images.main_background'})
    product_type=_norm(listing.get('product_type') or profile.get('product_type') or '')
    detected_risks=[name for name,terms in RISK_TERMS.items() if any(term in lower or term in product_type for term in terms)]
    for risk in detected_risks:
        warnings.append({'code':'category_risk','message':f'High-risk category signal detected: {risk}; verify category-specific policy and evidence','rule':'category_profile'})
    status='FAIL' if violations else ('PASS_WITH_WARNINGS' if warnings else 'PASS')
    return {'status':status,'violations':violations,'warnings':warnings,'snapshot_errors':[], 'detected_risks':detected_risks,'route':'amz-listing-creator','checked_at':snapshot.get('captured_at'),'source_urls':[s.get('url') for s in snapshot.get('sources',[])]}

def main(argv=None)->int:
    p=argparse.ArgumentParser(description='Amazon listing compliance auditor')
    sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('audit'); a.add_argument('--snapshot',type=Path,required=True); a.add_argument('--listing',type=Path,required=True); a.add_argument('--profile',type=Path); a.add_argument('--output',type=Path,required=True); a.add_argument('--max-age-hours',type=int,default=168)
    args=p.parse_args(argv)
    snapshot=json.loads(args.snapshot.read_text(encoding='utf-8')); listing=json.loads(args.listing.read_text(encoding='utf-8')); profile=json.loads(args.profile.read_text(encoding='utf-8')) if args.profile else {}
    result=audit_listing_compliance(listing,snapshot,profile,args.max_age_hours); args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(args.output); return 0 if result['status'] in {'PASS','PASS_WITH_WARNINGS'} else 2
if __name__=='__main__': raise SystemExit(main())
