#!/usr/bin/env python3
"""Bounded joint retrieval; keep hypotheses and source-linked mathematics separate."""
import argparse, json, sys
from pathlib import Path
import creative_knowledge as knowledge
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'intuition-v8/scripts'))
import intuition

def retrieve(query, tags='', limit=4):
    if not query.strip() or not 1<=limit<=10: raise ValueError('nonempty query and limit 1..10 required')
    cards,sources=knowledge.load(); knowledge.check(cards,sources)
    hits=knowledge.search(cards,tags.split(','),query,limit=limit)
    return {'status':'hypotheses_only','diagnosis':intuition.diagnose(query,limit), 'knowledge':{'cards':hits,'sources':{s:sources[s] for s in sorted({s for c in hits for s in c['source_ids']})}},'next':'select a discriminating probe, check assumptions, and record actual before/after evidence; follow the v6 direct editing rule when MCP is available','warning':'No hypothesis or crease pattern was verified by this lookup. Scores are relevance, not confidence.'}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('query');p.add_argument('--tags',default='');p.add_argument('--limit',type=int,default=4);a=p.parse_args()
    try: result=retrieve(a.query,a.tags,a.limit)
    except ValueError as e:p.error(str(e))
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
