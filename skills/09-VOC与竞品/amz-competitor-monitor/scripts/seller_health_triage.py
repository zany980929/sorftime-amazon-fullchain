#!/usr/bin/env python3
"""Read-only seller listing health triage and routing."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
SCRIPT_DIR=Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path: sys.path.insert(0,str(SCRIPT_DIR))
from catalog_identity import detect_catalog_identity

def triage_health(signals:dict)->dict:
    required=['listing_status','buybox_status','in_stock','search_visible']
    missing=[k for k in required if k not in signals or signals[k] in (None,'')]
    status=str(signals.get('listing_status') or 'UNKNOWN').upper()
    buybox=str(signals.get('buybox_status') or 'UNKNOWN').upper()
    policy=(signals.get('account_health') or {}).get('policy_warnings',0) or 0
    blocked=[]
    if status=='SUPPRESSED':
        result,route,reason,steps='SUPPRESSED','amz-listing-creator','Listing is suppressed','Open Listing troubleshooter; inspect suppression reasons; draft fixes for human approval.'
        blocked=['ad_scale','new_inventory']
    elif str(signals.get('catalog_identity_status') or 'UNKNOWN').upper()=='MISMATCH':
        result,route,reason,steps='LISTING_IDENTITY_RISK','amz-listing-creator','Listing title/product identity conflicts with review or catalog signals','Open a catalog identity review: compare title, bullets, variation theme, review topics and historical listing date; draft corrections for human approval.'
        blocked=['catalog_review','ad_scale','listing_write']
    elif int(policy)>0:
        result,route,reason,steps='ACCOUNT_RISK','amz-listing-creator','Account/policy warnings require review','Review policy warnings and prepare evidence; do not edit or appeal without human confirmation.'
        blocked=['ad_scale','listing_write']
    elif missing:
        result,route,reason,steps='DATA_INCOMPLETE','amz-competitor-monitor',f'Missing signals: {", ".join(missing)}','Collect public listing status, Buy Box, stock and search visibility before diagnosis.'
        blocked=['decision']
    elif buybox=='LOST':
        result,route,reason,steps='BUYABILITY_RISK','amz-competitor-monitor','Buy Box is lost','Check price, seller eligibility, fulfillment and offer completeness; draft only.'
        blocked=['ad_scale']
    elif signals.get('in_stock') is False:
        result,route,reason,steps='INVENTORY_RISK','amz-supply-chain','Listing is out of stock','Review days of supply and inbound plan; avoid ad spend until stock recovers.'
        blocked=['ad_scale']
    elif signals.get('search_visible') is False:
        result,route,reason,steps='SEARCHABILITY_RISK','amz-listing-creator','Listing is not visible in controlled search','Check indexation, title/topic relevance and suppressed search terms; do not increase ads first.'
        blocked=['ad_scale']
    else:
        result,route,reason,steps='HEALTHY','amz-competitor-monitor','Core public signals are healthy','Continue monitoring price, Buy Box, rank and reviews.'
    return {'status':result,'route':route,'reason':reason,'recommended_steps':steps,'missing_fields':missing,'blocked_actions':blocked,'write_mode':'READ_ONLY','catalog_identity':signals.get('catalog_identity'),'source_quality':'PUBLIC_OR_USER_SUPPLIED' if missing else 'SIGNALS_SUPPLIED'}

def main(argv=None)->int:
    p=argparse.ArgumentParser(description='Seller health triage')
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--product',type=Path)
    p.add_argument('--voice',type=Path)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(argv)
    data=json.loads(a.input.read_text(encoding='utf-8'))
    if a.product and a.voice:
        product=json.loads(a.product.read_text(encoding='utf-8'))
        voice=json.loads(a.voice.read_text(encoding='utf-8'))
        if isinstance(product.get('Data'),dict): product=product['Data']
        if isinstance(voice.get('Data'),dict): voice=voice['Data']
        identity=detect_catalog_identity(product,voice)
        data['catalog_identity_status']=identity['status']
        data['catalog_identity']=identity
    result=triage_health(data)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(a.output)
    return 0

if __name__=='__main__': raise SystemExit(main())
