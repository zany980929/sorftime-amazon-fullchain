#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Derive seller, developer and product-manager views from one evidence bundle."""
from __future__ import annotations
import argparse,html,json
from pathlib import Path
from typing import Any

def build_role_views(opportunities: list[dict], ad_decision: dict, product_context: dict | None = None) -> dict:
    product_context = product_context or {}
    seller_actions = [a for a in ad_decision.get('actions', []) if a.get('action_type') not in {'collect_data','collect_rank_data','refresh_data','resolve_metrics','set_target_acos','set_breakeven_acos','set_budget','set_stage','set_business_profile','check_inventory'}]
    seller = {
        'product_context': product_context,
        'ad_status': ad_decision.get('status'),
        'action_queue': seller_actions,
        'opportunity_shortlist': [o for o in opportunities if o.get('views',{}).get('seller') and o.get('decision') in {'SAMPLE','EXPLORE'}],
        'weekly_focus': ['确认库存和预算边界','处理高花费零单词','监测核心词自然位','只对有证据的动作开样'],
    }
    developer = {
        'product_context': product_context,
        'product_opportunities': [o for o in opportunities if o.get('views',{}).get('developer')],
        'validation_queue': [{'opportunity_id':o.get('opportunity_id'),'feature':o.get('feature'),'supplier_questions':o.get('supplier_questions',[]),'patent_questions':o.get('patent_questions',[]),'sample_tests':o.get('sample_tests',[]),'evidence_level':o.get('evidence_level')} for o in opportunities],
        'rule': '没有 observed 证据、样品和供应链确认，不进入大货',
    }
    blocked = ad_decision.get('status') == 'BLOCKED' or any(o.get('decision') == 'HOLD' for o in opportunities)
    product_manager = {
        'product_context': product_context,
        'decision_actions': [o for o in opportunities if o.get('views',{}).get('product_manager')],
        'ad_status': ad_decision.get('status'),
        'can_claim_go': False,
        'blocked': blocked,
        'reason': '存在数据/专利/供应链/证据缺口或广告数据阻断；不得把动作机会当成商业Go' if blocked else '仍需完成市场、专利、供应链和利润闸门',
        'next_gate': ['Amazon 需求', '供应链规格', '专利/外观', '四层利润', '广告实盘'],
    }
    return {'seller':seller,'developer':developer,'product_manager':product_manager}

def render_role_html(views: dict) -> str:
    def esc(x): return html.escape(str(x if x is not None else ''))
    def cards(name, items, title):
        return f"<h2>{title}</h2>" + ''.join(f"<div class='card'><b>{esc(x.get('opportunity_id',''))}</b> {esc(x.get('product_hypothesis') or x.get('action') or x.get('title',''))}<p>{esc(x.get('mechanism') or x.get('reason',''))}</p></div>" for x in items)
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>Role Views</title><style>body{{font:15px/1.7 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;max-width:1100px;margin:30px auto;padding:0 18px;background:#f6f8fc;color:#172033}}.card{{background:#fff;border:1px solid #e4eaf2;border-radius:12px;padding:14px;margin:10px 0}}h1,h2{{color:#15243b}}</style></head><body><h1>同一份证据，三种角色视图</h1>{cards('seller',views['seller'].get('action_queue',[]),'运营 / 卖家行动队列')}{cards('developer',views['developer'].get('product_opportunities',[]),'开发验证卡')}{cards('product_manager',views['product_manager'].get('decision_actions',[]),'产品经理决策备忘录')}<p>can_claim_go={{views['product_manager']['can_claim_go']}}</p></body></html>'''


def render_single_role_html(role: str, view: dict) -> str:
    import html
    title = {'seller':'运营 / 卖家行动队列','developer':'开发验证卡','product_manager':'产品经理决策备忘录'}.get(role, role)
    body = html.escape(json.dumps(view, ensure_ascii=False, indent=2))
    return f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{title}</title><style>body{{font:15px/1.7 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;max-width:1100px;margin:30px auto;padding:0 18px;background:#f6f8fc;color:#172033}}pre{{white-space:pre-wrap;background:#fff;border:1px solid #e4eaf2;border-radius:12px;padding:16px}}</style><h1>{title}</h1><pre>{body}</pre></html>'

def main(argv=None)->int:
 p=argparse.ArgumentParser(); p.add_argument('--opportunities',type=Path,required=True); p.add_argument('--ad-decision',type=Path,required=True); p.add_argument('--product-context',type=Path); p.add_argument('--output-dir',type=Path,required=True); a=p.parse_args()
 out=a.output_dir; out.mkdir(parents=True,exist_ok=True)
 opp=json.loads(a.opportunities.read_text()); ad=json.loads(a.ad_decision.read_text()); ctx=json.loads(a.product_context.read_text()) if a.product_context else {}
 views=build_role_views(opp,ad,ctx)
 for role in ['seller','developer','product_manager']:
  (out/f'{role}.json').write_text(json.dumps(views[role],ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 (out/'role-views.html').write_text(render_role_html(views),encoding='utf-8')
 print(out/'role-views.html'); return 0
if __name__=='__main__': raise SystemExit(main())
