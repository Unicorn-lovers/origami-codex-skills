"""Fold a zero-thickness square by straight, all-layer packet turns.

Coordinates start in the unit square, x right and y down. Each step gives
two points a, b on the line and a point p on the moving side. The reversed
moving stack goes on top by default, or underneath with under=True.
"""

from collections import defaultdict
from fractions import Fraction
from itertools import pairwise
from typing import NamedTuple

from creative_exact import audit_exact
from shapely import Polygon, STRtree, polygonize, union_all
from shapely.errors import GEOSException

MAX_STEPS = 24
MAX_FACES = 128
MAX_CELLS = 4096
GRID = 1e-11
TOL = 1e-8


def require(test, message):
    if not test:
        raise ValueError(message)


def point(v):
    require(
        isinstance(v, (list, tuple))
        and len(v) == 2
        and all(type(x) in (int, float) and -10 <= x <= 10 for x in v),
        "expected a finite coordinate pair within [-10, 10]",
    )
    return tuple(Fraction(str(x)) for x in v)


def ring(poly):
    return pairwise([*poly, poly[0]])


def area(poly):
    return sum(x * v - u * y for (x, y), (u, v) in ring(poly)) / 2


def transform(m, p):
    a, b, d, e, x, y = m
    u, v = p
    return a * u + b * v + x, d * u + e * v + y


def reflect(m, normal, offset):
    # Reflect each basis vector and then the translated origin.
    a, b, d, e, x, y = m
    nx, ny = normal
    f = 2 / (nx * nx + ny * ny)
    k = f * (a * nx + d * ny)
    h = f * (b * nx + e * ny)
    t = f * (x * nx + y * ny - offset)
    return a - k * nx, b - h * nx, d - k * ny, e - h * ny, x - t * nx, y - t * ny


class Face(NamedTuple):
    paper: list
    matrix: tuple
    front: int

    def pose(self):
        return [transform(self.matrix, p) for p in self.paper]


def divide(face, normal, offset):
    """Clip material polygons directly with exact signed distances in the pose."""
    nx, ny = normal
    ds = [nx * x + ny * y - offset for x, y in face.pose()]
    fixed, moving = [], []
    for i, q in enumerate(face.paper):
        u, v = ds[i - 1], ds[i]
        if u * v < 0:
            t = u / (u - v)
            cross = tuple(a + t * (b - a) for a, b in zip(face.paper[i - 1], q))
            fixed.append(cross)
            moving.append(cross)
        if v <= 0:
            fixed.append(q)
        if v >= 0:
            moving.append(q)
    return fixed, moving


def turn(faces, step):
    require(
        isinstance(step, dict)
        and {"a", "b", "p"} <= step.keys() <= {"a", "b", "p", "under"},
        "expected a, b, p and optional under",
    )
    under = step.get("under", False)
    require(type(under) is bool, "under must be boolean")
    (x, y), (u, v), (px, py) = [point(step[k]) for k in ("a", "b", "p")]
    nx, ny = y - v, u - x
    require(nx * nx + ny * ny > Fraction(1, 10**20), "degenerate fold line")
    offset = nx * x + ny * y
    side = nx * px + ny * py - offset
    require(
        side * side > (nx * nx + ny * ny) * Fraction(1, 10**20), "ambiguous moving side"
    )
    if side < 0:
        nx, ny, offset = -nx, -ny, -offset
    fixed, moving = [], []
    for face in faces:
        low, high = divide(face, (nx, ny), offset)
        if len(low) >= 3:
            fixed.append(Face(low, face.matrix, face.front))
        if len(high) >= 3:
            moving.append(
                Face(high, reflect(face.matrix, (nx, ny), offset), 1 - face.front)
            )
    require(len(moving) + len(fixed) > len(faces), "line must cut through the packet")
    require(len(moving) + len(fixed) <= MAX_FACES, "too many faces")
    moving.reverse()
    return moving + fixed if under else fixed + moving


def coords(vertices):
    return [[float(x), float(y)] for x, y in vertices]


