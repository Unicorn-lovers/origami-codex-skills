#!/usr/bin/env python3
"""Exact Q(sqrt(2)) arithmetic for 22.5-degree direction lines.
Constructs reference points only, not complete molecules or foldability proof."""
from dataclasses import dataclass
from fractions import Fraction as F
import argparse,json
from pathlib import Path
@dataclass(frozen=True)
class Q2:
    a:F=F(0); b:F=F(0)
    def __post_init__(self):
        object.__setattr__(self,'a',F(self.a));object.__setattr__(self,'b',F(self.b))
    def __add__(self,o):
        o=coerce(o);return Q2(self.a+o.a,self.b+o.b)
    def __neg__(self):return Q2(-self.a,-self.b)
    def __sub__(self,o):return self+-coerce(o)
    def __mul__(self,o):
        o=coerce(o);return Q2(self.a*o.a+2*self.b*o.b,self.a*o.b+self.b*o.a)
    def __truediv__(self,o):
        o=coerce(o);d=o.a**2-2*o.b**2
        if not d:raise ZeroDivisionError('zero algebraic denominator')
        return self*Q2(o.a/d,-o.b/d)
    def sign(self):
        a,b=self.a,self.b
        if not a:return (b>0)-(b<0)
        if not b or (a>0)==(b>0):return (a>0)-(a<0)
        return ((a*a>2*b*b)-(a*a<2*b*b))*((a>0)-(a<0))
    def export(self):return [str(self.a),str(self.b)]
def coerce(v):return v if isinstance(v,Q2) else Q2(*v) if isinstance(v,(list,tuple)) else Q2(v)
def direction(k):
    if not isinstance(k,int) or isinstance(k,bool):raise ValueError('integer direction index')
    x,y=Q2(1),Q2();t=Q2(-1,1)
    for _ in range(k%16):x,y=x-y*t,y+x*t
    return x,y
def cross(a,b):return a[0]*b[1]-a[1]*b[0]
def intersection(p,k,q,j):
    p,q=tuple(map(coerce,p)),tuple(map(coerce,q));r,s=direction(k),direction(j)
    d=cross(r,s)
    if not d.sign():raise ValueError('parallel/coincident lines')
    t=cross(tuple(b-a for a,b in zip(p,q)),s)/d
    return tuple(a+t*b for a,b in zip(p,r))
def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('input');a.add_argument('output');args=a.parse_args();v=json.loads(Path(args.input).read_text());p=intersection(v['p'],v['k'],v['q'],v['j']);Path(args.output).write_text(json.dumps({'point':[x.export() for x in p],'coordinate_basis':'a+b*sqrt(2)','scope':'exact reference point; no CP or foldability claim'},indent=2)+'\n')
if __name__=='__main__':main()
