#!/usr/bin/env python3
"""Failure-directed routing; do not confuse unknown with pass/fail."""
import argparse
from creative_design import load, save
STAGES=[('topology','structure_design'),('allocation','paper_allocation'),('construction','cp_construction'),('local','cp_geometry'),('global','layer_order_or_topology'),('dimensions','allocation_or_shaping'),('surfaces','surface_allocation'),('visibility','layer_access_or_shaping'),('fidelity','subject_shaping'),('three_dimensional','3d_shaping'),('sequence','fold_sequence'),('thickness','paper_and_structure'),('physical','physical_trial')]
def route(report):
    required=set(report.get('required',[])); known={x for x,y in STAGES}
    if not required or not required<=known: raise ValueError('explicit required stages')
    checks=report['checks'];
    for key,dest in STAGES:
        if key not in required: continue
        state=checks.get(key,'unknown')
        if state not in ('pass','fail','unknown'): raise ValueError(f'invalid status {key}')
        if state!='pass': return {'status':'blocked' if state=='unknown' else 'revise','stage':key,'next':dest,'reason':state,'complete':False}
    return {'status':'required_gates_passed','complete':True,'scope':sorted(required),'not_required':sorted(known-required)}
def main():
    p=argparse.ArgumentParser(); p.add_argument('report'); p.add_argument('output'); a=p.parse_args(); save(a.output,route(load(a.report)))
if __name__=='__main__': main()
