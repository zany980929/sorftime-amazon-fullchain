#!/usr/bin/env python3
"""Detect product identity conflict between catalog metadata and review voice."""
from __future__ import annotations
import argparse,json,re
from pathlib import Path

CONCEPTS={
 'calendar':['calendar','schedule','scheduling','chore','meal plan','planner','family organizer'],
 'frame':['picture frame','photo frame','digital frame','digital picture frame','photos','elderly'],
 'mug':['mug','coffee','heated mug'],
 'bottle':['bottle','tumbler','drinkware'],
}
def _norm(v): return ' '.join(str(v or '').lower().split())
def _terms(text):
 found=[]
 for concept,terms in CONCEPTS.items():
  if any(term in text for term in terms): found.append(concept)
 return found

def detect_catalog_identity(product:dict,voice:dict,title:str='',product_type:str='')->dict:
 catalog_text=_norm(' '.join([title,product.get('Title',''),product_type,product.get('ProductType','')]))
 voice_text=_norm(' '.join([voice.get('CustomerSay','')]+[d.get('Content','') for d in voice.get('Details',[]) if isinstance(d,dict)]))
 catalog_terms=_terms(catalog_text); voice_terms=_terms(voice_text)
 overlap=set(catalog_terms)&set(voice_terms)
 if not voice_terms or not catalog_terms:
  status='UNKNOWN'; reason='Insufficient concept terms in catalog or voice text.'
 elif overlap:
  status='MATCH'; reason='Review voice overlaps the catalog product concept.'
 else:
  status='MISMATCH'; reason='Review voice describes a different product concept from the catalog title/type.'
 return {'status':status,'catalog_terms':catalog_terms,'voice_terms':voice_terms,'overlap_terms':sorted(overlap),'reason':reason,'evidence':'catalog_title_product_type_vs_customers_say'}

def main(argv=None)->int:
 p=argparse.ArgumentParser(description='Catalog identity detector'); p.add_argument('--product',type=Path,required=True); p.add_argument('--voice',type=Path,required=True); p.add_argument('--output',type=Path,required=True); a=p.parse_args(argv)
 product=json.loads(a.product.read_text(encoding='utf-8')); voice=json.loads(a.voice.read_text())
 if isinstance(product.get('Data'),dict): product=product['Data']
 if isinstance(voice.get('Data'),dict): voice=voice['Data']
 result=detect_catalog_identity(product,voice); a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n'); print(a.output); return 0
if __name__=='__main__': raise SystemExit(main())
