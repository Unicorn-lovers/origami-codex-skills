#!/usr/bin/env python3
"""Topology-first planning: explicit leaf metric, continuous/grid layouts, no CP claim."""
import argparse, hashlib, json, math, random
from pathlib import Path
from itertools import combinations

VERSION = '2.0.0'
def load(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def save(path, data):
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def number(x, label, positive=True):
    if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or (positive and x<=0): raise ValueError(label)
    return float(x)
def validate(spec):
    if spec.get('paper') != {'shape':'square','sheets':1,'cuts':False,'glue':False}: raise ValueError('This planner requires one uncut, unglued square')
    ns=spec['nodes']; ids=[n['id'] for n in ns]
    if not ids or len(set(ids))!=len(ids) or not all(isinstance(x,str) and x for x in ids): raise ValueError('unique node ids required')
    graph={x:[] for x in ids}; es=spec['edges']; seen=set()
    for e in es:
        a,b=e['a'],e['b']; length=number(e['length'],'positive tree edge length')
        if a not in graph or b not in graph or a==b or frozenset((a,b)) in seen: raise ValueError('bad edge')
        seen.add(frozenset((a,b))); graph[a].append((b,length)); graph[b].append((a,length))
    if len(es)!=len(ids)-1: raise ValueError('tree edge count')
    visit=set(); stack=[ids[0]]
    while stack:
        a=stack.pop()
        if a in visit: continue
        visit.add(a); stack.extend(b for b,_ in graph[a] if b not in visit)
    if len(visit)!=len(ids): raise ValueError('tree must be connected')
    leaves=[x for x in ids if len(graph[x])==1]
    if len(leaves)<2: raise ValueError('at least two leaves')
    by={n['id']:n for n in ns}; fids=set()
    if not isinstance(spec.get('surfaces'),list): raise ValueError('surfaces must be explicit, even if empty')
    for n in ns:
        if n.get('kind') not in ('flap','junction'): raise ValueError('kind flap or junction')
        if (n['id'] in leaves)!=(n['kind']=='flap'): raise ValueError('all and only leaf nodes must be flap')
        if n['kind']=='flap':
            if n.get('priority') not in ('essential','supporting','optional'): raise ValueError('priority required')
            number(n['width'],'positive target width'); fids.add(n['id'])
    for surf in spec['surfaces']:
        if surf['id'] in fids or surf['root'] not in graph: raise ValueError('surface id/root')
        fids.add(surf['id']); number(surf['min_area'],'positive area target')
    pairs=[]
    for a in leaves:
        todo=[(a,None,0.)]; ds={}
        while todo:
            x,prev,d=todo.pop(); ds[x]=d; todo.extend((y,x,d+l) for y,l in graph[x] if y!=prev)
        pairs.extend((a,b,ds[b]) for b in leaves[leaves.index(a)+1:])
    return graph,leaves,pairs,by

def audit_layout(spec, points, scale, tol=1e-8):
    graph,leaves,pairs,by=validate(spec); scale=number(scale,'positive scale')
    if set(points)!=set(leaves): raise ValueError('every leaf must have one position')
    for p in points.values():
        if len(p)!=2 or any(not isinstance(v,(float,int)) or not math.isfinite(v) or v < -tol or v > 1+tol for v in p): raise ValueError('leaf outside square')
    constraints=[]
    for a,b,d in pairs:
        dist=math.dist(points[a],points[b]); slack=dist-scale*d
        constraints.append({'a':a,'b':b,'tree_distance':d,'required':scale*d,'actual':dist,'slack':slack,'active':abs(slack)<=1e-5})
    from creative_exact import tree_certificate
    exact=tree_certificate(spec,points,scale)
    return {'exact_metric_certificate':exact,'status':'metric_feasible' if min(x['slack'] for x in constraints)>=-tol else 'metric_infeasible', 'scale':scale,'min_slack':min(x['slack'] for x in constraints),'constraints':constraints,'terminal_circles':[{'id':x,'center':points[x],'radius':scale*graph[x][0][1]} for x in leaves], 'river_edge_requests':[{'a':e['a'],'b':e['b'],'length':scale*e['length']} for e in spec['edges'] if e['a'] not in leaves and e['b'] not in leaves], 'surface_requests':spec['surfaces'],'surface_allocation_status':'unverified','river_geometry_status':'unconstructed','cp_status':'not_generated'}

def optimize(spec,seed=17,restarts=10,grid=None):
    import numpy as np
    from scipy.optimize import minimize
    graph,leaves,pairs,_=validate(spec); n=len(leaves); idx={a:i for i,a in enumerate(leaves)}
    i=np.array([idx[a] for a,b,d in pairs]); j=np.array([idx[b] for a,b,d in pairs]); d=np.array([d for a,b,d in pairs]); cap=math.sqrt(2)/max(d)
    rng=np.random.default_rng(seed); solutions=[]
    def g(z):
        p=z[:-1].reshape(n,2); return np.linalg.norm(p[i]-p[j],axis=1)-z[-1]*d
    for _ in range(restarts):
        p=rng.uniform(0,1,(n,2)); s=float(np.min(np.linalg.norm(p[i]-p[j],axis=1)/d))*.95
        result=minimize(lambda z:-z[-1],np.r_[p.ravel(),s],method='SLSQP',bounds=[(0.,1.)]*(2*n)+[(0.,cap)],constraints=[{'type':'ineq','fun':g}],options={'maxiter':350,'ftol':1e-10})
        pos=np.clip(result.x[:-1].reshape(n,2),0,1)
        if grid is not None:
            if grid<2: raise ValueError('grid >=2')
            pos=np.round(pos*grid)/grid
        # Recompute feasible lower bound after clipping/snapping; no trust in optimizer flag.
        scale=float(np.min(np.linalg.norm(pos[i]-pos[j],axis=1)/d))
        if scale<=1e-12: continue
        pts={a:pos[k].tolist() for k,a in enumerate(leaves)}
        # Shrink only by rounding-sized amounts until the decimal certificate passes.
        from creative_exact import tree_certificate
        for _ in range(32):
            if tree_certificate(spec,pts,scale)['status']=='metric_exact_feasible': break
            scale=math.nextafter(scale,0.)
        report=audit_layout(spec,pts,scale)
        if report['status']=='metric_feasible' and report['exact_metric_certificate']['status']=='metric_exact_feasible': solutions.append({'points':pts,'audit':report,'optimizer_converged':bool(result.success),'grid':grid})
    solutions.sort(key=lambda x:x['audit']['scale'],reverse=True)
    # Keep materially distinct arrangements based on normalized pair distances, invariant to rotation/reflection.
    out=[]; fingerprints=[]
    for s in solutions:
        sig=np.array([v['actual'] for v in s['audit']['constraints']]);
        if all(np.linalg.norm(sig-f)>0.06 for f in fingerprints): out.append(s); fingerprints.append(sig)
        if len(out)>=3: break
    return out

def plan(spec,seed=17,restarts=10,grid=16):
    validate(spec)
    return {'version':VERSION,'subject':spec['subject'],'seed':seed,'restarts':restarts,'scope':'necessary tree metric constraints only, not paper allocation proof or CP','continuous':optimize(spec,seed,restarts),'grid_seed_candidates':optimize(spec,seed+1,restarts,grid),'methods':[{'method':'tree/circle-river','status':'metric_layout_available; actual rivers/molecules require construction'},{'method':'box-pleating','status':'grid seeds only; not box-pleated base construction'},{'method':'known-base','status':'compare with existing rank_bases.py and region assignments'},{'method':'22.5-degree','status':'use explicit geometric constructions and CP audit; no universal generator'}]}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('spec'); p.add_argument('output'); p.add_argument('--seed',type=int,default=17); p.add_argument('--restarts',type=int,default=10); p.add_argument('--grid',type=int,default=16); a=p.parse_args()
    if a.restarts<1 or a.grid<2: p.error('positive restarts and grid>=2 required')
    result=plan(load(a.spec),a.seed,a.restarts,a.grid); save(a.output,result); print(json.dumps({'output':a.output,'continuous_candidates':len(result['continuous']),'grid_candidates':len(result['grid_seed_candidates'])}))
if __name__=='__main__': main()
