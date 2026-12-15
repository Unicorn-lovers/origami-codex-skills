"""Recover two unpainted paper colours and their material origins in one flat state."""

import math

from edge_layers import check_layers
from shapely import Polygon

DISTANCE_EPS = 1e-6


def _inverse_face(fold, index):
    """Invert a rigid or reflected face without assuming an axis-aligned crease."""
    face = fold["FV"][index]
    before = [complex(*fold["V"][i]) for i in face]
    after = [complex(*fold["Vf"][i]) for i in face]
    j = max(range(1, len(face)), key=lambda i: abs(after[i] - after[0]))
    flipped = fold["Ff"][index]

    def local(z):
        diff = z - after[0]
        return diff.conjugate() if flipped else diff

    rotation = (before[j] - before[0]) / local(after[j])
    rotation /= abs(rotation)

    def apply(z):
        return before[0] + rotation * local(z)

    # An area-preserving shear passes an area check but has no rigid pullback.
    error = max(abs(apply(z) - p) for z, p in zip(after, before))
    if not math.isfinite(error) or error >= DISTANCE_EPS:
        raise ValueError(f"face {index} lacks a rigid material map")

    def source(polygon):
        points = [apply(complex(*p)) for p in polygon]
        return [[p.real, p.imag] for p in points]

    return source


def color_faces(state: dict) -> dict:
    """Map each cell to both visible surfaces. Both views use the same XY frame.

    Flat-Folder's conversion.js V_FV_EV_EA_2_Vf_Ff starts the first face
    unflipped. Its CF_edges_2_CD puts the first member of an order pair later
    in the stack. With solver.js EF_EA_Ff_BF_BI_2_BA0 and the fixed assignments
    imported by field_layers.mjs, a valley brings a flipped tab to index zero.
    The reverse viewer sees the opposite side of the last face.
    """
    audit = check_layers(state)
    fold, cell = state["fold"], state["cell"]
    maps = [_inverse_face(fold, i) for i in range(audit["faces"])]
    cells = []
    for i, (ring, stack) in enumerate(zip(cell["CP"], state["stacks"])):
        polygon = [list(cell["P"][j]) for j in ring]
        front, back = stack[0], stack[-1]
        cells.append(
            {
                "id": i,
                "polygon": polygon,
                "area": Polygon(polygon).area,
                "layers": len(stack),
                "front": int(fold["Ff"][front]),
                "back": int(not fold["Ff"][back]),
                "front_face": front,
                "back_face": back,
                "front_source": maps[front](polygon),
                "back_source": maps[back](polygon),
            }
        )

    area = math.fsum(c["area"] for c in cells)
    summary = {"area": area, "max_layers": audit["max_layers"]}
    for view in ("front", "back"):
        areas = [math.fsum(c["area"] for c in cells if c[view] == s) for s in (0, 1)]
        summary[view + "_areas"] = areas
        summary[view + "_fractions"] = [a / area for a in areas]

    return {
        "convention": {
            "sides": ["original sheet front", "original sheet reverse"],
            "front": "View from +Z, first stacked face.",
            "back": "View from -Z, last stacked face.",
            "coordinates": "Both views use solver XY. Reflect X once to display the reverse with Y held fixed.",
            "source": "Original sheet XY in polygon vertex order. Face and cell indices start at zero.",
            "fractions": "Projected area on one view, indexed by original sheet side [0, 1].",
        },
        "layer_check": audit,
        "cells": cells,
        "summary": summary,
    }
