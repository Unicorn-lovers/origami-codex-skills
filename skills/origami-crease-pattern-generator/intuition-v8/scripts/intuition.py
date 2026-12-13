#!/usr/bin/env python3
"""Offline decision support. Scores are retrieval scores, not probabilities or observations."""
import argparse, json, re, math, hashlib, pathlib, collections, sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
def read_jsonl(p):
    return [json.loads(l) for l in pathlib.Path(p).read_text(encoding='utf-8').splitlines() if l.strip()]
def grams(s):
    s=re.sub(r'\s+','',s.lower()); return {s[i:i+n] for n in (2,3) for i in range(len(s)-n+1)}
def retrieve(q, limit=4, category=None):
    rows=[r for r in read_jsonl(ROOT/'diagnostics.jsonl') if not category or r['category']==category]; qs=grams(q); df=collections.Counter(); index=[]
    for r in rows:
        primary=grams(' '.join(r[k] for k in ('title','tags','cue'))); secondary=grams(' '.join(r[k] for k in ('hypothesis_a','hypothesis_b','probe'))); df.update(primary|secondary); index.append((r,primary,secondary))
    def weight(g): return math.log(1+(len(rows)+1)/(df[g]+1))
    scored=[(sum(2*weight(g) for g in qs&a)+sum(weight(g) for g in qs&b)+sum(5 for term in q.split() if term in r['tags'] or term in r['title']),r) for r,a,b in index]
    return [dict(r,retrieval_score=round(s,3)) for s,r in sorted(scored,key=lambda x:-x[0]) if s>0][:max(0,limit)]
def diagnose(q,limit=4,category=None):
    return {'query':q,'status':'hypotheses_only','next':'select one reversible discriminating probe; record actual outcome before selecting a hypothesis','candidates':retrieve(q,limit,category),'confidence_note':'retrieval_score is lexical relevance, not confidence; unknown remains unknown'}
def hash_file(p): return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def validate_event(e):
    errs=[]
    for k in ('event_id','session_id','kind','source','visibility','observation','interpretations'):
        if k not in e: errs.append('missing '+k)
    if errs:return errs
    if not isinstance(e['event_id'],str) or not e['event_id'].strip():errs.append('event_id required')
    if not isinstance(e['session_id'],str) or not e['session_id'].strip():errs.append('session_id required')
    if e['kind'] not in ('synthetic_hypothesis','observed','creator_confirmed','replicated'):errs.append('invalid kind')
    if e['visibility'] not in ('visible','partial','occluded','unknown'):errs.append('invalid visibility')
    if not isinstance(e['observation'],str) or not e['observation'].strip():errs.append('observation required')
    if not isinstance(e['interpretations'],list):errs.append('interpretations must be list')
    s=e['source'];
    if not isinstance(s,dict):return errs+['source must be object']
    if e['kind']!='synthetic_hypothesis':
        if not s.get('uri') or not s.get('reviewer') or not s.get('access_basis'):errs.append('real record requires uri, reviewer and access_basis')
        if s.get('medium')=='video':
            a,b=s.get('start_ms'),s.get('end_ms')
            if type(a) not in (int,float) or type(b) not in (int,float) or not math.isfinite(a) or not math.isfinite(b) or a<0 or b<a:errs.append('valid video interval required')
        if e['kind']=='observed' and e['visibility'] in ('unknown','occluded'):errs.append('mark partially observed content or keep hypothesis; cannot claim fully hidden action observed')
        if e['kind']=='creator_confirmed' and not e.get('creator_statement'):errs.append('creator_statement required')
        if e['kind']=='replicated':
            if not e.get('conditions') or not isinstance(e.get('trials'),list) or not e['trials']:errs.append('conditions and individual trials required')
            if not e.get('comparison'):errs.append('comparison required')
    return errs

def validate_trial(t):
    errors=[]
    for k in ('trial_id','rule_id','before','after','probe','outcome','changed_variable','metrics','evidence_ids'):
        if k not in t: errors.append('missing '+k)
    if errors:return errors
    if t['outcome'] not in ('supports_a','supports_b','supports_both','supports_neither','inconclusive','not_run'):errors.append('invalid outcome')
    if t['rule_id'] not in {r['id'] for r in read_jsonl(ROOT/'diagnostics.jsonl')}:errors.append('unknown rule')
    if not isinstance(t['evidence_ids'],list) or not isinstance(t['metrics'],list):errors.append('metrics/evidence_ids must be lists')
    if t['outcome']!='not_run':
        for k in ('before','after','probe','changed_variable'):
            if not t[k]:errors.append(k+' required')
        if not t['evidence_ids']:errors.append('evidence_ids required for performed trial')
    return errors

def summarize(events,trials):
    byid={e['event_id']:e for e in events}; out={}; warnings=[]; seen=set()
    for t in trials:
        if t['trial_id'] in seen: warnings.append('duplicate trial '+t['trial_id']);continue
        seen.add(t['trial_id']); refs=t['evidence_ids'];
        if any(i not in byid for i in refs):warnings.append('missing evidence '+t['trial_id']);continue
        kind='recorded' if refs and all(byid[i]['kind']!='synthetic_hypothesis' for i in refs) else 'synthetic_or_unrun'
        key=t['rule_id']; d=out.setdefault(key,{'recorded':{},'synthetic_or_unrun':{}}); d[kind][t['outcome']]=d[kind].get(t['outcome'],0)+1
    return {'counts':out,'warnings':warnings,'note':'counts are not probabilities or automatic rule promotion; verify conditions, independent repetitions, bias and provenance manually'}
def main():
    ap=argparse.ArgumentParser(); sub=ap.add_subparsers(dest='cmd',required=True)
    q=sub.add_parser('diagnose');q.add_argument('query');q.add_argument('--limit',type=int,default=4);q.add_argument('--category')
    for name in ('validate-events','validate-trials'):
        a=sub.add_parser(name);a.add_argument('file')
    a=sub.add_parser('summarize');a.add_argument('events');a.add_argument('trials')
    a=sub.add_parser('hash');a.add_argument('file')
    args=ap.parse_args()
    if args.cmd=='diagnose': result=diagnose(args.query,args.limit,args.category)
    elif args.cmd=='hash': result={'sha256':hash_file(args.file)}
    elif args.cmd.startswith('validate'):
        rows=read_jsonl(args.file); fun=validate_event if args.cmd=='validate-events' else validate_trial; errors=[{'row':i+1,'errors':err} for i,r in enumerate(rows) if (err:=fun(r))]; result={'valid':not errors,'rows':len(rows),'errors':errors}; print(json.dumps(result,ensure_ascii=False,indent=2));return 1 if errors else 0
    else:
        events=read_jsonl(args.events);trials=read_jsonl(args.trials)
        if any(validate_event(e) for e in events) or any(validate_trial(t) for t in trials): raise SystemExit('validate input files first')
        if len({e['event_id'] for e in events})!=len(events):raise SystemExit('duplicate event IDs')
        result=summarize(events,trials)
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0
if __name__=='__main__':sys.exit(main())
