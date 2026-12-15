"""Recover simple turns from a static material mesh, then replay on a new square.

The reverse search opens exposed packets. Each dual edge on the chosen
hinge toggles packet membership. Other edges must stay together. Reverse
orders within the moving packet and forget only orders across the hinge.
Unsupported collapses are unknown. The recorded construction is never read.
"""

import argparse
import hashlib
import json
import math
import subprocess
import time
from collections import Counter
from pathlib import Path

import numpy as np
from creative_design import load, save
from creative_exact import parse_exact, q
from dotfold import verify_flat
from edge_layers import check_square
from field_design import check_isometry, rows, signature
from fold_path import _check, _draft
from packet_fold import MAX_FACES, MAX_STEPS, require
from shapely import Point, Polygon
from shapely.errors import GEOSException

TOL = 1e-8


def _line(x, a, b):
    v = x[b] - x[a]
    normal = np.array([-v[1], v[0]]) / np.linalg.norm(v)
    return normal, (x - x[a]) @ normal


def _mask(graph, cut):
    labels = {0: False}
    todo = [0]
    while todo:
        i = todo.pop()
        for k, j in graph[i]:
            flip = labels[i] ^ (k in cut)
            if j not in labels:
                labels[j] = flip
                todo.append(j)
            elif flip != labels[j]:
                return
    require(len(labels) == len(graph), "disconnected dual")
    return frozenset(i for i in labels if labels[i])


def _reverse(state, deadline, stats, deepest=None):
    f = state["fold"]
    vertices = np.array(f["Vf"]) / 400 + 0.5
    edges = f["EV"]
    adj = {k: pair for k, pair in enumerate(f["EF"]) if len(pair) == 2}
    graph = [[] for _ in f["FV"]]
    for k, (a, b) in adj.items():
        graph[a].append((k, b))
        graph[b].append((k, a))
    all_faces = frozenset(range(len(graph)))
    areas = [Polygon(vertices[row]).area for row in f["FV"]]
    seen = set()

    def visit(x, active, flipped, orders, opening):
        require(time.monotonic() < deadline, "time budget exhausted")
        if deepest is not None and len(opening) > len(deepest):
            deepest[:] = opening
        if not active:
            if len(flipped) in (0, len(graph)):
                stats["unrolled"] += 1
                yield opening[::-1]
            return
        if len(opening) >= MAX_STEPS:
            return
        key = (active, flipped, orders)
        if key in seen:
            return
        seen.add(key)
        stats["states"] += 1
        stats["opened_max"] = max(stats["opened_max"], len(opening))
        options = []
        used = set()
        for k in sorted(active):
            if k in used:
                continue
            n, d = _line(x, *edges[k])
            if d.min() < -TOL and d.max() > TOL:
                stats["axis_inside_packet"] += 1
            cut = frozenset(
                u for u in active if all(abs(d[i]) <= TOL for i in edges[u])
            )
            used.update(cut)
            first = _mask(graph, cut)
            if not first:
                stats["incompatible_connections"] += 1
                continue
            for moving in (first, all_faces - first):
                ids = list({v for i in moving for v in f["FV"][i]})
                if d[ids].min() < -TOL and d[ids].max() > TOL:
                    stats["straddles_axis"] += 1
                    continue
                # A fold made under the stack reverses every valley seen
                # on a front-up stationary panel.
                side = {
                    (f["EA"][u] == "M") ^ ((b if a in moving else a) in flipped)
                    for u in cut
                    for a, b in [adj[u]]
                }
                if len(side) != 1:
                    stats["assignment_conflict"] += 1
                    continue
                under = side.pop()
                if any(
                    (a in moving) != under and (b in moving) == under for a, b in orders
                ):
                    stats["blocked_layer"] += 1
                    continue
                partial = d.min() < -TOL and d.max() > TOL
                options.append(
                    (
                        partial + sum(areas[i] for i in moving),
                        cut,
                        moving,
                        n,
                        d,
                        partial,
                        under,
                    )
                )
        for _, cut, moving, n, d, partial, under in sorted(options, key=lambda q: q[0]):
            pre = x.copy()
            vids = list({v for i in moving for v in f["FV"][i]})
            pre[vids] -= 2 * d[vids, None] * n
            pairs = frozenset(
                (b, a) if a in moving else (a, b)
                for a, b in orders
                if (a in moving) == (b in moving)
            )
            if partial:
                # A selected packet must be on the chosen free side both
                # before and after the fold. Propagate the new overlap
                # constraints to the preceding layer configuration.
                polys = [Polygon(pre[face]) for face in f["FV"]]
                pairs = pairs | frozenset(
                    (i, j) if under else (j, i)
                    for i in moving
                    for j in all_faces - moving
                    if polys[i].intersection(polys[j]).area > 1e-11
                )
            yield from visit(
                pre, active - cut, flipped ^ moving, pairs, opening + [(cut, moving)]
            )

    yield from visit(
        vertices,
        frozenset(adj),
        frozenset(i for i, flag in enumerate(f["Ff"]) if flag),
        frozenset((i, j) for i, j, _ in state["orders"]),
        [],
    )


