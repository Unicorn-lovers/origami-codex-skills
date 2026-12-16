"""Lift groups of independently hinged tips on common strips of the same sheet.

A shoulder is a new through-stack hinge across the folded body. Its moving
half-plane must carry the selected roots and tips intact and no others.
This does not split a point or create new independent tips in the flat base.
"""

import math
from collections import defaultdict
from itertools import pairwise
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
    stations = {k: p["roots"] + p["end"] for k, p in parts.items()}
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
        out.append((tips, row, moving, idle))
    return [row for _, row, _, _ in reversed(out)]


def lift(v, q, branches):
    """Turn a fully posed child assembly about each ancestor's in-plane hinge."""
    for b in branches:
        x, y = b["normal"]
        if x * q[0] + y * q[1] <= b["offset"] + EPS:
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
    for arch in [*arches, None]:
        with TemporaryDirectory() as tmp:
            pose = Path(tmp) / "pose.fold"
            try:
                profile = b["profile"]
                if not requests and b.get("z_gt"):
                    from create_origami import aim

                    profile = aim(folder, profile, arch, b["z_gt"])
                summary = articulate(
                    folder, profile, pose, arch=arch, shoulders=requests
                )
                path = trace(folder, pose)
                require(path["finish"] == "separated", path.get("reason"))
            except ValueError as exc:
                attempts.append({"arch": arch, "reason": str(exc)})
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
