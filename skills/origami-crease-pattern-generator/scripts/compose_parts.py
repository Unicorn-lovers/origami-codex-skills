"""Compose asymmetric projections, then check their silhouette and fixed crease assignments."""

import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path

from creative_design import load, save
from dotfold import FLAT_REV, verify_flat
from edge_layers import check_layers, check_square
from field_design import (
    EPS,
    HALF,
    SIZE,
    Graph,
    clean,
    fan_grid,
    fixed_state,
    interval_cuts,
    require,
    solve,
    value,
)
from field_measure import outline
from shapely import Polygon, box, union_all

SIDES = ("left", "right", "top", "bottom")


def variable_fan(u, v, depth, sweep):
    # The pleat reverses the tangential direction. Each inner ray must be
    # perpendicular to its outside neighbour for alternating angles to sum to pi.
    tip = (u + v) / 2 - sweep
    require(u < tip < v, "tip offset outside the root")
    return clean((tip, u - depth**2 / (tip - u), v + depth**2 / (v - tip)))


def layout(spec):
    require(
        isinstance(spec, dict) and set(spec) <= {"parts", "body", "min_gap"},
        "unknown composition field",
    )
    parts = spec.get("parts")
    require(isinstance(parts, list) and 1 <= len(parts) <= 80, "provide 1 to 80 parts")
    body = spec.get("body", [None, None])
    require(
        isinstance(body, list) and len(body) == 2, "body must give width and height"
    )
    gap = value(spec.get("min_gap", 0))
    depths = dict.fromkeys(SIDES, 0)
    names = set()
    for p in parts:
        require(
            isinstance(p, dict)
            and set(p) - {"sweep"} == {"id", "side", "at", "width", "length"},
            "expected id, side, at, width and length",
        )
        name, side = p["id"], p["side"]
        require(
            isinstance(name, str) and name.strip() and name not in names,
            "unique part ids required",
        )
        names.add(name)
        require(side in SIDES, "unknown side")
        require(
            value(p["width"]) > 0 and value(p["length"]) > 0,
            "positive width and length required",
        )
        value(p["at"])
        shift = p.get("sweep", 0)
        require(
            type(shift) in (int, float) and abs(shift) < p["width"] / 2,
            "sweep must stay inside root",
        )
        depths[side] = max(depths[side], p["length"])

    trim = {}
    for side in SIDES:
        end = None
        for p in sorted((p for p in parts if p["side"] == side), key=lambda p: p["at"]):
            start = p["at"] - p["width"] / 2
            require(
                end is None or start > end and start - end + EPS >= gap,
                f"{side} roots overlap or leave too little gap",
            )
            end = start + p["width"]
            try:
                variable_fan(0, p["width"], depths[side], p.get("sweep", 0))
            except ValueError as exc:
                raise ValueError(f"{p['id']}: change width or sweep ({exc})") from exc
            if p["length"] < depths[side]:
                require(p["length"] > depths[side] / 2, "foldback would reach the body")
                trim[p["id"]] = p["length"]

    def allocate(sides, margins, requested):
        # Equal root spans on opposing sides share one returning pleat.
        slots = {}
        for p in parts:
            if p["side"] in sides:
                key = (p["at"], p["width"])
                slot = slots.setdefault(key, [p["at"], None, None])
                slot[1 + sides.index(p["side"])] = (p["id"], p.get("sweep", 0))
        lo, hi = (depths[s] for s in margins)
        free = SIZE - lo - hi - 2 * sum(width for _, width in slots)
        if requested is not None and value(requested) < free:
            # A passive interval, centred on the body, consumes any spare span.
            slots[requested / 2, 0] = [requested / 2, None, None]
        keys = sorted(slots)
        rows = [slots[k] for k in keys]
        cuts, length = interval_cuts(
            rows, lo - HALF, HALF - hi, [w for _, w in keys], requested
        )
        return rows, cuts, length

    top, x, w = allocate(SIDES[2:], SIDES[:2], body[0])
    left, y, h = allocate(SIDES[:2], SIDES[2:], body[1])
    graph, meta = fan_grid({"x": top, "y": left}, x, y, w, h, variable_fan)
    return graph, dict(meta, depths=depths, foldbacks=trim)


def foldback(f, meta):
    """Pull back a transverse hinge through all faces covering each shorter part."""
    paper = [clean(p) for p in f["V"]]
    image = [clean(p) for p in f["Vf"]]
    g = Graph()
    for i, (a, b) in enumerate(f["EV"]):
        g.add(paper[a], paper[b], "B" if f["EA"][i] == "B" else "U")
    for name, length in meta["foldbacks"].items():
        item = meta["parts"][name]
        a, b = [image[paper.index(clean(p))] for p in item["roots"]]
        tip = image[paper.index(clean(item["tip"]))]
        normal = 0 if a[0] == b[0] else 1
        tangent = 1 - normal
        require(a[normal] == b[normal], "tilted body")
        cut = a[normal] + math.copysign(length, tip[normal] - a[normal])
        lo, hi = sorted((a[tangent], b[tangent]))
        count = 0
        for face in f["FV"]:
            ds = [image[i][normal] - cut for i in face]
            if min(ds) >= -EPS or max(ds) <= EPS:
                continue
            hits = []
            for j, i in enumerate(face):
                p, q = ds[j - 1], ds[j]
                if abs(q) <= EPS or p * q < 0 and abs(p) > EPS:
                    u = 0 if abs(q) <= EPS else q / (q - p)
                    other = face[j - 1]
                    loc = image[i][tangent] * (1 - u) + image[other][tangent] * u
                    if lo - EPS <= loc <= hi + EPS:
                        hits.append(
                            clean(
                                [
                                    x * (1 - u) + y * u
                                    for x, y in zip(paper[i], paper[other])
                                ]
                            )
                        )
            if hits:
                require(len(hits) == 2, "ambiguous foldback through a face")
                g.add(*hits)
                count += 1
        require(count > 0, "missing foldback")
    return g.fold()


