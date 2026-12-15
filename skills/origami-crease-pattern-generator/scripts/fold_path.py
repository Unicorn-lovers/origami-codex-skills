"""Plan and replay simple folds followed by disjoint or nested local hinges.

Lines a,b and moving-side witness p are in the unit flat view. Optional pick
is in the *original material* and isolates one connected moving patch. A bend
uses the same flat coordinates and follows its parent if already raised.
Layers may touch. The thickness check budgets stacks, not flexible hinges.
The steps list describes full turns. bends use degrees from 0 (exclusive) to 90.
adjust permits shortening a return or reducing a bend after ordering fails.
Run: python3 scripts/fold_path.py input.json out --flat-folder-dir PATH
"""

import argparse
import hashlib
import json
import math
import subprocess
import time
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np
from creative_design import load, save
from creative_exact import parse_exact
from dotfold import FLAT_REV, verify_flat
from edge_layers import check_square
from field_design import Graph, signature, solve
from field_design import rows as cp_rows
from maneuver_flat import layers
from packet_fold import (
    MAX_FACES,
    MAX_STEPS,
    Face,
    crease_pattern,
    divide,
    point,
    reflect,
    require,
    ring,
    snapshot,
)
from practice_geometry import SHEET
from shapely import Point, Polygon
from shapely.errors import GEOSException

TOL = 1e-9


def _axis(step):
    require(
        isinstance(step, dict)
        and {"a", "b", "p"}
        <= step.keys()
        <= {"a", "b", "p", "under", "pick", "degrees", "id"},
        "unknown line parameter",
    )
    (x, y), (u, v), (r, s) = [point(step[k]) for k in ("a", "b", "p")]
    i, j = y - v, u - x
    d = i * (r - x) + j * (s - y)
    require(abs(d) > 1e-12, "ambiguous fold direction")
    if d < 0:
        i, j = -i, -j
    return (i, j), i * x + j * y


def _component(halves, pick):
    """A shared vertex alone does not join two movable regions."""
    shapes = {i: Polygon(poly) for i, (_, poly) in enumerate(halves) if len(poly) >= 3}
    if pick is None:
        return set(shapes)
    seed = Point(point(pick))
    selected = {i for i, s in shapes.items() if s.contains(seed)}
    require(len(selected) == 1, "pick must lie inside moving material")
    stack = list(selected)
    while stack:
        i = stack.pop()
        for j in shapes.keys() - selected:
            if shapes[i].intersection(shapes[j]).length > TOL:
                stack.append(j)
                selected.add(j)
    return selected


def _advance(panels, step, nflat, bend):
    n, h = _axis(step)
    under = step.get("under", False)
    require(type(under) is bool, "invalid side")
    halves = [divide(f, n, h) for f, _ in panels]
    moving = _component(halves, step.get("pick"))
    require(moving and any(len(halves[i][0]) >= 3 for i in moving), "no new hinge")
    parent = {panels[i][1][nflat:] for i in moving}
    require(len(parent) == 1, "moving region spans distinct poses")
    parts, turning = [], []
    for i, (f, history) in enumerate(panels):
        if i not in moving:
            parts.append((f, history + (False,)))
            continue
        low, high = halves[i]
        if len(low) >= 3:
            parts.append((f._replace(paper=low), history + (False,)))
        q = f._replace(paper=high)
        image = Polygon(q.pose())
        for j, (g, other) in enumerate(panels):
            if j in moving or other[nflat:] != history[nflat:]:
                continue
            if (under and j < i) or (not under and j > i):
                require(
                    image.intersection(Polygon(g.pose())).area < 1e-11,
                    "moving patch covered",
                )
        if not bend:
            q = Face(high, reflect(f.matrix, n, h), 1 - f.front)
        turning.append((q, history + (True,)))
    require(len(parts) + len(turning) <= MAX_FACES, "panel budget")
    if bend:
        return parts + turning
    turning.reverse()
    return turning + parts if under else parts + turning


def _basis(step, rotation, shift):
    # Sweep the positive signed half-plane toward the selected free side.
    n, _ = _axis(step)
    u = rotation @ np.array([*n, 0], float)
    u /= np.linalg.norm(u)
    v = rotation[:, 2] * (-1 if step.get("under") else 1)
    x = rotation @ np.array([*step["a"], 0]) + shift
    return x, u, v


