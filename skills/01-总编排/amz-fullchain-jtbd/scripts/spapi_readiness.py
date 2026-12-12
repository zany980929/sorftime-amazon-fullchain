#!/usr/bin/env python3
"""Assess read-only Amazon SP-API / report-import readiness without writing data."""
from __future__ import annotations
import argparse,json,os
from pathlib import Path

def assess_spapi_readiness(env:dict)->dict:
 connector=str(env.get('SPAPI_CONNECTOR_URL','')).strip()
 auth=str(env.get('SPAPI_AUTH_READY','')).strip().lower() in {'1','true','yes'}
 export_dir=str(env.get('SPAPI_REPORT_EXPORT_DIR','')).strip()
 if connector and auth:
  status='READY'; mode='READ_ONLY'; reason='Official Selling Partner connector configured; write actions remain prohibited.'
 elif export_dir:
  status='PARTIAL'; mode='REPORT_IMPORT'; reason='Only Seller Central report exports are available; live SP-API is not configured.'
 else:
  status='BLOCKED'; mode='NONE'; reason='No SP-API connector or report export directory configured.'
 return {'status':status,'mode':mode,'reason':reason,'allowed_operations':['read_reports','read_listings','read_analytics','read_inventory'] if status!='BLOCKED' else [],'blocked_operations':['price_write','listing_write','inventory_write','refund_write','shipment_write'],'connector_url':connector or None,'report_export_dir':export_dir or None}

def main(argv=None)->int:
 p=argparse.ArgumentParser(description='Read-only SP-API readiness'); p.add_argument('--output',type=Path); a=p.parse_args(argv); result=assess_spapi_readiness(dict(os.environ)); text=json.dumps(result,ensure_ascii=False,indent=2); print(text); 
 if a.output: a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(text+'\n',encoding='utf-8')
 return 0
if __name__=='__main__': raise SystemExit(main())
