"""Integrate projected Flat-Folder cells over a checked compose, narrow or return design.

Areas use the 400-unit square. Histogram values are projected areas, while
concentration weights these by the actual number of sheets in each stack.
Thickness is in layers, without a paper gauge, compression or bending model.
"""

import math
from collections import defaultdict
from pathlib import Path

import shapely as sh
from creative_design import load
from edge_layers import AREA_EPS
from field_design import SIZE, clean, require
from workshop_form import SIDES, check


def _stats(overlaps, stacks):
    hist = defaultdict(float)
    for i, area in overlaps:
        hist[len(stacks[i])] += area
    require(hist, "missing projected region")
    paper = math.fsum(n * a for n, a in hist.items())
    occupied = math.fsum(hist.values())
    dense = math.fsum(n * a for n, a in hist.items() if n >= 10)
    i, _ = max(overlaps, key=lambda p: (len(stacks[p[0]]), p[1], -p[0]))
    return {
        "peak": max(hist),
        "mean": paper / occupied,
        "area": occupied,
        "paper": paper,
        "concentration": dense / paper,
        "hotspot": i,
        "histogram": {str(n): hist[n] for n in sorted(hist)},
    }


def _paper_point(f, face, xy):
    """Invert the face isometry along a long edge and its oriented normal."""
    ring = f["FV"][face]
    image = f["Vf"]
    a, b = max(
        zip(ring, ring[1:] + ring[:1]),
        key=lambda e: math.dist(image[e[0]], image[e[1]]),
    )
    x, y = image[a]
    u, v = image[b][0] - x, image[b][1] - y
    r, s = xy[0] - x, xy[1] - y
    along = (r * u + s * v) / (u * u + v * v)
    across = (s * u - r * v) / (u * u + v * v) * (-1 if f["Ff"][face] else 1)
    x, y = f["V"][a]
    u, v = f["V"][b][0] - x, f["V"][b][1] - y
    return [x + along * u - across * v, y + along * v + across * u]


def _trace(f, stack, cell, region, part, advice):
    p = region.representative_point()
    xy = [p.x, p.y]
    faces = set(stack)
    # The nearest folds between faces in this stack are actionable landmarks,
    # not proof that changing just these creases will eliminate the stack.
    edges = []
    for i, (adj, mark, edge) in enumerate(zip(f["EF"], f["EA"], f["EV"], strict=True)):
        if mark in ("M", "V") and faces.issuperset(adj):
            line = sh.LineString([f["Vf"][v] for v in edge])
            edges.append((line.distance(p), i, mark, edge))
    return {
        "part": part,
        "cell": cell,
        "peak": len(stack),
        "projected": xy,
        "faces": stack,
        "paper_points": [_paper_point(f, j, xy) for j in stack],
        "creases": [
            {"index": i, "assignment": mark, "paper": [f["V"][k] for k in edge]}
            for _, i, mark, edge in sorted(edges)[:3]
        ],
        "tradeoff": advice,
    }


