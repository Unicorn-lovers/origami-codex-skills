"""Fold a field of coupled boundary fans on the actual material, one axis at a time."""

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import shapely as sh
from compose_parts import layout, verify_shape
from creative_design import load, save
from dotfold import FLAT_REV
from edge_layers import check_square
from field_design import Graph, clean, fixed_state, require, solve


def bands(spec, meta, axis):
    """Recover the two longitudinal hinges, not their projected separation."""
    sides = ("top", "bottom") if not axis else ("left", "right")
    depths = [meta["depths"][s] for s in sides]
    slots = {}
    for p in spec["parts"]:
        if p["side"] not in sides:
            continue
        require(not p.get("sweep"), "skew fan")
        part = meta["parts"][p["id"]]
        a, b = sorted(r[axis] for r in part["roots"])
        slots.setdefault((a, b), []).append(p["side"])
    require(
        all(len(v) == sum(bool(d) for d in depths) for v in slots.values()),
        "missing opposing fan",
    )
    return sorted(slots), depths


def sweep(xy, axis, folds, t, sign=1, shortening=0, weights=None):
    """tan(margin/2) = (sqrt(1+k²)-k) tan(strip/2), k=half width/depth."""
    slots, depths = folds
    q = np.c_[xy, np.zeros(len(xy))]
    if not slots:
        return q
    main = next(d for d in depths if d)
    beta = lambda b, d: d / (math.hypot(b, d) + b)
    factors = []
    x, y = xy[:, axis], xy[:, 1 - axis]
    flips = np.ones(len(x)) * (-sign)
    charts = []
    for j, (u, v) in enumerate(slots):
        b = (v - u) / 2
        k = beta(b, main)
        rate = [beta(b, d) / k if d else 0 for d in depths]
        if factors:
            require(
                np.max(np.abs(np.subtract(rate, factors))) < 1e-8,
                "incompatible opposite rates",
            )
        factors = rate
        theta = 2 * math.atan2(t, k * (1 - t))
        amount = np.clip(x - u, 0, 2 * b)
        # The free margin has corners (0,0), (b,d), (b+d*d/b,0).
        # A spoke introduces interior vertices. Decompose their motion
        # into the strip rotation and the lateral edge rotation using
        # projections onto the diagonal (b,d) and its normal.
        offset = x - (u + v) / 2
        for d, s in zip(depths, (-1, 1)):
            if not d:
                continue
            y0 = 200 - (shortening if s > 0 else 0) - s * y
            a = np.abs(offset)
            inside = (a > b * y0 / d + 1e-7) & (a < b + d * (d - y0) / b - 1e-7)
            if inside.any():
                direction = np.sign(offset[inside])
                reach = a[inside]
                if abs(d - b) < 1e-7:
                    along = (reach + y0[inside]) / 2
                    across = (reach - y0[inside]) / 2
                else:
                    norm = b * b + d * d
                    along = b * (b * reach + d * y0[inside]) / norm
                    across = b * (d * reach - b * y0[inside]) / norm
                amount[inside] = b + direction * along
                charts.append((s, inside, across, sign * (-1) ** j * direction))
        q[:, axis] += (math.cos(theta) - 1) * amount
        q[:, 2] += sign * (-1) ** j * math.sin(theta) * amount
        if weights is not None:
            weights[k][0][:, axis] += amount
            weights[k][1][:, 2] += sign * (-1) ** j * amount
        flips[x >= v - 1e-7] *= -1
        flips[(x > u + 1e-7) & (x < v - 1e-7)] = 0
    for d, s, r in zip(depths, (-1, 1), factors):
        if d:
            delta = np.maximum(s * y - (200 - d - (shortening if s > 0 else 0)), 0) * (
                flips != 0
            )
            for bank, mask, reach, side in charts:
                if bank == s:
                    delta[mask] = reach
                    flips[mask] = side
            phi = 2 * math.atan2(r * t, 1 - t)
            q[:, 1 - axis] += s * delta * (math.cos(phi) - 1)
            q[:, 2] += flips * delta * math.sin(phi)
            if weights is not None:
                weights[1 / r][0][:, 1 - axis] += s * delta
                weights[1 / r][1][:, 2] += flips * delta
    return q


