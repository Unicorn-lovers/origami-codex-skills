"""Local SEARCH-22.5 candidate adapter; all candidates are unverified."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

ASSIGN = {'b':'B','m':'M','rm':'M','hm':'M','v':'V','rv':'V','av':'V','hv':'V','h':'F','aux':'F','ax':'F','f':'F'}
CONFIGS = {(n,s) for n in range(2,6) for s in ('none','diag','book')} | {(6,'book')}

def config(value):
    n,s = value.split('_',1)
    pair = (int(n),s)
    if pair not in CONFIGS:
        raise ValueError('unsupported database config: '+value)
    return pair

def finite(v):
    if isinstance(v,bool): raise ValueError('expected numeric value')
    v=float(v)
    if not math.isfinite(v): raise ValueError('nonfinite number')
    return v

def normalize_tree(tree):
    nodes, edges = tree['nodes'], tree['edges']
    if not 2 <= len(nodes) <= 128 or len(edges)!=len(nodes)-1:
        raise ValueError('expected 2..128 nodes and n-1 edges')
    pos={}
    for node in nodes:
        i=node['id']
        if type(i) is not int or i in pos: raise ValueError('unique integer IDs required')
        pos[i]=(finite(node['x']),finite(node['y']))
    adj={i:set() for i in pos}; clean=[]
    for e in edges:
        u,v=e['u'],e['v']
        if type(u) is not int or type(v) is not int or u not in pos or v not in pos or u==v or v in adj[u]:
            raise ValueError('invalid/repeated edge')
        length=finite(e['length'])
        if length<1e-5: raise ValueError('length must be >=1e-5 in upstream units')
        adj[u].add(v); adj[v].add(u); clean.append({'u':u,'v':v,'length':length})
    seen=set(); stack=[next(iter(pos))]
    while stack:
        u=stack.pop()
        if u not in seen:
            seen.add(u); stack.extend(adj[u]-seen)
    if len(seen)!=len(pos): raise ValueError('disconnected graph')
    return {'nodes':[{'id':i,'x':p[0],'y':p[1]} for i,p in pos.items()],'edges':clean}

def export_geometry(exact):
    points=[]
    for v in exact['vertices']:
        if len(v)!=8 or any(type(x) is not int for x in v): raise ValueError('expected four rational pairs')
        a,b,c,d=[v[i]/v[i+1] for i in range(0,8,2)]
        points.append([finite(a+(b-d)/math.sqrt(2)),finite(c+(b+d)/math.sqrt(2))])
    if not points: raise ValueError('empty CP')
    xmin,ymin=map(min,zip(*points)); xmax,ymax=map(max,zip(*points))
    span=max(xmax-xmin,ymax-ymin)
    if span<=0 or abs((xmax-xmin)-(ymax-ymin))>span*1e-7: raise ValueError('expected square paper')
    pts=[[(x-xmin)*1000/span,(y-ymin)*1000/span] for x,y in points]
    edges=[]; assignments=[]; rows=[]; used=set(); boundary=[[],[],[],[]]; tol=1e-5
    for u,v,raw in exact['edges']:
        if type(u) is not int or type(v) is not int or not 0<=u<len(pts) or not 0<=v<len(pts) or u==v:
            raise ValueError('invalid edge index')
        key=tuple(sorted((u,v)))
        if key in used: raise ValueError('duplicate edge')
        used.add(key); a,b=pts[u],pts[v]
        if math.dist(a,b)<=1e-9: raise ValueError('zero-length edge')
        t=ASSIGN.get(str(raw).lower())
        if t is None: raise ValueError('unknown assignment: '+str(raw))
        edges.append([u,v]); assignments.append(t)
        if t=='B':
            side=next((i for i,(axis,val) in enumerate([(0,0),(0,1000),(1,0),(1,1000)]) if abs(a[axis]-val)<=tol and abs(b[axis]-val)<=tol),None)
            if side is None: raise ValueError('boundary outside square perimeter')
            axis=1 if side<2 else 0; boundary[side].append(sorted((a[axis],b[axis])))
        if t!='F': rows.append(' '.join([{'B':'1','M':'2','V':'3'}[t]]+[format(x,'.15g') for x in a+b]))
    for intervals in boundary:
        end=0.
        for lo,hi in sorted(intervals):
            if abs(lo-end)>tol: raise ValueError('boundary gap or overlap')
            end=hi
        if abs(end-1000)>tol: raise ValueError('incomplete boundary')
    return {'file_spec':1.1,'file_creator':'SEARCH-22.5 via skill adapter','vertices_coords':pts,'edges_vertices':edges,'edges_assignment':assignments}, '\n'.join(rows)+'\n',assignments.count('F')

def status(root,configs):
    root=Path(root).expanduser().resolve()
    if not configs or len(set(configs))!=len(configs) or any(c not in CONFIGS for c in configs): raise ValueError('invalid or repeated configs')
    if not (root/'database/tilings/query.py').is_file(): return {'status':'unavailable','reason':'upstream checkout missing'}
    missing=[]; db_files=[]
    for n,s in configs:
        for rel in (f'database/tilings/faiss_cache/db_{n}_{s}_data.pkl',f'database/tilings/faiss_cache/db_{n}_{s}_l2.index',f'database/tilings/storage/tilings_{n}_{s}.db'):
            p=root/rel
            if not p.is_file(): missing.append(rel)
            else: db_files.append({'path':rel,'bytes':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns})
    return {'status':'missing_data' if missing else 'files_present','missing':missing,'database_files':db_files,'note':'presence is not an execution test; use trusted data only'}

def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')

def run(root,tree,configs,n,out):
    if type(n) is not int or not 1<=n<=20: raise ValueError('n must be 1..20')
    clean=normalize_tree(tree); root=Path(root).expanduser().resolve(); out=Path(out).expanduser().resolve()
    pre=status(root,configs)
    if pre['status']!='files_present': raise RuntimeError(json.dumps(pre))
    out.mkdir(parents=True,exist_ok=False)
    os.chdir(root); sys.path.insert(0,str(root))
    import networkx as nx
    from database.tilings.query import query_tilings
    from interface.serialization import serialize_cp,serialize_fold,serialize_graph
    g=nx.Graph()
    for node in clean['nodes']: g.add_node(node['id'],pos=[node['x'],node['y']])
    for e in clean['edges']: g.add_edge(e['u'],e['v'],length=e['length'],weight=1/e['length'])
    dump(out/'query.json',tree)
    try:
        rev=subprocess.run(['git','rev-parse','HEAD'],cwd=root,capture_output=True,text=True,check=False)
        revision=rev.stdout.strip() if rev.returncode==0 else None
    except OSError: revision=None
    manifest={'status':'exploratory','engine':'SEARCH-22.5','source':'https://github.com/theplantpsychologist/SEARCH-22.5','revision':revision,'db_configs':configs,'database_files':pre['database_files'],'requested_count':n,'candidates':[],'rejected':[]}
    results=query_tilings(g,db_configs=configs,n=n)
    for r in results:
        meta={k:r.get(k) for k in ('rank','N','symmetry','topology_id','tiling_id','distance')}
        try:
            exact=serialize_cp(r['cp']); fold,cp,omitted=export_geometry(exact)
            dest=out/f"candidate-{int(r['rank']):02d}"; dest.mkdir()
            dump(dest/'exact-cp.json',exact); dump(dest/'candidate.fold',fold)
            (dest/'candidate.cp').write_text(cp,encoding='utf-8')
            dump(dest/'tree.json',serialize_graph(r['tree'])); dump(dest/'folded.json',serialize_fold(r['fold']))
            meta.update({'cp':str(dest/'candidate.cp'),'fold':str(dest/'candidate.fold'),'tree':str(dest/'tree.json'),'flat_auxiliary_omitted':omitted,'cp_sha256':hashlib.sha256(cp.encode()).hexdigest(),'validation':'unverified'})
            manifest['candidates'].append(meta)
        except (ValueError,TypeError,KeyError,ZeroDivisionError,OverflowError) as exc: manifest['rejected'].append({**meta,'reason':str(exc)})
    manifest['status']='exploratory' if manifest['candidates'] else ('export_rejected' if results else 'no_results')
    dump(out/'manifest.json',manifest); return manifest

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--engine-root',required=True); p.add_argument('--tree',required=True,type=Path)
    p.add_argument('--db',action='append',required=True); p.add_argument('--n',type=int,default=5); p.add_argument('--out-dir',required=True)
    a=p.parse_args()
    try: print(json.dumps(run(a.engine_root,json.loads(a.tree.read_text(encoding='utf-8')),[config(x) for x in a.db],a.n,a.out_dir),ensure_ascii=False))
    except Exception as exc: print(f'SEARCH-22.5 failed: {exc}',file=sys.stderr); return 1
    return 0

if __name__=='__main__': raise SystemExit(main())