def verify_shape(f, meta, parts):
    """Check both material identity and the complete union, including valleys."""
    folded = {tuple(clean(v)): clean(q) for v, q in zip(f["V"], f["Vf"])}

    def vertex(pt):
        return folded[tuple(clean(pt))]

    a, b, c, d = map(vertex, meta["anchors"])
    w, h = meta["body"]
    require(
        a[0] == c[0]
        and a[1] == b[1]
        and d == [b[0], c[1]]
        and abs(abs(b[0] - a[0]) - w) < EPS
        and abs(abs(c[1] - a[1]) - h) < EPS,
        "body projection differs",
    )

    def point(side, at, length):
        x, y = {
            "top": (at, -length),
            "bottom": (at, h + length),
            "left": (-length, at),
            "right": (w + length, at),
        }[side]
        return clean(
            (
                a[0] + x * (1 if b[0] > a[0] else -1),
                a[1] + y * (1 if c[1] > a[1] else -1),
            )
        )

    actual = outline(f)
    pieces = [box(*a, *d)]
    measured = {}
    for p in parts:
        name, side = p["id"], p["side"]
        material = meta["parts"][name]
        depth = meta["depths"][side]
        length = p["length"]
        offsets = [p["width"] / 2, -p["width"] / 2]
        shift = p.get("sweep", 0)
        roots = [point(side, p["at"] + r, 0) for r in offsets]
        tip = point(side, p["at"] + shift, 2 * length - depth)
        require(
            [vertex(r) for r in material["roots"]] == roots
            and vertex(material["tip"]) == tip,
            f"material identity differs for {name}",
        )
        # Transverse clipping of the ideal triangle leaves a finite end edge.
        end = [
            point(side, p["at"] + r + (shift - r) * length / depth, length)
            for r in reversed(offsets)
        ]
        pieces.append(Polygon(roots + end))
        # Measure the support of the *observed* outline inside this root span.
        normal = 0 if side in ("left", "right") else 1
        tangent = 1 - normal
        baseline = roots[0][normal]
        direction = math.copysign(1, end[0][normal] - baseline)
        lo, hi = sorted(r[tangent] for r in roots)
        candidates = [
            (direction * (q[normal] - baseline), q)
            for q in actual.exterior.coords
            if lo - EPS <= q[tangent] <= hi + EPS
            and direction * (q[normal] - baseline) > EPS
        ]
        require(candidates, f"missing projection for {name}")
        reach = max(d for d, _ in candidates)
        support = sorted(
            (q for d, q in candidates if reach - d < EPS), key=lambda q: q[tangent]
        )
        endpoints = [support[0], support[-1]]
        require(
            all(
                math.dist(e, q) < EPS
                for e, q in zip(sorted(end, key=lambda q: q[tangent]), endpoints)
            ),
            f"wrong outline end for {name}",
        )
        measured[name] = {
            "roots": roots,
            "material_tip": tip,
            "end": [list(q) for q in endpoints],
            "width": math.dist(*roots),
            "end_width": math.dist(*endpoints),
            "length": reach,
            "side": side,
        }
    delta = actual.symmetric_difference(union_all(pieces, grid_size=1e-7)).area
    require(delta < 1e-6, f"silhouette differs by {delta} square units")
    return {
        "projected": measured,
        "outline": list(actual.exterior.coords),
        "silhouette_error_area": delta,
    }


def compose(spec, folder, source, *, timeout=30, fine=False):
    source = verify_flat(source)
    graph, meta = layout(spec)
    folder.mkdir(parents=True, exist_ok=False)
    if meta["foldbacks"]:
        base = solve(source, folder, "base", graph, timeout=timeout, fine=fine)
        if fine:
            check_square(base)
        graph = foldback(base["fold"], meta)
    cp, state = fixed_state(graph, folder, source, timeout=timeout, fine=fine)
    layers = check_square(state) if fine else check_layers(state)
    require(abs(layers["layer_weighted_area"] - SIZE**2) < EPS, "paper area differs")
    report = {
        "design": spec,
        "flat_folder": FLAT_REV,
        "cp_sha256": hashlib.sha256(cp.read_bytes()).hexdigest(),
        "material": meta,
        "layers": layers,
        **verify_shape(state["fold"], meta, spec["parts"]),
    }
    if fine:
        report["intersection_tolerance_cap"] = 1e-7
    save(folder / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--flat-folder-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = compose(load(args.spec), args.out, args.flat_folder_dir)
        print(json.dumps(report["layers"]))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
