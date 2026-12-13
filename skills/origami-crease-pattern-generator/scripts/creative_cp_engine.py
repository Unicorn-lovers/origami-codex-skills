#!/usr/bin/env python3
"""Construct exact CPs in supported families, or use a configured tree solver.
No candidate from this module is an Oriedita-validated model.
"""
import argparse, hashlib, json, math, subprocess, tempfile
from pathlib import Path
from creative_design import load, save, validate, audit_layout
from creative_geometry import audit, write_cp, read_cp


def grid_cp(xs, ys, size=1000., mx=2, my=2):
    """Two successive perpendicular accordion families. MV parity reverses on
    the second family across the first; full rectangular sheet, no cuts.
    Nonuniform spacing is a local-validity candidate, not a collapse proof.
    """
    if not math.isfinite(size) or size <= 0 or mx not in (2,3) or my not in (2,3): raise ValueError('size or assignment')
    def coords(v):
        v=list(v)
        if len(v)>64 or any(not math.isfinite(a) or not 0<a<1 for a in v) or any(a>=b for a,b in zip(v,v[1:])): raise ValueError('ordered unique interior normalized coordinates (max 64)')
        return [0., *[a*size for a in v], size]
    X,Y=coords(xs),coords(ys); rows=[]
    for i,x in enumerate(X):
        code=1 if i in (0,len(X)-1) else (mx if i%2 else 5-mx)
        for a,b in zip(Y,Y[1:]): rows.append((code,x,a,x,b))
    for j,y in enumerate(Y):
        for i,(a,b) in enumerate(zip(X,X[1:])):
            code=1 if j in (0,len(Y)-1) else (my if (i+j)%2 else 5-my)
            rows.append((code,a,y,b,y))
    return rows


def radial_molecule(hx=.715,hy=.710,size=1000.,branch='outer'):
    """Parameterized 8-terminal frog-like molecule family. Solve each sector's
    Kawasaki equation, preserve opposite-sector symmetry and MV assignments.
    A local construction only; derived from the R4 structural trial geometry.
    """
    from scipy.optimize import brentq
    if not (0<hx<1 and 0<hy<1 and size>0) or branch not in ('inner','outer'): raise ValueError('radial parameters')
    def root(h):
        def k(x):
            a=sorted(math.atan2(y-h,u-x)%(2*math.pi) for u,y in [(0,0),(1,1),(0,1),(0,h)])
            return sum((a[(i+1)%4]-a[i])%(2*math.pi) for i in (0,2))-math.pi
        roots=[]; last=.000001
        for i in range(1,1000):
            x=i/1000
            if k(last)*k(x)<0: roots.append(brentq(k,last,x,xtol=1e-14))
            last=x
        if not roots: raise ValueError('no sector molecule root for this depth')
        return roots[0 if branch=='inner' else -1]
    rows=[]
    def add(c,a,b):rows.append((c,*[(v+1)*size/2 for v in (*a,*b)]))
    boundary=[(-1,-1),(0,-1),(1,-1),(1,0),(1,1),(0,1),(-1,1),(-1,0)]
    for a,b in zip(boundary,boundary[1:]+boundary[:1]):add(1,a,b)
    O=(0,0); add(2,O,(-1,-1)); add(2,O,(1,1))
    for k in range(4):
        h=hy if k%2==0 else hx; x=root(h)
        def rot(p):
            a,b=p
            for _ in range(k):a,b=-b,a
            return a,b
        Q=rot((0,-h)); B=rot((0,-1)); add(2,O,Q); add(3,Q,B)
        for sign in (-1,1):
            P=rot((sign*x,-h)); C=rot((sign,-1))
            for a in (O,C,B):add(3,a,P)
            add(2,P,Q)
    if not audit(rows)['local_screen_passed']:raise ValueError('radial candidate failed local screen')
    return rows


def project_axis(x, cuts):
    bounds=[0.,*cuts,1.]; value=0.
    for i,(a,b) in enumerate(zip(bounds,bounds[1:])):
        value+=(-1)**i*max(0.,min(x,b)-a)
    return value


