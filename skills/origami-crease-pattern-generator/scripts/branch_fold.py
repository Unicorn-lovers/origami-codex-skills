"""Fold sub-flaps first, then wrap one returning pleat around each group.

python3 scripts/branch_fold.py spec.json output --flat-folder-dir PATH
{"forks":[{"at":88,"width":80,"top":{"id":"stem","length":16,"inset":[16,16],
 "tips":[{"id":"a","offset":-14,"width":16,"length":12},
         {"id":"b","offset":14,"width":16,"length":12}]}}],"height":190}

Coordinates use a 400-unit square. 'at' is on the finished trunk. Signed
offsets, optional tip sweeps and both insets run left to right on the page.
A slot can carry top and/or bottom forks of the same root width. Use one
stem length per edge. A companion stem can have only one tip when
another stem forks. Optional 'sides' are compose_parts left/right parts
with 'at' measured from the finished trunk top. 'corners' clips the top
and bottom pairs of trunk corners. Flat states do not certify transitions.
"""

import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path

from compose_parts import foldback, layout, verify_shape
from creative_design import load, save
from dotfold import FLAT_REV, verify_flat
from edge_layers import check_square
from field_design import (
    EPS,
    HALF,
    Graph,
    clean,
    fixed_state,
    require,
    solve,
    value,
)
from field_measure import convex, outline
from shapely import LineString, Polygon, get_parts, union_all


def plan(spec):
    """Invert the two nested accordion maps. A returning interval reverses x."""
    require(
        isinstance(spec, dict) and set(spec) <= {"forks", "height", "sides", "corners"},
        "unknown branch field",
    )
    slots = spec["forks"]
    require(isinstance(slots, list) and 1 <= len(slots) <= 12, "provide fork slots")
    edges = ("top", "bottom")
    names = set()
    depths = dict.fromkeys(edges, 0)
    tips, stems, intervals = [], {}, []
    shift = end = 0
    for slot in sorted(slots, key=lambda s: value(s["at"])):
        require(
            set(slot) <= {"at", "width", *edges} and set(slot).intersection(edges),
            "empty or unknown fork",
        )
        at, half = slot["at"], value(slot["width"]) / 2
        require(half > 0 and at - half > end, "overlapping or marginal roots")
        end = at + half
        u, v = end + shift, end + shift + 2 * half
        intervals.append((slot, u, v))
        shift += 4 * half
        for side in edges:
            if side not in slot:
                continue
            fork = slot[side]
            require(set(fork) == {"id", "length", "inset", "tips"}, "invalid stem")
            name, d = fork["id"], value(fork["length"])
            require(
                isinstance(name, str) and name.strip() and name not in names,
                "duplicate or missing stem id",
            )
            require(d > 0 and depths[side] in (0, d), "use one stem depth per side")
            names.add(name)
            depths[side] = d
            l, r = map(value, fork["inset"])
            require(
                l > 0 and r > 0 and len(fork["tips"]) >= 1,
                "provide positive insets and a tip",
            )
            stems[name] = {
                "material_center": (u + v) / 2,
                "side": side,
                "base": [at - half, end],
                "rim": [at - half + l, end - r],
                "tips": [],
            }
            for tip in fork["tips"]:
                require(
                    set(tip) - {"sweep"} == {"id", "width", "length", "offset"},
                    "invalid tip",
                )
                off = tip["offset"]
                require(
                    type(off) in (int, float) and abs(off) < half, "invalid tip offset"
                )
                width = value(tip["width"])
                require(
                    -half + l < off - width / 2 and off + width / 2 < half - r,
                    "tip crosses a shoulder",
                )
                stems[name]["tips"].append(tip["id"])
                tips.append(
                    {
                        "id": tip["id"],
                        "side": side,
                        "at": (u + v) / 2 - off,
                        "width": width,
                        "length": tip["length"],
                        "sweep": -tip.get("sweep", 0),
                    }
                )
    require(
        any(len(s["tips"]) >= 2 for s in stems.values()), "at least one stem must fork"
    )
    dt, db = depths.values()
    height = value(spec["height"]) + dt + db if "height" in spec else None
    for part in spec.get("sides", []):
        require(part["side"] in ("left", "right"), "use lateral parts only")
        tips.append(dict(part, at=value(part["at"]) + dt))
    graph, meta = layout({"body": [None, height], "parts": tips})
    require(names.isdisjoint(meta["parts"]), "stem and tip share an id")
    x, y = meta["body"]
    w, h = x - shift, y - dt - db
    require(w > end and h > max(dt, db), "insufficient trunk after pleating")
    lines = []
    for _, u, v in intervals:
        for k in u, v:
            lines.append([(k, dt), (k, y - db)])
    for side, edge, root in (("top", 0, dt), ("bottom", y, y - db)):
        d = depths[side]
        if not d:
            continue
        last = bound = 0
        for slot, u, v in intervals:
            if side not in slot:
                require(bound < u, "overlap with passive return")
                lines.extend([[(k, root), (k, edge)] for k in (u, v)])
                bound = v
                continue
            # Due to the returning pleat the left material ray uses the right inset.
            left, right = slot[side]["inset"]
            a, b = u - d * d / right, v + d * d / left
            require(bound < a and b < x, "shoulder rays overlap or exceed the trunk")
            lines.append([(last, root), (u, root)])
            for k, t in ((u, a), (u, u + right), (v, v - left), (v, b)):
                lines.append([(k, root), (t, edge)])
            last, bound = v, b
        lines.append([(last, root), (x, root)])
    cuts = list(map(value, spec.get("corners", [0, 0])))
    require(len(cuts) == 2 and 2 * max(cuts) < min(w, h), "invalid corner span")
    for stem in stems.values():
        k = cuts[edges.index(stem["side"])]
        lo, hi = stem["base"]
        require(k < lo and hi < w - k, "corner hits a stem")
    for t in tips:
        if t["side"] in ("left", "right"):
            a = t["at"] - dt
            require(
                cuts[0] < a - t["width"] / 2 and a + t["width"] / 2 < h - cuts[1],
                "side part hits a shoulder or corner",
            )
    return (
        graph,
        meta,
        tips,
        lines,
        {"stems": stems, "body": [w, h], "depths": depths, "corners": cuts},
    )