def _forward(f, order):
    x = np.array(f["V"], float) / 400 + 0.5
    turns = []
    parity = set()
    for cut, moving in order:
        k = max(sorted(cut), key=lambda u: math.dist(*x[f["EV"][u]]))
        a, b = f["EV"][k]
        fixed = next(i for i in f["EF"][k] if i not in moving)
        under = (f["EA"][k] == "M") ^ (fixed in parity)
        n, d = _line(x, a, b)
        ids = sorted({v for i in moving for v in f["FV"][i]})
        p = max(ids, key=lambda i: abs(d[i]))
        turns.append(
            {
                "a": x[a].round(10).tolist(),
                "b": x[b].round(10).tolist(),
                "p": x[p].round(10).tolist(),
                "under": under,
            }
        )
        if any(
            d[v] * d[p] > TOL
            for i, face in enumerate(f["FV"])
            if i not in moving
            for v in face
        ):
            region = Polygon(np.array(f["V"])[f["FV"][min(moving)]] / 400 + 0.5)
            turns[-1]["pick"] = list(region.representative_point().coords[0])
        x[ids] -= 2 * d[ids, None] * n
        parity.symmetric_difference_update(moving)
    return turns, x


def _confirm(state, frame):
    f = state["fold"]
    polygons = [Polygon(q["paper"]) for q in frame["faces"]]
    match = []
    parity = set()
    for i, face in enumerate(f["FV"]):
        p = Polygon([[(z + 200) / 400 for z in f["V"][v]] for v in face])
        ids = [
            j for j, q in enumerate(polygons) if p.symmetric_difference(q).area < 1e-10
        ]
        require(len(ids) == 1, "material face mismatch")
        match.append(ids[0])
        parity.add(f["Ff"][i] != frame["faces"][ids[0]]["front"])
    require(
        len(parity) == 1 and sorted(match) == list(range(len(polygons))),
        "material bijection",
    )
    flip = parity.pop()
    require(
        all((match[i] > match[j]) == flip for i, j, _ in state["orders"]),
        "input layer order mismatch",
    )
    # Flat-Folder can choose another orientation and origin. Compare all
    # material landmarks with a single fitted rigid transformation.
    raw = np.array(f["V"]) / 400 + 0.5
    actual = np.full_like(raw, np.nan)
    for i, row in enumerate(f["FV"]):
        a, b, c, d, r, s = frame["faces"][match[i]]["matrix"]
        actual[row] = raw[row] @ np.array([[a, c], [b, d]]) + [r, s]
    given = np.array(f["Vf"]) / 400
    A = actual - actual.mean(axis=0)
    B = given - given.mean(axis=0)
    left, _, right = np.linalg.svd(A.T @ B)
    discrepancy = float(np.max(abs(A @ left @ right - B)))
    require(discrepancy < TOL, "changed flat coordinates")
    return discrepancy