def _rotate(x, u, v, angle):
    a = math.cos(angle) - 1
    b = math.sin(angle)
    m = (
        np.eye(3)
        + a * (np.outer(u, u) + np.outer(v, v))
        + b * (np.outer(v, u) - np.outer(u, v))
    )
    return m, x - m @ x


def _separated(fixed, moving, basis, angle):
    """Support over a full arc, not just sampled frames. For each vertex
    the projection is C+A cos(t)+B sin(t). Its extrema lie at an endpoint
    or a stationary angle. Reject if a separating direction is not found.
    """
    x, u, v = basis
    d = moving - x
    r = d @ u
    require(min(r) > -TOL and max(abs(d @ v)) < TOL, "not a rigid half-plane")
    # End contact and common hinges are allowed. Interior crossings are not.
    plane = (fixed - x) @ v
    if max(plane) <= TOL:
        return True
    edge = np.roll(fixed, 1, axis=0) - fixed
    normal = np.cross(fixed - fixed[0], edge).sum(axis=0)
    axes = np.vstack([v, u, np.cross(u, v), normal, np.eye(3), np.cross(edge, normal)])
    lengths = np.linalg.norm(axes, axis=1)
    axes = axes[lengths > TOL] / lengths[lengths > TOL, None]
    a, b = axes @ u, axes @ v
    m0, m1 = a, a * math.cos(angle) + b * math.sin(angle)
    critical = np.arctan2(b, a) % math.pi
    stationary = a * np.cos(critical) + b * np.sin(critical)
    peak = np.where(critical < angle, stationary, m0)
    low = np.minimum(np.minimum(m0, m1), peak)
    high = np.maximum(np.maximum(m0, m1), peak)
    center = (d - r[:, None] * u) @ axes.T
    mn = (center + r[:, None] * low).min(axis=0)
    mx = (center + r[:, None] * high).max(axis=0)
    other = (fixed - x) @ axes.T
    lower, upper = other.min(axis=0), other.max(axis=0)
    # Reject two coplanar, overlapping interiors on a candidate plane.
    spread = np.maximum(mx, upper) - np.minimum(mn, lower)
    return bool(np.any(((upper <= mn + TOL) | (mx <= lower + TOL)) & (spread > 1e-7)))


def _mesh(panels, ops, nflat):
    index = {}
    faces = []
    edges = defaultdict(list)
    for k, (f, _) in enumerate(panels):
        face = [index.setdefault(p, len(index)) for p in f.paper]
        faces.append(face)
        for a, b in ring(face):
            edges[tuple(sorted((a, b)))].append(k)
    marks = []
    for (a, b), ids in edges.items():
        if len(ids) == 1:
            p, q = panels[ids[0]][0].paper, faces[ids[0]]
            require(
                any(
                    x == y and x in (0, 1) for x, y in zip(p[q.index(a)], p[q.index(b)])
                ),
                "internal slit",
            )
            marks.append((-1, "B"))
            continue
        require(len(ids) == 2, "nonmanifold edge")
        h, k = [panels[j][1] for j in ids]
        diff = [j for j, (a, b) in enumerate(zip(h, k)) if a != b]
        require(len(diff) == 1, "a seam would open or be refolded")
        j = diff[0]
        valley = (sum(h[: min(j, nflat)]) % 2) == int(ops[j].get("under", False))
        marks.append((j, "V" if valley else "M"))
    require(len(index) - len(edges) + len(faces) == 1, "disconnected material")
    return np.array([[*p, 0] for p in index], float), faces, list(edges), marks