def _inverse(sheet, image, patch, face):
    sign = (
        1
        if patch.exterior.is_ccw == Polygon([sheet[i] for i in face]).exterior.is_ccw
        else -1
    )
    j, k = face[:2]
    a, b = image[j]
    dx, dy = image[k][0] - a, image[k][1] - b
    x, y = sheet[j]
    du, dv = sheet[k][0] - x, sheet[k][1] - y

    def inverse(point):
        m, n = point[0] - a, point[1] - b
        u = (m * dx + n * dy) / (dx * dx + dy * dy)
        v = sign * (n * dx - m * dy) / (dx * dx + dy * dy)
        return clean([x + u * du - v * dv, y + u * dv + v * du])

    return inverse


def pull(f, image, lines, *, keep_assignments=False):
    """Intersect in projection, inverse-map each segment on every covering facet."""
    sheet = [clean(p) for p in f["V"]]
    g = Graph()
    for (a, b), mark in zip(f["EV"], f["EA"]):
        g.add(sheet[a], sheet[b], mark if keep_assignments or mark == "B" else "U")
    segments = [LineString(s) for s in lines]
    for face in f["FV"]:
        patch = Polygon([image[i] for i in face])
        inverse = _inverse(sheet, image, patch, face)
        for segment in segments:
            for hit in get_parts(
                patch.intersection(segment).difference(patch.boundary)
            ):
                if hit.length > EPS:
                    g.add(inverse(hit.coords[0]), inverse(hit.coords[-1]))
    return g.fold()


def align(f, refs, expected):
    """Recover the page frame even if the flat solver reflected the model."""
    index = {tuple(clean(p)): i for i, p in enumerate(f["V"])}
    coords = [clean(p) for p in f["Vf"]]
    a, b, c = [coords[index[tuple(clean(p))]] for p in refs]
    (x, y), (u, _), (_, v) = expected
    sx = (b[0] - a[0]) / (u - x)
    sy = (c[1] - a[1]) / (v - y)
    require(abs(abs(sx) - 1) < EPS and abs(abs(sy) - 1) < EPS, "page axes changed")
    return [
        clean((x + (i - a[0]) * round(sx), y + (j - a[1]) * round(sy)))
        for i, j in coords
    ]


def check(f, meta, detail, tips):
    """Verify each material endpoint plus the whole branched silhouette."""
    w, h = detail["body"]
    dt, db = detail["depths"].values()
    a, b = detail["corners"]
    shapes = [
        Polygon(
            [
                (a, 0),
                (w - a, 0),
                (w, a),
                (w, h - b),
                (w - b, h),
                (b, h),
                (0, h - b),
                (0, a),
            ]
        )
    ]
    expected = {}
    for name, stem in detail["stems"].items():
        top = stem["side"] == "top"
        y, z = (0, -dt) if top else (h, h + db)
        l, r = stem["base"]
        p, q = stem["rim"]
        shapes.append(Polygon([(l, y), (r, y), (q, z), (p, z)]))
        for child in stem["tips"]:
            expected[child] = (name, (l + r) / 2, z, -1 if top else 1)
    projected = {}
    refs = []
    for tip in tips:
        name = tip["id"]
        src = meta["parts"][name]
        depth = meta["depths"][tip["side"]]
        length = tip["length"]
        half = tip["width"] / 2
        sweep = tip.get("sweep", 0)
        if name in expected:
            parent, at, z, direction = expected[name]
            slot = detail["stems"][parent]
            mid = slot["material_center"]

            def point(t, r, origin=at + mid - tip["at"], base=z, sign=direction):
                return [origin - t, base + sign * r]
        else:
            parent = None
            left = tip["side"] == "left"

            def point(t, r, on_left=left, at=tip["at"] - dt):
                return [-r if on_left else w + r, at + t]

        roots = [point(t, 0) for t in (half, -half)]
        apex = point(sweep, 2 * length - depth)
        rim = [point(t + (sweep - t) * length / depth, length) for t in (-half, half)]
        shapes.append(Polygon(roots + rim))
        projected[name] = {
            "parent": parent,
            "side": tip["side"],
            "width": tip["width"],
            "length": length,
            "roots": roots,
            "material_tip": apex,
            "end": rim,
        }
        refs.extend(zip([*src["roots"], src["tip"]], [*roots, apex]))
    image = align(f, [p for p, _ in refs[:3]], [q for _, q in refs[:3]])
    folded = {tuple(clean(p)): q for p, q in zip(f["V"], image)}
    require(
        all(math.dist(folded[tuple(clean(p))], q) < EPS for p, q in refs),
        "branch material identity changed",
    )
    actual = outline(dict(f, Vf=image))
    delta = actual.symmetric_difference(union_all(shapes, grid_size=1e-7)).area
    require(delta < EPS, "lost or protruding branch")
    for name, part in projected.items():
        require(
            all(convex(actual, q) for q in part["end"]), f"indistinct branch {name}"
        )
    return image, {
        "projected": projected,
        "outline": list(actual.exterior.coords),
        "silhouette_error_area": delta,
    }


