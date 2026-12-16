"""Lift groups of independently hinged tips on common strips of the same sheet.

A shoulder is a new through-stack hinge across the folded body. Its moving
half-plane must carry the selected roots and tips intact and no others.
After independent root turns, a finite hinge can stop at the edge of
the body, letting a raised tip overhang the line of another shoulder.
This does not split a point or create new independent tips in the flat base.
"""

import math
from collections import defaultdict
from itertools import pairwise, product
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from field_design import EPS, SIZE, require
from shapely import LineString, MultiPoint, Polygon
from shapely.ops import nearest_points, split


def blade(row):
    n = np.array(row["normal"])
    tangent = np.array([-n[1], n[0]])
    return LineString([row["offset"] * n + s * SIZE * tangent for s in (-4, 4)])


def _cut(body, selected, fixed, depth, nested, fraction=None):
    # The nearest points of disjoint convex hulls define a maximum-margin
    # separating normal. A middle group with occupied neighbours may have
    # no such line; a crease ending inside the sheet would need other folds.
    yes = MultiPoint(selected).convex_hull
    no = MultiPoint(fixed).convex_hull
    p, q = nearest_points(yes, no)
    gap = p.distance(q)
    require(gap > 2 * EPS, "no straight shoulder clears the other roots and tips")
    n = (np.array(p.coords[0]) - q.coords[0]) / gap
    if depth is None:
        depth = gap * (fraction if fraction is not None else (0.8 if nested else 0.45))
    require(
        type(depth) in (float, int) and EPS < depth < gap - EPS,
        "shoulder depth crosses an attachment",
    )
    offset = float(min(np.array(selected) @ n) - depth)
    require(max(np.array(fixed) @ n) < offset - EPS, "ambiguous shoulder")
    row = {"normal": n.tolist(), "offset": offset, "depth": depth, "clearance": gap}
    line = blade(row)
    pieces = list(split(body, line).geoms)
    require(len(pieces) == 2 and min(x.area for x in pieces) > EPS, "no shared body")
    positive, negative = sorted(
        pieces, key=lambda x: x.centroid.coords[0] @ n, reverse=True
    )
    row["hinge"] = [list(x) for x in body.intersection(line).coords]
    row["projected_body_area"] = positive.area
    return row, positive, negative


def plan(anchors, parts, requests, profile, spine=()):
    """Reserve parent strips first; execute in the reverse topological order."""
    body = MultiPoint(anchors).convex_hull
    require(isinstance(body, Polygon), "missing body")
    require(
        all(not p.get("parent") for p in parts.values()), "requires direct flat tips"
    )
    # An already lifted limb can overhang a projected shoulder. Its entire
    # cross-section must follow the root, including any overhanging tip.
    # The sweep validator still checks the actual world-space panels.
    rooted = bool(requests) and all(g.get("root_carrier") is True for g in requests)
    require(
        rooted or not any(g.get("root_carrier") for g in requests),
        "mixed carrier masks",
    )
    if rooted:
        require(
            all(profile.get(k) and profile[k][0][0] == 0 for k in parts),
            "root carriers need every tip hinged before the shoulder",
        )
    stations = {
        k: p["roots"] if rooted else p["roots"] + p["end"] for k, p in parts.items()
    }
    names = set(parts)
    groups = []
    for req in requests:
        name, tips, angle = req["id"], req["tips"], req["degrees"]
        require(
            isinstance(name, str) and name and name not in names,
            "duplicate or missing shoulder id",
        )
        names.add(name)
        require(
            isinstance(tips, list)
            and len(set(tips)) == len(tips) >= 2
            and set(tips) <= parts.keys(),
            "need at least two distinct tips",
        )
        require(
            type(angle) in (float, int) and 0 < abs(angle) < 90,
            "invalid shoulder angle",
        )
        require(
            all(profile.get(k) and profile[k][0][0] == 0 for k in tips),
            "each tip needs an independent root turn",
        )
        groups.append((set(tips), req))
    out = []
    for tips, req in sorted(groups, key=lambda g: -len(g[0])):
        selected = [x for k in sorted(tips) for x in stations[k]]
        fixed = [body.centroid.coords[0]]
        fixed.extend(x for k in sorted(parts.keys() - tips) for x in stations[k])
        parent = None
        for others, row, moving, idle in out:
            if tips < others:
                parent = row["id"]
                fixed.extend(idle.exterior.coords)
            else:
                require(tips.isdisjoint(others), "crossing or duplicate tip groups")
                fixed.extend(moving.exterior.coords)
        # An arch turns after the shoulder. Its axis must be on stationary
        # paper, leaving the entire shoulder on one of its two panels.
        for _, _, _, line in spine:
            fixed.extend(body.intersection(line).coords)
        row, moving, idle = _cut(
            body,
            selected,
            fixed,
            req.get("depth"),
            any(g < tips for g, _ in groups),
            req.get("clearance_fraction"),
        )
        row.update(
            id=req["id"], tips=req["tips"], degrees=req["degrees"], parent=parent
        )
        if rooted:
            row["root_bounds"] = list(body.bounds)
        out.append((tips, row, moving, idle))
    return [row for _, row, _, _ in reversed(out)]


