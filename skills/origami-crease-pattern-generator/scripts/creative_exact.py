#!/usr/bin/env python3
"""Exact predicates for finite decimal coordinates. No global folding claim.
Rational arithmetic describes the serialized input, not an intended irrational construction.
"""
import argparse, math, json
from fractions import Fraction as F
from functools import cmp_to_key
from collections import defaultdict
from pathlib import Path

def q(x):
    if type(x) is F:return x
    if isinstance(x,bool): raise ValueError('boolean is not a coordinate')
    return F(str(x))
def sub(a,b): return tuple(x-y for x,y in zip(a,b))
def dot(a,b): return sum(x*y for x,y in zip(a,b))
def cross(a,b): return a[0]*b[1]-a[1]*b[0]
def mul(a,b): return (a[0]*b[0]-a[1]*b[1],a[0]*b[1]+a[1]*b[0])
def conj(a): return (a[0],-a[1])
def sign(x): return (x>0)-(x<0)
def half(a): return 0 if a[1]>0 or a[1]==0 and a[0]>=0 else 1
def cmp(a,b): return sign(half(a)-half(b)) or -sign(cross(a,b))
def on(a,b,p): return cross(sub(b,a),sub(p,a))==0 and dot(sub(p,a),sub(p,b))<=0
def parse_exact(path):
    rows=[]
    for line in Path(path).read_text().splitlines():
        if not line.strip():continue
        c,*v=line.split()
        if len(v)!=4:raise ValueError('bad row')
        rows.append((int(c),*map(q,v)))
    return rows

def _overlapping_boxes(seg):
    """Exact rank sweep. A tied endpoint remains active for contact checks."""
    ranks = [
        {x: i for i, x in enumerate(sorted({p[axis] for _, a, b in seg for p in (a, b)}))}
        for axis in (0, 1)
    ]
    boxes = []
    for i, (_, a, b) in enumerate(seg):
        x, u = sorted((ranks[0][a[0]], ranks[0][b[0]]))
        y, v = sorted((ranks[1][a[1]], ranks[1][b[1]]))
        boxes.append((x, u, y, v, i))
    active = []
    for x, u, y, v, i in sorted(boxes):
        active = [box for box in active if box[0] >= x]
        for _, lo, hi, j in active:
            if lo <= v and hi >= y:
                yield (i, j) if i < j else (j, i)
        active.append((u, y, v, i))


