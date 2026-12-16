"""Pose a verified composition through local, all-layer hinges.

python3 scripts/articulate.py DESIGN PROFILE.json OUT.fold [--arch x -20]
Example profile {"左翅":[[0,32],[0.62,-44]], "右翅":[[0,24]]} lists
[distance / observed reach, incremental degrees toward +z]. An entry {"ground":-8,
"run":12} solves two hinges for local extension and global floor contact,
with optional knee fraction "joint" (default 0.5). Only direct limbs can
target a floor. Fingers inherit their stem's final slope. Optional body
bends run across gaps in the roots. The output's second frame is the
subdivided square with matching vertex indices. Only a static ideal pose.
"""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from itertools import combinations, pairwise
from pathlib import Path

import numpy as np
from compose_parts import verify_shape
from creative_design import load
from creative_exact import parse_exact
from creative_exact import q as rational
from edge_layers import check_square
from field_design import (
    EPS,
    HALF,
    SIZE,
    check_isometry,
    clean,
    require,
    rows,
    signature,
)
from shapely import LineString, Polygon, box, union_all
from shapely.ops import split
from shoulder import blade, lift, plan

_verified = ContextVar("verified_flat_design", default=None)


@contextmanager
def source_cache():
    """Share verified geometry only during one search on an unchanged sheet."""
    token = _verified.set({})
    try:
        yield
    finally:
        _verified.reset(token)


def _source(folder):
    cache = _verified.get()
    if cache is None:
        return _verify(folder)
    key = tuple(
        (folder / name).read_bytes()
        for name in ("report.json", "state.json", "candidate.cp")
    )
    if key not in cache:
        cache[key] = _verify(folder)
    return cache[key]


def _verify(folder):
    report, state = load(folder / "report.json"), load(folder / "state.json")
    cp = folder / "candidate.cp"
    f = state["fold"]
    require(
        hashlib.sha256(cp.read_bytes()).hexdigest() == report["cp_sha256"], "CP digest"
    )
    require(
        signature([(m, *map(rational, v)) for m, *v in rows(f)])
        == signature(parse_exact(cp)),
        "CP and state differ",
    )
    check_square(state)
    check_isometry(f)
    if "source_design" in report:
        from narrow_flap import _frame, measure

        meta, body = report["material"], report["body"]
        image, vertices, region = _frame(f, meta, body)
        parts = measure(
            region, body, report["source_design"]["parts"], meta["parts"], vertices
        )
        anchors = [vertices[tuple(p)] for p in meta["anchors"]]
        if meta.get("corner_return"):
            from narrow_flap import body_polygon

            anchors = body_polygon(meta)
        if meta.get("spoke_roots"):
            # Recover the rigid image before the silhouette was quantized.
            a, b, c = [f["Vf"][f["V"].index(u)] for u in meta["anchors"][:3]]
            sx = 1 if b[0] > a[0] else -1
            sy = 1 if c[1] > a[1] else -1
            u, v = vertices[tuple(meta["anchors"][0])]
            full = [
                [round((x - a[0]) * sx + u, 11), round((y - a[1]) * sy + v, 11)]
                for x, y in f["Vf"]
            ]
            require(np.max(abs(np.array(full) - image)) < EPS, "oblique image differs")
            return dict(f, Vf=full, oblique=True), parts, anchors, report["cp_sha256"]
        return dict(f, Vf=image), parts, anchors, report["cp_sha256"]
    if "forks" in report["design"]:
        from branch_fold import articulation

        return (*articulation(report["design"], f), report["cp_sha256"])
    meta = report["material"]
    parts = verify_shape(f, meta, report["design"]["parts"])["projected"]
    folded = dict(zip(map(tuple, map(clean, f["V"])), map(clean, f["Vf"])))
    return f, parts, [folded[tuple(p)] for p in meta["anchors"]], report["cp_sha256"]


def _line(i, d, lo, hi):
    return LineString([(d, t) if i == 0 else (t, d) for t in (lo, hi)])