def lift(v, q, branches):
    """Turn a fully posed child assembly about each ancestor's in-plane hinge."""
    for b in branches:
        x, y = b["normal"]
        qx, qy = q
        if "root_bounds" in b:
            left, top, right, bottom = b["root_bounds"]
            qx, qy = min(max(qx, left), right), min(max(qy, top), bottom)
        if x * qx + y * qy <= b["offset"] + EPS:
            continue
        d = x * v[0] + y * v[1] - b["offset"]
        a = math.radians(b["degrees"])
        delta = d * (math.cos(a) - 1) - v[2] * math.sin(a)
        v = [v[0] + x * delta, v[1] + y * delta, d * math.sin(a) + v[2] * math.cos(a)]
    return v


def _carrier(stem, parent, children, adjacent):
    # Stacked patches can move together without sharing a material edge.
    # Demand a continuous strip from the parent hinge to every child.
    pending = set(stem)
    while pending:
        component = {pending.pop()}
        neighbours = set()
        stack = list(component)
        while stack:
            contacts = adjacent[stack.pop()]
            neighbours.update(contacts)
            new = contacts & pending
            stack.extend(new)
            component.update(new)
            pending.difference_update(new)
        if neighbours - parent and all(neighbours & child for child in children):
            return sorted(component)
    raise ValueError("no continuous strip connects the parent and every child")


def check(branches, steps, model):
    """Verify actual material membership, independently of the tip labels."""
    masks = {s["part"]: set(s["moving_faces"]) for s in steps if s["part"]}
    material = np.asarray(model["file_frames"][0]["vertices_coords"])
    faces = model["faces_vertices"]
    by_edge = defaultdict(set)
    adjacent = defaultdict(set)
    for j, face in enumerate(faces):
        for a, b in pairwise(face + [face[0]]):
            by_edge[tuple(sorted((a, b)))].add(j)
    for pair in by_edge.values():
        for j in pair:
            adjacent[j].update(pair)
    report = []
    branch_names = {b["id"] for b in branches}
    for row in branches:
        tips, name = set(row["tips"]), row["id"]
        children = [b for b in branches if b["parent"] == name]
        direct = tips.difference(*(c["tips"] for c in children))
        members = sorted(direct) + [c["id"] for c in children]
        parent = masks[name]
        carried = set()
        for child in members:
            require(
                masks[child] < parent and not masks[child] & carried,
                "dependent or detached child hinge",
            )
            carried.update(masks[child])
        for k, mask in masks.items():
            if k not in tips and k not in branch_names:
                require(not mask & parent, "unrelated tip moved with shoulder")
        stem = sorted(parent - carried)
        require(stem, "no body faces beyond children")
        strip = _carrier(stem, parent, [masks[k] for k in members], adjacent)
        report.append(
            dict(
                row,
                children=members,
                body_faces=stem,
                connected_strip=strip,
                material_area=sum(Polygon(material[faces[j]]).area for j in stem),
            )
        )
    return report


