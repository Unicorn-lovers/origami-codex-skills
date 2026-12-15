"""Predict flat overlap and rigid poses from CP or unfolded FOLD."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from shapely import Polygon, STRtree, polygonize, union_all
from shapely.errors import GEOSException
from structure import face_records
from structure_graph import EPS, Graph, xy
from structure_outline import detect
from world_pose import pose
from world_verify import score_state


def _pullback(g, face, z, flipped):
    # Coordinates along the first crease give an inverse isometry of the whole face.
    p, q = face[0]
    u, v = g.projection[p], g.projection[q]
    local = (z - u) / (v - u)
    return g.point(p + (q - p) * (local.conjugate() if flipped else local))


def _edge_material(regions, cells):
    """Parts of boundary faces in deep stacks, without assuming a layer order."""
    candidates = []
    for r in regions:
        edges = sorted(
            {
                i
                for k, sources in zip(r["marks"], r["edge_sources"])
                if k == "B"
                for i in sources
            }
        )
        deep = [c for c in r["cells"] if cells[c]["layers"] >= 3]
        if edges and deep:
            candidates.append(
                {
                    "face": r["id"],
                    "boundary_sources": edges,
                    "cells": deep,
                    "area": math.fsum(cells[c]["area"] for c in deep),
                }
            )
    return sorted(candidates, key=lambda item: (-item["area"], item["face"]))


def _project(g, outline, thickness):
    fail = {"status": "unknown", "closure_residual": g.error}
    if g.projection is None:
        return dict(fail, reason="incompatible_cycle")

    polys = [Polygon([xy(g.projection[p]) for p, _ in face]) for face in g.faces]
    if any(not p.is_valid or p.area <= EPS**2 for p in polys):
        return dict(fail, reason="unresolved_face")
    tree = STRtree(polys)
    edges = union_all([p.boundary for p in polys], grid_size=EPS)
    regions = list(face_records(g))
    for r, face, poly in zip(regions, g.faces, polys):
        r.update(
            marks=[g.adj[p][q][0] for p, q in face],
            flipped=not poly.exterior.is_ccw,
            area=Polygon([xy(p) for p, _ in face]).area * g.scale**2,
            cells=[],
            parts=[],
        )
    parts = outline["candidates"]
    for i, part in enumerate(parts):
        for j in part["faces"]:
            regions[j]["parts"].append(i)

    cells = []
    histogram = defaultdict(float)
    for cell in polygonize([edges]).geoms:
        # Sub-grid slivers can otherwise create a spurious peak layer count.
        if cell.area <= EPS * cell.length:
            continue
        seed = cell.representative_point()
        ids = sorted(int(i) for i in tree.query(seed, predicate="within"))
        if not ids:
            continue
        n = len(ids)
        area = cell.area * g.scale**2
        histogram[n] += area
        cid = len(cells)
        for j in ids:
            regions[j]["cells"].append(cid)
        cells.append(
            {
                "id": cid,
                "faces": ids,
                "layers": n,
                "area": area,
                "thickness_mm": None if thickness is None else thickness * n,
                "rings": [
                    [g.point(complex(*p)) for p in ring.coords]
                    for ring in [cell.exterior, *cell.interiors]
                ],
                "sample": g.point(complex(seed.x, seed.y)),
            }
        )
    if not cells:
        return dict(fail, reason="unresolved_cover")
    total_error = 0.0
    for r in regions:
        if not r["cells"]:
            return dict(fail, reason="subgrid_face", face=r["id"])
        total_error += abs(r["area"] - math.fsum(cells[c]["area"] for c in r["cells"]))
        r["max_layers"] = max(cells[c]["layers"] for c in r["cells"])
    if total_error > 1e-7 * g.scale**2:
        return dict(fail, reason="area_residual", area_error=total_error)

    peak = max(histogram)
    hotspots = []
    for c in cells:
        if c["layers"] == peak and peak > 1:
            sample = (complex(*c["sample"]) - g.origin) / g.scale
            material = [
                {
                    "face": i,
                    "point": _pullback(g, g.faces[i], sample, regions[i]["flipped"]),
                }
                for i in c["faces"]
            ]
            hotspots.append({"cell": c["id"], "material": material})
    return {
        "status": "predicted",
        "closure_residual": g.error,
        "outline_status": outline["projection"],
        "parts": parts,
        "regions": regions,
        "cells": cells,
        "coverage_area": math.fsum(histogram.values()),
        "area_error": total_error,
        "area_by_layers": {str(k): v for k, v in sorted(histogram.items())},
        "interior_layer_area": math.fsum(
            max(0, k - 2) * v for k, v in histogram.items()
        ),
        "max_layers": peak,
        "max_thickness_mm": None if thickness is None else thickness * peak,
        "hotspots": hotspots,
        "reserve_candidates": _edge_material(regions, cells),
        "scope": "全折り筋を180度折った投影。層順・可動性・余った紙の取り出しやすさは未判定。",
    }


def predict(path, *, thickness_mm=None, angles=None):
    """No reference state, design metadata or part names are read."""
    path = Path(path)
    if path.suffix.lower() not in (".cp", ".fold"):
        raise ValueError("expected .cp or .fold")
    if thickness_mm is not None and (
        type(thickness_mm) not in (float, int)
        or not math.isfinite(thickness_mm)
        or thickness_mm <= 0
    ):
        raise ValueError("expected a positive finite thickness in mm")
    fold = path.suffix.lower() == ".fold"
    data = path.read_bytes()
    g = Graph(data, fold)
    if angles is None and fold:
        spec = json.loads(data.decode("utf-8-sig"))
        if "edges_foldAngle" in spec:
            raw = spec["edges_foldAngle"]
            if not isinstance(raw, list) or len(raw) != len(spec["edges_vertices"]):
                raise ValueError("invalid edges_foldAngle")
            angles = dict(enumerate(raw))
    outline = detect(path)
    if outline["sha256"] != hashlib.sha256(data).hexdigest():
        raise ValueError("source changed during analysis")
    return {
        "sha256": outline["sha256"],
        "scale": g.scale,
        "source_index": "fold_edge_0" if fold else "cp_line_1",
        "warnings": outline["warnings"],
        "thickness_mm": thickness_mm,
        "flat": _project(g, outline, thickness_mm),
        "pose": None if angles is None else pose(g, angles),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--thickness-mm", type=float)
    p.add_argument(
        "--angles", type=Path, help="JSON map of source IDs to signed degrees"
    )
    p.add_argument(
        "--state",
        type=Path,
        help="optional Flat-Folder witness for scoring after prediction",
    )
    args = p.parse_args()
    try:
        angles = None
        if args.angles:
            angles = json.loads(args.angles.read_text(encoding="utf-8"))
            if not isinstance(angles, dict):
                raise ValueError("expected JSON object for angles")
        report = predict(args.input, thickness_mm=args.thickness_mm, angles=angles)
        if args.state:
            report["verification"] = score_state(
                report, json.loads(args.state.read_text(encoding="utf-8"))
            )
        out = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
        if args.out:
            args.out.parent.mkdir(exist_ok=True, parents=True)
            with args.out.open("x", encoding="utf-8") as f:
                f.write(out + "\n")
        else:
            print(out)
    except (OSError, ValueError, TypeError, OverflowError, GEOSException) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
