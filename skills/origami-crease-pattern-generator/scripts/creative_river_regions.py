#!/usr/bin/env python3
"""Compute clipped terminal disks and candidate reservation bands for tree cuts.
The expanded-disk bands are geometric proposals, NOT Lang river/molecule proof.
"""
import argparse, math
from itertools import combinations
from shapely.geometry import Point, box, mapping
from shapely.ops import unary_union
from creative_design import load, save, validate, audit_layout


def reserve(spec,points,scale,resolution=48):
    if not 8<=resolution<=128:raise ValueError('resolution 8..128')
    graph,leaves,_,_=validate(spec); a=audit_layout(spec,points,scale)
    if a['status']!='metric_feasible':raise ValueError('layout fails necessary tree metric')
    paper=box(0,0,1,1)
    def disk(name,r):return Point(points[name]).buffer(r,quad_segs=resolution)
    discs={k:disk(k,scale*graph[k][0][1]).intersection(paper) for k in leaves}; leaf_union=unary_union(list(discs.values()))
    def side(root,blocked):
        todo=[(root,blocked,0.)]; out={}
        while todo:
            x,prev,d=todo.pop()
            if x in leaves:out[x]=d*scale
            todo.extend((n,x,d+v) for n,v in graph[x] if n!=prev)
        return out
    selected=[]; alternatives=[]
    for e in spec['edges']:
        u,v=e['a'],e['b']
        if u in leaves or v in leaves:continue
        length=scale*e['length']; choices=[]
        for x,y in [(u,v),(v,u)]:
            distances=side(x,y)
            inner=unary_union([disk(k,r) for k,r in distances.items()]); outer=unary_union([disk(k,r+length) for k,r in distances.items()]); band=outer.difference(inner).intersection(paper)
            leaf_overlap=band.intersection(leaf_union).area; prior_overlap=sum(band.intersection(p).area for p in selected)
            choices.append((leaf_overlap+prior_overlap,-band.area, x,band,leaf_overlap,prior_overlap))
        choices.sort(key=lambda a:a[:3]); _,_,root,band,lo,po=choices[0]; selected.append(band)
        alternatives.append({'edge':[u,v],'width_parameter':length,'chosen_expansion_from':root,'area':band.area,'overlap_with_terminal_disks':lo,'overlap_with_prior_bands':po,'geometry':mapping(band),'alternative_areas':[{'from':c[2],'area':c[3].area,'overlap_score':c[0]} for c in choices]})
    reserved=unary_union([leaf_union,*selected]); overlap=sum(a.intersection(b).area for a,b in combinations(discs.values(),2))
    return {'status':'reservation_candidates_only','scope':'polygonal approximations of clipped terminal disks and one-sided expanded-disk bands; no guaranteed disjoint river topology or crease construction','terminal_disks':[{'id':k,'radius':scale*graph[k][0][1],'area':v.area,'geometry':mapping(v)} for k,v in discs.items()],'terminal_pair_overlap_area':overlap,'river_candidates':alternatives,'reserved_union_area':reserved.area,'unreserved_area':paper.difference(reserved).area,'river_geometry_gate':'unknown','surface_gate':'unknown','cp_gate':'unknown'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('spec');p.add_argument('layout');p.add_argument('output');a=p.parse_args();l=load(a.layout);save(a.output,reserve(load(a.spec),l['points'],l.get('scale',l.get('audit',{}).get('scale'))))
if __name__=='__main__':main()