def _lead(profile, goals, parts, spine, arch, branches):
    """Compensate the tips for lift inherited from their actual carriers."""
    from articulate import _joints, _pose

    if not goals or any(isinstance(v, dict) for v in profile.values()):
        return profile
    names = sorted({k for pair in goals for k in pair})
    require(
        all(len(g) == 2 for g in goals) and set(names) <= parts.keys(),
        "invalid depth goal",
    )
    gap = 0.08 * min(parts[k]["length"] for k in names)

    def height(k, bends):
        joints = list(_joints(parts, {k: bends} if bends else {}))
        z = [_pose(q, joints, spine, arch, branches)[2] for q in parts[k]["end"]]
        return sum(z) / len(z)

    def loss(z):
        return sum(max(0, gap + z[b] - z[a]) ** 2 for a, b in goals)

    # The root limits, reach and local folds are per tip. Its height already
    # includes every ancestor, so a trial need only move one child.
    current = profile.copy()
    z = {k: height(k, profile.get(k)) for k in names}
    for step in (24, 14, 8, 4, 2):
        if not loss(z):
            break
        for k in names:
            bends = current.get(k)
            if not bends or bends[0][0] != 0:
                continue
            for delta in (-step, step):
                angle = bends[0][1] + delta
                option = [[0, angle], *bends[1:]]
                try:
                    trial = {**z, k: height(k, option)}
                except ValueError:
                    continue
                if loss(trial) < loss(z):
                    current[k], z = option, trial
    return current


def _connections(f, parts):
    """Cheap necessary test before subdivision, never proof of a carrier.

    A material path between child turns must pass through adjacent original
    faces. Admit whole faces and edges even when only a single endpoint
    reaches the strip. The final check still needs connected stem subfaces.
    """
    v = np.asarray(f["Vf"])
    edges = np.asarray(f["EV"])
    contacts = {}
    for name, part in parts.items():
        i = 0 if part["side"] in ("left", "right") else 1
        lo, hi = sorted(q[1 - i] for q in part["roots"])
        axis = part["roots"][0][i]
        sign = math.copysign(1, part["end"][0][i] - axis)
        exposed = (
            (sign * (v[:, i] - axis) > EPS)
            & (v[:, 1 - i] > lo - EPS)
            & (v[:, 1 - i] < hi + EPS)
        )
        contacts[name] = {
            j for j, face in enumerate(f["FV"]) if any(exposed[k] for k in face)
        }

    def possible(row):
        tips = [contacts[k] for k in row["tips"]]
        if not all(tips):
            return True
        reaches = (v @ row["normal"] >= row["offset"] - EPS)[edges].any(axis=1)
        adjacent = defaultdict(set)
        for j in np.flatnonzero(reaches):
            incident = f["EF"][j]
            if len(incident) == 2:
                a, b = incident
                adjacent[a].add(b)
                adjacent[b].add(a)
        pending = set(tips[0])
        while pending:
            stack = [pending.pop()]
            component = set(stack)
            while stack:
                new = adjacent[stack.pop()] - component
                component.update(new)
                stack.extend(new)
            if all(component & child for child in tips[1:]):
                return True
            pending.difference_update(component)
        return False

    return possible


def _layouts(folder, b, arches, attempts):
    """Keep bilateral arches first. If blocked, reserve just one body panel."""
    from articulate import _arch, _source
    from joint_plan import reserve_depth

    f, parts, anchors, _ = _source(folder)
    possible = _connections(f, parts)
    groups = b["shoulders"]
    profile = b["profile"]
    sets = [set(g["tips"]) for g in groups]
    nested = any(c < p for c in sets for p in sets)
    flexible = nested and all(
        not {"depth", "clearance_fraction"} & g.keys() for g in groups
    )

    def probe(arch, panels, req):
        spine = _arch(anchors, parts, arch, panels)
        branches = plan(anchors, parts, req, profile, spine)
        require(all(map(possible, branches)), "no material path between child turns")
        room = min(r["depth"] for r in branches)
        if panels and 0 in panels:
            # Balance shoulder clearance against the change in actual
            # body span. An oversized turn also eats into the central panel.
            axis, side, at, _ = spine[0]
            lo, hi = min(v[axis] for v in anchors), max(v[axis] for v in anchors)
            span = at - lo if side < 0 else hi - at
            nominal = 0.24 * (hi - lo)
            room *= min(span, nominal) / max(span, nominal)
        return room, (arch, panels, req, spine, branches)

    def target(arch, panels, req, spine, branches):
        adjusted = _lead(profile, b.get("z_gt"), parts, spine, arch, branches)
        return arch, panels, req, adjusted

    for arch in arches:
        try:
            _, choice = probe(arch, None, groups)
        except ValueError as exc:
            attempts.append({"arch": arch, "reason": str(exc)})
            continue
        yield target(*choice)

    if not b.get("lock_axis") and tuple(arches[0][2:]) in ((), (1,)):
        # A narrow inner strip can miss a child on the actual material.
        # First move the two ribs independently towards the middle, then
        # try a single end panel. Preserve at least 12% of the central span.
        variants = [reserve_depth(groups) if flexible else groups]
        if flexible and all(g.get("root_carrier") for g in groups):
            # Push the child toward the next attachment to reach the return
            # crease. Keep more of the shared corner for the unrelated strip.
            variants.append(
                [
                    dict(
                        g,
                        clearance_fraction=0.95
                        if any(c < tips for c in sets)
                        else 0.9
                        if any(tips < p for p in sets)
                        else 0.5,
                    )
                    for g, tips in zip(groups, sets, strict=True)
                ]
            )
        ends = (0.24, 0.16, 0.19, 0.33)
        for widths, limit in (
            (product((0.24, 0.33, 0.40, 0.44), repeat=2), 1),
            ([(s, 0) for s in ends] + [(0, s) for s in ends], 2),
        ):
            options = {}
            for low, high in widths:
                if low == high == 0.24 and not flexible:
                    continue
                for arch, req in product(arches, variants):
                    try:
                        room, choice = probe(arch, [low, high], req)
                    except ValueError:
                        continue
                    # Keep the second mesh attempt on a different side.
                    key = (arch[0], bool(low), bool(high))
                    score = (room, -abs(low - 0.24) - abs(high - 0.24))
                    if key not in options or score > options[key][0]:
                        options[key] = score, choice
            # Prefer the widest bottleneck. Connectivity and sweep checks
            # on the actual mesh still decide whether a layout works.
            for _, choice in sorted(
                options.values(), key=lambda opt: opt[0], reverse=True
            )[:limit]:
                yield target(*choice)
    try:
        probe(None, None, groups)
    except ValueError as exc:
        attempts.append({"arch": None, "reason": str(exc)})
    else:
        yield None, None, groups, profile


