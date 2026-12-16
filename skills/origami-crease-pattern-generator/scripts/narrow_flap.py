"""Narrow a composed flap with two parallel creases through the entire stack.

Coordinates throughout the report are relative to the upper left of the
projected body, with positive x right and y down. Keep the existing mountains and valleys,
then solve the additional creases. Only the static flat state is certified.
"""

import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path

from branch_fold import align, pull
from compose_parts import layout, verify_shape
from creative_design import load, save
from creative_exact import parse_exact, q
from dotfold import FLAT_REV, verify_flat
from edge_layers import check_square
from field_design import (
    EPS,
    SIZE,
    check_isometry,
    clean,
    fixed_state,
    require,
    rows,
    signature,
    value,
)
from field_measure import outline
from shapely import LineString, box, get_parts, union_all
from shapely.affinity import scale, translate


def tangent(side):
    return 1 if side in ("left", "right") else 0


def plan(parts, part, width):
    target = next((p for p in parts if p["id"] == part), None)
    require(target is not None, "unknown part")
    span, center = target["width"], target["at"]
    require(0 < value(width) < span, "require a strictly smaller positive width")
    # The middle strip reverses. Its two outer sections translate relative
    # to each other by twice the rail separation.
    quarter = (span - width) / 4
    require(3 * width >= span, "returned strip would exceed the requested root")
    axis = tangent(target["side"])
    lo, hi = clean((center - quarter, center + quarter))
    require(hi - lo > EPS, "unresolved pleat spacing")
    for p in parts:
        if tangent(p["side"]) != axis:
            continue
        a, b = (p["at"] + sign * p["width"] / 2 for sign in (-1, 1))
        # A coincident opposite flap can share the operation. A fold through
        # just one shoulder could hide or displace the material root.
        if a <= hi and b >= lo:
            require(
                a <= lo - (hi - lo) and b >= hi + (hi - lo),
                f"ambiguous overlap with {p['id']}",
            )
    return axis, lo, hi


def pleated_outline(poly, axis, lo, hi):
    """Independent prediction from the three clipped regions of the old silhouette."""

    def band(a, b):
        limits = (a, -SIZE, b, SIZE) if axis == 0 else (-SIZE, a, SIZE, b)
        return poly.intersection(box(*limits))

    factors, center, shift = [1, 1], [0, 0], [0, 0]
    factors[axis], center[axis], shift[axis] = -1, lo, -2 * (hi - lo)
    return union_all(
        [
            band(-SIZE, lo),
            scale(band(lo, hi), *factors, origin=tuple(center)),
            translate(band(hi, SIZE), *shift),
        ],
        grid_size=1e-7,
    )


def measure(poly, body, parts, material, vertices):
    """Match each connected protrusion to its material roots and measure its support."""
    # The outline and material roots already use the seven-place projection
    # grid. A single ulp at the trunk edge can falsely join adjacent tips.
    body = clean(body)
    trunk = box(0, 0, *body)
    regions = list(get_parts(poly.difference(trunk)))
    require(len(regions) == len(parts), "merged or missing projection")
    measured = {}
    for p in parts:
        name, side = p["id"], p["side"]
        t = tangent(side)
        n = 1 - t
        sign = -1 if side in ("top", "left") else 1
        baseline = 0 if sign < 0 else body[n]
        src = material[name]
        roots = [vertices[tuple(clean(pt))] for pt in src["roots"]]
        tip = vertices[tuple(clean(src["tip"]))]
        base = LineString(roots)
        matches = [
            i
            for i, shape in enumerate(regions)
            if shape.intersection(trunk).equals(base)
        ]
        require(len(matches) == 1 and base.length > EPS, f"ambiguous root for {name}")
        region = regions.pop(matches[0])
        require(
            region.geom_type == "Polygon"
            and all(abs(r[n] - baseline) < EPS for r in roots),
            f"wrong side for {name}",
        )
        extent = region.bounds[n + (2 if sign > 0 else 0)]
        reach = sign * (extent - baseline)
        require(abs(reach - p["length"]) < EPS, f"reach changed for {name}")
        edge = [(x, extent) if t == 0 else (extent, x) for x in (-SIZE, SIZE)]
        support = region.intersection(LineString(edge))
        require(
            not support.is_empty and support.geom_type in ("Point", "LineString"),
            f"ambiguous support for {name}",
        )
        points = sorted(support.coords, key=lambda xy: xy[t])
        end = [list(points[0]), list(points[-1])]
        at = sum(r[t] for r in roots) / 2
        measured[name] = {
            "side": side,
            "roots": roots,
            "at": at,
            "width": base.length,
            "material_tip": tip,
            "end": end,
            "end_width": math.dist(*end),
            "length": reach,
            "area": region.area,
        }
    return measured