def snapshot(faces):
    """Material and stack order are exact. Validate the numerical cell overlay."""
    rows, shapes = [], []
    total = 0
    for face in faces:
        a, b, d, e, _, _ = face.matrix
        require(
            a * a + d * d == b * b + e * e == 1 and a * b + d * e == 0,
            "non-isometric face",
        )
        pose = face.pose()
        size = area(face.paper)
        require(
            size > Fraction(1, 10**12) and area(pose) == size * (-1) ** face.front,
            "unresolved or inverted face",
        )
        total += size
        polygon = coords(pose)
        rows.append(
            {
                "paper": coords(face.paper),
                "polygon": polygon,
                "matrix": list(map(float, face.matrix)),
                "front": face.front,
            }
        )
        shapes.append(Polygon(polygon))
    require(total == 1, "material area changed")
    require(all(p.is_valid for p in shapes), "invalid projected shape")
    lines = union_all([p.boundary for p in shapes], grid_size=GRID)
    regions = polygonize([lines]).geoms
    require(0 < len(regions) <= MAX_CELLS, "too many or no regions")
    tree = STRtree(shapes)
    membership = [[] for _ in faces]
    cells = []
    visible = weighted = 0.0
    for part in regions:
        ids = sorted(
            map(int, tree.query(part.representative_point(), predicate="within"))
        )
        if not ids:
            continue
        require(not part.interiors, "unresolved hole in projected region")
        visible += part.area
        weighted += part.area * len(ids)
        for i in ids:
            membership[i].append(part)
        cells.append(
            {
                "polygon": coords(list(part.exterior.coords)[:-1]),
                "layers": ids,
                "front": faces[ids[-1]].front,
                "back": 1 - faces[ids[0]].front,
            }
        )
    for shape, pieces in zip(shapes, membership):
        require(
            pieces and shape.symmetric_difference(union_all(pieces)).area < TOL,
            "layer coverage mismatch",
        )
    cover = union_all(shapes, grid_size=GRID)
    require(
        abs(visible - cover.area) < TOL and abs(weighted - 1) < TOL,
        "projected or layer-weighted area changed",
    )
    return {
        "faces": rows,
        "cells": cells,
        "bounds": list(cover.bounds),
        "area": cover.area,
        "max_layers": max(len(c["layers"]) for c in cells),
    }


def decimal(x):
    v = f"{float(400 * x - 200):.12f}".rstrip("0").rstrip(".")
    return "0" if v == "-0" else v


def crease_pattern(faces, audit):
    # Across a hinge the two incident faces overlap with opposite orientations.
    # A front-up lower face means that the front sides touch (valley).
    incident = defaultdict(list)
    images = {}
    for face in faces:
        for a, b in ring(face.paper):
            image = transform(face.matrix, a)
            require(images.setdefault(a, image) == image, "disconnected paper vertex")
            incident[tuple(sorted((a, b)))].append(face.front)
    rows = []
    for (p, q), sides in sorted(incident.items()):
        outer = any(x == y and x in (0, 1) for x, y in zip(p, q))
        if outer:
            require(len(sides) == 1, "duplicate boundary")
            mark = 1
        else:
            require(sorted(sides) == [0, 1], "inconsistent hinge")
            mark = 3 - sides[0]
        rows.append((mark, *map(decimal, (*p, *q))))
    result = audit_exact(rows) if audit else None
    require(
        not result or result["interior_vertex_status"] != "fail",
        "decimal crease pattern failed local audit",
    )
    return "".join(" ".join(map(str, row)) + "\n" for row in rows), result


def simulate(steps, *, audit=True):
    """Return JSON-safe frames including the initial sheet and final Oriedita CP.

    Frame-local face indices and cell layers run bottom to top. A face's matrix
    [a,b,d,e,x,y] maps material (u,v) to (a*u+b*v+x, d*u+e*v+y).
    Cell front and back select color 0 (original front) or 1 (reverse). Both
    use the same coordinates as viewed from above. Mirror to display the back.
    The audit concerns serialized decimal CP values, not a physical fold test.
    """
    require(
        isinstance(steps, (list, tuple)) and len(steps) <= MAX_STEPS,
        "expected up to 24 steps",
    )
    require(type(audit) is bool, "audit must be boolean")
    square = [point(v) for v in ((0, 0), (1, 0), (1, 1), (0, 1))]
    faces = [Face(square, (1, 0, 0, 1, 0, 0), 0)]
    frames = [snapshot(faces)]
    for n, step in enumerate(steps, 1):
        try:
            faces = turn(faces, step)
            frames.append(snapshot(faces))
        except (ValueError, GEOSException) as exc:
            raise ValueError(f"step {n}: {exc}") from exc
    cp, report = crease_pattern(faces, audit)
    return {"frames": frames, "cp": cp, "audit": report}
