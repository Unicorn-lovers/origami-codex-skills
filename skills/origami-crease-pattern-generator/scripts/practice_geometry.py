"""Relative all-layer moves. Keep the full material map until CP audit."""

from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from math import pi

from packet_fold import Face, crease_pattern, point, require, snapshot, turn
from shapely import Polygon, union_all
from shapely.affinity import scale
from shapely.errors import GEOSException

DIRECTIONS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))
METRICS = ("width", "height", "area", "reverse", "symmetry", "compactness", "layers")
SHEET = [
    Face([point(v) for v in ((0, 0), (1, 0), (1, 1), (0, 1))], (1, 0, 0, 1, 0, 0), 0)
]


def program(raw):
    require(
        isinstance(raw, (list, tuple)) and len(raw) <= 12,
        "expected at most twelve moves",
    )
    for v in raw:
        require(
            isinstance(v, (list, tuple))
            and len(v) == 3
            and all(type(x) is int for x in v)
            and v[0] in range(8)
            and 1 <= v[1] <= 4
            and v[2] in (0, 1),
            "expected [direction, eighths, under]",
        )
    return tuple(tuple(v) for v in raw)


def step(faces, move):
    (x, y), depth, under = DIRECTIONS[move[0]], move[1], move[2]
    extent = [x * u + y * v for f in faces for u, v in f.pose()]
    h = (max(extent) - (max(extent) - min(extent)) * Fraction(depth, 8)) / (
        x * x + y * y
    )
    return {
        "a": [float(x * h), float(y * h)],
        "b": [float(x * h - y), float(y * h + x)],
        "p": [float(x * h + x), float(y * h + y)],
        "under": bool(under),
    }


def describe(faces):
    state = snapshot(faces)
    shape = union_all([Polygon(c["polygon"]) for c in state["cells"]], grid_size=1e-11)
    require(
        shape.geom_type == "Polygon" and not shape.interiors, "unresolved silhouette"
    )
    x, y, u, v = shape.bounds
    fraction = (
        sum(Polygon(c["polygon"]).area for c in state["cells"] if c["front"] == 1)
        / shape.area
    )
    mirror = scale(shape, xfact=-1, origin="center")
    values = {
        "width": u - x,
        "height": v - y,
        "area": shape.area,
        "reverse": fraction,
        "symmetry": shape.intersection(mirror).area / shape.area,
        "compactness": 4 * pi * shape.area / shape.length**2,
        "layers": state["max_layers"],
    }
    return {k: round(v, 9) for k, v in values.items()}, shape


@lru_cache(maxsize=384)
def pose(plan):
    if not plan:
        return SHEET, None, *describe(SHEET)
    prior = pose(plan[:-1])[0]
    op = step(prior, plan[-1])
    try:
        faces = turn(prior, op)
        return faces, op, *describe(faces)
    except GEOSException as exc:
        raise ValueError("unresolved cell overlay") from exc


def replay(plan):
    require(bool(plan), "empty plan")
    faces, _, _, shape = pose(plan)
    cp, audit = crease_pattern(faces, True)
    require(
        audit["interior_vertex_status"] == "pass"
        and audit["graph_connected"]
        and not audit["topology_issues"],
        "unresolved local audit",
    )
    frames = [pose(plan[:i]) for i in range(len(plan) + 1)]
    return {
        "plan": plan,
        "steps": [s[1] for s in frames[1:]],
        "states": [s[2] for s in frames],
        "outline": [list(p) for p in list(shape.exterior.coords)[:-1]],
        "cp_sha256": sha256(cp.encode()).hexdigest(),
    }, cp


def changes(before, after):
    return {k: round(after[k] - before[k], 9) for k in METRICS}


def forecast_features(state, move):
    x, y = DIRECTIONS[move[0]]
    return {
        **state,
        "depth": move[1] / 8,
        "under": move[2],
        "diagonal": abs(x * y),
        "horizontal": abs(x),
        "vertical": abs(y),
        "nx": x,
        "ny": y,
        "cut_span": (abs(x) * state["width"] + abs(y) * state["height"]) * move[1] / 8,
    }


def lookahead(raw):
    base = program(raw)
    require(bool(base), "supply a sequence")
    (d, f, u), tail = base[0], base[1:]
    original, cp = replay(base)
    variants = []
    for op in [
        ((d + 1) % 8, f, u),
        ((d - 1) % 8, f, u),
        (d, f, 1 - u),
        (d, f % 4 + 1, u),
    ]:
        try:
            row, _ = replay((op,) + tail)
            row["difference"] = [
                changes(a, b) for a, b in zip(original["states"], row["states"])
            ]
            row["status"] = "pass"
        except ValueError as exc:
            row = {"plan": (op,) + tail, "status": "unknown", "reason": str(exc)}
        variants.append(row)
    return {"original": original, "variants": variants}, cp
