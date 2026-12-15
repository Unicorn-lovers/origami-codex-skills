"""Bind a prediction to a static layer witness, then compare projected material."""

from __future__ import annotations

from collections import defaultdict
from math import fsum

import numpy as np
from edge_layers import check_layers
from shapely import LineString, Polygon, STRtree, union_all
from shapely.affinity import affine_transform


def _bind(regions, fold, tol):
    """Match material polygons and marks geometrically, ignoring face numbering."""
    polys = [Polygon([fold["V"][i] for i in ring]) for ring in fold["FV"]]
    if len(polys) != len(regions):
        raise ValueError("different face count")
    index = STRtree(polys)
    assigned = defaultdict(list)
    for (a, b), mark in zip(fold["EV"], fold["EA"]):
        assigned[mark].append(LineString([fold["V"][a], fold["V"][b]]))
    marks = {k: union_all(v).buffer(tol) for k, v in assigned.items()}
    lookup = {}
    before = []
    after = []
    for r in regions:
        p = Polygon(r["polygon"])
        hits = [
            int(i)
            for i in index.query(p.representative_point(), predicate="within")
            if p.hausdorff_distance(polys[i]) <= tol
        ]
        if len(hits) != 1 or hits[0] in lookup:
            raise ValueError("different or ambiguous material faces")
        j = hits[0]
        lookup[j] = r["id"]
        vertices = fold["FV"][j]
        material = np.array([fold["V"][v] for v in vertices])
        for i, (point, projected, k) in enumerate(
            zip(r["polygon"], r["projected"], r["marks"])
        ):
            line = LineString([point, r["polygon"][(i + 1) % len(r["polygon"])]])
            if k != "U" and (k not in marks or not marks[k].covers(line)):
                raise ValueError("different crease assignments")
            d = np.linalg.norm(material - point, axis=1)
            if min(d) > tol:
                raise ValueError("missing material vertex")
            before.append(projected)
            after.append(fold["Vf"][vertices[int(np.argmin(d))]])
    return lookup, np.array(before), np.array(after)


def _register(before, after):
    # Either side may be presented as the viewing side. Never fit scale or shear.
    x, y = before.mean(axis=0), after.mean(axis=0)
    u, _, v = np.linalg.svd((before - x).T @ (after - y))
    rot = u @ v
    t = y - x @ rot
    error = float(np.linalg.norm(before @ rot + t - after, axis=1).max())
    return [*rot.T.ravel(), *t], error


def score_state(prediction, state):
    """Compare the area and location of each unordered face set, not cell counts."""
    flat = prediction["flat"]
    if flat["status"] != "predicted":
        return {"status": "unknown", "reason": flat["reason"]}
    audit = check_layers(state)
    scale = prediction["scale"]
    lookup, before, after = _bind(flat["regions"], state["fold"], 1e-7 * scale)
    transform, error = _register(before, after)

    expected = defaultdict(list)
    actual = defaultdict(list)
    for c in flat["cells"]:
        polygon = Polygon(c["rings"][0], c["rings"][1:])
        expected[tuple(sorted(c["faces"]))].append(affine_transform(polygon, transform))
    witness = state["cell"]
    for ring, stack in zip(witness["CP"], state["stacks"]):
        p = Polygon([witness["P"][i] for i in ring])
        actual[tuple(sorted(lookup[j] for j in stack))].append(p)
    delta = fsum(
        union_all(expected[key]).symmetric_difference(union_all(actual[key])).area
        for key in sorted(expected.keys() | actual.keys())
    )
    match = (
        error <= 1e-7 * scale
        and delta <= 1e-7 * scale**2
        and flat["max_layers"] == audit["max_layers"]
    )
    return {
        "status": "pass" if match else "mismatch",
        "max_vertex_error": error,
        "face_set_difference_area": delta,
        "reference_max_layers": audit["max_layers"],
        "reference_coverage_area": audit["coverage_area"],
        "scope": "静的な投影と重なる面の集合の比較。層順・厚み・立体配置・実紙は評価対象外。",
    }