def _joints(parts, profile):
    slopes = {}
    for name in sorted(profile, key=lambda k: (bool(parts[k].get("parent")), k)):
        bends = profile[name]
        p = parts[name]
        i = 0 if p["side"] in ("left", "right") else 1
        base = p["roots"][0][i]
        sign = math.copysign(1, p["end"][0][i] - base)
        lo, hi = sorted(x[1 - i] for x in p["roots"])
        require(isinstance(bends, list) and bends, "empty profile")
        previous = -1
        angle = slopes.get(p.get("parent"), 0)
        for bend in bends:
            require(
                isinstance(bend, list)
                and len(bend) == 2
                and all(type(x) in (int, float) and math.isfinite(x) for x in bend),
                "expected [fraction, degrees]",
            )
            fraction, delta = bend
            angle += delta
            require(
                0 <= fraction < 1
                and fraction > previous
                and delta != 0
                and abs(angle) < 90,
                "unordered, redundant or overturned bend",
            )
            d = base + fraction * p["length"] * sign
            yield i, sign, d, lo, hi, angle, _line(i, d, lo, hi)
            previous = fraction
        slopes[name] = angle


def _arch(anchors, parts, arch, body_panels=None):
    require(
        body_panels is None
        or (
            arch is not None
            and isinstance(body_panels, list)
            and len(body_panels) == 2
            and any(body_panels)
            and all(
                type(d) in (int, float) and (d == 0 or 0.15 <= d <= 0.44)
                for d in body_panels
            )
        ),
        "invalid body panels",
    )
    if arch is None:
        return []
    axis, angle, *extra = arch
    n = extra[0] if extra else 1
    require(
        len(extra) <= 1 and type(n) is int and 1 <= n <= 6, "expected 1–6 ribs per side"
    )
    require(
        axis in ("x", "y") and type(angle) in (float, int) and 0 < abs(angle) < 90,
        "invalid arch",
    )
    i = "xy".index(axis)
    a, b = min(p[i] for p in anchors), max(p[i] for p in anchors)
    occupied = sorted(
        sorted(r[i] for r in p["roots"])
        for p in parts.values()
        if not p.get("parent") and p["roots"][0][i] != p["roots"][1][i]
    )
    # Opposite attachments may overlap or nest in this projection.
    merged = []
    for lo, hi in occupied:
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(hi, merged[-1][1])
        else:
            merged.append([lo, hi])
    occupied = merged
    # Leave attachments intact and retain a rigid central panel.
    gaps = list(zip([a] + [v for _, v in occupied], [u for u, _ in occupied] + [b]))
    margin = (b - a) * 0.015
    result = []
    require(
        body_panels is None or n == 1,
        "independent panel widths require one rib per side",
    )
    for sign, edge, width in zip(
        (-1, 1), (a, b), body_panels or [0.24, 0.24], strict=True
    ):
        if not width:
            continue
        # Choose clear stations on each side, always hinging the outer strip
        # first. An inner turn then carries all its descendants rigidly.
        selected = []
        for j in range(n):
            t = edge - sign * (width if n == 1 else 0.08 + 0.31 * j / (n - 1)) * (b - a)
            targets = []
            for lo, hi in gaps:
                if sign < 0:
                    hi = min(hi, a + 0.44 * (b - a))
                else:
                    lo = max(lo, b - 0.44 * (b - a))
                if hi - lo <= 2 * margin:
                    continue
                h = max(lo + margin, min(hi - margin, t))
                if all(abs(d - h) > 2 * margin for d in selected):
                    targets.append((abs(t - h), h))
            if targets:
                selected.append(min(targets)[1])
        require(selected, "arch would cross a root")
        if body_panels is not None:
            # Turning a sliver next to the edge would leave the body flat.
            require(
                max(abs(d - edge) for d in selected) >= 0.15 * (b - a),
                "insufficient body panel for adjusted turn",
            )
        for d in sorted(selected, reverse=sign > 0):
            result.append((i, sign, d, _line(i, d, -2 * SIZE, 2 * SIZE)))
    return result


