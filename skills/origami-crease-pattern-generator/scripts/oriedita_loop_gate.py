#!/usr/bin/env python3
"""Audit recorded Oriedita direct-edit rounds; no simulated calls or tool authentication."""
import argparse, hashlib, json, math, sys
from pathlib import Path
from collections import Counter

CORE={'topology','allocation','construction','local','global','dimensions','surfaces','visibility','fidelity'}
EXTRA={'sequence','thickness','physical','three_dimensional'}
EDIT={'add_line','perform_action','click','drag'}
SAVE={'export_file','save_file'}
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def signature(p):
    rows=[]
    for line in p.read_text(encoding='utf-8').splitlines():
        if not line.strip(): continue
        c,x,y,u,v=line.split(); c=int(c); a,b=tuple(map(float,(x,y))),tuple(map(float,(u,v)))
        if c not in (1,2,3) or a==b or not all(map(math.isfinite,a+b)): raise ValueError('invalid CP segment')
        # Fixed exporter coordinates; tolerate only serialization-level differences.
        a,b=tuple(round(t,8) for t in a),tuple(round(t,8) for t in b)
        if a==b: raise ValueError('degenerate rounded segment')
        rows.append((c,*sorted((a,b))))
    if not rows or not any(r[0]==1 for r in rows): raise ValueError('missing CP/boundary')
    if len(rows)!=len(set(rows)): raise ValueError('duplicate CP segments')
    return Counter(rows)