def _trace(panels, ops, nflat, deadline):
    material, faces, edges, marks = _mesh(panels, ops, nflat)
    xyz = material.copy()
    memory = {(): (np.eye(3), np.zeros(3))}
    frames = []
    order = []
    worst = 0
    material_lengths = [
        [(a, b, math.dist(material[a], material[b])) for a, b in combinations(face, 2)]
        for face in faces
    ]

    def frame(n, fraction):
        angles = []
        kinds = []
        for j, m in marks:
            if j < 0 or j > n:
                kinds.append("B" if j < 0 else "F")
                angles.append(0)
            else:
                kinds.append(m)
                angles.append(
                    (1 if m == "V" else -1)
                    * ops[j].get("degrees", 180)
                    * (fraction if j == n else 1)
                )
        return {
            "frame_classes": ["foldedForm"],
            "vertices_coords": current.tolist(),
            "edges_vertices": edges,
            "faces_vertices": faces,
            "edges_assignment": kinds,
            "edges_foldAngle": angles,
            "fold_path:step": n + 1,
            "fold_path:fraction": fraction,
        }

    for i, step in enumerate(ops):
        require(time.monotonic() < deadline, "time budget exhausted")
        moving = [j for j, (_, history) in enumerate(panels) if history[i]]
        fixed = [k for k in range(len(panels)) if k not in moving]
        moving_ids = sorted({p for j in moving for p in faces[j]})
        fixed_ids = {p for j in fixed for p in faces[j]}
        shared = sorted(set(moving_ids) & fixed_ids)
        require(len(shared) >= 2, "missing hinge")
        path = tuple(j for j in range(nflat, i) if panels[moving[0]][1][j])
        m, s = memory[path]
        basis = _basis(step, m, s)
        angle = math.radians(step.get("degrees", 180))
        require(
            max(
                np.linalg.norm(
                    np.cross(xyz[shared] - basis[0], np.cross(basis[1], basis[2])),
                    axis=1,
                )
            )
            < TOL,
            "off-axis shared material",
        )
        moving_points = xyz[moving_ids]
        for j in fixed:
            block = xyz[faces[j]]
            if not _separated(block, moving_points, basis, angle):
                require(
                    all(_separated(block, xyz[faces[t]], basis, angle) for t in moving),
                    f"step {i + 1}, fixed panel {j}: sweep interference or clearance unresolved",
                )
        order.append(
            {
                "operation": step,
                "moving_panels": moving,
                "axis_vertices": shared,
                "parent_bends": [j + 1 for j in path],
                "axis_origin": basis[0].tolist(),
                "moving_normal": basis[1].tolist(),
                "outward": basis[2].tolist(),
            }
        )
        for fraction in (0.25, 0.5, 0.75, 1):
            a, b = _rotate(*basis, angle * fraction)
            current = xyz.copy()
            current[moving_ids] = xyz[moving_ids] @ a.T + b
            for face in material_lengths:
                worst = max(
                    worst,
                    max(abs(math.dist(current[j], current[k]) - d) for j, k, d in face),
                )
            require(worst < 1e-8, "distorted facet")
            frames.append(frame(i, fraction))
        xyz = current
        if i >= nflat:
            memory[(*path, i)] = (a @ m, a @ s + b)
        if i == nflat - 1:
            for (panel, _), ids in zip(panels, faces):
                require(
                    np.max(np.abs(xyz[ids, :2] - np.asarray(panel.pose(), float)))
                    < TOL,
                    "flat trace mismatch",
                )
    original = {
        "frame_classes": ["creasePattern"],
        "vertices_coords": material[:, :2].tolist(),
        "edges_vertices": edges,
        "faces_vertices": faces,
        "edges_assignment": [m for _, m in marks],
    }
    return original, frames, order, worst


def _draft(steps, bends, thickness, limit, deadline=math.inf):
    require(
        isinstance(steps, list)
        and steps
        and isinstance(bends, list)
        and len(steps) + len(bends) <= MAX_STEPS,
        "expected 1..24 operations incl flat steps",
    )
    panels = [(SHEET[0], ())]
    snapshots = [snapshot(SHEET)]
    for i, step in enumerate(steps + bends):
        require(time.monotonic() < deadline, "time budget exhausted")
        bend = i >= len(steps)
        deg = step.get("degrees") if isinstance(step, dict) else None
        require(
            (type(deg) in (int, float) and 0 < deg <= 90)
            if bend
            else isinstance(step, dict) and "degrees" not in step,
            "expected a bend 0..90 or a flat turn",
        )
        try:
            panels = _advance(panels, step, len(steps), bend)
        except ValueError as exc:
            raise ValueError(f"step {i + 1}: {exc}") from exc
        if bend:
            continue
        flat = [f for f, _ in panels]
        layers(flat)
        state = snapshot(flat)
        require(
            thickness * state["max_layers"] <= limit + TOL,
            f"step {i + 1}: stack thickness budget exceeded ({state['max_layers']} layers)",
        )
        snapshots.append(state)
    cp, audit = crease_pattern(flat, True)
    require(
        audit["interior_vertex_status"] == "pass"
        and not audit["topology_issues"]
        and audit["graph_connected"],
        "local gate unresolved",
    )
    return cp, audit, snapshots, _trace(panels, steps + bends, len(steps), deadline)