def _support(p, target, spine, arch):
    """Solve a two-link chain in the panel's normal section, knee upward."""
    require(
        set(target) in ({"run", "ground"}, {"run", "ground", "joint"})
        and all(type(x) in (float, int) and math.isfinite(x) for x in target.values()),
        "expected ground, run and optional joint",
    )
    require(not p.get("parent"), "ground target requires a direct limb")
    run = target["run"]
    joint = target.get("joint", 0.5)
    require(0 < joint < 1 and 0 < run < p["length"], "invalid support reach")
    i = 0 if p["side"] in ("left", "right") else 1
    axis = p["roots"][0][i]
    sign = math.copysign(1, p["end"][0][i] - axis)
    # A clipped tip may touch on only one end after an arch. Compute
    # the target normal lift from the lower endpoint on its rigid panel.
    ends = [list(q) for q in p["end"]]
    for q in ends:
        q[i] = axis + sign * run
    floor = min(_pose(q, [], spine, arch)[2] for q in ends)
    scale = math.cos(
        sum(
            math.radians(s * arch[1] / sum(row[1] == s for row in spine))
            for k, s, d, _ in spine
            if s * (ends[0][k] - d) > 0
        )
    )
    z = (target["ground"] - floor) / scale
    a = joint * p["length"]
    b = p["length"] - a
    radius = math.hypot(run, z)
    require(abs(a - b) < radius < a + b, "unreachable ground target")
    offset = math.atan2(z, run)

    def angle(x, y):
        return math.degrees(
            math.acos(
                min(1, max(-1, (x * x + radius * radius - y * y) / (2 * x * radius)))
            )
        )

    first = math.degrees(offset) + angle(a, b)
    second = math.degrees(offset) - angle(b, a)
    return ([[0, first]] if abs(first) > 1e-10 else []) + [[joint, second - first]]


def _pose(q, joints, spine, arch, branches=()):
    # Accumulate the shortening and lift beyond each bend by the difference
    # in unit tangents. Tangential offset (including any swept tip) is fixed.
    v = [*q, 0.0]
    slope = 0.0
    for i, sign, d, lo, hi, angle, _ in joints:
        run = sign * (q[i] - d)
        if run > 0 and lo - EPS <= q[1 - i] <= hi + EPS:
            a = math.radians(angle)
            v[i] += sign * run * (math.cos(a) - math.cos(slope))
            v[2] += run * (math.sin(a) - math.sin(slope))
            slope = a
    v = lift(v, q, branches)
    for i, sign, d, _ in spine:
        if sign * (q[i] - d) > 0:
            a = math.radians(sign * arch[1] / sum(row[1] == sign for row in spine))
            r, z = v[i] - d, v[2]
            v[i] = d + r * math.cos(a) - z * math.sin(a)
            v[2] = r * math.sin(a) + z * math.cos(a)
    return v


def _hinge_pieces(poly, line):
    """Retry a through-cut when its computed endpoint falls just inside a face."""
    if not line.intersects(poly):
        return [poly]
    result = split(poly, line).geoms
    if (
        len(result) > 1
        or line.intersection(poly).difference(poly.boundary).length < EPS
    ):
        return result
    # Extend the splitter by one material-coordinate rounding unit only.
    # Keep the original axis, eligibility masks and panel distance checks.
    (x, y), (u, v) = line.coords
    delta = 1e-8 / line.length
    extended = LineString(
        [
            (x + (x - u) * delta, y + (y - v) * delta),
            (u + (u - x) * delta, v + (v - y) * delta),
        ]
    )
    retry = split(poly, extended).geoms
    return retry if len(retry) > 1 else result