def audit(data,base):
    problems=[]; results=[]; prev=None; prev_failed=None
    def check(ok,msg):
        if not ok: problems.append(msg)
    def artifact(ref,label):
        if not isinstance(ref,dict) or not isinstance(ref.get('path'),str) or not ref['path']:
            problems.append(label+': missing artifact'); return None
        p=(base/ref['path']).resolve()
        if not p.is_file() or not p.stat().st_size: problems.append(label+': missing/empty file'); return None
        if ref.get('sha256')!=sha(p): problems.append(label+': SHA256 mismatch'); return None
        return p
    def json_artifact(ref,label):
        p=artifact(ref,label)
        if p:
            try: return json.loads(p.read_text(encoding='utf-8'))
            except (ValueError,UnicodeError): problems.append(label+': invalid JSON')
        return None
    required=data.get('required',[]); required=set(required) if isinstance(required,list) and all(isinstance(x,str) for x in required) else set()
    check(CORE<=required and required<=CORE|EXTRA,'mandatory gates missing or unknown')
    spec=artifact(data.get('specification'),'specification')
    check(data.get('mode')=='mcp_direct','not MCP direct mode')
    status=json_artifact(data.get('initial_status'),'initial get_status response'); check(bool(status),'missing initial status')
    check(data.get('isolated_document') is True,'isolated document not confirmed')
    rounds=data.get('rounds',[])
    if not isinstance(rounds,list) or not rounds: return {'complete':False,'status':'incomplete','issues':problems+['no rounds'],'rounds':[]}
    ids=set()
    for i,r in enumerate(rounds):
        start=len(problems); label=f'round {i+1}'; rid=r.get('id'); check(isinstance(rid,str) and bool(rid) and rid not in ids,label+': invalid/duplicate ID'); ids.add(rid)
        a=artifact(r.get('before_cp'),label+' before CP'); b=artifact(r.get('after_cp'),label+' after CP')
        sa=sb=None
        try:
            if a and b: sa,sb=signature(a),signature(b)
        except (ValueError,UnicodeError) as e: problems.append(label+': '+str(e))
        check(sa is not None and sb is not None and sa!=sb,label+': no CP edit')
        if i: check(prev is not None and sa==prev,label+': discontinuous CP chain')
        prev=sb
        check(isinstance(r.get('hypothesis'),str) and bool(r['hypothesis'].strip()),label+': missing hypothesis')
        if i and prev_failed is not None:
            check(r.get('responds_to')==rounds[i-1].get('id'),label+': revision not linked to previous round')
            check(isinstance(r.get('revision_reason'),str) and bool(r['revision_reason'].strip()),label+': missing feedback-based reason')
        events=r.get('events',[]); names=[e.get('tool') for e in events]
        # Check chronological phases, not merely presence. No import as a substitute for direct editing.
        check(not any(n in {'open_file','load_cp','build_cp','adapt_base','iterate_design','generate_box_pleat'} for n in names),label+': import/high-level substitute in direct round')
        for j,e in enumerate(events):
            resp=json_artifact(e.get('response'),f'{label} event {j+1} response'); check(resp is not None,f'{label} event {j+1}: missing response'); check(e.get('ok') is True,f'{label} event {j+1}: unsuccessful call')
        def find(pred,after=-1): return next((j for j,n in enumerate(names) if j>after and pred(n)),-1)
        pre=find(lambda n:n=='get_crease_pattern'); pre_save=find(lambda n:n in SAVE,pre); edit=find(lambda n:n in EDIT,pre_save); last_edit=max((j for j,n in enumerate(names) if n in EDIT),default=-1); post=find(lambda n:n=='get_crease_pattern',last_edit); post_save=find(lambda n:n in SAVE,post); calc=find(lambda n:n=='calculate_fold',post_save)
        check(0<=pre<pre_save<edit<=last_edit<post<post_save<calc,label+': missing/incorrect direct edit sequence')
        # An added line or an actual modification of a non-boundary crease is required.
        if sa is not None and sb is not None: check(any(row[0] in (2,3) for row in (sa-sb)+(sb-sa)),label+': only paper boundary changed')
        report=json_artifact(r.get('validation'),label+' validation') or {}; cp_hash=sha(b) if b else None
        check(cp_hash is not None and report.get('cp_sha256')==cp_hash,label+': validation CP binding')
        check(report.get('source')=='oriedita_mcp',label+': validation source')
        local=report.get('violationCount'); started=report.get('started'); completed=report.get('completed')
        folded=(type(local) is int and local==0 and started is True and completed is True)
        if folded:
            fig=find(lambda n:n=='get_folded_figure',calc); model=find(lambda n:n=='get_folded_model',calc)
            check(calc>=0 and fig>calc and model>calc,label+': missing fresh folded figure/model calls')
            png=artifact(r.get('folded_image'),label+' image'); check(png is not None and png.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'),label+': missing PNG')
            md=json_artifact(r.get('folded_model'),label+' model'); check(isinstance(md,dict) and bool(md),label+': missing model data')
            check(r.get('folded_evidence_cp_sha256')==cp_hash,label+': folded evidence CP binding')
            check(isinstance(r.get('image_observation'),str) and bool(r['image_observation'].strip()),label+': missing image observation')
        gates=json_artifact(r.get('gate_report'),label+' gates') or {}
        check(gates.get('candidate_cp_sha256')==cp_hash,label+': gate CP binding')
        check(spec is not None and gates.get('spec_sha256')==sha(spec),label+': gate specification binding')
        checks=gates.get('checks',{}); evidence=gates.get('evidence_paths',{})
        check(set(gates.get('required',[]))==required,label+': required gates changed')
        for k in required:
            state=checks.get(k,'unknown'); check(state in ('pass','fail','unknown'),label+': invalid '+k)
            if state=='pass': artifact(evidence.get(k),label+' evidence '+k)
        if not folded: check(checks.get('local')!='pass' or (type(local) is int and local==0),label+': inconsistent local gate'); check(checks.get('global')!='pass',label+': global gate without completed fold')
        allpass=folded and all(checks.get(k)=='pass' for k in required)
        prev_failed=None if allpass else True
        results.append({'id':rid,'folded':folded,'all_gates_pass':allpass,'added_segments':sum((sb-sa).values()) if sa is not None and sb is not None else None,'removed_segments':sum((sa-sb).values()) if sa is not None and sb is not None else None,'record_issues':problems[start:]})
    complete=not problems and results[-1]['all_gates_pass'] and data.get('final_candidate')==rounds[-1].get('id')
    if not complete and not problems: problems.append('final candidate not selected or required gates unmet')
    return {'complete':complete,'status':'recorded_direct_loop_passed' if complete else 'incomplete','issues':problems,'rounds':results,'scope':'record consistency only; not authentication of MCP calls, visual inspection, or physical foldability'}
def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('ledger',type=Path); p.add_argument('report',type=Path); a=p.parse_args()
    try: result=audit(json.loads(a.ledger.read_text(encoding='utf-8')),a.ledger.resolve().parent)
    except (ValueError,TypeError,KeyError,AttributeError,OSError) as e: result={'complete':False,'status':'incomplete','issues':[str(e)]}
    a.report.parent.mkdir(parents=True,exist_ok=True); a.report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); print(json.dumps(result,ensure_ascii=False)); return 0 if result['complete'] else 1
if __name__=='__main__': sys.exit(main())
