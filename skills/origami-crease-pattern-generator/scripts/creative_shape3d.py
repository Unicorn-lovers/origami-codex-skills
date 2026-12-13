#!/usr/bin/env python3
"""Numerical zero-thickness 3D origami pose solver. Rigid triangle lengths and
signed hinge targets; no continuous collision-free or physical-folding claim.
Input: 2D material vertices, CCW triangles, optional initial 3D pose, hinge
angles in degrees (directed edge, left/right triangle determined by winding).
"""
import argparse, math, json, hashlib
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
from creative_design import load, save


def mesh(spec):
    p=np.asarray(spec['vertices'],float); faces=np.asarray(spec['triangles'],int)
    if p.ndim!=2 or p.shape[1]!=2 or len(p)<3 or not np.isfinite(p).all() or faces.ndim!=2 or faces.shape[1]!=3 or len(faces)<1: raise ValueError('2D points and triangle indices required')
    if len(p)>350 or len(faces)>700 or faces.min()<0 or faces.max()>=len(p): raise ValueError('mesh limit or index')
    if len({tuple(row) for row in p})!=len(p): raise ValueError('duplicate vertices')
    if set(faces.ravel())!=set(range(len(p))): raise ValueError('unused vertex')
    area=np.cross(np.pad(p[faces[:,1]]-p[faces[:,0]],((0,0),(0,1))),np.pad(p[faces[:,2]]-p[faces[:,0]],((0,0),(0,1))))[:,2]
    if np.any(area<=1e-12): raise ValueError('triangles must be nondegenerate and CCW')
    edge_map={}
    for k,t in enumerate(faces):
        for a,b in zip(t,np.roll(t,-1)):
            key=tuple(sorted((int(a),int(b)))); edge_map.setdefault(key,[]).append((k,int(a),int(b)))
    for e,v in edge_map.items():
        if len(v)>2 or len(v)==2 and v[0][1:]==v[1][1:]: raise ValueError('nonmanifold or inconsistent winding')
    # Material triangulation must be a connected non-overlapping square sheet.
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union
    polygons=[Polygon(p[t]) for t in faces]; union=unary_union(polygons); extent=np.ptp(p,axis=0); side=float(extent[0]); origin=p.min(axis=0)
    if side<=0 or abs(extent[1]-side)>1e-8*side or abs(sum(t.area for t in polygons)-side**2)>1e-8*side**2 or union.symmetric_difference(box(*origin,*(origin+side))).area>1e-8*side**2: raise ValueError('material triangles must tile exactly one square, no overlap or holes')
    edges=np.array(sorted(edge_map)); lengths=np.linalg.norm(p[edges[:,1]]-p[edges[:,0]],axis=1)
    hinges={}
    for h in spec['hinges']:
        a,b=h['edge']; theta=float(h['angle_deg']); key=tuple(sorted((a,b)))
        if not math.isfinite(theta) or abs(theta)>180 or key in hinges or key not in edge_map or len(edge_map[key])!=2: raise ValueError('hinge must be unique internal edge and finite angle [-180,180]')
        # Internal edges use the sorted orientation. Reverse edge reverses both normals and direction, same signed angle convention.
        hinges[key]=theta
    # Unspecified interior edges are rigid triangulation seams, never free hinges.
    for e,inc in edge_map.items():
        if len(inc)==2: hinges.setdefault(e,0.)
    hdata=[]
    for (a,b),theta in sorted(hinges.items()):
        inc=edge_map[a,b]; left=next(k for k,x,y in inc if (x,y)==(a,b)); right=next(k for k,x,y in inc if (x,y)==(b,a)); hdata.append((a,b,left,right,theta))
    return p,faces,edges,lengths,hdata,side


def normals(q,f):
    n=np.cross(q[f[:,1]]-q[f[:,0]],q[f[:,2]]-q[f[:,0]])
    return n/np.maximum(np.linalg.norm(n,axis=1)[:,None],1e-12)


def hinge_values(q,f,hd):
    if not hd:return np.empty((0,2))
    a,b,l,r=np.asarray([h[:4] for h in hd],int).T; n=normals(q,f); v=q[b]-q[a]; v/=np.maximum(np.linalg.norm(v,axis=1)[:,None],1e-12)
    return np.column_stack([np.einsum('ij,ij->i',n[l],n[r]),np.einsum('ij,ij->i',v,np.cross(n[l],n[r]))])