def stages(spec, meta, first=0, returns=None):
    if "spokes" in spec:
        from spoke_fold import stages as spokes

        return spokes(spec, meta, first, returns)
    if "edge_fans" in spec:
        from needle import edge_stages

        return edge_stages(spec, meta, first, returns or {})
    if returns:
        from inset_motion import inserts

        _, base = layout(spec)
        seq = []
        # The second pass uses its own material stations. Its blade can
        # cross a folded first bank only in the straight part of the run.
        for axis, group in stages(spec, base, first):
            seq.append((axis, group))
            subset = {
                p["id"]: returns[p["id"]]
                for p in spec["parts"]
                if p["id"] in returns and (p["side"] in ("left", "right")) == bool(axis)
            }
            for rank in reversed(range(max(map(len, subset.values()), default=0))):
                seq.append((axis, inserts(spec, meta, subset, axis, rank)))
        return seq
    seq = []
    for axis in (first, 1 - first):
        f = bands(spec, meta, axis)
        if f[0]:
            seq.append((axis, f))
    return seq


def motion(f, seq):
    xy = np.array(f["V"], float)
    levels = []
    shrink = 0
    banks = {}
    for axis, g in seq:
        if isinstance(g, dict):
            from inset_motion import pinch

            if "spokes" in g:
                from spoke_fold import turn

                sample = turn(f, xy, axis, g, banks[axis])
            else:
                sample = pinch(f, xy, axis, g, banks[axis])
            levels.append(sample)
            xy = sample(1)[:, :2]
            continue

        def sample(t, xy=xy, axis=axis, g=g, shrink=shrink):
            return sweep(xy, axis, g, t, shortening=shrink)

        banks[axis] = g[0]
        count = len(xy)

        def factory(n=count):
            return np.zeros((2, n, 3))

        sample.weights = defaultdict(factory)
        sweep(xy, axis, g, 0.5, shortening=shrink, weights=sample.weights)
        sample.rates = list(sample.weights)
        levels.append(sample)
        xy = sample(1)[:, :2]
        shrink += sum((b - a) * 2 for a, b in g[0])
    return levels


def algebra(f, seq):
    """Signed depth at closure on each moving plane; earlier stacks flip with later turns."""
    levels = motion(f, seq)
    end = levels[-1](1)[:, :2]
    # All closures use the same design matrix. Solve all plane fields for
    # one material face together, then flip by that face's later turns.
    ids = np.concatenate(f["FV"])
    rings = np.repeat(np.arange(len(f["FV"])), list(map(len, f["FV"])))

    def winding(xy):
        return sh.is_ccw(sh.linearrings(xy[ids, :2], indices=rings))

    final = winding(end)
    heights = []
    signs = []
    for level in reversed(levels):
        z = sum(2 * k * block[1][:, 2] for k, block in level.weights.items())
        heights.append(z)
        signs.append(np.where(winding(level(1)) == final, 1, -1))
    coordinates = np.c_[end, np.ones(len(end))]
    values = np.column_stack(heights)
    planes = []
    for face in f["FV"]:
        a, b = coordinates[face], values[face]
        p = np.linalg.lstsq(a, b, rcond=None)[0]
        require(np.max(abs(a @ p - b)) < 1e-5, "nonrigid depth field")
        planes.append(p.T)
    return end, list(np.transpose(planes, (1, 0, 2)) * np.array(signs)[:, :, None])