def _patches(f, blades):
    for j, face in enumerate(f["FV"]):
        p = [complex(*clean(f["V"][i])) for i in face]
        q = [
            complex(*(f["Vf"][i] if f.get("oblique") else clean(f["Vf"][i])))
            for i in face
        ]
        # Inverse of this face's flat rigid transformation, including its parity.
        k = max(range(len(q)), key=lambda k: abs(q[k] - q[0]))

        pieces = [Polygon([(z.real, z.imag) for z in q])]
        flip = (
            Polygon([(z.real, z.imag) for z in p]).exterior.is_ccw
            != pieces[0].exterior.is_ccw
        )

        def local(z, p=p, q=q, k=k, flip=flip):
            x = (z - q[0]) / (q[k] - q[0])
            return p[0] + (p[k] - p[0]) * (x.conjugate() if flip else x)

        for line in blades:
            pieces = [r for poly in pieces for r in _hinge_pieces(poly, line)]
        for piece in pieces:
            xy = list(piece.exterior.coords)[:-1]
            uv = [(z.real, z.imag) for z in (local(complex(*v)) for v in xy)]
            if not Polygon(uv).exterior.is_ccw:
                uv.reverse()
                xy.reverse()
            yield j, uv, xy


def _mesh(f, blades, pose):
    material, world, indices, faces, parents, normals = [], [], {}, [], [], []
    edges = defaultdict(list)
    worst = 0.0
    seams = defaultdict(dict)
    # The oblique frame in _source is stored to eleven decimal places.
    resolution = 1e-11 if f.get("oblique") else 32 * math.ulp(HALF)
    adjacent = {tuple(sorted(pair)) for pair in f["EF"] if len(pair) == 2}
    for j, uv, xy in _patches(f, blades):
        face = []
        for u, q in zip(uv, xy):
            key = tuple(round(v, 8) for v in u)
            # Two inverse face maps can round the same blade crossing to
            # opposite sides of a decimal tie. Share its existing key only
            # across a source crease, with identical projected coordinates
            # and a discrepancy bounded by the source chart resolution.
            owners = seams[q]
            for other, (point, canonical) in owners.items():
                if (
                    tuple(sorted((other, j))) in adjacent
                    and math.dist(u, point) <= resolution
                ):
                    key = canonical
                    break
            owners[j] = (u, key)
            w = pose(q)
            if key not in indices:
                indices[key] = len(material)
                material.append(key)
                world.append(w)
            k = indices[key]
            require(math.dist(w, world[k]) < EPS, "discontinuous hinge")
            face.append(k)
        require(len(set(face)) == len(face) >= 3, "degenerate subdivision")
        for a, b in combinations(face, 2):
            worst = max(
                worst,
                abs(
                    math.dist(material[a], material[b]) - math.dist(world[a], world[b])
                ),
            )
        require(worst < EPS, "hinge distorted a rigid panel")
        points = np.array([world[i] for i in face])
        normal = np.cross(points, np.roll(points, -1, axis=0)).sum(axis=0)
        length = float(np.linalg.norm(normal))
        area = Polygon([material[i] for i in face]).area
        require(area > 1e-8 and abs(length / 2 - area) < 1e-5, "panel area mismatch")
        normals.append(normal / length)
        for a, b in pairwise(face + [face[0]]):
            edges[tuple(sorted((a, b)))].append((a, b, len(faces)))
        parents.append(j)
        faces.append(face)
    require(len(material) - len(edges) + len(faces) == 1, "broken square topology")
    paper = [Polygon([material[i] for i in face]) for face in faces]
    require(
        abs(math.fsum(p.area for p in paper) - SIZE**2) < EPS
        and union_all(paper).symmetric_difference(box(-HALF, -HALF, HALF, HALF)).area
        < EPS,
        "sheet coverage",
    )
    inherited = {
        tuple(sorted(pair)): m for pair, m in zip(f["EF"], f["EA"]) if len(pair) == 2
    }
    marks, angles = [], []
    for incident in edges.values():
        a, b, j = incident[0]
        if len(incident) == 1:
            require(
                any(
                    abs(material[a][i]) == HALF and material[a][i] == material[b][i]
                    for i in range(2)
                ),
                "interior slit",
            )
            m, theta = "B", 0
        else:
            require(
                len(incident) == 2 and incident[1][:2] == (b, a), "nonmanifold seam"
            )
            k = incident[1][2]
            c = float(normals[k] @ normals[j])
            if parents[k] != parents[j]:
                require(abs(1 + c) < EPS, "original fold opened")
                m = inherited[tuple(sorted((parents[j], parents[k])))]
                theta = 180 if m == "V" else -180
            else:
                axis = np.subtract(world[b], world[a])
                sine = float(
                    np.cross(normals[k], normals[j]) @ axis / np.linalg.norm(axis)
                )
                theta = math.degrees(math.atan2(sine, c))
                if abs(theta) < EPS:
                    theta = 0
                m = "V" if theta > 0 else "M" if theta < 0 else "F"
        marks.append(m)
        angles.append(theta)
    common = {
        "faces_vertices": faces,
        "edges_vertices": list(edges),
        "edges_assignment": marks,
    }
    model = dict(
        **common,
        frame_classes=["foldedForm"],
        vertices_coords=world,
        edges_foldAngle=angles,
        file_frames=[
            dict(**common, frame_classes=["creasePattern"], vertices_coords=material)
        ],
        **{"articulate:source_faces": parents},
    )
    return model, worst


