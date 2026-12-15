"""Relate independently detected crease junctions to a fixed flat state."""

import itertools
import math

from shapely import (
    LineString,
    Point,
    Polygon,
    box,
    get_parts,
    intersection,
    line_merge,
    union_all,
)
from shapely.geometry.polygon import orient
from structure import analyze


def outline(f):
    # Merge coincident projections at 1e-7 in a 400-unit square, never snap the CP.
    points = [(round(x, 7), round(y, 7)) for x, y in f["Vf"]]
    body = union_all(
        [Polygon([points[i] for i in face]) for face in f["FV"]], grid_size=1e-7
    )
    if body.geom_type != "Polygon" or body.interiors or not body.is_valid:
        raise ValueError("single outline unresolved")
    return orient(body.simplify(1e-7), sign=1)


def convex(poly, tip):
    pts = list(poly.exterior.coords)[:-1]
    for i, (x, y) in enumerate(pts):
        if math.dist((x, y), tip) < 1e-6:
            a, b = pts[i - 1]
            u, v = pts[(i + 1) % len(pts)]
            return (x - a) * (v - y) - (y - b) * (u - x) > 1e-7
    return False


def visible_gap(p, q, boundary):
    """Longest uninterrupted return to the body between two neighboring roots."""
    exposed = intersection(LineString([p, q]), boundary, grid_size=1e-7)
    return round(
        max((line.length for line in get_parts(line_merge(exposed))), default=0), 6
    )


def measure(cp, meta, state):
    f = state["fold"]
    poly = outline(f)
    report = analyze(cp)

    def vertex(p):
        hits = [i for i, v in enumerate(f["V"]) if math.dist(p, v) < 1e-6]
        if len(hits) != 1:
            raise ValueError("material point missing or ambiguous")
        return f["Vf"][hits[0]]

    parts = {}
    for name, material in meta["parts"].items():
        tip = vertex(material["tip"])
        a, b = map(vertex, material["roots"])
        p = Point(tip)
        base = LineString([a, b])
        if base.length <= 1e-6:
            raise ValueError("coincident roots")
        foot = base.interpolate(base.project(p))
        hits = [
            fan
            for fan in report["paired_fans"]
            if math.dist(fan["point"], material["tip"]) < 1e-6
            and all(
                any(math.dist(origin, r) < 1e-6 for r in fan["roots"])
                for origin in material["roots"]
            )
        ]
        parts[name] = {
            "material": material,
            "folded": {"tip": tip, "roots": [a, b], "foot": list(foot.coords[0])},
            "width": round(base.length, 7),
            "depth": round(p.distance(foot), 7),
            "convex": convex(poly, tip),
            "sources": hits[0]["source_ids"] if len(hits) == 1 else [],
        }
    for item in parts.values():
        item["distinct"] = all(
            other is item
            or math.dist(other["folded"]["tip"], item["folded"]["tip"]) > 1e-6
            for other in parts.values()
        )
    return {
        "cp_sha256": report["sha256"],
        "parts": parts,
        "outline": list(poly.exterior.coords),
        "anchors": meta["anchors"],
        **body_metrics(poly, parts),
        "summary": {
            "parts": len(parts),
            "convex_distinct": sum(
                i["convex"] and i["distinct"] for i in parts.values()
            ),
            "matched_fans": sum(bool(i["sources"]) for i in parts.values()),
            "faces": len(f["FV"]),
            "max_layers": max(map(len, state["stacks"])),
        },
        "scope": "One zero-thickness flat state. Source IDs count CP lines from one. Root foot is a projection, not a joint. No human, motion or independent flap claim.",
    }


def body_metrics(poly, parts):
    # A turned-in material corner ceases to mark the edge. Locate the baseline
    # independently at the paired roots, using the silhouette on a plain side.
    limits = list(poly.bounds)
    groups = {i: [] for i in range(4)}
    for item in parts.values():
        geom = item["folded"]
        a, b = geom["roots"]
        axis = 0 if abs(a[0] - b[0]) < 1e-6 else 1
        if abs(a[axis] - b[axis]) > 1e-6 or abs(a[axis] - geom["tip"][axis]) < 1e-6:
            raise ValueError("roots moved off the axis")
        side = axis + (2 if geom["tip"][axis] > a[axis] else 0)
        if groups[side] and abs(limits[side] - a[axis]) > 1e-6:
            raise ValueError("no common baseline for the tips")
        limits[side] = a[axis]
        groups[side].append(geom["roots"])
    body = box(*limits)
    gaps = []
    nominal_gaps = []
    for i, roots in groups.items():
        spans = sorted(sorted(p[1 - i % 2] for p in ab) for ab in roots)
        for (_, u), (v, _) in itertools.pairwise(spans):
            p, q = [limits[i], limits[i]], [limits[i], limits[i]]
            p[1 - i % 2], q[1 - i % 2] = u, v
            nominal_gaps.append(round(v - u, 6))
            gaps.append(visible_gap(p, q, poly.boundary) if v > u else 0)
    return {
        "body": [round(limits[i + 2] - limits[i], 7) for i in range(2)],
        "gaps": gaps,
        "nominal_gaps": nominal_gaps,
        "body_covered_area": round(poly.intersection(body).area, 6),
    }