def projected_points(points,xs,ys):
    return {k:[project_axis(p[0],xs),project_axis(p[1],ys)] for k,p in points.items()}


def metric_fit(spec, points, scale, xs, ys):
    _,_,pairs,_=validate(spec); q=projected_points(points,xs,ys)
    errors=[]
    for a,b,d in pairs:
        desired=scale*d; actual=math.dist(q[a],q[b]); errors.append({'a':a,'b':b,'target_tree_distance':desired,'projected_distance':actual,'relative_error':abs(actual-desired)/desired})
    # This is only a ranking heuristic: tree path lengths are not generally Euclidean folded distances.
    return {'points':q,'mean_pair_error':sum(e['relative_error'] for e in errors)/len(errors),'pair_errors':errors,'scope':'Euclidean projected-distance heuristic, not proof of flap lengths or tree realization'}


def grid_search(spec, points, scale, grid=16, budget=60, seed=17):
    import random
    if not 2<=grid<=64 or not 1<=budget<=1000: raise ValueError('grid 2..64, budget 1..1000')
    if audit_layout(spec,points,scale)['status']!='metric_feasible': raise ValueError('infeasible input layout')
    rng=random.Random(seed); candidates=[]; seen=set()
    # Use input leaf coordinates to propose grid-aligned fold axes and explore alternatives.
    near=sorted({max(1,min(grid-1,round(v*grid))) for p in points.values() for v in p})
    pool=list(range(1,grid)); attempts=[((),()),((grid//2,),()),((),(grid//2,)),((grid//2,),(grid//2,))]
    for _ in range(budget*3):
        def sample():
            n=rng.randint(0,min(4,grid-1)); src=near if len(near)>=n and rng.random()<.65 else pool
            return tuple(sorted(rng.sample(src,n)))
        attempts.append((sample(),sample()))
    for x,y in attempts:
        if (x,y) in seen or not (x or y): continue
        seen.add((x,y)); xs=[v/grid for v in x]; ys=[v/grid for v in y]; fit=metric_fit(spec,points,scale,xs,ys)
        candidates.append({'x':xs,'y':ys,'fit':fit})
        if len(candidates)>=budget: break
    return sorted(candidates,key=lambda c:c['fit']['mean_pair_error'])


def two_terminal(spec,points,scale):
    """Exact one-crease symmetric base when both terminals are opposite on
    one paper edge and the tree path fits that edge. No claim of independent flaps.
    More general trees go to the external solver / candidate search.
    """
    _,leaves,pairs,_=validate(spec)
    if len(leaves)!=2 or spec['surfaces']: return None
    a,b=[points[k] for k in leaves]; d=scale*pairs[0][2]; tol=1e-7
    if abs(d-1)>tol or abs(math.dist(a,b)-1)>tol: return None
    for axis in (0,1):
        if abs(a[axis]-b[axis])<tol and min(abs(a[axis]),abs(a[axis]-1))<tol:
            rows=grid_cp([.5],[]) if axis==0 else grid_cp([],[.5]); return rows
    return None


def external_tree(spec,points,scale,command,timeout=120):
    """Adapter contract: user-supplied executable + argv with {input}/{output}.
    The external program must actually construct CP from the provided tree and allocation.
    No guessed TreeMaker CLI; no shell. Output is audited, not trusted.
    """
    if not isinstance(command,list) or not command or not all(isinstance(x,str) and x for x in command): raise ValueError('explicit argv required')
    if not any('{input}' in x for x in command) or not any('{output}' in x for x in command): raise ValueError('input/output placeholders required')
    with tempfile.TemporaryDirectory() as td:
        inp=Path(td)/'request.json'; out=Path(td)/'candidate.cp'
        save(inp,{'spec':spec,'points':points,'scale':scale,'layout_audit':audit_layout(spec,points,scale),'coordinate_convention':'CP square 0..1000'})
        argv=[x.replace('{input}',str(inp)).replace('{output}',str(out)) for x in command]
        subprocess.run(argv,check=True,timeout=timeout,capture_output=True,text=True)
        rows=read_cp(out)
    return rows


def construct(spec, points,scale,outdir,method='auto',grid=16,budget=60,seed=17,command=None):
    out=Path(outdir); out.mkdir(parents=True,exist_ok=False)
    layout=audit_layout(spec,points,scale)
    report={'subject':spec['subject'],'method':method,'layout':layout,'status':'unresolved','candidates':[], 'tree_realization':'unverified','oriedita':'not_run','physical':'unknown'}
    if layout['status']!='metric_feasible' or layout['exact_metric_certificate']['status']!='metric_exact_feasible': save(out/'report.json',report); return report
    def emit(rows,kind,meta):
        p=out/f'candidate-{len(report["candidates"])+len(report.get("rejected_candidates",[]))+1:02d}.cp'; write_cp(rows,p); local=audit(read_cp(p)); save(p.with_suffix('.local.json'),local)
        if not local['local_screen_passed']:
            report.setdefault('rejected_candidates',[]).append({'path':p.name,'reason':'local_screen_failed','audit':p.with_suffix('.local.json').name})
            return
        report['candidates'].append({'path':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'kind':kind,'local_screen_passed':local['local_screen_passed'],'strict_local_status':local['strict_local_status'],'construction_evidence':meta,'global_status':'unknown','feature_gate':'unknown'})
    if method in ('auto','tree'):
        # Match the eight corner/edge terminal slots before trying this molecule family.
        slots=[(0,0),(.5,0),(1,0),(1,.5),(1,1),(.5,1),(0,1),(0,.5)]
        if len(points)==8 and len({min(range(8),key=lambda i:math.dist(p,slots[i])) for p in points.values()})==8 and all(min(math.dist(p,t) for t in slots)<=.08 for p in points.values()):
            for hx,hy in ((.715,.710),(.74,.74),(.8,.76)):
                try: emit(radial_molecule(hx,hy),'radial_eight_terminal_molecule',{'hx':hx,'hy':hy,'scope':'candidate molecule family; slot correspondence, actual flap lengths and rivers unverified'})
                except ValueError: pass
        if command:
            try: emit(external_tree(spec,points,scale,command),'external_tree_molecule',{'solver_argv':command})
            except (ValueError,OSError,subprocess.SubprocessError) as e: report['external_error']=str(e)
        r=two_terminal(spec,points,scale)
        if r: emit(r,'restricted_two_terminal_strip',{'scope':'edge terminals preserved; independent flap and surface requirements not established'})
    if method in ('auto','box'):
        for c in grid_search(spec,points,scale,grid,budget,seed)[:min(5,budget)]: emit(grid_cp(c['x'],c['y']),'cross_accordion',c)
    report['status']='candidates_generated_not_validated' if report['candidates'] else 'unsupported_or_unresolved'
    save(out/'report.json',report); return report


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    r=sub.add_parser('radial'); r.add_argument('output'); r.add_argument('--hx',type=float,default=.715); r.add_argument('--hy',type=float,default=.710); r.add_argument('--branch',choices=['inner','outer'],default='outer')
    g=sub.add_parser('grid'); g.add_argument('output'); g.add_argument('--x',type=float,nargs='*',default=[]); g.add_argument('--y',type=float,nargs='*',default=[])
    c=sub.add_parser('construct'); c.add_argument('spec'); c.add_argument('layout'); c.add_argument('output'); c.add_argument('--method',choices=['auto','tree','box'],default='auto'); c.add_argument('--grid',type=int,default=16); c.add_argument('--budget',type=int,default=60); c.add_argument('--seed',type=int,default=17); c.add_argument('--solver-config')
    a=p.parse_args()
    if a.cmd=='grid': write_cp(grid_cp(a.x,a.y),a.output)
    elif a.cmd=='radial': write_cp(radial_molecule(a.hx,a.hy,branch=a.branch),a.output)
    else:
        v=load(a.layout); r=construct(load(a.spec),v['points'],v.get('scale',v.get('audit',{}).get('scale')),a.output,a.method,a.grid,a.budget,a.seed,load(a.solver_config)['command'] if a.solver_config else None); print(json.dumps({'status':r['status'],'candidates':len(r['candidates'])}))
if __name__=='__main__': main()
