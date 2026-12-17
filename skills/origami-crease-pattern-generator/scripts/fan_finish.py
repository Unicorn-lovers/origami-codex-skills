"""Turn exposed tip packets and return bands after the two fan collapses."""

import hashlib
import itertools

import numpy as np
import shapely as sh
from branch_fold import align, pull
from creative_design import load, save
from edge_layers import check_square
from field_design import Graph, clean, fixed_state, require, solve
from narrow_flap import _frame, measure, projected_frame
from shapely import Polygon


def plane(f, meta):
    w, h = meta["body"]
    page = align(
        projected_frame(f, meta), meta["anchors"][:3], [(0, 0), (w, 0), (0, h)]
    )
    if not any("depth" in rib for rib in meta.get("ribs", ())):
        return page
    # A shallow intersection can magnify even a half-grid error. Align
    # the solver's unrounded image to the same three material anchors.
    # Keep exact incidences, and still certify every inverse on the CP grid.
    ids = {tuple(clean(p)): i for i, p in enumerate(f["V"])}
    a, b, c = [ids[tuple(clean(p))] for p in meta["anchors"][:3]]
    raw = np.asarray(f["Vf"])
    signs = np.sign([raw[b, 0] - raw[a, 0], raw[c, 1] - raw[a, 1]])
    direct = (raw - raw[a]) * signs
    residual = abs(direct - page)
    require(np.max(residual) < 1e-6, "inconsistent projected chart")
    return np.where(residual < 1e-9, page, direct).tolist()


def panels(points, faces):
    """Build one polygon per material ring, preserving face and vertex order."""
    indices = np.repeat(np.arange(len(faces)), list(map(len, faces)))
    return sh.polygons(sh.linearrings(points[np.concatenate(faces)], indices=indices))


def _contained_triangle(parent, child):
    """Prove inclusion on the serialized decimal chart, including shared edges."""
    from creative_exact import cross, q, sub

    if len(parent) != 3 or len(child) != 3:
        return False
    a, b, c = [tuple(map(q, p)) for p in parent]
    u, v, w = [tuple(map(q, p)) for p in child]
    orientation = cross(sub(b, a), sub(c, a))
    if not orientation or not cross(sub(v, u), sub(w, u)):
        return False
    return all(
        orientation * cross(sub(y, x), sub(p, x)) >= 0
        for x, y in ((a, b), (b, c), (c, a))
        for p in (u, v, w)
    )


def lift(old, points, faces):
    """Locate the unique material parent and barycentric map of every new vertex."""
    from scipy.sparse import csr_matrix
    from shapely import STRtree

    raw = np.array(old["V"], float)
    tree = STRtree(panels(raw, old["FV"]))
    regions = panels(points, faces)
    i, j = tree.query(sh.point_on_surface(regions), predicate="within")
    require(np.array_equal(i, np.arange(len(faces))), "missing source face")
    # Overlay on coincident oblique edges can return the whole child as
    # both intersection and difference. Keep the area threshold and only
    # accept an exception after testing each vertex against all three
    # parent edges exactly.
    outside = sh.area(sh.difference(regions, tree.geometries[j]))
    require(
        np.all(np.isfinite(outside))
        and all(
            _contained_triangle(raw[old["FV"][j[k]]], points[faces[k]])
            for k in np.flatnonzero(outside >= 1e-5)
        ),
        "new face straddles an old crease",
    )
    parent = j.tolist()
    mapping = {}
    charts = {}
    for ids, j in zip(faces, parent, strict=True):
        if j not in charts:
            face = old["FV"][j]
            tri = np.c_[raw[face], np.ones(len(face))]
            charts[j] = face, np.linalg.pinv(tri)
        face, basis = charts[j]
        for k in ids:
            if k not in mapping:
                mapping[k] = face, np.append(points[k], 1) @ basis
    values = []
    rows = []
    cols = []
    for i, (face, v) in mapping.items():
        rows.extend([i] * len(face))
        cols.extend(face)
        values.extend(v)
    mat = csr_matrix((values, (rows, cols)), shape=(len(points), len(raw)))
    require(np.max(abs(mat @ raw - points)) < 1e-6, "missing material")
    return mat, parent