def articulate(folder, profile, out, *, arch=None, shoulders=None, body_panels=None):
    """Create a 3D FOLD without modifying or recertifying the flat design."""
    folder, out = Path(folder), Path(out)
    require(out.suffix == ".fold", "output must be a .fold")
    f, parts, anchors, digest = _source(folder)
    spine = _arch(anchors, parts, arch, body_panels)
    require(
        isinstance(profile, dict) and profile.keys() <= parts.keys(), "unknown part"
    )
    resolved = {
        k: _support(parts[k], v, spine, arch) if isinstance(v, dict) else v
        for k, v in profile.items()
    }
    joints = list(_joints(parts, resolved))
    require(joints or spine, "no bends")

    branches = plan(anchors, parts, shoulders, resolved, spine) if shoulders else []

    def pose(q):
        return _pose(q, joints, spine, arch, branches)

    blades = [joint[-1] for joint in joints + spine] + [
        LineString(row["hinge"]) if "root_bounds" in row else blade(row)
        for row in branches
    ]
    model, error = _mesh(f, blades, pose)
    z = [v[2] for v in model["vertices_coords"]]
    end_edges = {k: list(map(pose, p["end"])) for k, p in parts.items()}
    for name, target in profile.items():
        if isinstance(target, dict):
            require(
                abs(min(q[2] for q in end_edges[name]) - target["ground"]) < EPS
                and abs(min(z) - target["ground"]) < EPS,
                "ground misses foot or intersects paper",
            )
    summary = {
        "cp_sha256": digest,
        "profile": profile,
        "arch": arch,
        "body_hinges": [s[2] for s in spine],
        "body_turns": [
            {
                "axis": "xy"[i],
                "coordinate": d,
                "side": side,
                "degrees": side * arch[1] / sum(row[1] == side for row in spine),
            }
            for i, side, d, _ in spine
        ],
        "end_edges": end_edges,
        "z_range": [min(z), max(z)],
        "panels": len(model["faces_vertices"]),
        "max_distance_error": error,
        "scope": "Verified static flat input. Static pose checks panel distances, area and seams. Collision, folding sequence, thickness and real paper unverified.",
    }
    if body_panels is not None:
        summary["body_panels"] = body_panels
        if 0 in body_panels:
            summary["roll_side"] = spine[0][1]
    if branches:
        summary.update(shoulders=shoulders, branches=branches)
    if resolved != profile:
        summary["resolved"] = resolved
    model["articulate:pose"] = summary
    with out.open("x", encoding="utf8") as stream:
        json.dump(model, stream, ensure_ascii=False, allow_nan=False)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    parser.add_argument("profile", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--arch", nargs=2, metavar=("AXIS", "DEGREES"))
    parser.add_argument("--ribs", type=int, default=1)
    args = parser.parse_args()
    try:
        arch = (args.arch[0], float(args.arch[1])) if args.arch else None
        if args.ribs != 1:
            require(arch, "--ribs needs --arch")
            arch += (args.ribs,)
        print(
            json.dumps(
                articulate(args.design, load(args.profile), args.out, arch=arch),
                ensure_ascii=False,
            )
        )
    except (ValueError, OSError, TypeError, KeyError, IndexError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
