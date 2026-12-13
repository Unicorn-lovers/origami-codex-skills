#!/usr/bin/env python3
"""Conservative local screening for normalized straight-edge FOLD on one axis-aligned square. Not a global solver."""
import argparse,json,math,sys
from pathlib import Path

def cross(a,b):return a[0]*b[1]-a[1]*b[0]
def sub(a,b):return (a[0]-b[0],a[1]-b[1])
def check(f,tol=1e-7,angle_tol=1e-4):
    vs=f['vertices_coords'];es=f['edges_vertices'];ass=f['edges_assignment']; errors=[]; notes=[]; local=[]
    def fail(s):errors.append(s)
    if len(es)!=len(ass):return {'status':'invalid_input','errors':['assignment length mismatch']}
    if len(vs)<4 or any(len(x)!=2 or any(type(n) not in (int,float) or not math.isfinite(n) for n in x) for x in vs):return {'status':'invalid_input','errors':['finite 2D coordinates required']}
    if any(len(e)!=2 or any(type(i)!=int or i<0 or i>=len(vs) for i in e) for e in es):return {'status':'invalid_input','errors':['bad edge endpoints']}
    if any(a not in ('M','V','B','F','U') for a in ass):return {'status':'invalid_input','errors':['unsupported edge assignment']}
    lo=[min(v[i] for v in vs) for i in (0,1)]; hi=[max(v[i] for v in vs) for i in (0,1)]; scale=max(hi[i]-lo[i] for i in (0,1)); eps=tol*scale
    if scale<=0:return {'status':'invalid_input','errors':['zero scale']}
    if abs((hi[0]-lo[0])-(hi[1]-lo[1]))>eps:fail('not axis-aligned square bounding box')
    # Normalize coordinates to avoid scale-dependent cross-product tolerance.
    vs=[((x-lo[0])/scale,(y-lo[1])/scale) for x,y in vs];eps=tol
    for i,x in enumerate(vs):
        for j,y in enumerate(vs[:i]):
            if math.dist(x,y)<=eps:fail(f'coincident vertices {j},{i}; normalize first')
    seen=set();adj=[[] for _ in vs]; sides=[[] for _ in range(4)]
    for k,((i,j),a) in enumerate(zip(es,ass)):
        key=tuple(sorted((i,j)));d=math.dist(vs[i],vs[j]);
        if d<=eps:fail(f'zero edge {k}');continue
        if key in seen:fail(f'duplicate edge {k}')
        seen.add(key);adj[i].append((j,a));adj[j].append((i,a))
        if a=='B':
            x,y=vs[i],vs[j]; side=None
            for s,(axis,val) in enumerate(((0,0),(0,1),(1,0),(1,1))):
                if abs(x[axis]-val)<=eps and abs(y[axis]-val)<=eps:side=s;axis2=1-axis;break
            if side is None:fail(f'boundary edge {k} not on square boundary')
            else:sides[side].append(sorted([x[axis2],y[axis2]]))
    for i,intervals in enumerate(sides):
        end=0
        for a,b in sorted(intervals):
            if abs(a-end)>eps:fail(f'boundary side {i} gap or overlap')
            end=max(end,b)
        if abs(end-1)>eps:fail(f'boundary side {i} incomplete')
    # Reject any unsegmented crossing, T junction, or collinear overlap, including reference edges.
    for k,(i,j) in enumerate(es):
        a,b=vs[i],vs[j];r=sub(b,a)
        if math.hypot(*r)<=eps:continue
        for h,(m,n) in enumerate(es[:k]):
            c,d=vs[m],vs[n];s=sub(d,c);den=cross(r,s); delta=sub(c,a); lr=math.hypot(*r);ls=math.hypot(*s)
            if ls<=eps:continue
            if abs(den)>eps*lr*ls:
                t=cross(delta,s)/den;u=cross(delta,r)/den
                if -eps<=t<=1+eps and -eps<=u<=1+eps and not ({i,j}&{m,n}):fail(f'unsplit crossing or T junction {h},{k}')
            elif abs(cross(delta,r))<=eps*lr:
                axis=0 if abs(r[0])>=abs(r[1]) else 1; overlap=min(max(a[axis],b[axis]),max(c[axis],d[axis]))-max(min(a[axis],b[axis]),min(c[axis],d[axis]));
                if overlap>eps:fail(f'collinear overlap {h},{k}')
    if errors:return {'status':'invalid_or_unnormalized','errors':errors,'local':[],'global':'not_checked'}
    unknown=False;violations=0
    for i,(x,y) in enumerate(vs):
        if min(abs(x),abs(y),abs(1-x),abs(1-y))<=eps:continue
        if any(a=='U' for _,a in adj[i]):unknown=True;local.append({'vertex':i,'status':'unknown_unassigned'});continue
        rays=[(math.atan2(vs[j][1]-y,vs[j][0]-x),a) for j,a in adj[i] if a in ('M','V')];rays.sort();n=len(rays)
        if n==0:continue
        sectors=[(rays[(j+1)%n][0]-rays[j][0])%(2*math.pi) for j in range(n)] if n>1 else [2*math.pi]
        err=abs(math.degrees(sum(sectors[::2]))-180); mv=abs(sum(1 if a=='M' else -1 for _,a in rays)); passed=n%2==0 and err<=angle_tol and mv==2
        violations+=not passed;local.append({'vertex':i,'degree':n,'kawasaki_error_deg':err,'maekawa_abs_difference':mv,'status':'pass' if passed else 'fail'})
    return {'status':'local_fail' if violations else ('unknown_unassigned' if unknown or 'U' in ass else 'local_screen_pass'),'violations':violations,'local':local,'global':'not_checked','path':'not_checked','thickness':'not_checked','scope':'ideal fully flat active M/V folds; axis-aligned square; F ignored; U unknown','tolerance':{'relative_position':tol,'angle_deg':angle_tol}}
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('fold');args=ap.parse_args(); print(json.dumps(check(json.loads(Path(args.fold).read_text())),ensure_ascii=False,indent=2))