def topology(rows):
    """Axis-aligned square; complete outer edge partition; exact planar embedding."""
    if not rows: raise ValueError('empty CP')
    seg=[]; issues=[]; seen=set(); vertices=set(); adjacency=defaultdict(set)
    for c,x,y,u,v in rows:
        if c not in (1,2,3):raise ValueError('unsupported assignment')
        a,b=(q(x),q(y)),(q(u),q(v)); key=tuple(sorted((a,b)))
        if a==b:issues.append('zero segment')
        if key in seen:issues.append('duplicate/conflicting segment')
        seen.add(key);seg.append((c,a,b));vertices.update((a,b));adjacency[a].add(b);adjacency[b].add(a)
    bd=[(a,b) for c,a,b in seg if c==1]; bv={p for e in bd for p in e}
    if not bv:return seg,set(),['missing paper boundary'],False
    x0=min(p[0] for p in bv); x1=max(p[0] for p in bv);y0=min(p[1] for p in bv);y1=max(p[1] for p in bv)
    if x1-x0!=y1-y0 or x1==x0:issues.append('boundary not a nondegenerate square')
    intervals=[[],[],[],[]]
    for a,b in bd:
        if a[0]==b[0]==x0: intervals[0].append(tuple(sorted((a[1],b[1]))))
        elif a[0]==b[0]==x1: intervals[1].append(tuple(sorted((a[1],b[1]))))
        elif a[1]==b[1]==y0: intervals[2].append(tuple(sorted((a[0],b[0]))))
        elif a[1]==b[1]==y1: intervals[3].append(tuple(sorted((a[0],b[0]))))
        else:issues.append('boundary segment off square edge')
    for k,ints in enumerate(intervals):
        end=y0 if k<2 else x0; target=y1 if k<2 else x1
        for a,b in sorted(ints):
            if a!=end or b<=a:issues.append('boundary gap or overlap')
            end=b
        if end!=target:issues.append('incomplete square boundary')
    for p in vertices:
        if not(x0<=p[0]<=x1 and y0<=p[1]<=y1):issues.append('vertex outside paper')
    for c,a,b in seg:
        if c!=1 and (a[0]==b[0] and a[0] in (x0,x1) or a[1]==b[1] and a[1] in (y0,y1)):issues.append('fold on boundary')
    for i,j in _overlapping_boxes(seg):
        _,a,b=seg[i]; _,c,d=seg[j]
        r,s=sub(b,a),sub(d,c); den=cross(r,s)
        if den:
            t=cross(sub(c,a),s)/den; u=cross(sub(c,a),r)/den
            if 0<=t<=1 and 0<=u<=1 and (0<t<1 or 0<u<1):issues.append(f'unsplit intersection {i},{j}')
        elif r!=(0,0) and cross(sub(c,a),r)==0:
            k=0 if r[0] else 1; lo=max(min(a[k],b[k]),min(c[k],d[k]));hi=min(max(a[k],b[k]),max(c[k],d[k]))
            if lo<hi:issues.append(f'collinear overlap {i},{j}')
    visited=set(); stack=[next(iter(vertices))]
    while stack:
        p=stack.pop()
        if p in visited:continue
        visited.add(p);stack.extend(adjacency[p]-visited)
    return seg,bv,sorted(set(issues)),visited==vertices

def sectors(rays):
    return [(dot(a,b),cross(a,b)) for a,b in zip(rays,rays[1:]+rays[:1])]
def kawasaki(arcs):
    # Alternate angular sum is strictly between 0 and 2pi; product negative real iff pi.
    p=(F(1),F(0))
    for a in arcs[::2]:p=mul(p,a)
    return p[1]==0 and p[0]<0

def crimp(arcs,mv,limit=10000):
    """Witness search via opposite-MV non-strict local minima. No witness or
    budget exhaustion is unknown, unless an independent necessary condition fails.
    Crimp reconstruction uses angle prev + next - min (complex product)."""
    remaining=[limit]
    if len(arcs)>128:return None
    def go(a,m):
        remaining[0]-=1
        if remaining[0]<0:return None
        n=len(a)
        if n==2:return [] if cmp(a[0],a[1])==0 and m[0]==m[1] else None
        for i in range(n):
            if cmp(a[i],a[i-1])>0 or cmp(a[i],a[(i+1)%n])>0 or m[i]==m[(i+1)%n]:continue
            # Rotate so minimum sector is index 1; remove its two bounding creases.
            k=(i-1)%n; b=a[k:]+a[:k]; v=m[k:]+m[:k]
            merged=mul(mul(b[0],b[2]),conj(b[1])); factor=max(abs(x) for x in merged); merged=tuple(x/factor for x in merged); out=go([merged]+b[3:],[v[0]]+v[3:])
            if out is not None:return [{'sector_index':i,'bounding_assignments':[m[i],m[(i+1)%n]]}]+out
        return None
    return go(arcs,mv)