def _check(cp, frame, folder, source, deadline):
    graph = Graph()
    original = []
    for m, x, y, u, v in parse_exact(cp):
        vals = list(map(float, (x, y, u, v)))
        original.append((m, *vals))
        graph.add(vals[:2], vals[2:], " BMV"[m])
    left = deadline - time.monotonic()
    require(left > 0, "time budget exhausted")
    result = solve(source, folder, "state", graph.fold(), timeout=left, fine=True)
    check = check_square(result)
    fold = result["fold"]
    require(signature(cp_rows(fold)) == signature(original), "solver changed CP")
    polygons = [Polygon(q["paper"]) for q in frame["faces"]]
    match = []
    parity = set()
    for k, face in enumerate(fold["FV"]):
        poly = Polygon([[(z + 200) / 400 for z in fold["V"][p]] for p in face])
        ids = [
            j
            for j, p in enumerate(polygons)
            if p.symmetric_difference(poly).area < 1e-10
        ]
        require(len(ids) == 1, "external material match")
        match.append(ids[0])
        parity.add(fold["Ff"][k] != frame["faces"][ids[0]]["front"])
    require(
        len(parity) == 1 and sorted(match) == list(range(len(polygons))),
        "external orientation",
    )
    flipped = parity.pop()
    require(
        check["max_layers"] == frame["max_layers"]
        and abs(check["coverage_area"] / 160000 - frame["area"]) < TOL,
        "external surface mismatch",
    )
    differences = sum((match[a] > match[b]) != flipped for a, b, _ in result["orders"])
    return check, differences


def _adjust(steps, bends):
    """Move a single axis towards the farthest point on its moving side.
    Compute extents in the local folded view, not the original square.
    """
    panels = [(SHEET[0], ())]
    for i, step in enumerate(steps + bends):
        try:
            (a, b), h = _axis(step)
            if i < len(steps):
                margin = max(a * x + b * y - h for f, _ in panels for x, y in f.pose())
                for scale in (0.125, 0.375):
                    ds = float(margin / (a * a + b * b)) * scale
                    shift = {
                        k: [round(x + ds * float(a), 8), round(y + ds * float(b), 8)]
                        for k in ("a", "b", "p")
                        for x, y in [step[k]]
                    }
                    yield (
                        f"shorten reach {i + 1} by {scale}",
                        steps[:i] + [{**step, **shift}] + steps[i + 1 :],
                        bends,
                    )
            else:
                j = i - len(steps)
                alt = dict(step, degrees=step["degrees"] / 2)
                yield f"halve bend {j + 1}", steps, bends[:j] + [alt] + bends[j + 1 :]
            panels = _advance(panels, step, len(steps), i >= len(steps))
        except (ValueError, GEOSException):
            break


def _variants(spec):
    """Try the prescribed construction, then nearby schedules and substitutes."""
    for k, op in enumerate([spec, *spec.get("alternatives", [])]):
        steps, bends = op["steps"], op.get("bends", [])
        yield k, "given", steps, bends
        for mode, rows in (("steps", steps), ("bends", bends)):
            for i in range(len(rows) - 1):
                changed = rows[:i] + [rows[i + 1], rows[i]] + rows[i + 2 :]
                yield (
                    k,
                    f"exchange {mode} {i + 1},{i + 2}",
                    changed if mode == "steps" else steps,
                    changed if mode == "bends" else bends,
                )
        if spec.get("adjust", False):
            for edit, s, b in _adjust(steps, bends):
                yield k, edit, s, b


