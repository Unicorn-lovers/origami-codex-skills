"""Numerical read-only material graph for structure.py. No foldability verdict."""

from __future__ import annotations

import cmath
import json
import math
from collections import defaultdict, deque
from itertools import pairwise

from pattern_geometry import finite_point

EPS = 1e-9
ANGLE = 1e-8


def read(data, fold):
    text = data.decode("utf-8-sig")
    if not fold:
        for index, line in enumerate(text.splitlines(), 1):
            fields = line.split()
            if not fields or fields[0].startswith("#"):
                continue
            if len(fields) != 5 or fields[0] not in {"1", "2", "3", "4"}:
                raise ValueError(f"unsupported CP line {index}")
            a, b, c, d = map(float, fields[1:])
            yield index, "_BMVF"[int(fields[0])], complex(a, b), complex(c, d)
        return
    doc = json.loads(text)
    if not isinstance(doc, dict):
        raise TypeError("expected FOLD object")
    if any("foldedForm" in doc.get(k, []) for k in ("frame_classes", "file_classes")):
        raise ValueError("unfolded root frame required")
    verts = [complex(*finite_point(p)) for p in doc.get("vertices_coords", [])]
    edges, kinds = doc.get("edges_vertices", []), doc.get("edges_assignment", [])
    if (
        not isinstance(edges, list)
        or not isinstance(kinds, list)
        or len(edges) != len(kinds)
    ):
        raise ValueError("missing FOLD edges or assignments")
    for i, (e, k) in enumerate(zip(edges, kinds)):
        if (
            not isinstance(e, list)
            or len(e) != 2
            or any(type(v) is not int or not 0 <= v < len(verts) for v in e)
        ):
            raise ValueError(f"invalid vertex reference at edge {i}")
        if k not in ("B", "M", "V", "U", "F"):
            raise ValueError(f"unsupported assignment at edge {i}")
        yield i, k, verts[e[0]], verts[e[1]]


def cross(a, b):
    return (a.conjugate() * b).imag


def unit(z):
    return z / abs(z)


def straight(z, w):
    c = unit(z).conjugate() * unit(w)
    return c.real < 0 and abs(c.imag) < ANGLE


def xy(p):
    return p.real, p.imag


def split(segments):
    """Split crossings and T junctions virtually, return provenance on both sides."""
    bins = defaultdict(list)

    def snap(p):
        x, y = math.floor(p.real / EPS), math.floor(p.imag / EPS)
        for i in (x - 1, x, x + 1):
            for j in (y - 1, y, y + 1):
                for q in bins.get((i, j), ()):
                    if abs(p - q) <= EPS:
                        return q
        bins[x, y].append(p)
        return p

    cuts, active = {}, []
    for index, kind, a, b in segments:
        if abs(a - b) <= EPS:
            raise ValueError(f"degenerate or unresolved short edge {index}")
        cuts[index] = {snap(a), snap(b)}
        active = [s for s in active if s[2].real >= a.real - EPS]
        r = b - a
        for j, c, d in active:
            if max(a.imag, b.imag) + EPS < min(c.imag, d.imag) or max(
                c.imag, d.imag
            ) + EPS < min(a.imag, b.imag):
                continue
            w = d - c
            # A shared end already fixes the only possible intersection.
            # Nearly parallel continuations make a determinant ratio unstable.
            if a == c or a == d or b == c or b == d:
                v = r if a in (c, d) else -r
                h = w if c in (a, b) else -w
                if abs(unit(v) - unit(h)) < ANGLE:
                    raise ValueError(f"overlap at common endpoint {index}, {j}")
                continue
            div = cross(r, w)
            if abs(div) <= 1e-12 * abs(r) * abs(w):
                if abs(cross(c - a, unit(r))) <= EPS:
                    lo, hi = sorted(((z - a) / unit(r)).real for z in (c, d))
                    if min(hi, abs(r)) - max(0, lo) > EPS:
                        raise ValueError(f"overlap or conflicting marks {index}, {j}")
                continue
            t = cross(c - a, w) / div
            u = cross(c - a, r) / div
            if -EPS / abs(r) <= t <= 1 + EPS / abs(r) and -EPS / abs(
                w
            ) <= u <= 1 + EPS / abs(w):
                p = snap(a + t * r)
                cuts[index].add(p)
                cuts[j].add(p)
        active.append((index, a, b))

    adj = defaultdict(dict)

    def join(p, q, k, ids):
        if p == q or p in adj[q]:
            raise ValueError("overlap or degenerate edge")
        adj[p][q] = adj[q][p] = (k, ids)

    for i, k, a, b in segments:
        for p, q in pairwise(sorted(cuts[i], key=lambda z: abs(z - a))):
            join(p, q, k, [i])
    removed = 0
    for p in list(adj):
        if len(adj[p]) != 2:
            continue
        a, b = adj[p]
        k, l = adj[p][a]
        other, r = adj[p][b]
        if k == other and straight(a - p, b - p):
            join(a, b, k, l + r)
            del adj[p], adj[a][p], adj[b][p]
            removed += 1
    return adj, sum(len(c) - 2 for c in cuts.values()), removed