def _pose_steps(f, xy, model):
    """Find hinge fronts separating anchored panels from the still-raised parts.
    Reconstruct the projected material on the solved base by affine charts.
    """
    raw = np.array(model["file_frames"][0]["vertices_coords"], float)
    end = np.array(model["vertices_coords"], float)
    require(
        raw.ndim == 2 and raw.shape[1] == 2 and end.shape == (len(raw), 3),
        "unknown pose coordinates",
    )
    faces = model["faces_vertices"]
    require(len(faces) <= MAX_FACES and np.isfinite(end).all(), "pose mesh budget")
    image = np.full_like(raw, np.nan)
    paper = np.array(f["V"]) / 400 + 0.5
    for face in f["FV"]:
        u = paper[face]
        tr = np.linalg.lstsq(np.c_[u, np.ones(len(face))], xy[face], rcond=None)[0]
        poly = Polygon(u).buffer(TOL)
        ids = [i for i, q in enumerate(raw) if poly.contains(Point(q))]
        image[ids] = np.c_[raw[ids], np.ones(len(ids))] @ tr
    require(np.isfinite(image).all(), "missing material chart")
    stationary = np.linalg.norm(np.c_[image, np.zeros(len(image))] - end, axis=1) < TOL
    fixed = {i for i, row in enumerate(faces) if stationary[row].all()}
    require(fixed, "target pose has no anchor")
    flipped = [
        Polygon(raw[row]).exterior.is_ccw != Polygon(image[row]).exterior.is_ccw
        for row in faces
    ]
    maps = [
        np.linalg.lstsq(np.c_[image[row], np.ones(len(row))], end[row], rcond=None)[0]
        for row in faces
    ]
    graph = [set() for _ in faces]
    dual = [set() for _ in faces]
    degree = []
    incidence = {}
    for i, row in enumerate(faces):
        for a, b in zip(row, row[1:] + row[:1]):
            incidence.setdefault(tuple(sorted((a, b))), []).append(i)
    for (a, b), angle in zip(
        model["edges_vertices"], model["edges_foldAngle"], strict=True
    ):
        adj = incidence[tuple(sorted((a, b)))]
        if len(adj) == 1:
            continue
        i, j = adj
        dual[i].add(j)
        dual[j].add(i)
        if abs(angle) in (0, 180):
            graph[i].add(j)
            graph[j].add(i)
        else:
            degree.append((a, b, i, j, angle))
    while len(fixed) < len(faces):
        options = []
        for a, b, i, j, angle in degree:
            if (i in fixed) == (j in fixed):
                continue
            if i not in fixed:
                i, j = j, i
            delta = image[b] - image[a]
            axis = int(abs(delta[0]) > abs(delta[1]) + 1e-9)
            t = 1 - axis
            slope = delta[axis] / delta[t]
            q0 = np.zeros(2)
            q1 = np.ones(2)
            q0[axis] = image[a, axis] - slope * image[a, t]
            q1[axis] = q0[axis] + slope
            point = np.mean(image[faces[j]], axis=0)
            pick = Polygon(raw[faces[j]]).representative_point()
            op = {
                "a": q0.round(9).tolist(),
                "b": q1.round(9).tolist(),
                "p": point.round(8).tolist(),
                "degrees": abs(angle),
                "under": bool((angle < 0) ^ flipped[i]),
                "pick": list(pick.coords[0]),
            }
            options.append((-abs(angle), -np.linalg.norm(delta), pick.x, pick.y, op, j))
        require(options, "no accessible finishing front")
        _, _, _, _, op, j = min(options, key=lambda r: r[:4])
        # A distal bend can connect two apparent islands of a proximal
        # one. Test connectivity on the unsplit moving half before deciding
        # which portions of the exposed front lock together.
        x0 = np.array(op["a"])
        dx = np.array(op["b"]) - x0
        sign = (image - x0) @ np.array([-dx[1], dx[0]])
        if sign[faces[j]].mean() < 0:
            sign = -sign
        available = {
            i
            for i, row in enumerate(faces)
            if min(sign[row]) >= -TOL and max(sign[row]) > TOL
        }
        packet = set()
        todo = [j]
        while todo:
            i = todo.pop()
            if i in packet:
                continue
            packet.add(i)
            todo.extend(dual[i] & available - packet)
        coherent = {
            k
            for *_, other, k in options
            if all(
                other[field] == op[field] for field in ("a", "b", "degrees", "under")
            )
            and np.max(abs(maps[k] - maps[j])) < TOL
        }
        if not coherent <= packet and not fixed.intersection(available):
            packet = available
            del op["pick"]
        todo = [k for k in packet if np.max(abs(maps[k] - maps[j])) < TOL]
        require(todo, "unmatched front")
        while todo:
            i = todo.pop()
            if i in fixed:
                continue
            fixed.add(i)
            todo.extend(graph[i] - fixed)
        yield op


def _same_pose(model, paper, pose):
    actual = paper["vertices_coords"]
    target = model["file_frames"][0]["vertices_coords"]
    require(len(actual) == len(target), "pose subdivision size")
    lookup = {tuple(np.round(v, 8)): i for i, v in enumerate(actual)}
    require(len(actual) == len(lookup), "ambiguous vertex")
    ids = [lookup.get(tuple(np.round(v, 8))) for v in target]
    require(
        None not in ids and sorted(ids) == list(range(len(actual))),
        "pose material mismatch",
    )
    err = np.max(
        abs(np.array(pose["vertices_coords"])[ids] - np.array(model["vertices_coords"]))
    )
    require(err < TOL, "different final coordinates")

    def panels(data, idx):
        return sorted(
            tuple(sorted(idx[v] for v in row)) for row in data["faces_vertices"]
        )

    require(
        panels(pose, range(len(ids))) == panels(model, ids), "different material panels"
    )

    def angles(data, idx):
        return {
            tuple(sorted((idx[i], idx[j]))): (m, a)
            for (i, j), m, a in zip(
                data["edges_vertices"],
                data["edges_assignment"],
                data["edges_foldAngle"],
                strict=True,
            )
        }

    require(
        angles(pose, range(len(ids))) == angles(model, ids),
        "changed pose hinge assignment",
    )
    return float(err)


def _openings(sequence):
    return [
        {"input_edges": sorted(cut), "moving_faces": sorted(moving)}
        for cut, moving in sequence
    ]


