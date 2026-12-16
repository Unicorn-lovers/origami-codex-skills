"""Turn the two exposed shoulders of a returning strip before the transverse pass."""

import hashlib
import subprocess
from itertools import combinations
from pathlib import Path

import numpy as np
import shapely as sh
from creative_design import load, save
from creative_exact import audit_exact, parse_exact
from dotfold import FLAT_REV
from edge_layers import check_square
from field_design import Graph, check_isometry, clean, require, rows, signature, solve
from pleated_limb import pattern, rails, verify


def inserts(spec, meta, returns, axis, rank):
    """Each side of the strip has two longitudinal creases joined at a reflected ray."""
    banks = ("top", "bottom") if axis == 0 else ("left", "right")
    depth = [meta["depths"][s] for s in banks]
    groups = {}
    for part in spec["parts"]:
        name = part["id"]
        if name not in returns or len(returns[name]) <= rank:
            continue
        require(
            part["side"] in banks and len(returns[name]) <= 16,
            "return outside the first bank",
        )
        center = meta["parts"][name]["tip"][axis]
        a = returns[name][0]
        b = part["width"] / 2
        offsets = returns[name]
        step = a if abs(center) == 200 else 2 * a
        require(
            all(abs(k - (a + j * step)) < 1e-7 for j, k in enumerate(offsets))
            and offsets[-1] < b <= offsets[-1] + step + 1e-7,
            "unsupported spacing",
        )
        groups[center] = (b, offsets[rank])
    return {"depth": depth, "groups": sorted([c, b, a] for c, (b, a) in groups.items())}


def pinch(f, xy, axis, g, slots):
    """The strip's crest goes up, its trough goes down. Neither moves the body."""
    v = np.array(f["V"])
    distances = np.zeros(len(v))
    lifts = np.zeros(len(v))
    turns = []
    faces = f["FV"]
    for center, b, a in g["groups"]:
        require(0 < a < b, "return exceeds root")
        j = next(
            i
            for i, (l, h) in enumerate(slots)
            if abs(l - center + b) < 1e-6 and abs(h - center - b) < 1e-6
        )
        for side in (-1, 1):
            if center == 200 * side:
                continue  # The other half of a corner fan is off the sheet.
            x = (v[:, axis] - center) * side
            mask = (x >= a - 1e-7) & (x <= 2 * b - a + 1e-7)
            for s, d in zip((-1, 1), g["depth"]):
                if d:
                    inner, outer = rails(b, d, a)
                    stop = inner + (outer - inner) * (x - a) / (2 * (b - a))
                    mask &= 200 - s * v[:, 1 - axis] >= stop - 1e-7
            line = center - 2 * sum(r - l for l, r in slots[:j]) - 2 * b - side * a
            dist = xy[:, axis] - line
            require(
                np.any(mask) and min(-side * dist[mask]) > -1e-6, "missed moving strip"
            )
            require(not np.any(abs(distances[mask]) > 1e-6), "overlapping return")
            ids = np.flatnonzero(mask & (abs(dist) > 1e-6))
            direction = side * (-1) ** j
            distances[ids] = dist[ids]
            lifts[ids] = direction * abs(dist[ids])
            moving = [
                k
                for k, q in enumerate(faces)
                if any(mask[i] and abs(dist[i]) > 1e-6 for i in q)
            ]
            require(
                moving and all(all(mask[i] for i in faces[k]) for k in moving),
                "unhinged packet",
            )
            turns.append(
                {"strip": j, "axis_at": line, "direction": direction, "faces": moving}
            )

    def sample(t):
        a = 2 * np.arctan2(t, 1 - t)
        p = np.c_[xy, lifts * np.sin(a)]
        p[:, axis] += distances * (np.cos(a) - 1)
        return p

    block = np.zeros((2, len(v), 3))
    block[0, :, axis] = distances
    block[1, :, 2] = lifts
    sample.weights = {1.0: block}
    sample.rates = [1.0]
    sample.turns = turns
    return sample