def build(spec, out, source, timeout=12):
    start = time.monotonic()
    source = verify_flat(Path(source))
    out = Path(out)
    require(
        isinstance(spec, dict)
        and isinstance(spec.get("alternatives", []), list)
        and type(spec.get("adjust", False)) is bool,
        "invalid plan",
    )
    for route in [spec, *spec.get("alternatives", [])]:
        require(
            isinstance(route, dict)
            and isinstance(route.get("steps"), list)
            and isinstance(route.get("bends", []), list)
            and route["steps"]
            and len(route["steps"]) + len(route.get("bends", [])) <= MAX_STEPS,
            "expected 1..24 operations incl flat steps",
        )
        for turn in route["steps"]:
            _axis(turn)
            require("degrees" not in turn, "a flat step takes no angle")
        for joint in route.get("bends", []):
            _axis(joint)
            require(
                type(joint.get("degrees")) in (float, int)
                and 0 < joint["degrees"] <= 90,
                "invalid bend angle",
            )
    thickness = spec.get("thickness_mm", 0.1)
    limit = spec.get("limit_mm", 1.2)
    require(
        all(
            type(x) in (int, float) and math.isfinite(x) and x > 0
            for x in (timeout, thickness, limit)
        ),
        "invalid thickness or budget",
    )
    deadline = start + timeout
    out.mkdir(parents=True, exist_ok=False)
    save(out / "spec.json", spec)
    attempts = []
    report = {
        "status": "unresolved",
        "flat_folder": FLAT_REV,
        "motion": "unknown",
        "physical": "unknown",
        "thickness_mm": thickness,
        "limit_mm": limit,
        "attempts": attempts,
        "scope": "Rigid zero-thickness turns. Layer contact allowed. Stack budget uses flat states only; finite hinge radius, friction and manipulation untested.",
    }
    for k, edit, steps, bends in _variants(spec):
        attempt = {"variant": k, "order": edit}
        if edit.startswith(("shorten", "halve")):
            attempt.update(steps=steps, bends=bends)
        attempts.append(attempt)
        if time.monotonic() > deadline:
            attempt["reason"] = "timeout"
            break
        try:
            cp, audit, frames, (paper, path, order, worst) = _draft(
                steps, bends, thickness, limit, deadline
            )
            work = out / f"attempt-{len(attempts)}"
            work.mkdir()
            pattern = work / "candidate.cp"
            pattern.write_text(cp, encoding="utf8")
            static, differences = _check(pattern, frames[-1], work, source, deadline)
            require(not differences, "external order differs")
            require(time.monotonic() <= deadline, "time budget exhausted")
            for file in work.iterdir():
                file.rename(out / file.name)
            work.rmdir()
            attempt["status"] = "verified"
            save(out / "local.json", audit)
            save(out / "order.json", {"operations": order, "flat_states": frames})
            save(out / "path.fold", dict(paper, file_frames=path))
            save(out / "pose.fold", dict(path[-1], file_frames=[paper]))
            z = [q[2] for q in path[-1]["vertices_coords"]]
            maximum = max(frame["max_layers"] for frame in frames)
            report.update(
                status="verified",
                motion="separated",
                max_layers=maximum,
                peak_mm=maximum * thickness,
                flat_steps=len(steps),
                bends=len(bends),
                depth=max(z) - min(z),
                flat=static,
                cp_sha256=hashlib.sha256(cp.encode()).hexdigest(),
                order_differences=differences,
                panels=len(paper["faces_vertices"]),
                max_distance_error=worst,
            )
            break
        except (ValueError, GEOSException, subprocess.SubprocessError) as exc:
            attempt["reason"] = (
                type(exc).__name__
                if isinstance(exc, subprocess.SubprocessError)
                else str(exc)
            )
    report["seconds"] = time.monotonic() - start
    save(out / "report.json", report)
    return report