def _prioritize(f, options, model, stats):
    # Reversing either half of a symmetric fold can leave the entire
    # design reflected. Prefer a frame matching the stationary landmarks.
    anchors = []
    if model and model.get("file_frames"):
        raw = model["file_frames"][0]["vertices_coords"]
        uv = np.array(f["V"]) / 400 + 0.5
        for a, b in zip(raw, model["vertices_coords"]):
            if len(b) == 3 and abs(b[2]) < TOL and len(a) == 2:
                dist = np.linalg.norm(uv - a, axis=1)
                if min(dist) < TOL:
                    anchors.append((int(np.argmin(dist)), b[:2]))
    pending = []
    for order in options:
        steps, x = _forward(f, order)
        if len(pending) < 16 and any(
            np.linalg.norm(x[k] - a) > TOL for k, a in anchors
        ):
            pending.append((order, steps, x))
            stats["deferred_orientation"] += 1
            continue
        yield order, steps, x
    yield from pending


def solve(folder, out, source, timeout=12):
    """Return status for the base and a separate finish status for the optional target pose."""
    require(math.isfinite(timeout) and timeout > 0, "invalid timeout")
    start = time.monotonic()
    deadline = start + timeout
    folder = Path(folder)
    out = Path(out)
    source = verify_flat(Path(source))
    out.mkdir(parents=True)
    stats = Counter()
    deepest = []
    target = folder / "candidate.cp"
    result = {
        "status": "unresolved",
        "physical": "unknown",
        "finish": "unknown",
        "attempts": stats,
        "cp_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "scope": "Zero thickness. Contacts allowed. Simple packet turns only.",
    }
    try:
        state = load(folder / "state.json")
        f = state["fold"]
        check_isometry(f)
        check_square(state)
        result["input_faces"] = len(f["FV"])
        require(len(f["FV"]) <= MAX_FACES, "packet face budget")
        expected = signature(parse_exact(target))
        require(
            expected == signature([(m, *map(q, r)) for m, *r in rows(f)]),
            "CP and input state differ",
        )
        model = load(folder / "pose.fold") if (folder / "pose.fold").is_file() else None
        options = _reverse(state, deadline, stats, deepest)
        for order, steps, x in _prioritize(f, options, model, stats):
            try:
                cp, audit, frames, (paper, path, moves, worst) = _draft(
                    steps, [], 0.1, MAX_FACES, deadline
                )
                pattern = out / "candidate.cp"
                pattern.write_text(cp)
                require(
                    signature(parse_exact(pattern)) == expected,
                    "different crease or assignment",
                )
                plane_error = _confirm(state, frames[-1])
                static, differences = _check(pattern, frames[-1], out, source, deadline)
                require(not differences, "external order mismatch")
                require(time.monotonic() < deadline, "time budget exhausted")
            except (ValueError, subprocess.SubprocessError, GEOSException) as exc:
                stats[
                    str(exc) if isinstance(exc, ValueError) else type(exc).__name__
                ] += 1
                continue
            if model:
                try:
                    bends = list(_pose_steps(f, x, model))
                    cp2, _, _, final = _draft(steps, bends, 0.1, MAX_FACES, deadline)
                    require(cp2 == cp, "finishing changed CP")
                    error = _same_pose(model, final[0], final[1][-1])
                    require(time.monotonic() < deadline, "time budget exhausted")
                    paper, path, moves, worst = final
                    result.update(
                        finish="verified", bends=len(bends), max_position_error=error
                    )
                except (ValueError, KeyError, IndexError, GEOSException) as exc:
                    result["finish_reason"] = str(exc)
            save(out / "local.json", audit)
            save(
                out / "order.json",
                {
                    "operations": moves,
                    "flat_states": frames,
                    "reverse": _openings(order[::-1]),
                },
            )
            save(out / "path.fold", dict(paper, file_frames=path))
            save(out / "pose.fold", dict(path[-1], file_frames=[paper]))
            result.update(
                status="verified",
                flat_position_error=plane_error,
                flat_steps=len(steps),
                motion="separated",
                max_distance_error=worst,
                flat=static,
                replay_sha256=hashlib.sha256(pattern.read_bytes()).hexdigest(),
            )
            break
        else:
            result["reason"] = "no exposed packet sequence in this search"
    except (ValueError, subprocess.SubprocessError, GEOSException) as exc:
        result["reason"] = (
            str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        )
    if result["status"] != "verified" and deepest:
        result["partial_opening"] = _openings(deepest)
    result["seconds"] = time.monotonic() - start
    save(out / "report.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--flat-folder-dir", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=12)
    args = parser.parse_args()
    print(json.dumps(solve(args.folder, args.out, args.flat_folder_dir, args.timeout)))
