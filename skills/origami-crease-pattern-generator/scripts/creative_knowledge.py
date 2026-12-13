#!/usr/bin/env python3
"""Retrieve bounded, source-linked origami knowledge. Not a proof or design solver."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'references' / 'knowledge'
KINDS = {'identity','theorem','algorithm','principle','heuristic','estimate','metric','example','tool'}

def load():
    cards = json.loads((ROOT/'catalog.json').read_text(encoding='utf-8'))
    sources = json.loads((ROOT/'sources.json').read_text(encoding='utf-8'))
    return cards, sources

def check(cards, sources):
    ids = set()
    fields = ['title','assumptions','formula_or_rule','design_action','verification_and_limits','chapter']
    for card in cards:
        if card['id'] in ids: raise ValueError('duplicate card ID: '+card['id'])
        ids.add(card['id'])
        if card['kind'] not in KINDS or not all(isinstance(card[f],str) and card[f].strip() for f in fields):
            raise ValueError('invalid card: '+card['id'])
        if not card['tags'] or not card['source_ids'] or any(s not in sources for s in card['source_ids']):
            raise ValueError('missing tags/sources: '+card['id'])
        if not (ROOT/card['chapter']).is_file(): raise ValueError('missing chapter: '+card['chapter'])
    for s in sources.values():
        if not s['url'].startswith('https://') or not s['review_scope']: raise ValueError('invalid source')
    return {'cards':len(cards),'sources':len(sources),'chapters':len({c['chapter'] for c in cards})}

def search(cards, tags=(), query='', kinds=(), limit=6):
    if not 1<=limit<=30: raise ValueError('limit must be 1..30')
    tags={t.casefold().strip() for t in tags if t.strip()}
    words=[x.casefold() for x in query.split() if x]
    if not tags and not words and not kinds: raise ValueError('specify tags, query, or kind')
    ranked=[]
    for c in cards:
        if kinds and c['kind'] not in kinds: continue
        tag_score=len(tags & set(t.casefold() for t in c['tags']))
        title=c['title'].casefold()
        body=' '.join(str(c[f]) for f in ('assumptions','formula_or_rule','design_action','verification_and_limits','tags')).casefold()
        text_score=sum(4 if w in title else 1 if w in body else 0 for w in words)
        score=3*tag_score+text_score
        if (tags or words) and score==0: continue
        ranked.append((-score,c['id'],c))
    return [c for _,_,c in sorted(ranked)[:limit]]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('check'); sub.add_parser('tags')
    s=sub.add_parser('search'); s.add_argument('--tags',default=''); s.add_argument('--query',default=''); s.add_argument('--kind',action='append',choices=sorted(KINDS),default=[]); s.add_argument('--limit',type=int,default=6)
    g=sub.add_parser('get'); g.add_argument('ids',nargs='+')
    a=p.parse_args(); cards,sources=load(); stats=check(cards,sources)
    if a.cmd=='check': result=stats
    elif a.cmd=='tags': result=sorted({t for c in cards for t in c['tags']})
    else:
        if a.cmd=='search': selected=search(cards,a.tags.split(','),a.query,a.kind,a.limit)
        else:
            mapping={c['id']:c for c in cards}; missing=set(a.ids)-mapping.keys()
            if missing: p.error('unknown IDs: '+','.join(sorted(missing)))
            selected=[mapping[i] for i in dict.fromkeys(a.ids)]
        result={'cards':selected,'sources':{s:sources[s] for s in sorted({s for c in selected for s in c['source_ids']})},'warning':'Retrieval does not establish that a theorem applies or that an algorithm is implemented.'}
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
