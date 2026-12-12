#!/usr/bin/env python3
"""FBA referral/FBA fee variance and reimbursement gap audit."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
SCRIPT_DIR=Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path: sys.path.insert(0,str(SCRIPT_DIR))
from fee_schedule import resolve_referral_fee

def _num(v,default=0.0):
    try: return float(v)
    except: return default

def audit_fees(data:dict,tolerance:float=0.50,fee_schedule:dict|None=None)->dict:
    findings=[]; warnings=[]
    price=_num(data.get('price')); actual_ref=_num(data.get('actual_referral_fee'))
    schedule_result=None
    if fee_schedule:
        schedule_result=resolve_referral_fee(price,data.get('category_path') or [],data.get('title') or '',fee_schedule)
        expected_ref=schedule_result.get('expected_fee') if schedule_result.get('status')=='RESOLVED' else None
    else:
        rate=_num(data.get('expected_referral_rate')); expected_ref=round(price*rate,2)
    expected_ref=expected_ref or 0.0
    if actual_ref and expected_ref and abs(actual_ref-expected_ref)>tolerance:
        findings.append({'code':'referral_fee_variance','expected':expected_ref,'actual':actual_ref,'variance':round(actual_ref-expected_ref,2),'message':'Referral fee differs from expected rate.'})
    expected_fba=_num(data.get('expected_fba_fee')); actual_fba=_num(data.get('actual_fba_fee'))
    if expected_fba and actual_fba and abs(actual_fba-expected_fba)>tolerance:
        findings.append({'code':'fba_fee_variance','expected':expected_fba,'actual':actual_fba,'variance':round(actual_fba-expected_fba,2),'message':'FBA fee differs from expected fee.'})
    reimbursements={str(x.get('event_id')):_num(x.get('amount')) for x in data.get('reimbursements',[]) or []}
    for event in data.get('inventory_events',[]) or []:
        if str(event.get('type','')).lower() not in {'lost','damaged','missing'}:
            continue
        event_id=str(event.get('event_id','')); expected=round(_num(event.get('units'))*_num(event.get('unit_value')),2); actual=round(reimbursements.get(event_id,0),2)
        if actual+tolerance<expected:
            findings.append({'code':'missing_reimbursement','event_id':event_id,'expected':expected,'reimbursed':actual,'gap':round(expected-actual,2),'message':'Potential unreimbursed inventory event.'})
    if not data.get('fee_report_source') or not data.get('inventory_report_source'):
        warnings.append({'code':'private_reports_missing','message':'Fee/inventory source reports were not supplied; result is provisional.'})
    if fee_schedule and (not schedule_result or schedule_result.get('status')!='RESOLVED'):
        status='BLOCKED'
    else:
        status='REVIEW_REQUIRED' if findings else ('PASS_WITH_WARNINGS' if warnings else 'PASS')
    return {'status':status,'findings':findings,'warnings':warnings,'fee_schedule':schedule_result,'expected_referral_fee':expected_ref,'actual_referral_fee':actual_ref,'expected_fba_fee':expected_fba,'actual_fba_fee':actual_fba,'evidence_status':'PROVISIONAL' if warnings else 'READY','write_mode':'READ_ONLY'}

def main(argv=None)->int:
    p=argparse.ArgumentParser(description='FBA fee and reimbursement audit'); p.add_argument('--input',type=Path,required=True); p.add_argument('--output',type=Path,required=True); p.add_argument('--schedule',type=Path); p.add_argument('--tolerance',type=float,default=0.5); a=p.parse_args(argv); data=json.loads(a.input.read_text(encoding='utf-8')); schedule=json.loads(a.schedule.read_text(encoding='utf-8')) if a.schedule else None; result=audit_fees(data,a.tolerance,schedule); a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); print(a.output); return 0
if __name__=='__main__': raise SystemExit(main())
