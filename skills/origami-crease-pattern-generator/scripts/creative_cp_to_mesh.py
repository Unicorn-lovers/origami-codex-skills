#!/usr/bin/env python3
"""Convert a planarized square CP into a triangulated material mesh for 3D posing.
Only convex faces supported; triangulation diagonals are rigid seams.
"""
import argparse, hashlib, math
from pathlib import Path
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize
from creative_design import save, load
from creative_geometry import read_cp
from creative_shape3d import mesh


def convert(rows, mountain=-90., valley=90., overrides=None):
    overrides=overrides or {}; pts=[]; ix={}; tris=[]; creases={}; edges=set()
    def idx(p):
        p=tuple(round(float(x),10) for x in p)
        if p not in ix:ix[p]=len(pts);pts.append(list(p))
        return ix[p]
    lines=[]
    for k,(c,x,y,u,v) in enumerate(rows):
        a,b=idx((x,y)),idx((u,v)); key=tuple(sorted((a,b)))
        if key in edges:raise ValueError('duplicate segment')
        edges.add(key); lines.append(LineString([pts[a],pts[b]]))
        if c!=1:creases[key]=float(overrides.get(str(k),mountain if c==2 else valley))
    if any(str(k) not in {str(i) for i,r in enumerate(rows) if r[0]!=1} for k in overrides): raise ValueError('unknown override row')
    faces=list(polygonize(lines)); used=set()
    for f in faces:
        if f.interiors or abs(f.area-f.convex_hull.area)>1e-8*max(1.,f.area):raise ValueError('nonconvex or holed face requires explicit triangulation')
        q=list(f.exterior.coords)[:-1]; ids=[idx(p) for p in q]
        # Orient CCW, choose a fan origin with no zero-area triangles; collinear boundary points may need another triangulator.
        signed=sum(q[i][0]*q[(i+1)%len(q)][1]-q[(i+1)%len(q)][0]*q[i][1] for i in range(len(q)))
        if signed<0:ids.reverse()
        for i in range(len(ids)):used.add(tuple(sorted((ids[i],ids[(i+1)%len(ids)]))))
        def area(a,b,c):
            p,q,r=[pts[i] for i in (a,b,c)];return (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
        fan=None
        for k in range(len(ids)):
            a=ids[k:]+ids[:k]; t=[[a[0],a[i],a[i+1]] for i in range(1,len(a)-1)]
            if all(area(*x)>1e-12 for x in t):fan=t;break
        if fan is None:raise ValueError('face needs constrained triangulator')
        tris+=fan
    if used!=edges:raise ValueError('CP not planarized or contains dangling/unused edges')
    spec={'vertices':pts,'triangles':tris,'hinges':[{'edge':list(e),'angle_deg':a} for e,a in sorted(creases.items())]}
    mesh(spec);return spec


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('cp');p.add_argument('output');p.add_argument('--mountain',type=float,default=-90.);p.add_argument('--valley',type=float,default=90.);p.add_argument('--overrides',help='JSON mapping zero-based CP row number to angle in degrees');a=p.parse_args();r=convert(read_cp(a.cp),a.mountain,a.valley,load(a.overrides) if a.overrides else None);r['cp_sha256']=hashlib.sha256(Path(a.cp).read_bytes()).hexdigest();save(a.output,r)
if __name__=='__main__':main()
