"""Turn exposed tip packets and return bands after the two fan collapses."""

import hashlib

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
    return align(
        projected_frame(f, meta), meta["anchors"][:3], [(0, 0), (w, 0), (0, h)]
    )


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
                0 < width / 3 <= final < width and at - width / 2 > last,
                "overlapping band",
            )
            parts = [
                p
                for p in spec["parts"]
                if int(p["side"] in ("left", "right")) == axis
                and p["at"] == at
                and p["width"] == width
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


def move(image, faces, ops):
    xyz = np.c_[image, np.zeros(len(image))]
    frames = []
    masks = []
    details = []
    for op in ops:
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


def refine(base_dir, folder, source, tuck, rails, timeout=12, *, directed=False):
    r = load(base_dir / "report.json")
    base = load(base_dir / "state.json")
    f = base["fold"]
    meta = r["material"]
    ops, body = turns(r, tuck, rails)
    lines = [
        [([op["d"], x] if op["i"] == 0 else [x, op["d"]]) for x in op["span"]]
        for op in ops
    ]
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