def vertex(rays, angle_tol=1e-4):
    rays=sorted(rays,key=cmp_to_key(lambda a,b:cmp(a[0],b[0])))
    v=[r for r,c in rays]; m=[c for r,c in rays]; n=len(v)
    if n<2 or n%2 or abs(m.count(2)-m.count(3))!=2:return {'status':'fail','reason':'degree_or_maekawa'}
    a=sectors(v)
    if any(y==0 and x>0 for x,y in a):return {'status':'fail','reason':'coincident_rays'}
    exact=kawasaki(a); deg=[math.degrees(math.atan2(float(y),float(x)))%360 for x,y in a]; err=abs(sum(deg[::2])-180)
    if not exact and err>angle_tol:return {'status':'fail','reason':'kawasaki','kawasaki_error_deg':err}
    # Strict local minimum with same MV: a necessary condition. For rounded
    # coordinates ignore tiny angular differences in the numerical screen.
    bad=[i for i in range(n) if cmp(a[i],a[i-1])<0 and cmp(a[i],a[(i+1)%n])<0 and m[i]==m[(i+1)%n]] if n>2 else []
    robust=[i for i in bad if min(deg[i-1],deg[(i+1)%n])-deg[i]>angle_tol]
    if (exact and bad) or robust:return {'status':'fail','reason':'big_little_big','sectors':bad,'kawasaki_exact':exact}
    if not exact:return {'status':'unknown','reason':'rounded_kawasaki_not_exact','kawasaki_error_deg':err}
    witness=crimp(a,m)
    return {'status':'pass' if witness is not None else 'unknown','reason':'exact_crimp_witness' if witness is not None else 'no_witness_within_search','kawasaki_exact':True,'crimps':witness}

def audit_exact(rows,angle_tol=1e-4):
    seg,boundary,issues,connected=topology(rows);adj=defaultdict(list)
    for c,a,b in seg:
        if c!=1 and a!=b:adj[a].append((sub(b,a),c));adj[b].append((sub(a,b),c))
    records=[]
    for p,rays in sorted(adj.items()):
        if p not in boundary:records.append({'point':[str(x) for x in p],**vertex(rays,angle_tol)})
    status='fail' if issues or any(v['status']=='fail' for v in records) else 'unknown' if not connected or any(v['status']=='unknown' for v in records) else 'pass'
    return {'scope':'exact decimal square topology and interior single-vertex crimp witnesses only; boundary folding, global layers, physical motion separate','topology_issues':issues,'graph_connected':connected,'interior_vertices':records,'interior_vertex_status':status,'global_status':'unknown'}

def tree_certificate(spec,points,scale):
    from creative_design import validate
    _,leaves,_,_=validate(spec)
    if set(points)!=set(leaves):raise ValueError('leaf IDs mismatch')
    p={k:tuple(map(q,v)) for k,v in points.items()}; s=q(scale)
    if s<=0 or any(len(v)!=2 or any(x<0 or x>1 for x in v) for v in p.values()):raise ValueError('scale or coordinate out of bounds')
    g=defaultdict(list)
    for e in spec['edges']:
        a,b,l=e['a'],e['b'],q(e['length']);g[a].append((b,l));g[b].append((a,l))
    pairs=[]
    for i,a in enumerate(leaves):
        stack=[(a,None,F(0))];ds={}
        while stack:
            x,prev,d=stack.pop();ds[x]=d;stack.extend((y,x,d+l) for y,l in g[x] if y!=prev)
        for b in leaves[i+1:]:
            d=ds[b];dist=dot(sub(p[a],p[b]),sub(p[a],p[b]));slack=dist-(s*d)**2
            pairs.append({'a':a,'b':b,'tree_distance':str(d),'squared_slack':str(slack),'status':'violated' if slack<0 else 'active_exact' if slack==0 else 'inactive_exact'})
    return {'status':'metric_exact_feasible' if all(x['status']!='violated' for x in pairs) else 'metric_exact_infeasible','pairs':pairs,'scope':'finite decimal tree metric only; exact equality identifies active metric pairs, not a constructed molecule or finished base','cp_status':'unknown'}

def main():
    a=argparse.ArgumentParser();sp=a.add_subparsers(dest='cmd',required=True); c=sp.add_parser('cp');c.add_argument('input');c.add_argument('output');t=sp.add_parser('tree');t.add_argument('spec');t.add_argument('layout');t.add_argument('output');args=a.parse_args()
    if args.cmd=='cp':r=audit_exact(parse_exact(args.input))
    else:
        spec=json.loads(Path(args.spec).read_text());l=json.loads(Path(args.layout).read_text());r=tree_certificate(spec,l['points'],l.get('scale',l.get('audit',{}).get('scale')))
    Path(args.output).write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