def inspect(folder: Path, subject: list, thin=None, allow=None):
    """Analyze existing checked witnesses only. IDs in allow retain all measured loads."""
    check(subject)
    folder = Path(folder)
    report = load(folder / "report.json")
    state = load(folder / "state.json")
    f, c, stacks = state["fold"], state["cell"], state["stacks"]
    layers = report["layers"]
    require(
        layers["status"] == "pass" and layers["cells"] == len(stacks) == len(c["CP"]),
        "missing checked projection",
    )
    projected = report["projected"]
    rows = subject[4]
    ids = {r[0] for r in rows}
    thin = {k for k, _, _, w, l in rows if l > w} if thin is None else set(thin)
    allow = set(allow or ())
    require(
        ids == projected.keys() and (thin | allow) <= ids, "unknown or missing part"
    )
    meta = report["material"]
    vertices = {tuple(v): p for v, p in zip(f["V"], f["Vf"], strict=True)}

    if meta.get("spoke_roots"):
        from spoke_fold import register

        register(f, meta, vertices)
    if meta.get("edge_roots"):
        from needle import boundary_roots

        boundary_roots(f, meta, vertices)

    def vertex(v):
        # Intersections such as 131.01999999999998 are serialized at the
        # same precision as the CP. Never select a different nearby face.
        key = tuple(v) if tuple(v) in vertices else tuple(clean(v))
        require(key in vertices, "missing material vertex")
        return vertices[key]

    a, b, d, e = map(vertex, meta["anchors"])
    w, h = meta["body"]
    sx, sy = math.copysign(1, b[0] - a[0]), math.copysign(1, d[1] - a[1])
    local = report.get("frame") == "Body top left, positive right and down"

    def raw(p):
        return [a[0] + sx * p[0], a[1] + sy * p[1]] if local else p

    if meta.get("corner_return"):
        from narrow_flap import corner_frame

        x, y, sx, sy = corner_frame(f, meta)
        a, e = (x, y), (x + w * sx, y + h * sy)
    body = sh.box(*a, *e)
    require(abs(body.area - w * h) < 1e-6, "wrong body frame")
    # A cell can cross the body boundary. Clip the whole polygon, including
    # slivers and partial cells. Selecting a centre point biases small limbs.
    points = c["P"]
    cells = [sh.Polygon([points[j] for j in ring]) for ring in c["CP"]]
    tree = sh.STRtree(cells)

    def region(shape):
        ix = tree.query(shape)
        areas = sh.area(sh.intersection(tree.geometries[ix], shape))
        return _stats(
            [(int(i), float(v)) for i, v in zip(ix, areas) if v > AREA_EPS], stacks
        )

    overall = _stats(list(enumerate(sh.area(cells).tolist())), stacks)
    require(
        abs(overall["paper"] - SIZE**2) < 1e-6
        and overall["peak"] == layers["max_layers"]
        and abs(overall["area"] - layers["coverage_area"]) < 1e-6,
        "layer totals differ",
    )
    trunk = region(body)
    parts = {}
    masks = {}
    for name, side, _, _, _ in rows:
        item = projected[name]
        require(item["side"] == SIDES[side], "part side differs")
        roots = list(map(raw, item["roots"]))
        source = meta["parts"][name]["roots"]
        require(
            all(
                math.dist(p, vertex(v)) < 1e-6
                for p, v in zip(roots, source, strict=True)
            ),
            "part root material differs",
        )
        # These three designers guarantee disjoint outward root spans. Use
        # the mask only as a window. The solver cells supply the real shoulder.
        xs, ys = zip(*roots, *map(raw, item["end"]))
        mask = sh.box(min(xs), min(ys), max(xs), max(ys))
        masks[name] = mask
        part = region(mask)
        require(
            abs(part["area"] - item.get("area", part["area"])) < 1e-6,
            "part area differs",
        )
        parts[name] = dict(part, thin=name in thin, tolerant=name in allow)
    for key in ("paper", "area"):
        require(
            abs(trunk[key] + math.fsum(v[key] for v in parts.values()) - overall[key])
            < 1e-5,
            "part windows do not partition the sheet",
        )

    def peak(keys):
        return max((parts[k]["peak"] for k in keys), default=0)

    def trace(name, stats, shape, advice):
        i = stats["hotspot"]
        return _trace(f, stacks[i], i, cells[i].intersection(shape), name, advice)

    critique = [
        trace(
            None,
            trunk,
            body,
            "根元の重なる位置をずらして再計算する。左右の揃いと部位の間隔も確認する。",
        )
    ]
    candidates = (thin - allow) or (ids - allow)
    if candidates:
        name = max(
            sorted(candidates), key=lambda k: (parts[k]["peak"], parts[k]["mean"])
        )
        if (
            name in report.get("returns", {})
            or report.get("changes", {}).get(name, {}).get("width", 0) < 0
        ):
            advice = "絞りを浅くして再計算する。根元が太くなり、反対側の部位も動く可能性がある。"
        elif name in meta.get("foldbacks", {}):
            advice = "先端の折り戻しを減らして再計算する。部位が目標より長くならないか確認する。"
        else:
            advice = "根元幅と突き出し量を一つずつ変える。層数と使える胴幅を比較する。"
        critique.append(trace(name, parts[name], masks[name], advice))
    return dict(
        overall,
        coverage=overall["area"] / SIZE**2,
        thin_peak=peak(thin),
        fragile_peak=peak(thin - allow),
        body=trunk,
        parts=parts,
        critique=critique,
    )
