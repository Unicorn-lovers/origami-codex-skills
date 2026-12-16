"""Audit one static Flat-Folder layer witness against projected face polygons."""

import marshal
import math
from collections import defaultdict, deque
from itertools import combinations, pairwise

from shapely import Polygon, union_all
from shapely.errors import GEOSException

# Absolute square units for the 400-unit edge designs.
AREA_EPS = 1e-7


def _require(ok, label):
    if not ok:
        raise ValueError(label)


def _indices(row, n):
    _require(
        isinstance(row, list)
        and bool(row)
        and all(type(i) is int and 0 <= i < n for i in row)
        and len(set(row)) == len(row),
        "invalid, empty or repeated index",
    )
    return set(row)


def _polygons(points, rings):
    _require(
        points
        and rings
        and all(
            len(p) == 2 and all(type(x) in (int, float) and math.isfinite(x) for x in p)
            for p in points
        ),
        "invalid coordinates",
    )
    result = []
    for ring in rings:
        _require(len(_indices(ring, len(points))) >= 3, "short polygon")
        p = Polygon([points[i] for i in ring])
        _require(
            p.is_valid and math.isfinite(p.area) and p.area > AREA_EPS,
            "invalid polygon or unresolved area",
        )
        result.append(p)
    return result


def _check_creases(f, above):
    # Reconstruct incidence rather than trusting the state edge-to-face map.
    incident = defaultdict(set)
    for i, face in enumerate(f["FV"]):
        for a, b in pairwise([*face, face[0]]):
            incident[tuple(sorted((a, b)))].add(i)
    _require(
        len(f["EV"]) == len(f["EF"]) == len(f["EA"]) == len(incident), "edge count"
    )
    for edge, adj, mark in zip(f["EV"], f["EF"], f["EA"]):
        key = tuple(sorted(_indices(edge, len(f["V"]))))
        _require(
            incident.pop(key, None) == _indices(adj, len(f["FV"])),
            "edge-to-face incidence",
        )
        if len(adj) == 1:
            _require(mark == "B", "non-boundary mark on paper edge")
            continue
        _require(len(adj) == 2, "non-manifold edge")
        a, b = sorted(adj)
        _require(
            f["Ff"][a] != f["Ff"][b] and ((a, b) in above or (b, a) in above),
            "missing order across crease",
        )
        expected = "M" if ((b, a) in above) != f["Ff"][a] else "V"
        _require(mark == expected, "layer order contradicts crease assignment")


def _audit(state):
    f, c, stacks = state["fold"], state["cell"], state["stacks"]
    paper = _polygons(f["V"], f["FV"])
    faces = _polygons(f["Vf"], f["FV"])
    cells = _polygons(c["P"], c["CP"])
    _require(
        len(f["V"]) == len(f["Vf"])
        and len(f["Ff"]) == len(c["FC"]) == len(faces)
        and len(stacks) == len(c["CF"]) == len(cells),
        "incomplete state arrays",
    )
    # In Flat-Folder's CD list the later face is first in the order record.
    above = set()
    by_face = [[] for _ in faces]
    for i, stack in enumerate(stacks):
        ids = _indices(stack, len(faces))
        _require(ids == _indices(c["CF"][i], len(faces)), f"cell {i} membership")
        for j in ids:
            by_face[j].append(i)
        for a, b in combinations(stack, 2):
            _require((a, b) not in above, f"inverted pair in cell {i}")
            above.add((b, a))
    orders = set()
    for a, b, sign in state["orders"]:
        _indices([a, b], len(faces))
        _require(type(sign) is int and sign == (1 if f["Ff"][b] else -1), "order sign")
        _require((a, b) not in orders, "duplicate face order")
        orders.add((a, b))
    _require(orders == above, "orders differ from stacked pairs")
    _check_creases(f, above)

    # A disjoint partition plus equality of each reconstructed face tests
    # membership on the whole cell, including thin slivers away from its centre.
    cover = union_all(cells)
    _require(
        abs(math.fsum(p.area for p in cells) - cover.area) <= AREA_EPS,
        "overlapping cells",
    )
    errors = []
    for j, (before, after) in enumerate(zip(paper, faces)):
        flip = bool(before.exterior.is_ccw != after.exterior.is_ccw)
        _require(f["Ff"][j] is flip, f"face {j} orientation")
        _require(abs(before.area - after.area) <= AREA_EPS, f"face {j} area")
        _require(
            _indices(c["FC"][j], len(cells)) == set(by_face[j]), f"face {j} membership"
        )
        reconstructed = union_all([cells[i] for i in by_face[j]])
        error = after.symmetric_difference(reconstructed).area
        _require(error <= AREA_EPS, f"face {j} coverage")
        errors.append(error)
    weighted = math.fsum(p.area * len(stack) for p, stack in zip(cells, stacks))
    _require(
        abs(weighted - math.fsum(p.area for p in paper)) <= AREA_EPS,
        "layer-weighted area",
    )
    return {
        "status": "pass",
        "faces": len(faces),
        "cells": len(cells),
        "ordered_pairs": len(above),
        "max_layers": max(map(len, stacks)),
        "coverage_area": cover.area,
        "layer_weighted_area": weighted,
        "max_face_area_error": max(errors),
        "scope": "Static cell coverage, pair order and crease assignments only. No motion or physical folding test.",
    }


def check_layers(state: dict) -> dict:
    """Return JSON-safe metrics, raising ValueError on malformed or inconsistent data."""
    try:
        return _audit(state)
    except (TypeError, KeyError, IndexError, OverflowError, GEOSException) as exc:
        raise ValueError(f"invalid layer witness: {exc}") from exc


# The same base and refined states are independently reopened for each
# finishing hinge. Match their full typed bytes (including all face orders),
# never a filename, digest alone, or Python equality where True == 1.
_verified = deque(maxlen=2)


def check_square(state):
    """A projection and an order witness alone cannot certify the material boundary."""
    from field_design import EPS, HALF, SIZE
    from shapely import box

    try:
        snapshot = marshal.dumps(state, 2)
    except (ValueError, TypeError, OverflowError):
        snapshot = None
    if snapshot is not None:
        for old, result in tuple(_verified):
            if snapshot == old:
                return result.copy()
    layers = check_layers(state)
    f = state["fold"]
    pieces = [Polygon([f["V"][i] for i in face]) for face in f["FV"]]
    square = box(-HALF, -HALF, HALF, HALF)
    _require(
        abs(layers["layer_weighted_area"] - SIZE**2) < EPS
        and abs(math.fsum(p.area for p in pieces) - square.area) < EPS
        and union_all(pieces).symmetric_difference(square).area < EPS,
        "square material changed",
    )
    if snapshot is not None and len(snapshot) <= 4_000_000:
        _verified.append((snapshot, layers.copy()))
    return layers