def recipes(family, style="natural"):
    require(style in ("natural", "dynamic", "geometric", "cute"), "unknown style")
    s = ["natural", "dynamic", "geometric", "cute"].index(style)
    r = [0.14, 0.1, 0.125, 0.18][s]
    tilt = [37, 58, 29, 46][s]

    def fold(label, axis, d, p, angle=0, under=False, pick=None):
        x, y = axis
        a, b = [[d / x, 0], [(d - y) / x, 1]] if x else [[0, d / y], [1, d / y]]
        step = {
            "id": label,
            "a": [round(t, 8) for t in a],
            "b": [round(t, 8) for t in b],
            "p": p,
            "under": under,
        }
        if angle:
            step["degrees"] = angle
        if pick:
            step["pick"] = pick
        return step

    p = (1, 1)
    q = (1, -1)
    x = (1, 0)
    y = (0, 1)
    nw, ne, sw, se = [0, 0], [1, 0], [0, 1], [1, 1]
    diag = fold("背の稜", p, 1, se)
    book = fold("中央の稜", x, 0.5, ne)
    if family in ("insect", "bird"):
        if family == "insect":
            steps = [
                fold("左前縁", p, r, nw),
                fold("右前縁", q, 1 - r, ne),
                fold("左後縁", q, -0.76, sw, under=True),
                fold("右後縁", p, 1.76, se, under=True),
                book,
                fold("腹端", p, 1.46, se),
            ]
        else:
            steps = [
                fold("左の肩", p, 0.44, nw),
                fold("右の肩", q, 0.56, ne),
                fold("左尾", q, -0.88, sw),
                fold("右尾", p, 1.88, se),
                book,
                fold("尾の谷", p, 1.4, se, under=True),
            ]
        d = 0.44 if family == "insect" else 0.39
        wing = "翅" if family == "insect" else "翼"
        bends = []
        for side, under, pick in [
            ("右", False, [0.98, 0.64]),
            ("左", True, [0.02, 0.64]),
        ]:
            bends.append(
                fold(
                    side + wing + "根",
                    x,
                    d,
                    nw,
                    tilt + (9 if under else 2),
                    under,
                    pick,
                )
            )
            bends.append(fold(side + wing + "先", x, r + 0.03, nw, 24, not under, pick))
    elif family in ("mammal", "fantasy"):
        k = [0.4, 0.31, 0.49, 0.46][s]
        steps = [
            diag,
            fold("鼻", p, r, nw),
            fold("耳右", (1, -2), k, ne),
            fold("耳左", (-2, 1), k, sw),
        ]
        bends = [
            fold("耳右の反り", p, 1.06, se, tilt, False, [0.98, 0.01]),
            fold("耳左の反り", p, 1.06, se, tilt - 13, False, [0.01, 0.98]),
            fold("口元", p, 0.41, nw, 23),
        ]
        if family == "fantasy":
            steps[1] = fold("吻の根", p, 0.26, nw, pick=[0.98, 0.98])
            bends = bends[:2] + [fold("顎", p, 0.22, nw, tilt, True, [0.02, 0.02])]
    elif family == "plant":
        steps = [
            fold("芽", p, r, nw),
            fold("蕾", q, 1 - r, ne),
            fold("葉先", q, r - 1, sw),
            fold("茎の先", p, 2 - r, se),
        ]
        bends = [
            fold("花弁", p, 0.53, nw, tilt),
            fold("右葉", q, 0.56, ne, tilt + 8),
            fold("左葉", q, -0.56, sw, tilt - 11),
            fold("茎", p, 1.58, se, 29, True),
            fold("花弁の反り", p, 0.31, nw, 28, True),
        ]
    elif family == "reptile":
        steps = [
            fold("背左", p, 0.74, nw),
            fold("背右", p, 1.26, se, under=True),
            fold("鼻先", q, 1 - r, ne),
            fold("尾端", q, r - 1, sw),
        ]
        bends = [
            fold("後頭", q, 0.54, ne, tilt),
            fold("吻", q, 0.72, ne, 17, True),
            fold("尾根", q, -0.28, sw, 26, True),
            fold("尾先", q, -0.54, sw, 43),
        ]
    elif family == "human":
        steps = [
            fold("右の裾", p, 1.5, se),
            fold("左の裾", q, -0.5, sw),
            fold("左の肩", p, r, nw),
            fold("右の肩", q, 1 - r, ne),
        ]
        bends = [
            fold("右腕", q, 0.58, ne, tilt),
            fold("左腕", p, 0.42, nw, tilt - 7, True),
            fold("腰", y, 0.54, sw, 18),
            fold("足元", y, 0.72, sw, 31, True),
        ]
    else:
        raise ValueError("unknown family")
    if family in ("insect", "bird") and style == "dynamic":
        offset = 0.07
        for b in bends:
            b["a"][0] = round(b["a"][0] - offset, 6)

    if family == "insect" and style == "geometric":
        # Spread two corner sectors instead of separating a book at its edge.
        steps = [
            diag,
            fold("腹の先", p, 0.55, nw, pick=[0.95, 0.95]),
            fold("頭", p, r, nw, under=True, pick=[0.04, 0.04]),
        ]
        bends = [
            fold("右前翅", q, 0.23, ne, 33),
            fold("左前翅", q, -0.23, sw, 38),
            fold("右翅端", q, 0.68, ne, 26, True),
            fold("左翅端", q, -0.68, sw, 26, True),
        ]
    return {
        "family": family,
        "style": style,
        "steps": steps,
        "bends": bends,
        "adjust": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--flat-folder-dir", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=12)
    args = parser.parse_args()
    print(
        json.dumps(build(load(args.spec), args.out, args.flat_folder_dir, args.timeout))
    )
