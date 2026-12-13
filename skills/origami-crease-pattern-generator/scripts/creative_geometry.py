#!/usr/bin/env python3
"""Exact restricted constructions and local vertex diagnostics. Not a global solver."""
import argparse, math, json
from collections import defaultdict
from pathlib import Path
from creative_design import save

def accordion(n, axis='x', size=1000.):
    if isinstance(n,bool) or not isinstance(n,int) or n<1 or n>256: raise ValueError('1..256 pleats')
    if axis not in ('x','y') or not math.isfinite(size) or size<=0: raise ValueError('axis or size')
    xs=[size*k/(n+1) for k in range(n+2)]; seg=[]
    def add(code,a,b): seg.append((code,*a,*b))
    for a,b in zip(xs,xs[1:]):
        add(1,(a,0),(b,0)); add(1,(a,size),(b,size))
    add(1,(0,0),(0,size)); add(1,(size,0),(size,size))
    for k,x in enumerate(xs[1:-1]): add(2+k%2,(x,0),(x,size))
    if axis=='y': seg=[(c,y,x,v,u) for c,x,y,u,v in seg]
    return seg

def write_cp(rows,path):
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(''.join(str(r[0])+' '+' '.join(format(x,'.15g') for x in r[1:])+'\n' for r in rows))
def read_cp(path):
    out=[]
    for line in Path(path).read_text().splitlines():
        if not line.strip(): continue
        c,x,y,u,v=line.split(); r=(int(c),float(x),float(y),float(u),float(v))
        if r[0] not in (1,2,3) or not all(math.isfinite(t) for t in r[1:]) or r[1:3]==r[3:]: raise ValueError('bad CP row')
        out.append(r)
    if not out: raise ValueError('empty CP')
    return out

def audit(rows, tol=1e-6, angle_tol=1e-4):
    if not rows: raise ValueError('empty CP')
    # Require already planarized CP: detect un-split crossings and T junctions or collinear overlaps.
    def cross(a,b): return a[0]*b[1]-a[1]*b[0]
    def sub(a,b): return a[0]-b[0],a[1]-b[1]
    def dot(a,b): return a[0]*b[0]+a[1]*b[1]
    def key(p): return tuple(round(x/tol) for x in p)
    adj=defaultdict(list); boundary=set(); issues=[]; edges=set()
    for c,x,y,u,v in rows:
        a=(x,y); b=(u,v); ka,kb=key(a),key(b); e=tuple(sorted((ka,kb)))
        if ka==kb: issues.append('near-zero segment')
        if e in edges: issues.append('duplicate segment')
        edges.add(e)
        if c==1: boundary.update((ka,kb))
        else:
            adj[ka].append((math.degrees(math.atan2(v-y,u-x))%360,c)); adj[kb].append((math.degrees(math.atan2(y-v,x-u))%360,c))
    for i,(_,x,y,u,v) in enumerate(rows):
        a=(x,y); b=(u,v); r=sub(b,a); rr=dot(r,r)
        if rr==0: continue
        for j,(_,X,Y,U,V) in enumerate(rows[i+1:],i+1):
            c=(X,Y); d=(U,V); s=sub(d,c); delta=sub(c,a); den=cross(r,s)
            if abs(den)>1e-12*max(1.,math.hypot(*r)*math.hypot(*s)):
                t=cross(delta,s)/den; z=cross(delta,r)/den
                if -1e-8<=t<=1+1e-8 and -1e-8<=z<=1+1e-8 and (1e-8<t<1-1e-8 or 1e-8<z<1-1e-8): issues.append(f'unsplit intersection {i},{j}')
            elif abs(cross(delta,r))<=tol*math.sqrt(rr):
                t0,t1=sorted([dot(delta,r)/rr,dot(sub(d,a),r)/rr]);
                if min(1.,t1)-max(0.,t0)>1e-8: issues.append(f'collinear overlap {i},{j}')
    records=[]
    for p, rays in adj.items():
        if p in boundary: continue
        rays.sort(); angles=[a for a,c in rays]; n=len(angles); sectors=[(angles[(i+1)%n]-angles[i])%360 for i in range(n)] if n>1 else [360.]
        k=abs(sum(sectors[::2])-180); m=abs(sum(1 if c==2 else -1 for a,c in rays)); passed=n>=2 and n%2==0 and min(sectors)>angle_tol and k<=angle_tol and m==2
        records.append({'point':[x*tol for x in p],'degree':n,'sectors_deg':sectors,'kawasaki_error_deg':k,'mountain_valley_abs_diff':m,'passed':passed})
    from creative_exact import audit_exact
    exact = audit_exact(rows, angle_tol)
    issues.extend(exact['topology_issues'])
    if any(v['status']=='fail' for v in exact['interior_vertices']): issues.append('exact local necessary condition failed')
    return {'exact_audit':exact,'scope':'local interior-vertex screening for already split segments; not boundary/topology/global verification','segment_count':len(rows),'interior_vertex_count':len(records),'issues':issues,'vertices':records,'local_screen_passed':not issues and all(x['passed'] for x in records), 'strict_local_status':exact['interior_vertex_status'],'global_status':'unverified'}

def bisector(tip,target):
    a,b=tip,target; d=[b[i]-a[i] for i in range(2)]; l=math.hypot(*d)
    if l<=1e-12: raise ValueError('tip and target coincide')
    n=[x/l for x in d]; return {'normal':n,'offset':sum(n[i]*(a[i]+b[i])/2 for i in range(2)),'status':'folded-state line only; choose actual moving faces, layer access, inverse map and M/V separately'}
def main():
    p=argparse.ArgumentParser(); s=p.add_subparsers(dest='cmd',required=True); a=s.add_parser('accordion'); a.add_argument('output'); a.add_argument('--pleats',type=int,required=True); a.add_argument('--axis',choices=['x','y'],default='x'); b=s.add_parser('audit'); b.add_argument('cp'); b.add_argument('report'); c=s.add_parser('bisector'); c.add_argument('coords',type=float,nargs=4); args=p.parse_args()
    if args.cmd=='accordion': write_cp(accordion(args.pleats,args.axis),args.output)
    elif args.cmd=='audit': save(args.report,audit(read_cp(args.cp)))
    else: print(json.dumps(bisector(args.coords[:2],args.coords[2:])))
if __name__=='__main__': main()
