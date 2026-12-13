#!/usr/bin/env python3
"""Measure mapped material vertices in solver output; distinguish dimensions from visibility and physical feasibility."""
import argparse, hashlib, math
from pathlib import Path
from creative_design import load, save, number

def point_segment(p,a,b):
    d=[b[k]-a[k] for k in range(2)]; den=sum(x*x for x in d)
    if den==0: return math.dist(p,a)
    t=max(0,min(1,sum((p[k]-a[k])*d[k] for k in range(2))/den)); return math.dist(p,[a[k]+t*d[k] for k in range(2)])
def evaluate(state, mapping, source_hash, tol=1e-6):
    if mapping.get('cp_sha256')!=source_hash: raise ValueError('mapping is not bound to this CP')
    f=state['fold']; v=f['V']; vf=f['Vf'];
    if len(v)!=len(vf) or not v: raise ValueError('incomplete solver state')
    if any(len(p)!=2 or any(not isinstance(x,(int,float)) or not math.isfinite(x) for x in p) for p in v+vf): raise ValueError('expected finite 2D vertices')
    cell=state.get('cell',{}); outline=[]
    if all(k in cell for k in ('P','SP','SC')):
        outline=[(cell['P'][a],cell['P'][b]) for (a,b),incident in zip(cell['SP'],cell['SC']) if len(incident)==1]
    def material(p):
        if len(p)!=2: raise ValueError('material point must be 2D')
        matches=[i for i,q in enumerate(v) if math.dist(p,q)<=tol]
        if len(matches)!=1: raise ValueError('material point must identify a unique solver vertex')
        return matches[0],vf[matches[0]]
    feats=[]; names=set(); scale=number(mapping['target_scale'],'target scale')
    for item in mapping['features']:
        name=item['id']; priority=item['priority'];
        if name in names or priority not in ('essential','supporting','optional'): raise ValueError('duplicate ID or bad priority')
        names.add(name); checks={}; record={'id':name,'priority':priority}
        try:
            ti,tip=material(item['tip']); ri,root=material(item['root']); length=math.dist(tip,root); target=number(item['target_length'],'target length')*scale
            err=abs(length-target)/target; limit=number(item.get('relative_tolerance',.10),'tolerance')
            record.update({'tip_vertex':ti,'root_vertex':ri,'tip_folded':tip,'root_folded':root,'projected_length':length,'target_length':target,'relative_error':err}); checks['length']=err<=limit
            if item.get('outline_required',False): checks['outline']=min(point_segment(tip,a,b) for a,b in outline)<=tol if outline else None
            if 'root_width_points' in item:
                _,a=material(item['root_width_points'][0]); _,b=material(item['root_width_points'][1]); width=math.dist(a,b); record['projected_root_width']=width; checks['width']=width>=number(item['min_width'],'min width')*scale
            else: checks['width']=None if item.get('width_required',False) else True
        except (ValueError,KeyError,IndexError) as e: record['error']=str(e); checks['mapping']=None
        record['checks']=checks; feats.append(record)
    coincident=[]
    for i,a in enumerate(feats):
        for b in feats[i+1:]:
            if 'tip_folded' in a and 'tip_folded' in b and math.dist(a['tip_folded'],b['tip_folded'])<=tol:
                coincident.append([a['id'],b['id']]); a['checks']['distinct']=False; b['checks']['distinct']=False
    required=set(mapping.get('essential_ids',[])); essentials=[a for a in feats if a['priority']=='essential']; missing=sorted(required-{a['id'] for a in essentials})
    vals=[v for a in essentials for v in a['checks'].values()]; status='fail' if missing or False in vals else ('unknown' if not required or not essentials or None in vals else 'pass')
    return {'cp_sha256':source_hash,'scope':'projected 2D geometry only; no proof of layer access, actual visible side, surfaces, 3D fidelity or physical sequence','state_binding':'external solver run must independently establish that the state is derived from this exact CP','dimension_gate':status,'missing_essential_ids':missing,'features':feats,'coincident_tips':coincident,'surface_gate':'unknown','visibility_gate':'unknown','physical_gate':'unknown'}
def main():
    p=argparse.ArgumentParser(); p.add_argument('cp'); p.add_argument('state'); p.add_argument('mapping'); p.add_argument('report'); a=p.parse_args(); h=hashlib.sha256(Path(a.cp).read_bytes()).hexdigest(); save(a.report,evaluate(load(a.state),load(a.mapping),h))
if __name__=='__main__': main()