def order(state, seq):
    from fan_finish import panels

    f = state["fold"]
    end, depth = algebra(f, seq)
    material = np.asarray(f["V"])
    polys = panels(end, f["FV"])
    parity = (
        sh.is_ccw(sh.get_exterior_ring(polys))
        != sh.is_ccw(sh.get_exterior_ring(panels(material, f["FV"])))
    ).tolist()
    above = set()
    # Batch exact same overlap and point-on-surface operations in GEOS.
    # At coincident faces use the first resolvable component, in closure order.
    if state["orders"]:
        i, j = np.asarray([(i, j) for i, j, _ in state["orders"]], dtype=np.int64).T
        points = sh.point_on_surface(sh.intersection(polys[i], polys[j]))
        require(not np.any(sh.is_empty(points)), "mismatched projection")
        p = np.c_[sh.get_coordinates(points), np.ones(len(i))]
        for field in depth:
            h = np.einsum("ij,ij->i", field[i] - field[j], p)
            up = h > 1e-5
            down = h < -1e-5
            above.update(zip(i[up].tolist(), j[up].tolist()))
            above.update(zip(j[down].tolist(), i[down].tolist()))
            unresolved = ~(up | down)
            if not unresolved.any():
                break
            i, j, p = i[unresolved], j[unresolved], p[unresolved]
        else:
            raise ValueError("inseparable depths")
    marks = []
    for pair in f["EF"]:
        if len(pair) == 1:
            marks.append("B")
        else:
            a, b = sorted(pair)
            marks.append("M" if ((b, a) in above) != parity[a] else "V")
    return above, marks, parity


def configure(spec, folder, source, *, first=0, timeout=12):
    graph, meta = layout(spec)
    seq = stages(spec, meta, first)
    initial = solve(source, folder, "initial", graph, timeout=timeout, fine=True)
    f = initial["fold"]
    above, marks, parity = order(initial, seq)
    initial_marks = marks
    fixed = Graph()
    for (a, b), m in zip(f["EV"], marks):
        fixed.add(clean(f["V"][a]), clean(f["V"][b]), m)
    cp, state = fixed_state(fixed.fold(), folder, source, timeout=timeout, fine=True)
    layers = check_square(state)
    f = state["fold"]
    above, marks, parity = order(state, seq)
    require(marks == f["EA"], "change of assignment")
    inverted = parity[0] != f["Ff"][0]
    require(
        all((p != q) == inverted for p, q in zip(parity, f["Ff"])), "wrong orientation"
    )
    actual = {(j, i) if inverted else (i, j) for i, j, _ in state["orders"]}
    if above != actual:
        # The solver may return another layer arrangement. Test the full
        # ordering predicted by the continuous motion as extra constraints.
        from field_design import rows, signature

        graph = load(folder / "state.fold")
        graph["motion_orders"] = sorted(
            (j, i) if inverted else (i, j) for i, j in above
        )
        retry = solve(source, folder, "constrained", graph, timeout=timeout, fine=True)
        require(
            signature(rows(retry["fold"])) == signature(rows(f)) and retry["fold"] == f,
            "changed graph in order check",
        )
        layers = check_square(retry)
        state = retry
        actual = {(j, i) if inverted else (i, j) for i, j, _ in state["orders"]}
        save(folder / "state.json", state)

    report = dict(
        design=spec,
        material=meta,
        cp_sha256=hashlib.sha256(cp.read_bytes()).hexdigest(),
        flat_folder=FLAT_REV,
        layers=layers,
        **verify_shape(f, meta, spec["parts"]),
        order_errors=len(above - actual),
        changed=sum(x != y for x, y in zip(initial["fold"]["EA"], initial_marks)),
        physical="unknown",
        motion="unknown",
    )
    from narrow_flap import _frame, measure

    _, vertices, poly = _frame(f, meta, meta["body"])
    report.update(
        source_design=spec,
        body=meta["body"],
        frame="Body top left, positive right and down",
        outline=list(poly.exterior.coords),
        projected=measure(poly, meta["body"], spec["parts"], meta["parts"], vertices),
    )
    save(folder / "report.json", report)
    return report