def exposed(f, seq, turns, step):
    """Check the open side on the actual overlap polygons at the first stop."""
    from fan_finish import panels
    from fan_motion import algebra

    xy, fields = algebra(f, seq[:step])
    polys = sh.set_precision(panels(xy, f["FV"]), 1e-7)
    tree = sh.STRtree(polys)
    directions = np.zeros(len(polys), dtype=int)
    for t in turns:
        directions[t["faces"]] = t["direction"]
    moving = np.flatnonzero(directions)
    idx, j = tree.query(polys[moving])
    i = moving[idx]
    test = directions[i] != directions[j]
    i, j = i[test], j[test]
    regions = sh.intersection(polys[i], polys[j])
    overlap = sh.area(regions) >= 1e-7
    i, j, regions = i[overlap], j[overlap], regions[overlap]
    if not len(i):
        return 0
    coords = sh.get_coordinates(sh.point_on_surface(regions))
    p = np.c_[coords, np.ones(len(i))]
    dz = np.zeros_like(p)
    unresolved = np.ones(len(i), dtype=bool)
    for z in fields:
        dz[unresolved] = directions[i[unresolved], None] * (
            z[i[unresolved]] - z[j[unresolved]]
        )
        h = np.einsum("ij,ij->i", dz, p)
        unresolved = abs(h) <= 1e-6
        if not unresolved.any():
            break
    points, idx = sh.get_coordinates(regions, return_index=True)
    require(
        np.all(h > 1e-6)
        and np.min(np.einsum("ij,ij->i", points, dz[idx, :2]) + dz[idx, 2]) >= -1e-5,
        "return under another layer",
    )
    return len(i)


def mesh(source, folder, graph, timeout, key="mesh"):
    """Get topology only. This call supplies no layer witness."""
    path = folder / f"{key}.fold"
    output = folder / f"{key}.json"
    save(path, graph)
    subprocess.run(
        [
            "node",
            str(Path(__file__).with_name("field_layers.mjs")),
            str(source),
            str(path),
            str(output),
            "fine",
            "mesh",
        ],
        timeout=timeout,
        check=True,
    )
    data = load(output)
    check_isometry(data["fold"])
    pairs = sorted(
        {pair for cell in data["cell"]["CF"] for pair in combinations(sorted(cell), 2)}
    )
    data["orders"] = [[i, j, None] for i, j in pairs]
    return data


def witness(source, folder, geometry, above, marks, parity, timeout):
    f = geometry["fold"]
    fixed = Graph()
    for (a, b), m in zip(f["EV"], marks):
        fixed.add(clean(f["V"][a]), clean(f["V"][b]), m)
    graph = fixed.fold()
    # Splitting the linework changes the solver's vertex and face indices.
    # Transfer each constraint by its polygon in the material coordinates.
    target = mesh(source, folder, graph, timeout, "split")["fold"]

    def keys(g):
        return [tuple(sorted(tuple(clean(g["V"][i])) for i in ids)) for ids in g["FV"]]

    index = {q: i for i, q in enumerate(keys(target))}
    src = keys(f)
    require(
        len(index) == len(src) and set(index) == set(src),
        "changed material subdivision",
    )
    translate = [index[q] for q in src]
    flip = [p != target["Ff"][t] for p, t in zip(parity, translate)]
    require(len(set(flip)) == 1, "projection orientation")
    imposed = {
        (translate[j], translate[i]) if flip[0] else (translate[i], translate[j])
        for i, j in above
    }
    graph["motion_orders"] = sorted(imposed)
    state = solve(source, folder, "state", graph, timeout=timeout, fine=True)
    g = state["fold"]
    require(g == target, "changed mesh or assignment")
    require(imposed == {(i, j) for i, j, _ in state["orders"]}, "different layer order")
    check_square(state)
    path = folder / "candidate.cp"
    path.write_text(
        "".join(
            " ".join(str(int(x)) if int(x) == x else str(x) for x in row) + "\n"
            for row in rows(g)
        )
    )
    parsed = parse_exact(path)
    from creative_exact import q

    require(
        signature(parsed) == signature([(m, *map(q, v)) for m, *v in rows(g)]),
        "serialized crease mismatch",
    )
    audit = audit_exact(parsed)
    save(folder / "local.json", audit)
    require(audit["interior_vertex_status"] == "pass", "local vertex failure")
    return path, state


def build(spec, returns, first, folder, source, timeout=12):
    from fan_motion import order, stages

    cut, confirm = pattern, verify
    if "spokes" in spec:
        from spoke_fold import confirm
        from spoke_fold import pattern as cut
    elif "edge_fans" in spec:
        from needle import edge_pattern, edge_verify

        cut, confirm = edge_pattern, edge_verify
    graph, meta = cut(spec, returns)
    seq = stages(spec, meta, first, returns)
    initial = mesh(source, folder, graph, timeout)
    above, marks, parity = order(initial, seq)
    cp, state = witness(source, folder, initial, above, marks, parity, timeout)
    projected, outline, delta = confirm(state["fold"], meta, spec, returns)
    report = {
        "design": spec,
        "source_design": spec,
        "material": meta,
        "returns": returns,
        "body": meta["body"],
        "cp_sha256": hashlib.sha256(cp.read_bytes()).hexdigest(),
        "flat_folder": FLAT_REV,
        "layers": check_square(state),
        "order_errors": 0,
        "projected": projected,
        "outline": outline,
        "silhouette_error_area": delta,
        "frame": "Body top left, positive right and down",
        "physical": "unknown",
        "motion": "unknown",
    }
    save(folder / "report.json", report)
    return report