class Graph:
    def __init__(self, data, fold):
        edges = list(read(data, fold))
        if any(not cmath.isfinite(z) or a == b for _, _, a, b in edges for z in (a, b)):
            raise ValueError("non-finite coordinates or zero-length edge")
        paper = [a for _, k, p, q in edges if k == "B" for a in (p, q)]
        if len(set(paper)) < 3:
            raise ValueError("missing sheet boundary")
        self.origin = complex(min(p.real for p in paper), min(p.imag for p in paper))
        self.scale = max(abs(p - self.origin) for p in paper)
        if not math.isfinite(self.scale) or not self.scale:
            raise ValueError("paper scale")
        segments = []
        self.ignored = []
        for i, k, a, b in edges:
            if k == "F":
                self.ignored.append(i)
                continue
            a, b = sorted(
                ((a - self.origin) / self.scale, (b - self.origin) / self.scale), key=xy
            )
            if max(abs(a), abs(b)) > 1 + EPS:
                raise ValueError("edge outside sheet bounds")
            segments.append((i, k, a, b))
        self.adj, self.ncuts, self.removed = split(
            sorted(segments, key=lambda s: (xy(s[2]), xy(s[3])))
        )
        self.ring = {
            p: sorted(nb, key=lambda q: cmath.phase(q - p))
            for p, nb in self.adj.items()
        }
        self.boundary = {p for p in self.ring if self.borders(p)}
        if any(len(self.borders(p)) != 2 for p in self.boundary):
            raise ValueError("expected single closed paper boundary")
        self.faces, self.left = self.regions()
        self.projection, self.error = self.project()

    def borders(self, p):
        return [q for q, (k, _) in self.adj[p].items() if k == "B"]

    def point(self, p):
        return xy(self.origin + self.scale * p)

    def ids(self, edges):
        return sorted({i for p, q in edges for i in self.adj[p][q][1]})

    def regions(self):
        left = {}
        faces = []
        exterior = 0
        for start, neighbors in self.ring.items():
            for first in neighbors:
                if (start, first) in left:
                    continue
                p, q = start, first
                cycle = []
                while (p, q) not in left:
                    cycle.append((p, q))
                    left[p, q] = len(faces)
                    ring = self.ring[q]
                    p, q = q, ring[ring.index(p) - 1]
                area = sum(cross(a, b) for a, b in cycle) * 0.5
                if area < 0:
                    if any(self.adj[a][b][0] != "B" for a, b in cycle):
                        raise ValueError(
                            "disconnected component or ink outside boundary"
                        )
                    exterior += 1
                    for e in cycle:
                        left[e] = None
                elif not area or len({p for p, q in cycle}) != len(cycle):
                    raise ValueError("isolated, dangling or pinched region")
                else:
                    faces.append(cycle)
        if exterior != 1 or any(
            (left[a, b] is None or left[b, a] is None) != (k == "B")
            for a, nb in self.adj.items()
            for b, (k, _) in nb.items()
        ):
            raise ValueError("expected one simple sheet without holes")
        return faces, left

    def project(self):
        """Reflect one face at a time. Check residual on *every* neighboring pair."""

        def mapped(t, p):
            a, b, rev = t
            return a + b * (p.conjugate() if rev else p)

        transforms = {0: (0j, 1 + 0j, False)}
        queue = deque([0])
        residual = 0.0
        while queue:
            i = queue.popleft()
            t = transforms[i]
            for p, q in self.faces[i]:
                j = self.left[q, p]
                if j is None:
                    continue
                d = unit(q - p) ** 2
                new = (
                    mapped(t, p - d * p.conjugate()),
                    t[1] * (d.conjugate() if t[2] else d),
                    not t[2],
                )
                if j not in transforms:
                    transforms[j] = new
                    queue.append(j)
                else:
                    ref = transforms[j]
                    residual = max(
                        residual,
                        abs(ref[0] - new[0]),
                        abs(ref[1] - new[1]),
                        float(ref[2] != new[2]),
                    )
        if len(transforms) != len(self.faces):
            raise ValueError("disconnected face graph")
        if residual > 1e-7:
            return None, residual
        return {
            p: mapped(transforms[i], p)
            for i, face in enumerate(self.faces)
            for p, q in face
        }, residual