def _boundaries(polys):
    # Adjacent faces and closed stacks repeat the very same segments.
    # Node each undirected edge once, retaining every original vertex.
    # Only the subdivision uses this set. Count and audit all faces below.
    rings = sh.get_parts(sh.boundary(polys))
    points, ring = sh.get_coordinates(rings, return_index=True)
    start = np.flatnonzero(ring[1:] == ring[:-1])
    vertices, ids = np.unique(points, axis=0, return_inverse=True)
    edges = ids.reshape(-1)[start[:, None] + [0, 1]]
    edges.sort(axis=1)
    unique = np.unique(edges, axis=0)
    return sh.union_all(sh.linestrings(vertices[unique]))


def handling(points, faces, original, moving=None):
    """Estimate flat stack loads and a projected purchase on an exposed packet.

    Independently polygonize the current material, not the final flat cells.
    A disk in the projection is a handling cue, not a model of a finger.
    """
    from fan_finish import panels

    polys = sh.set_precision(panels(points[:, :2], faces), 1e-7)
    boundaries = _boundaries(polys)
    cells = sh.get_parts(sh.polygonize(sh.get_parts(boundaries)))
    cells = cells[sh.area(cells) > 1e-5]
    # At a collinear spoke junction the GEOS scan line can land on a
    # near-zero-width spike, even outside the cell. Move the probe, never
    # the boundary, and only if the new point is strictly farther inside.
    probes = sh.point_on_surface(cells)
    distance = sh.distance(probes, sh.boundary(cells))
    suspect = np.flatnonzero(distance <= 1e-7)
    if len(suspect):
        regions = cells[suspect]
        centers = sh.centroid(regions)
        better = sh.within(centers, regions) & (
            sh.distance(centers, sh.boundary(regions)) > distance[suspect]
        )
        probes[suspect[better]] = centers[better]
    require(np.all(sh.within(probes, cells)), "ambiguous intermediate cell")
    i, j = sh.STRtree(polys).query(probes, predicate="within")
    counts = np.bincount(i, minlength=len(cells))
    areas = sh.area(cells)
    require(abs(areas @ counts - 400**2) < 0.1, "missing intermediate paper")
    # A loss on one face cannot be offset by counting another face twice.
    covered = np.bincount(j, weights=areas[i], minlength=len(polys))
    require(
        np.sum(np.abs(covered - sh.area(polys))) < 0.1,
        "intermediate face coverage differs",
    )
    info = {"peak": int(max(counts))}
    if moving:
        info.update(_purchase(points, faces, original, moving, polys[moving]))
    return info


def _purchase(points, faces, original, moving, packet):
    from shapely.ops import polylabel

    info = {}
    # Only the moving packet is exposed. The other layers directly under
    # a return are not part of the grip.
    cover = sh.union_all(packet)
    island = max(sh.get_parts(cover), key=lambda p: p.area)
    center = polylabel(island, tolerance=0.25)
    grip = np.array([center.x, center.y])
    contacts = []
    for fid, poly in zip(moving, packet, strict=True):
        if not poly.covers(center):
            continue
        ring = faces[fid]
        mat = np.c_[points[ring, :2], np.ones(len(ring))]
        inv = np.linalg.lstsq(mat, original[ring], rcond=None)[0]
        contacts.append({"face": fid, "paper": (np.r_[grip, 1] @ inv).tolist()})
    require(contacts, "no packet purchase")
    info.update(
        approach="+z",
        xy=grip.tolist(),
        radius=center.distance(island.boundary),
        contacts=contacts,
    )
    return info


def checked_order(base_dir, seq):
    """Repeat the order test when replaying a stored plan."""
    from articulate import _source

    f, _, _, _ = _source(base_dir)
    state = load(base_dir / "state.json")
    above, marks, parity = order(state, seq)
    inv = parity[0] != f["Ff"][0]
    require(
        marks == f["EA"]
        and above == {(b, a) if inv else (a, b) for a, b, _ in state["orders"]},
        "inconsistent base motion",
    )
    return state


