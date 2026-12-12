#!/usr/bin/env python3
"""Mine Amazon Q&A / Alexa questions into listing and A+ improvements."""
from __future__ import annotations
import argparse,csv,io,json,re
from collections import Counter,defaultdict
from pathlib import Path

THEMES={
 'compatibility':['compatible','work with','google calendar','outlook','ios','android','alexa','alexa+','ifttt'],
 'setup_app':['set up','setup','wifi','wi-fi','app','pair','connect','account','bluetooth','install app'],
 'installation':['mount','wall mount','stand','hang','screw','drill','tabletop','desk'],
 'battery_power':['battery','charging','charge','power','adapter','cord','plug'],
 'performance':['slow','lag','freeze','responsive','update','sync','refresh'],
 'size_display':['size','inch','screen','display','bright','resolution','glare'],
 'cleaning':['clean','dust','wipe','wash'],
 'warranty_support':['warranty','support','replace','replacement','return','refund','broken'],
 'price_value':['price','worth','cost','expensive','cheap'],
 'gifting':['gift','present','christmas','birthday'],
}

def _norm(q): return ' '.join(str(q or '').lower().split())
def mine_questions(items:list[dict])->dict:
    normalized=[]; theme_questions=defaultdict(list); unanswered=[]
    for i,item in enumerate(items):
        q=str(item.get('question') or item.get('title') or '').strip()
        if not q: continue
        text=_norm(q); themes=[name for name,terms in THEMES.items() if any(term in text for term in terms)]
        if not themes: themes=['other']
        row={'question_id':str(item.get('question_id') or item.get('id') or f'q{i+1}'),'question':q,'answer_count':int(item.get('answer_count') or 0),'votes':int(item.get('votes') or item.get('score') or 0),'source':str(item.get('source') or 'unknown'),'answered':bool(item.get('answered',int(item.get('answer_count') or 0)>0)),'themes':themes}
        normalized.append(row)
        for t in themes: theme_questions[t].append(row)
        if not row['answered']: unanswered.append(row)
    themes=[]
    for name,rows in sorted(theme_questions.items(),key=lambda kv:(-len(kv[1]),kv[0])):
        themes.append({'theme':name,'count':len(rows),'unanswered':sum(1 for r in rows if not r['answered']),'votes':sum(r['votes'] for r in rows),'sample_questions':[r['question'] for r in sorted(rows,key=lambda x:x['votes'],reverse=True)[:3]]})
    feedback={'bullet_candidates':[f'Clarify {t["theme"]}: '+t['sample_questions'][0] for t in themes if t['theme']!='other'][:6],
              'a_plus_candidates':[f'Create an A+ module answering {t["theme"]} concerns.' for t in themes if t['theme']!='other'][:5],
              'backend_keyword_candidates':sorted(set(word for t in themes for q in t['sample_questions'] for word in re.findall(r'[a-z0-9]+',q.lower()) if len(word)>3))[:20]}
    result={'summary':{'total':len(normalized),'unanswered':len(unanswered),'themes':len(themes)},'themes':themes,'unanswered':unanswered,'questions':normalized,'listing_feedback':feedback,'evidence_status':'READY' if normalized else 'BLOCKED'}
    if not normalized:
        result['missing_reason']='No Amazon Q&A or Ask Alexa question records were supplied.'
    return result

def parse(path:Path):
    if path.suffix.lower()=='.json': return json.loads(path.read_text(encoding='utf-8'))
    return list(csv.DictReader(io.StringIO(path.read_text(encoding='utf-8-sig'))))
def main(argv=None)->int:
    p=argparse.ArgumentParser(description='Amazon Q&A intent miner'); p.add_argument('--input',type=Path,required=True); p.add_argument('--output',type=Path,required=True); a=p.parse_args(argv)
    result=mine_questions(parse(a.input)); a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); print(a.output); return 0
if __name__=='__main__': raise SystemExit(main())