def projected_frame(f, meta):
    """Rational oblique reflections need not land on the material CP lattice."""
    if not meta.get("spoke_roots"):
        return f
    # Only quantize the flat image to the same grid as field_measure.outline.
    # Material vertices, assignments and layer certificates are never changed.
    return dict(f, Vf=[[round(q, 7) for q in p] for p in f["Vf"]])


def body_polygon(meta):
    """The perimeter of the trunk after a diagonal return of a bare corner."""
    w, h = meta["body"]
    corner, distance = meta["corner_return"]
    require(
        type(corner) is int and 0 <= corner < 4 and 0 < distance < min(w, h) / 2,
        "invalid corner return",
    )
    points = []
    for k in (0, 1, 3, 2):
        p = [w * (k % 2), h * (k // 2)]
        if k != corner:
            points.append(p)
        else:
            for axis in (1, 0) if k in (0, 3) else (0, 1):
                q = list(p)
                q[axis] += -distance if p[axis] else distance
                points.append(clean(q))
    return points


def corner_frame(f, meta):
    """Recover the body rectangle from the three untouched corners.

    The fourth *material* point must land at the reflected corner. It
    must not be interpreted as an extremum of the projected rectangle.
    """
    from math import copysign

    w, h = meta["body"]
    corner, distance = meta["corner_return"]
    body_polygon(meta)
    table = dict(zip(map(tuple, f["V"]), f["Vf"], strict=True))
    refs = [table[tuple(p)] for p in meta["anchors"]]
    lo = corner ^ 3
    sx, sy = [
        copysign(1, refs[lo | bit][i] - refs[lo & ~bit][i])
        for i, bit in enumerate((1, 2))
    ]
    x, y = refs[lo]
    a = x - sx * (lo % 2) * w
    b = y - sy * (lo // 2) * h
    for k, (x, y) in enumerate(refs):
        u, v = w * (k % 2), h * (k // 2)
        if k == corner:
            u += -distance if u else distance
            v += -distance if v else distance
        require(
            math.dist((x, y), (a + sx * u, b + sy * v)) < EPS, "corner anchor mismatch"
        )
    return a, b, sx, sy


def _frame(f, meta, body):
    w, h = body
    if meta.get("corner_return"):
        a, b, sx, sy = corner_frame(f, meta)
        image = [[round((x - a) * sx, 7), round((y - b) * sy, 7)] for x, y in f["Vf"]]
    else:
        image = align(
            projected_frame(f, meta), meta["anchors"][:3], [(0, 0), (w, 0), (0, h)]
        )
    vertices = {tuple(clean(p)): v for p, v in zip(f["V"], image, strict=True)}
    require(
        len(vertices) == len(image)
        and (
            meta.get("corner_return")
            or vertices[tuple(clean(meta["anchors"][3]))] == clean(body)
        ),
        "ambiguous material or body frame",
    )
    if meta.get("spoke_roots"):
        from spoke_fold import register

        register(f, meta, vertices)
    if meta.get("edge_roots"):
        from needle import boundary_roots

        boundary_roots(f, meta, vertices)
    return image, vertices, outline(dict(f, Vf=image))


def _input(folder):
    report = load(folder / "report.json")
    cp = folder / "candidate.cp"
    require(
        report["flat_folder"] == FLAT_REV
        and hashlib.sha256(cp.read_bytes()).hexdigest() == report["cp_sha256"],
        "source CP or solver revision changed",
    )
    _, meta = layout(report["design"])
    require(
        json.loads(json.dumps(meta)) == report["material"], "source material changed"
    )
    state = load(folder / "state.json")
    fold = state["fold"]
    check_isometry(fold)
    layers = check_square(state)
    require(abs(layers["layer_weighted_area"] - SIZE**2) < EPS, "source area differs")
    exact = [(mark, *map(q, coords)) for mark, *coords in rows(fold)]
    require(
        signature(exact) == signature(parse_exact(cp)), "source CP and state differ"
    )
    parts = report["design"]["parts"]
    verify_shape(fold, meta, parts)
    return fold, meta, report, layers


def narrow(folder, part, width, out, source, *, timeout=30):
    source = verify_flat(source)
    f, meta, original, old_layers = _input(folder)
    parts = original["design"]["parts"]
    axis, lo, hi = plan(parts, part, width)
    image, old_vertices, initial = _frame(f, meta, meta["body"])
    before = measure(initial, meta["body"], parts, meta["parts"], old_vertices)
    for a, b in f["EV"]:
        for x in (lo, hi):
            require(
                max(abs(image[i][axis] - x) for i in (a, b)) > EPS,
                "pleat coincides with an existing edge",
            )
    lines = [[(x, y) if axis == 0 else (y, x) for y in (-SIZE, SIZE)] for x in (lo, hi)]
    out.mkdir(parents=True, exist_ok=False)
    operation = {
        "part": part,
        "width": width,
        "axis": "xy"[axis],
        "lines": lines,
        "source_cp_sha256": original["cp_sha256"],
    }
    save(out / "operation.json", operation)
    graph = pull(f, image, lines, keep_assignments=True)
    cp, state = fixed_state(graph, out, source, timeout=timeout, fine=True)
    layers = check_square(state)
    require(abs(layers["layer_weighted_area"] - SIZE**2) < EPS, "paper area differs")
    body = meta["body"].copy()
    body[axis] = round(body[axis] - 2 * (hi - lo), 7)
    _, vertices, actual = _frame(state["fold"], meta, body)
    for key, pt in old_vertices.items():
        expected = pt.copy()
        x = pt[axis]
        expected[axis] = x if x <= lo else 2 * lo - x if x < hi else x - 2 * (hi - lo)
        require(
            key in vertices and math.dist(vertices[key], expected) < EPS,
            "pleat changed material correspondence",
        )
    predicted = pleated_outline(initial, axis, lo, hi)
    delta = actual.symmetric_difference(predicted).area
    require(delta < EPS, "pleated silhouette differs")
    projected = measure(actual, body, parts, meta["parts"], vertices)
    require(abs(projected[part]["width"] - width) < EPS, "requested width not achieved")
    changes = {}
    for name, after in projected.items():
        old = before[name]
        change = {
            k: after[k] - old[k] for k in ("at", "width", "length", "end_width", "area")
        }
        change["root_shift"] = [
            sum(r[i] for r in after["roots"]) / 2 - sum(r[i] for r in old["roots"]) / 2
            for i in (0, 1)
        ]
        changes[name] = change
    report = {
        "operation": operation,
        "source_design": original["design"],
        "material": dict(meta, body=body),
        "body": body,
        "before": {"body": meta["body"], "layers": old_layers, "projected": before},
        "projected": projected,
        "changes": changes,
        "layers": layers,
        "outline": list(actual.exterior.coords),
        "silhouette_error_area": delta,
        "cp_sha256": hashlib.sha256(cp.read_bytes()).hexdigest(),
        "flat_folder": FLAT_REV,
        "intersection_tolerance_cap": 1e-7,
        "frame": "Body top left, positive right and down",
        "assignments": "inherited, new rails solved",
        "motion": "unknown",
        "physical": "unknown",
    }
    save(out / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("part")
    parser.add_argument("width", type=float)
    parser.add_argument("out", type=Path)
    parser.add_argument("--flat-folder-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = narrow(
            args.folder, args.part, args.width, args.out, args.flat_folder_dir
        )
        print(json.dumps(report["projected"][args.part]))
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