def replay(folder, base_dir, first=0, samples=12):
    """Subdivide the source sheet just once and replay on those material IDs."""
    from articulate import _source
    from fan_finish import lift, move, panels, plane
    from finish_path import _paper
    from panel_contact import screen
    from sweep_check import triple_test

    folder = Path(folder)
    base = load(base_dir / "report.json")
    require(base["order_errors"] == 0, "different layer order")
    require(type(samples) is int and samples > 0, "need motion samples")
    result = load(folder / "report.json")
    f, _, _, digest = _source(folder)
    model = load(folder / "pose.fold")
    steps = load(folder / "pose.steps.json")
    pose = load(folder / "pose.path.fold")
    require(
        steps["finish"] == "separated" and steps["cp_sha256"] == digest,
        "unresolved finishing turns",
    )
    seq = stages(base["design"], base["material"], first, base.get("returns"))
    raw_state = checked_order(base_dir, seq)
    raw = raw_state["fold"]
    require(
        steps["pose_sha256"]
        == hashlib.sha256((folder / "pose.fold").read_bytes()).hexdigest(),
        "pose digest",
    )
    if result.get("operations"):
        from fan_finish import correspondence

        above, marks, _, parity = correspondence(
            f, raw_state, base["material"], result["operations"]
        )
        inv = parity[0] != f["Ff"][0]
        require(
            marks == f["EA"]
            and all(
                above(i, j) != inv for i, j, _ in load(folder / "state.json")["orders"]
            ),
            "inconsistent packet motion",
        )
    else:
        require(digest == base["cp_sha256"], "different base")
    levels = motion(raw, seq)
    original = np.array(model["file_frames"][0]["vertices_coords"])
    faces = model["faces_vertices"]
    mat, parents = lift(raw, original, faces)
    origin = np.array([*base["material"]["anchors"][0], 0.0])
    # The low edge may have returned along with the first corner fan.
    # Use its closed location for the entire replay, including frame zero.
    for axis, slots in enumerate(base["design"].get("edge_fans", [])):
        if slots and slots[0][0] == -200:
            origin[axis] -= 4 * slots[0][1]
    frames = []
    checks = []
    for step, ((axis, g), func) in enumerate(zip(seq, levels)):
        check = triple_test(func, raw["FV"])
        if hasattr(func, "turns"):
            from inset_motion import exposed

            count = exposed(raw, seq, func.turns, step)
            for turn in func.turns:
                mask = set(turn.pop("faces"))
                turn["moving_faces"] = [j for j, p in enumerate(parents) if p in mask]
                if "hinge" in turn:
                    turn["path_hinge"] = (
                        np.asarray(turn["hinge"]) - origin[:2]
                    ).tolist()
                else:
                    turn["path_axis_at"] = float(turn["axis_at"] - origin[axis])
            checks.append(
                dict(axis="xy"[axis], insets=func.turns, exposure_pairs=count, **check)
            )
        else:
            checks.append(dict(axis="xy"[axis], stations=g[0], margins=g[1], **check))
        save(folder / "intervals.json", checks)
        require(not check["unresolved"], "continuous separation unresolved")
        for k in range(1, samples + 1):
            points = func(k / samples)
            hit = screen(points, raw["FV"])
            require(not hit, f"transverse contact {hit[:1]} at {k}/{samples}")
            frames.append(mat @ points - origin)
        if not hasattr(func, "turns"):
            checks[-1]["strip_signs"] = [(-1) ** i for i in range(len(g[0]))]
        checks[-1]["closed"] = handling(frames[-1], faces, original)
    xy = mat @ plane(raw, base["material"])
    require(
        np.max(abs(frames[-1] - np.c_[xy, np.zeros(len(xy))])) < 1e-6,
        "fan closure mismatch",
    )
    end, _, folds, turns = move(xy, faces, result.get("operations", []))
    # Each turn starts at the previous validated stop with exactly the
    # same face table. Reuse its full stack check, recompute the new grip.
    start, closed = frames[-1], checks[-1]["closed"]
    for j, turn in enumerate(turns):
        moving = turn["moving_faces"]
        turn["access"] = closed.copy()
        if moving:
            packet = sh.set_precision(
                panels(start[:, :2], [faces[k] for k in moving]), 1e-7
            )
            turn["access"].update(_purchase(start, faces, original, moving, packet))
        if turn.get("parked_faces"):
            # A purchase on the translating trunk alone cannot locate the
            # independent margins that must be raised before the contraction.
            turn["parked_access"] = [
                dict(
                    name=tab["name"],
                    **_purchase(
                        start,
                        faces,
                        original,
                        ids,
                        sh.set_precision(
                            panels(start[:, :2], [faces[k] for k in ids]), 1e-7
                        ),
                    ),
                )
                for tab, ids in zip(turn["parked"], turn["parked_faces"], strict=True)
            ]
            turn["phases"] = ["lift", "half_pleat", "close_pleat", "release"]
        start = folds[4 * j + 3]
        closed = turn["closed"] = handling(start, faces, original)
    frames += folds
    flat = _paper(model, f)
    require(
        np.max(abs(flat[:, :2] - end)) < 1e-6
        and np.max(abs(frames[-1] - pose["vertices_coords"])) < 1e-6,
        "different flat endpoint",
    )
    before = len(frames)
    frames.extend(np.array(frame["vertices_coords"]) for frame in pose["file_frames"])
    require(np.max(abs(frames[-1] - model["vertices_coords"])) < 1e-6, "missed pose")
    from itertools import combinations

    a, b = np.array([e for face in faces for e in combinations(face, 2)]).T
    history = np.array(frames)
    target = np.linalg.norm(original[a] - original[b], axis=1)
    error = float(
        np.max(abs(np.linalg.norm(history[:, a] - history[:, b], axis=2) - target))
    )
    require(error < 1e-6, "material seam or length changed")
    # Compact JSON keeps every sample and its full floating-point precision.
    trajectory = {
        "frame_classes": ["creasePattern"],
        "vertices_coords": (original - origin[:2]).tolist(),
        "edges_vertices": model["edges_vertices"],
        "faces_vertices": faces,
        "edges_assignment": model["edges_assignment"],
        "file_frames": [
            {
                "frame_classes": ["foldedForm"],
                "frame_inherit": True,
                "frame_parent": 0,
                "vertices_coords": v.tolist(),
            }
            for v in frames
        ],
    }
    (folder / "path.fold").write_text(
        json.dumps(
            trajectory, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
        + "\n",
        encoding="utf-8",
    )
    proof = {
        "cp_sha256": digest,
        "base_cp_sha256": base["cp_sha256"],
        "pose_sha256": steps["pose_sha256"],
        "fan_passes": checks,
        "samples_per_pass": samples,
        "packet_turns": turns,
        "frames_per_packet": 4,
        "base_parent_faces": parents,
        "finish": steps["operations"],
        "flat_frame": before,
        "origin": origin.tolist(),
        "frames": len(frames),
        "max_distance_error": error,
        "screened_crossings": 0,
        "layer_order_differences": 0,
        "motion": "continuous_model",
        "scope": "Linked fan motion and exposed packets, followed by local hinges. Numerical separation excludes transverse interior crossings; boundary and coplanar contact allowed. No grip, bent sheet or finite thickness proof.",
        "physical": "unknown",
        "aesthetic": "unknown",
    }
    save(folder / "order.json", proof)
    result["motion"] = proof["motion"]
    save(folder / "report.json", result)
    return proof


def recover(path):
    """Detect paired diagonal rays emanating from the paper perimeter.

    Return a material layout only. The caller must verify every crease
    and assignment after compilation, including unrecognized extras.
    """
    from creative_exact import audit_exact, parse_exact

    cp = parse_exact(path)
    require(
        audit_exact(cp)["interior_vertex_status"] == "pass", "invalid local geometry"
    )
    edges = defaultdict(list)
    for m, x, y, u, v in cp:
        if m != 1:
            edges[x, y].append((u, v))
            edges[u, v].append((x, y))
    data = []
    margins = defaultdict(int)
    slots = [set(), set()]
    sides = [("top", "bottom"), ("left", "right")]
    for p, roots in sorted(edges.items()):
        if len(roots) != 2:
            continue
        for i in (0, 1):
            n = 1 - i
            if abs(p[n]) != 200:
                continue
            left, right = sorted(roots, key=lambda x: x[i])
            if (
                left[n] != right[n]
                or left[i] + right[i] != 2 * p[i]
                or left[i] >= right[i]
            ):
                continue
            side = sides[i][int(p[n] > 0)]
            depth = abs(p[n] - left[n])
            require(depth > 0 and margins[side] in (0, depth), "inconsistent fan depth")
            margins[side] = depth
            low = left[i]
            w = right[i] - low
            data.append((i, side, low, w, depth))
            slots[i].add((low, w))
    require(data, "no paired fan rays")
    parts = []
    for j, (i, side, low, w, d) in enumerate(data):
        shift = sum(2 * r for l, r in slots[i] if l < low)
        center = low + 200 - margins[sides[1 - i][0]] - shift - w / 2
        parts.append(
            {
                "id": f"{side}-{j + 1}",
                "side": side,
                "at": float(center),
                "width": float(w),
                "length": float(d),
            }
        )
    return {"parts": parts}


def reconstruct(path, out, source, *, allow_reassignment=False):
    """Search both collapse directions, preserving the input unless explicitly revising."""
    from create_origami import FAILURES, finish
    from creative_exact import parse_exact
    from dotfold import verify_flat
    from field_design import signature
    from workshop_form import classify

    source = verify_flat(Path(source))
    path, out = Path(path), Path(out)
    out.mkdir(parents=True)
    result = {
        "cp_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "attempts": [],
        "status": "unresolved",
        "physical": "unknown",
    }
    try:
        spec = recover(path)
        original = signature(parse_exact(path))
        save(out / "inferred.json", spec)
        for first in [0, 1]:
            target = out / f"first-{first}"
            target.mkdir()
            row = {"first": first}
            result["attempts"].append(row)
            try:
                report = configure(spec, target, source, first=first)
                proposal = signature(parse_exact(target / "candidate.cp"))
                same = original == proposal
                row["same_assignments"] = same
                require(
                    sorted(v[1:] for v in original) == sorted(v[1:] for v in proposal),
                    "extra or missing crease",
                )
                require(same or allow_reassignment, "would change assignments")
                b = {
                    "profile": {p["id"]: [[0, 19], [0.6, -41]] for p in spec["parts"]},
                    "arch": ["x", -12],
                }
                finish(target, b, report)
                require((target / "pose.steps.json").is_file(), "no finishing pose")
                r = replay(target, target, first)
                result.update(
                    status="same_cp" if same else "reassigned",
                    path=target.name,
                    generated_pose=True,
                    frames=r["frames"],
                )
                break
            except FAILURES as exc:
                row["reason"] = classify(exc, target)[1]
    except FAILURES as exc:
        result["reason"] = classify(exc, out)[1]
    save(out / "reconstruction.json", result)
    return result


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cp", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--flat-folder-dir", required=True, type=Path)
    p.add_argument("--allow-reassignment", action="store_true")
    a = p.parse_args()
    print(
        reconstruct(
            a.cp, a.out, a.flat_folder_dir, allow_reassignment=a.allow_reassignment
        )
    )
