#!/usr/bin/env python3
"""Offline Japanese character n-gram retrieval; no extra packages."""
import argparse,json,re,math,collections
from pathlib import Path
P=Path(__file__).resolve().parent.parent

def grams(s):
    s=re.sub(r'\s+','',s.lower())
    return set(s[i:i+n] for n in (2,3) for i in range(len(s)-n+1))

def main():
    p=argparse.ArgumentParser();p.add_argument('query');p.add_argument('--limit',type=int,default=5);p.add_argument('--category');p.add_argument('--json',action='store_true');a=p.parse_args()
    rows=[json.loads(l) for l in (P/'cases.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]; rows=[r for r in rows if not a.category or a.category in (r['category'],r['category_ja'])]
    q=grams(a.query); terms=a.query.lower().split(); idx=[]; df=collections.Counter()
    for r in rows:
        primary=' '.join(r[k] for k in ('title','cue','hypothesis','action','test'))
        context=' '.join(r[k] for k in ('context','context_setup','context_guard','context_check','category_ja'))
        g1,g2=grams(primary),grams(context);df.update(g1|g2);idx.append((r,g1,g2,primary.lower(),context.lower()))
    def score(item):
        r,g1,g2,primary,context=item
        w=lambda g: math.log(1+(len(rows)+1)/(df[g]+1))
        return sum(1.5*w(g) for g in q&g1)+sum(w(g) for g in q&g2)+sum(4 for t in terms if t in primary)+sum(3 for t in terms if t in context)
    chosen=[]; seen=set()
    for item in sorted(idx,key=score,reverse=True):
        r=item[0]
        if score(item)<=0 or r['rule_id'] in seen: continue
        chosen.append(r);seen.add(r['rule_id'])
        if len(chosen)>=max(0,a.limit):break
    if a.limit<=0:chosen=[]
    if a.json:print(json.dumps(chosen,ensure_ascii=False,indent=2))
    else:
        for r in chosen: print(f"## {r['id']} {r['title']} × {r['context']}\n[{r['status']}]\n{r['text']}\n")
        if not chosen: print('該当するケースなし。別の症状・部位名で検索してください。')
if __name__=='__main__':main()