def finish(folder, b, *, joint=False):
    """Write a checked pose, turn list and frame sequence for a solved flat base."""
    from articulate import articulate
    from finish_path import trace

    folder = Path(folder)
    requests = b.get("shoulders")
    require(requests or joint, "no shoulders requested")
    arches = []
    if b.get("arch"):
        requested = b["arch"]
        if not requests and len(requested) == 2:
            requested = [*requested, 3]  # Standard unbranched body.
        arches.append(requested)
        if joint and not b.get("lock_axis") and requested[0] in ("x", "y"):
            # Keep the rise and rib count. The perpendicular panel may leave
            # every shoulder intact where the requested line cuts a carrier.
            arches.append(["y" if requested[0] == "x" else "x", *requested[1:]])
    attempts = []
    layouts = (
        _layouts(folder, b, arches, attempts)
        if joint and requests and arches
        else ((a, None, requests, b["profile"]) for a in [*arches, None])
    )
    for arch, panels, groups, profile in layouts:
        with TemporaryDirectory() as tmp:
            pose = Path(tmp) / "pose.fold"
            try:
                if not requests and b.get("z_gt"):
                    from create_origami import aim

                    profile = aim(folder, profile, arch, b["z_gt"])
                summary = articulate(
                    folder,
                    profile,
                    pose,
                    arch=arch,
                    shoulders=groups,
                    body_panels=panels,
                )
                base = folder / "base" / "state.json"
                if panels is not None and base.is_file():
                    # An additional rib must still lift back to the original
                    # fan mesh, even after clipping tips or returning a rail.
                    from creative_design import load
                    from fan_finish import lift as material_map

                    model = load(pose)
                    uv = np.array(model["file_frames"][0]["vertices_coords"])
                    material_map(load(base)["fold"], uv, model["faces_vertices"])
                path = trace(folder, pose)
                require(path["finish"] == "separated", path.get("reason"))
            except ValueError as exc:
                attempts.append(
                    {"arch": arch, "body_panels": panels, "reason": str(exc)}
                )
                continue
            outputs = [
                pose,
                pose.with_suffix(".steps.json"),
                pose.with_suffix(".path.fold"),
            ]
            require(
                all(not (folder / p.name).exists() for p in outputs),
                "pose already exists",
            )
            for p in outputs:
                with (folder / p.name).open("xb") as f:
                    f.write(p.read_bytes())
            return {
                "status": "static",
                "pose": summary,
                "attempts": attempts,
                "branches": path["branches"] if requests else [],
                "sweep": {"status": path["finish"], "turns": len(path["operations"])},
            }
    raise ValueError(f"shoulders unresolved: {attempts}")