def turns(r, tuck, rails):
    spec = r["design"]
    w, h = r["material"]["body"]
    labels = {p["id"] for p in spec["parts"]}
    require(set(tuck) <= labels, "unknown tip")
    ops = []
    for p in spec["parts"]:
        name = p["id"]
        if name not in tuck:
            continue
        i = int(p["side"] in ("top", "bottom"))
        sign = 1 if p["side"] in ("bottom", "right") else -1
        out = tuck[name]
        require(
            out == 0 or p["length"] / 2 < out < p["length"],
            "shortened tip would touch the trunk",
        )
        d = ([w, h][i] if sign > 0 else 0) + sign * out
        x = p["at"]
        # The support can be much smaller than the original band, especially
        # at a corner. A line beyond it may cut an unrelated folded fan.
        a = r["projected"][name]["width"] / 2
        ops.append(
            {
                "name": name,
                "i": i,
                "d": d,
                "sign": sign,
                "span": [x - a, x + a],
                "kind": "tuck" if out == 0 else "clip",
            }
        )
    removed = [0, 0]
    for axis in (0, 1):
        last = 0
        for i, at, width, final in sorted(rails):
            if i != axis:
                continue
            require(
                0 < final < width
                and width / 3 <= final + 1e-9
                and at - width / 2 > last,
                "overlapping band",
            )
            parts = [
                p
                for p in spec["parts"]
                if int(p["side"] in ("left", "right")) == axis
                and p["at"] == at
                and (
                    p["width"] == width
                    or abs(
                        r.get("projected", {}).get(p["id"], {}).get("width", p["width"])
                        - width
                    )
                    < 1e-6
                )
            ]
            if not parts:
                # A passive band may shorten the trunk, but cannot
                # share its landing interval with a projected root.
                require(
                    at + width / 2 < (w, h)[axis]
                    and all(
                        abs(p["at"] - at) > (p["width"] + width) / 2
                        for p in spec["parts"]
                        if int(p["side"] in ("left", "right")) == axis
                    ),
                    "band missing",
                )
            last = at + width / 2
            delta = (width - final) / 4
            for k in [-1, 1]:
                raw = at + k * delta
                crease = at + (k if k < 0 else -3) * delta - removed[i]
                ops.append(
                    {
                        "name": [p["id"] for p in parts],
                        "i": i,
                        "d": raw,
                        "crease": crease,
                        "sign": 1,
                        "span": [-500, 500],
                        "kind": "pleat" if k < 0 else "return",
                    }
                )
            removed[i] += 4 * delta
    return ops, [w - removed[0], h - removed[1]]