def articulation(spec, f):
    """Recheck all nested projections and expose the finished frame to articulate."""
    _, meta, tips, _, detail = plan(spec)
    image, shape = check(f, meta, detail, tips)
    parts = shape["projected"]
    w, h = detail["body"]
    for name, stem in detail["stems"].items():
        side = stem["side"]
        d = detail["depths"][side]
        y, z = (0, -d) if side == "top" else (h, h + d)
        parts[name] = {
            "parent": None,
            "side": side,
            "length": d,
            "roots": [[x, y] for x in stem["base"]],
            "end": [[x, z] for x in stem["rim"]],
            "width": stem["base"][1] - stem["base"][0],
        }
    flips = [
        Polygon([f["V"][i] for i in face]).exterior.is_ccw
        != Polygon([image[i] for i in face]).exterior.is_ccw
        for face in f["FV"]
    ]
    return dict(f, Vf=image, Ff=flips), parts, [[0, 0], [w, 0], [0, h], [w, h]]


def _split(graph):
    """Pre-node the fan graph so close ray ends cannot overrun the sheet."""
    g = Graph()
    v = graph["vertices_coords"]
    segments = [LineString([v[a], v[b]]) for a, b in graph["edges_vertices"]]
    for edge in get_parts(union_all(segments)):
        p, q = clean(edge.coords[0]), clean(edge.coords[-1])
        g.add(
            p, q, "B" if any(x == y and abs(x) == HALF for x, y in zip(p, q)) else "U"
        )
    return g.fold()


def build(spec, folder, source, *, timeout=30):
    source = verify_flat(source)
    graph, meta, tips, lines, detail = plan(spec)
    folder.mkdir(parents=True, exist_ok=False)
    graph = _split(graph)
    if meta["foldbacks"]:
        long = solve(source, folder, "long", graph, timeout=timeout)
        check_square(long)
        graph = foldback(long["fold"], meta)
    first = solve(source, folder, "tips", graph, timeout=timeout)
    check_square(first)
    f = first["fold"]
    verify_shape(f, meta, tips)
    x, y = meta["body"]
    image = align(f, meta["anchors"][:3], [(0, 0), (x, 0), (0, y)])
    graph = pull(f, image, lines)
    w, h = detail["body"]
    upper, lower = detail["corners"]
    if upper or lower:
        stage = solve(source, folder, "trunk", graph, timeout=timeout)
        check_square(stage)
        raw, _ = check(stage["fold"], meta, dict(detail, corners=[0, 0]), tips)
        clips = []
        for y, dy, k in [(0, 1, upper), (h, -1, lower)]:
            if k:
                clips.extend(
                    [[(x, y + dy * k), (x + dx * k, y)] for x, dx in [(0, 1), (w, -1)]]
                )
        graph = pull(stage["fold"], raw, clips)
    cp, state = fixed_state(graph, folder, source, timeout=timeout)
    layers = check_square(state)
    _, shape = check(state["fold"], meta, detail, tips)
    report = dict(
        design=spec,
        material=meta,
        tree=detail,
        **shape,
        layers=layers,
        cp_sha256=hashlib.sha256(cp.read_bytes()).hexdigest(),
        flat_folder=FLAT_REV,
        motion="unknown",
        physical="unknown",
    )
    save(folder / "report.json", report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--flat-folder-dir", type=Path, required=True)
    args = p.parse_args()
    try:
        report = build(load(args.spec), args.out, args.flat_folder_dir)
        print(json.dumps(report["layers"]))
    except (
        ValueError,
        KeyError,
        OSError,
        TypeError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