def collision_screen(q,f,tol):
    """Broad phase only: report overlapping 3D bounding boxes for non-edge-
    adjacent triangles. Cannot prove absence of collision at adjacent faces,
    and overlap may be a false positive. Never called a collision proof."""
    lo=q[f].min(axis=1); hi=q[f].max(axis=1); pairs=[]
    for i in range(len(f)):
        for j in range(i+1,len(f)):
            if len(set(f[i])&set(f[j]))>=2:continue
            if np.all(lo[i]<=hi[j]+tol) and np.all(lo[j]<=hi[i]+tol):pairs.append([i,j])
    return {'possible_nonadjacent_contacts':pairs,'status':'unknown','scope':'AABB broad phase only, excludes edge-adjacent pairs; no swept collision check'}


def solve(spec,restarts=4,max_nfev=500,seed=17):
    if not 1<=restarts<=20 or not 1<=max_nfev<=5000: raise ValueError('search budget')
    p,f,e,l,hd,side=mesh(spec); p=p/side; l=l/side; base=np.column_stack([p,np.zeros(len(p))]); target=np.radians([h[4] for h in hd]); desired=np.column_stack([np.cos(target),np.sin(target)]); rng=np.random.default_rng(seed)
    initial=np.asarray(spec.get('initial_3d',base*side),float)/side
    if initial.shape!=base.shape or not np.isfinite(initial).all():raise ValueError('initial_3d shape')
    # Optimize pose with weak translation anchor, not fictitious sheet stretch.
    def fun(z):
        q=z.reshape(-1,3); lengths=(np.linalg.norm(q[e[:,0]]-q[e[:,1]],axis=1)-l)/l; angles=(hinge_values(q,f,hd)-desired).ravel(); anchor=(q[0]-initial[0]); return np.r_[lengths*10,angles,anchor]
    best=None
    for k in range(restarts):
        q=initial.copy() if k==0 else initial+rng.normal(0,.035,initial.shape)
        res=least_squares(fun,q.ravel(),max_nfev=max_nfev,ftol=1e-10,xtol=1e-10,gtol=1e-10)
        if best is None or res.cost<best.cost:best=res
        if res.cost<1e-18:break
    q=best.x.reshape(-1,3); rel=np.abs(np.linalg.norm(q[e[:,0]]-q[e[:,1]],axis=1)-l)/l; hval=hinge_values(q,f,hd); actual=np.arctan2(hval[:,1],hval[:,0]); err=np.abs(np.degrees(np.arctan2(np.sin(actual-target),np.cos(actual-target))))
    rigid=float(max(rel)); angle=float(max(err,default=0.)); passed=rigid<=1e-5 and angle<=.1
    q=q*side
    return {'status':'pose_constraints_passed' if passed else 'pose_constraints_unresolved','scope':'zero-thickness static triangular pose; physical foldability, layer ordering, exact collisions and continuous motion unknown','vertices_3d':q.tolist(),'triangles':f.tolist(),'max_relative_edge_error':rigid,'max_hinge_error_deg':angle,'hinges':[{'edge':[a,b],'target_deg':t,'actual_deg':float(math.degrees(v))} for (a,b,_,_,t),v in zip(hd,actual)],'collision_screen':collision_screen(q,f,side*1e-7),'physical_gate':'unknown','oriedita_gate':'unknown','solver_converged':bool(best.success),'cost':float(best.cost)}


def write_obj(result,path):
    Path(path).write_text('# Zero-thickness static origami pose; not physical proof\n'+''.join('v %.12g %.12g %.12g\n'%tuple(v) for v in result['vertices_3d'])+''.join('f %d %d %d\n'%tuple(x+1 for x in f) for f in result['triangles']))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('spec');p.add_argument('outdir');p.add_argument('--restarts',type=int,default=4);p.add_argument('--max-nfev',type=int,default=500);a=p.parse_args();out=Path(a.outdir);out.mkdir(parents=True,exist_ok=False);r=solve(load(a.spec),a.restarts,a.max_nfev);r['input_sha256']=hashlib.sha256(Path(a.spec).read_bytes()).hexdigest();save(out/'pose.json',r);write_obj(r,out/'pose.obj');print(json.dumps({'status':r['status'],'max_relative_edge_error':r['max_relative_edge_error'],'max_hinge_error_deg':r['max_hinge_error_deg']}))
if __name__=='__main__':main()