def _corner(r, corner):
    from narrow_flap import body_polygon

    poly = body_polygon(dict(r["material"], corner_return=corner))
    k, length = corner
    w, h = r["material"]["body"]
    x, y = (k % 2) * w, (k // 2) * h
    line = [p for p in poly if abs(abs(p[0] - x) + abs(p[1] - y) - length) < 1e-6]
    require(len(line) == 2, "invalid corner axis")
    # Only a free triangle of the trunk may move. Even hidden tabs are
    # accounted for here because they have not been tucked at this stop.
    for p in r["projected"].values():
        for u, v in p["roots"]:
            require(abs(u - x) + abs(v - y) > length + 1e-6, "corner crosses a root")
    return {
        "kind": "corner",
        "origin": [x, y],
        "line": line,
        "length": length,
        "normal": [1 if x else -1, 1 if y else -1],
    }


def _turn_corner(xyz, faces, op, frames):
    # Fold the triangle in the trunk only. All its layers move, the
    # exterior tips stay flat. Their roots are outside the triangle.
    n = np.array(op["normal"]) / np.sqrt(2)
    delta = (xyz[:, :2] - op["origin"]) * op["normal"]
    dist = (delta.sum(axis=1) + op["length"]) / np.sqrt(2)
    active = (delta.max(axis=1) <= 1e-6) & (dist > 1e-6)
    mask = np.array([any(active[f]) for f in faces])
    ids = sorted({k for j, f in enumerate(faces) if mask[j] for k in f})
    fixed = {k for j, f in enumerate(faces) if not mask[j] for k in f}
    seam = sorted(fixed.intersection(ids))
    require(
        len(seam) > 1
        and np.max(abs(dist[seam])) < 1e-6
        and np.min(dist[ids]) >= -1e-6
        and np.max(delta[ids]) < 1e-6,
        "corner seam",
    )
    for theta in np.linspace(0, np.pi, 5)[1:]:
        current = xyz.copy()
        current[ids, :2] += np.outer(dist[ids] * (np.cos(theta) - 1), n)
        current[ids, 2] = dist[ids] * np.sin(theta)
        frames.append(current)
    current[:, 2] = 0
    return current, mask


def _coordinate(ops, rails):
    """Move each parallel run in one sweep. Keep unrelated tab tips accessible."""
    if not rails or len({r[0] for r in rails}) != 1:
        return ops
    axis = rails[0][0]
    tips, pleats = ops[: -2 * len(rails)], ops[-2 * len(rails) :]
    parked, before = [], []
    for op in tips:
        lo, hi = op["span"]
        # Outboard tabs can stay upright while a through-pleat beneath
        # their intended landing is formed. Disjoint tangent intervals
        # ensure independent opening and release without tip collisions.
        if (
            op["kind"] == "tuck"
            and op["i"] == axis
            and all(
                hi <= other["span"][0] or lo >= other["span"][1] for other in parked
            )
        ):
            parked.append(op)
        else:
            before.append(op)
    names = [name for op in pleats[::2] for name in op["name"]]
    return [
        *before,
        {
            "kind": "concertina" if parked or names or len(rails) > 1 else "accordion",
            "i": axis,
            "name": names,
            "hinges": [op["d"] for op in pleats],
            **({"parked": parked} if parked else {}),
        },
    ]


def _accordion(xyz, faces, op, frames):
    """Close disjoint pairs of through-hinges on parallel horizontal carriers.

    At angle t each carrier translates by the accumulated run at earlier
    strips times (cos(t)-1, sin(t)). For 0 < t < pi carrier height strictly
    increases between successive carriers. The open strips interpolate
    disjoint height intervals, even where their planar projections overlap.
    """
    axis = op["i"]
    hinges = op["hinges"]
    require(
        len(hinges) >= 2
        and len(hinges) % 2 == 0
        and all(b > a for a, b in itertools.pairwise(hinges))
        and np.max(abs(xyz[:, 2])) < 1e-6,
        "expected ordered flat hinges",
    )
    x = xyz[:, axis]
    masks = []
    for line in hinges:
        plus = x > line + 1e-6
        minus = x < line - 1e-6
        moving = np.array([any(plus[f]) for f in faces])
        require(
            not any(moving[j] and any(minus[f]) for j, f in enumerate(faces)),
            "accordion crosses an uncreased face",
        )
        inside = {k for j, f in enumerate(faces) if moving[j] for k in f}
        outside = {k for j, f in enumerate(faces) if not moving[j] for k in f}
        seam = sorted(inside & outside)
        require(
            len(seam) >= 2 and np.max(abs(x[seam] - line)) < 1e-6,
            "broken accordion seam",
        )
        require(
            moving.any()
            and (~moving).any()
            and (not masks or (masks[-1] & ~moving).any()),
            "empty accordion panel",
        )
        masks.append(moving)
    run = sum(
        np.clip(x - a, 0, b - a) for a, b in zip(hinges[::2], hinges[1::2], strict=True)
    )
    for theta in np.linspace(0, np.pi, 5)[1:]:
        current = xyz.copy()
        current[:, axis] += run * (np.cos(theta) - 1)
        current[:, 2] = run * np.sin(theta)
        frames.append(current)
    current[:, 2] = 0
    return current, masks


def _park(xyz, end, faces, op, frames):
    """Raise each free margin, shorten its carrier underneath, then tuck.

    Every stationary point moves at fixed tangent coordinate, affinely
    in cos(t). Checking the outboard half-strip at both ends certifies
    that it cannot cross the vertical tab during the coupled sweep.
    """
    axis = op["i"]
    x, y = xyz[:, axis], xyz[:, 1 - axis]
    output = end.copy()
    masks = []
    spans = []
    for packet in op["parked"]:
        line, sign = packet["d"], packet["sign"]
        lo, hi = packet["span"]
        require(
            packet["i"] == axis
            and packet["kind"] == "tuck"
            and sign in (-1, 1)
            and lo < hi
            and all(hi <= a or lo >= b for a, b in spans)
            and (line < op["hinges"][0] if sign < 0 else line > op["hinges"][-1]),
            "invalid parked margin",
        )
        spans.append((lo, hi))
        distance = sign * (x - line)
        active = (distance > 1e-6) & (y >= lo - 1e-6) & (y <= hi + 1e-6)
        moving = np.array([any(active[f]) for f in faces])
        ids = sorted({k for j, f in enumerate(faces) if moving[j] for k in f})
        fixed_faces = [f for j, f in enumerate(faces) if not moving[j]]
        seam = sorted(set(ids).intersection(k for f in fixed_faces for k in f))
        require(
            len(seam) >= 2
            and np.max(abs(distance[seam])) < 1e-6
            and np.min(distance[ids]) >= -1e-6
            and np.min(y[ids]) >= lo - 1e-6
            and np.max(y[ids]) <= hi + 1e-6,
            "parked packet seam",
        )
        for stop in (xyz, end):
            hinge = stop[seam[0], axis]
            edge = sh.box(
                min(hinge, hinge + sign * 500), lo, max(hinge, hinge + sign * 500), hi
            )
            fixed = panels(stop[:, [axis, 1 - axis]], fixed_faces)
            require(
                np.all(sh.area(sh.intersection(fixed, edge)) < 1e-6),
                "obstructed vertical pocket",
            )
        for frame in frames[-4:-1]:
            frame[ids, axis] -= sign * distance[ids]
            frame[ids, 2] += distance[ids]
        output[ids, axis] -= 2 * sign * distance[ids]
        masks.append(moving)
    frames[-1] = output
    return output, masks


def move(image, faces, ops):
    xyz = np.c_[image, np.zeros(len(image))]
    frames = []
    masks = []
    details = []
    for op in ops:
        if op["kind"] in ("accordion", "concertina"):
            start = xyz
            xyz, sequence = _accordion(start, faces, op, frames)
            # Descending carriers land above earlier ones. Nested masks
            # reverse ordering only within each turning strip.
            masks.extend(sequence)
            moving = sequence[0].copy()
            translated = np.logical_xor.reduce(sequence[1:], axis=0)
            info = {}
            if op.get("parked"):
                # Four samples: upright, halfway along the rail, end
                # of rail still upright, and released on the final stack.
                frames[-4:] = [start.copy(), frames[-3], xyz.copy(), xyz]
                xyz, held = _park(start, xyz, faces, op, frames)
                masks.extend(held)
                for mask in held:
                    moving |= mask
                    translated &= ~mask
                info["parked_faces"] = [np.flatnonzero(mask).tolist() for mask in held]
            if op["kind"] == "concertina":
                info["hinge_faces"] = [
                    np.flatnonzero(mask).tolist() for mask in sequence
                ]
            details.append(
                dict(
                    op,
                    moving_faces=np.flatnonzero(moving).tolist(),
                    translated_faces=np.flatnonzero(translated).tolist(),
                    **info,
                )
            )
            continue
        if op["kind"] == "corner":
            require(not masks, "corner must precede packet turns")
            xyz, mask = _turn_corner(xyz, faces, op, frames)
            masks.append(mask)
            details.append(dict(op, moving_faces=np.flatnonzero(mask).tolist()))
            continue
        i = op["i"]
        t = 1 - i
        sign = op["sign"]
        lo, hi = op["span"]
        d = op["d"]
        active = (
            (sign * (image[:, i] - d) > 1e-6)
            & (image[:, t] >= lo - 1e-6)
            & (image[:, t] <= hi + 1e-6)
        )
        mask = np.array([any(active[f]) for f in faces])
        ids = sorted({k for j, f in enumerate(faces) if mask[j] for k in f})
        seam = list(
            set(ids).intersection(
                k for j, f in enumerate(faces) if not mask[j] for k in f
            )
        )
        line = op.get("crease", d)
        require(
            len(seam) > 1 and np.max(abs(xyz[seam, i] - line)) < 1e-6,
            "off-axis material",
        )
        side = -1 if op["kind"] == "return" else sign
        distance = (xyz[ids, i] - line) * side
        require(min(distance) > -1e-6, "packet crosses axis")
        # All turns go to +z. A return only lifts a subset of the packet
        # just placed on top. Any other turn moves a complete half-plane
        # or an entire extremity beyond the perimeter of the body.
        if op["kind"] == "return":
            require(masks and np.all(~mask | masks[-1]), "covered return")
        else:
            fixed = {k for j, f in enumerate(faces) if not mask[j] for k in f}
            if op["kind"] == "pleat":
                require(
                    max((xyz[k, i] - line for k in fixed), default=0) < 1e-6,
                    "incomplete half-plane",
                )
            else:
                moving_cover = Polygon(
                    [
                        (line, lo),
                        (line, hi),
                        (line + side * 500, hi),
                        (line + side * 500, lo),
                    ]
                )
                fixed_faces = [f for j, f in enumerate(faces) if not mask[j]]
                if fixed_faces:
                    stationary = panels(xyz[:, [i, t]], fixed_faces)
                    require(
                        np.all(
                            sh.area(sh.intersection(stationary, moving_cover)) < 1e-6
                        ),
                        "tip obstructed",
                    )
        for theta in np.linspace(0, np.pi, 5)[1:]:
            current = xyz.copy()
            current[ids, i] = line + side * distance * np.cos(theta)
            current[ids, 2] = distance * np.sin(theta)
            frames.append(current)
        xyz = current
        xyz[:, 2] = 0
        masks.append(mask)
        details.append(
            dict(op, axis_at=line, moving_faces=np.flatnonzero(mask).tolist())
        )
    return xyz[:, :2], masks, frames, details


def correspondence(f, base, meta, ops):
    old = base["fold"]
    mat, parents = lift(old, np.asarray(f["V"]), f["FV"])
    image = np.asarray(plane(old, meta))
    xy = mat @ image
    end, masks, _, _ = move(xy, f["FV"], ops)

    def winding(points):
        return sh.is_ccw(sh.get_exterior_ring(panels(points, f["FV"])))

    parity = (winding(end) != winding(np.asarray(f["V"]))).tolist()
    # Reorient the solver's order to the folded view with the body axes positive.
    first = old["FV"][0]
    invert = (
        Polygon(image[first]).exterior.is_ccw
        != Polygon(np.asarray(old["V"])[first]).exterior.is_ccw
    ) != old["Ff"][0]
    above = {(b, a) if invert else (a, b) for a, b, _ in base["orders"]}

    def higher(i, j):
        flip = False
        for m in reversed(masks):
            if m[i] != m[j]:
                return bool(m[i]) != flip
            flip = flip != m[i]
        a, b = parents[i], parents[j]
        require((a, b) in above or (b, a) in above, "ambiguous old layer")
        return ((a, b) in above) != flip

    marks = []
    for face in f["EF"]:
        if len(face) == 1:
            marks.append("B")
        else:
            a, b = sorted(face)
            marks.append("M" if higher(b, a) != parity[a] else "V")
    return higher, marks, end, parity


def refine(
    base_dir,
    folder,
    source,
    tuck,
    rails,
    timeout=12,
    *,
    directed=False,
    corner=None,
    synchronize=False,
    coordinated=False,
):
    r = load(base_dir / "report.json")
    base = load(base_dir / "state.json")
    f = base["fold"]
    meta = r["material"]
    ops, body = turns(r, tuck, rails)
    lines = [
        [([op["d"], x] if op["i"] == 0 else [x, op["d"]]) for x in op["span"]]
        for op in ops
    ]
    if coordinated:
        ops = _coordinate(ops, rails)
    elif synchronize and len(rails) == 1 and not ops[-1]["name"]:
        # The crease pattern, mountain/valley assignments and closed
        # geometry are identical to two consecutive packet turns.
        low, high = ops[-2:]
        ops[-2:] = [
            {
                "kind": "accordion",
                "i": low["i"],
                "name": [],
                "hinges": [low["d"], high["d"]],
            }
        ]
    if corner:
        op = _corner(r, corner)
        if rails:
            require(coordinated and len(rails) == 1, "corner requires a free trunk")
            # Both the source triangle and its reflected landing are
            # inside the corner square. Keep that entire square on one
            # rigid outer carrier, even after the rail shortens the body.
            rail_axis, at, span, _ = rails[0]
            _, leg = corner
            distance = meta["body"][rail_axis] - at if op["origin"][rail_axis] else at
            require(
                distance - span / 2 > leg + 1e-6 and 2 * leg < min(body),
                "rail touches corner return",
            )
        ops.insert(0, op)
        lines.append(op["line"])
    graph = pull(f, plane(f, meta), lines)
    if directed:
        from inset_motion import mesh, witness

        sample = mesh(source, folder, graph, timeout)
        higher, marks, _, parity = correspondence(sample["fold"], base, meta, ops)
        above = {(a, b) if higher(a, b) else (b, a) for a, b, _ in sample["orders"]}
        cp, state = witness(source, folder, sample, above, marks, parity, timeout)
        layers = check_square(state)
        f = state["fold"]
        _, _, end, _ = correspondence(f, base, meta, ops)
    else:
        sample = solve(source, folder, "overlay", graph, timeout=timeout, fine=True)
        f = sample["fold"]
        _, marks, _, _ = correspondence(f, base, meta, ops)
        fixed = Graph()
        for (a, b), m in zip(f["EV"], marks):
            fixed.add(clean(f["V"][a]), clean(f["V"][b]), m)
        cp, state = fixed_state(
            fixed.fold(), folder, source, timeout=timeout, fine=True
        )
        layers = check_square(state)
        f = state["fold"]
        higher, marks, end, parity = correspondence(f, base, meta, ops)
        inv = parity[0] != f["Ff"][0]
        require(marks == f["EA"], "unexpected crease assignment")
        if not all(higher(a, b) != inv for a, b, _ in state["orders"]):
            graph = load(folder / "state.fold")
            graph["motion_orders"] = [
                (a, b) if higher(a, b) != inv else (b, a) for a, b, _ in state["orders"]
            ]
            state = solve(
                source, folder, "constrained", graph, timeout=timeout, fine=True
            )
            require(
                f == state["fold"]
                and all(higher(a, b) != inv for a, b, _ in state["orders"]),
                "different final layer order",
            )
            layers = check_square(state)
            save(folder / "state.json", state)
    if corner:
        meta = dict(meta, corner_return=corner, body=body)
    image, vertices, region = _frame(f, meta, body)
    require(np.max(abs(end - image)) < 1e-6, "different folded projection")
    parts = [
        dict(p, length=tuck.get(p["id"], p["length"]))
        for p in r["design"]["parts"]
        if tuck.get(p["id"]) != 0
    ]
    projected = measure(region, body, parts, meta["parts"], vertices)
    result = {
        "source_design": {"parts": parts},
        "material": dict(meta, body=body),
        "body": body,
        "projected": projected,
        "operations": ops,
        "frame": "Body top left, positive right and down",
        "outline": list(region.exterior.coords),
        "layers": layers,
        "base_cp_sha256": r["cp_sha256"],
        "flat_folder": r["flat_folder"],
        "cp_sha256": hashlib.sha256(cp.read_bytes()).hexdigest(),
        "physical": "unknown",
        "motion": "unknown",
    }
    save(folder / "report.json", result)
    return result
