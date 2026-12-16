"""Route half-fans at material corners, keeping the root and tip locations explicit."""

import itertools
from collections import defaultdict

from field_design import EPS, HALF, Graph, clean, require
from narrow_flap import _frame, measure, tangent
from pleated_limb import rails
from shapely import Polygon, box, union_all

AXES = (("top", "bottom"), ("left", "right"))


def edge_stages(spec, meta, first, returns):
    from inset_motion import inserts

    seq = []
    for axis in (first, 1 - first):
        slots = spec["edge_fans"][axis]
        if not slots:
            continue
        limits = [(c - b, c + b) for c, b in slots]
        seq.append((axis, (limits, [meta["depths"][s] for s in AXES[axis]])))
        selected = {
            p["id"]: returns[p["id"]]
            for p in spec["parts"]
            if p["side"] in AXES[axis] and p["id"] in returns
        }
        for k in reversed(range(max(map(len, selected.values()), default=0))):
            seq.append((axis, inserts(spec, meta, selected, axis, k)))
    return seq


def edge_pattern(spec, returns):
    """Construct only the rays that land inside the square, without trimming material."""
    g = Graph()
    names = {}
    boundary = []
    groups = defaultdict(dict)
    depths = dict.fromkeys((*AXES[0], *AXES[1]), 0)
    for p in spec["parts"]:
        j = tangent(p["side"])
        c, b = spec["edge_fans"][j][p["slot"]]
        side = p["side"]
        require(
            depths[side] in (0, p["length"])
            and p["length"] > 0
            and p["width"] == 2 * b,
            "incompatible edge fan",
        )
        depths[side] = p["length"]
        require(side not in groups[j, c], "duplicate corner")
        groups[j, c][side] = p["id"]
    require(returns.keys() <= {p["id"] for p in spec["parts"]}, "missing edge fan")
    require(
        all(1 <= len(v) <= 16 for v in returns.values()), "empty or excessive returns"
    )
    bounds = [[-HALF + depths[a], HALF - depths[b]] for a, b in reversed(AXES)]
    anchors = [line.copy() for line in bounds]
    body = []
    for j, slots in enumerate(spec["edge_fans"]):
        pt = lambda x, y, j=j: clean((x, y) if not j else (y, x))
        lo, hi = bounds[1 - j]
        last = [-HALF, -HALF]
        stop = [-HALF, -HALF]
        edge = [-HALF, HALF]
        span = bounds[j][1] - bounds[j][0]
        require(
            all(u + b < v - r for (u, b), (v, r) in itertools.pairwise(slots)),
            "intersecting edge fans",
        )
        for c, b in slots:
            require(b > 0 and -HALF <= c <= HALF, "off sheet")
            offsets = [returns.get(n, []) for n in groups[j, c].values()]
            require(
                offsets and all(o == offsets[0] for o in offsets), "opposite returns"
            )
            offsets = offsets[0]
            a = offsets[0] if offsets else b
            span -= 4 * b
            for sign in (-1, 1):
                if c == sign * HALF:
                    require(
                        bounds[j][int(sign > 0)] == c, "corner needed by other axis"
                    )
                    span += 2 * b + a
                    anchors[j][int(sign > 0)] = c - sign * (2 * b - a)
                    continue
                x = c + sign * b
                require(-HALF < x < HALF, "root outside sheet")
                g.add(pt(x, lo), pt(x, hi))
            for k, s in enumerate(AXES[j]):
                if not depths[s]:
                    continue
                d = depths[s]
                root = (lo, hi)[k]
                e = edge[k]
                require(s in groups[j, c], "missing opposing tip")
                n = groups[j, c][s]
                roots = []
                for sign in (-1, 1):
                    if c == sign * HALF:
                        if a > b / 2:
                            boundary.append(pt(c, root))
                            roots.append(boundary[-1])
                        else:
                            roots.append(pt(c - sign * (2 * b - 2 * a), root))
                        continue
                    x = c + sign * b
                    outer = x + sign * d * d / b
                    if sign < 0:
                        require(outer > stop[k], "overlapping corner rays")
                        g.add(pt(last[k], root), pt(x, root))
                    else:
                        last[k] = x
                        stop[k] = outer
                        require(outer < HALF, "outside corner")
                    g.add(pt(x, root), pt(c, e))
                    g.add(pt(x, root), pt(outer, e))
                    roots.append(pt(c + sign * (2 * b - a), root))
                require(n not in names, "duplicate tip")
                names[n] = {"tip": pt(c, e), "roots": roots}
            for sign in (-1, 1):
                if c == sign * HALF:
                    continue
                for z in offsets:
                    x, y = c + sign * z, c + sign * (2 * b - z)
                    ends = []
                    for k, side in enumerate(AXES[j]):
                        e = edge[k]
                        if depths[side]:
                            m, n = rails(b, depths[side], z)
                            q = 1 - 2 * k
                            pair = pt(x, e + q * m), pt(y, e + q * n)
                            g.add(*pair)
                        else:
                            pair = pt(x, e), pt(y, e)
                        ends.append(pair)
                    for u, v in zip(*ends):
                        g.add(u, v)
        require(span > EPS, "no body left")
        body.append(round(span, 7))
        for k, side in enumerate(AXES[j]):
            if depths[side] and slots[-1][0] != HALF:
                g.add(pt(last[k], (lo, hi)[k]), pt(HALF, (lo, hi)[k]))
        for x in (-HALF, HALF):
            cuts = sorted({-HALF, lo, hi, HALF})
            for l, h in itertools.pairwise(cuts):
                g.add(pt(x, l), pt(x, h), "B")
    return g.fold(), {
        "edge_roots": boundary,
        "anchors": [clean((x, y)) for y in anchors[1] for x in anchors[0]],
        "depths": depths,
        "parts": names,
        "body": body,
    }


def edge_verify(f, meta, spec, returns):
    _, vertices, poly = _frame(f, meta, meta["body"])
    measured = measure(poly, meta["body"], spec["parts"], meta["parts"], vertices)
    shapes = [box(0, 0, *meta["body"])]
    for p in spec["parts"]:
        k = p["id"]
        j = tangent(p["side"])
        c, b = spec["edge_fans"][j][p["slot"]]
        a = returns.get(k, [b])[0]
        m = measured[k]
        require(
            abs(m["at"] - p["at"]) < EPS
            and abs(m["width"] - a * (1 if abs(c) == HALF else 2)) < EPS,
            "unexpected foot",
        )
        tip = m["material_tip"]
        x = tip[j]
        want = p["at"] + (a / 2 if c == -HALF else -a / 2 if c == HALF else 0)
        require(
            abs(x - want) < EPS and m["end"][0] == tip == m["end"][1], "incorrect tip"
        )
        root = m["roots"][0][1 - j]
        y = tip[1 - j] + (root - tip[1 - j]) * a / b
        l, r = sorted(v[j] for v in m["roots"])
        verts = [(l, root), (r, root), (r, y), (x, tip[1 - j]), (l, y)]
        shapes.append(Polygon([v if j == 0 else v[::-1] for v in verts]))
    delta = poly.symmetric_difference(union_all(shapes, grid_size=1e-7)).area
    require(delta < EPS, "unexpected outline")
    return measured, list(poly.exterior.coords), delta


def edge_offsets(b, a):
    """A corner packet turns every a units rather than every 2a for a full fan."""
    require(
        a <= b and a > 0 and b <= 17 * a + EPS, "corner pitch requires 1 to 17 widths"
    )
    return [round(k * a, 7) for k in range(1, 17) if k * a < b - 1e-7]


def edge_slots(parts, returns, edges):
    """Recover raw strip centres from folded feet. Edges maps tip ids to -1 or +1."""
    spec = {"parts": [dict(p) for p in parts], "edge_fans": [[], []]}
    for j, axis in enumerate(AXES):
        slots = spec["edge_fans"][j]
        used = defaultdict(list)
        for p in spec["parts"]:
            if p["side"] in axis:
                used[p["at"]].append(p)
        xmin = -HALF + max(
            (p["length"] for p in parts if p["side"] == AXES[1 - j][0]), default=0
        )
        for x, members in sorted(used.items()):
            side = {edges[p["id"]] for p in members if p["id"] in edges}
            require(side <= {-1, 1} and len(side) <= 1, "inconsistent corner group")
            b = members[0]["width"] / 2
            c = next(iter(side)) * HALF if side else round(xmin + x + 2 * b, 7)
            for p in members:
                p["slot"] = len(slots)
            slots.append([c, b])
            if side:
                offsets = returns.get(members[0]["id"], [])
                require(
                    not offsets or offsets == edge_offsets(b, offsets[0]),
                    "incorrect edge returns",
                )
                xmin += 2 * b - (offsets[0] if offsets else b)
            else:
                xmin += 4 * b
    return spec


def boundary_roots(f, meta, vertices):
    """Recover an exact material endpoint inside a merged boundary segment.

    The mesher drops degree-two collinear boundary vertices. Interpolate
    solely between the ends of the actual uncut boundary edge.
    """
    for root in meta["edge_roots"]:
        key = tuple(clean(root))
        if key in vertices:
            continue
        matches = []
        for (i, j), mark in zip(f["EV"], f["EA"], strict=True):
            if mark != "B":
                continue
            p, q = f["V"][i], f["V"][j]
            axis = int(p[0] == q[0])
            if not (
                p[1 - axis] == q[1 - axis] == key[1 - axis]
                and abs(key[1 - axis]) == HALF
            ):
                continue
            t = (key[axis] - p[axis]) / (q[axis] - p[axis])
            if 0 < t < 1:
                a, b = vertices[tuple(clean(p))], vertices[tuple(clean(q))]
                matches.append(clean([x + t * (y - x) for x, y in zip(a, b)]))
        require(len(matches) == 1, "missing or ambiguous boundary support")
        vertices[key] = matches[0]


def drills(case):
    """Propose independent exercises for the selected work's missed dimensions."""
    rows = case["subject"][4]
    chosen = case["best"]
    if chosen is None:
        return [
            {
                "cause": "no verified path",
                "steps": sorted({r.get("stage", "selection") for r in case["trials"]}),
            }
        ]
    r = case["trials"][chosen]
    details = {v["name"]: v for v in r["part_details"]}
    result = []
    sides = set()
    for n, side, t, w, l in rows:
        if l < 2 * w or n in r["retained_long"]:
            continue
        sides.add(side in "LR")
        errors = details[n]["errors"]
        cause = [
            k for k, v in errors.items() if v > (0.08 if k == "position" else 0.25)
        ]
        ratio = next((q for q in (2, 4, 8, 16) if q >= l / w), 16)
        result.append(
            {
                "tip": n,
                "cause": cause or ["aspect"],
                "layout": "corner" if min(t, 1 - t) < 0.2 else "interior",
                "ratio": ratio,
            }
        )
    if len(sides) > 1:
        result.append(
            {
                "cause": ["crossing"],
                "layout": "fork" if case.get("requested_groups") else "cross",
                "ratio": 2,
            }
        )
    return result


def practice(ratio, layout="corner", depth=32):
    """Build comparable planning briefs with identical tip length and width.

    These are synthetic tests of reach, independent of named-work evaluation.
    A corner uses width a after each return. An interior tip has two flanks
    and must return them separately at half that pitch.
    """
    require(
        layout in ("corner", "cross", "interior", "fork")
        and 0 < depth <= 48
        and 1 <= ratio <= 16,
        "invalid practice parameters",
    )
    a = depth / ratio
    require(abs(a - round(a, 5)) < 1e-8, "use a terminating pitch")
    a = round(a, 5)
    pairs = [("先端", 0, -1)]
    if layout == "interior":
        pairs = [("先端", 0, 0)]
    elif layout in ("cross", "fork"):
        pairs.append(("脇の先端", 1, 1))
        if layout == "fork":
            pairs.extend([("内枝", 0, 0), ("脇の内枝", 1, 0)])
    body = [400.0, 400.0]
    sides = ["top", "right"]
    for axis in {i for _, i, _ in pairs}:
        body[1 - axis] -= depth
    for _, axis, edge in pairs:
        body[axis] -= 2 * depth - a if edge else 4 * depth
    edges = {}
    parts = []
    rows = []
    returns = {}
    for name, i, edge in pairs:
        at = (a / 2 if edge < 0 else body[i] - a / 2) if edge else body[i] / 2
        if edge:
            edges[name] = edge
            pitches = edge_offsets(depth, a)
        else:
            pitches = [
                round(a * (k + 0.5), 7)
                for k in range(16)
                if a * (k + 0.5) < depth - EPS
            ]
        if pitches:
            returns[name] = pitches
        parts.append(
            {
                "id": name,
                "side": sides[i],
                "at": at,
                "width": depth * 2,
                "length": depth,
            }
        )
        rows.append([name, sides[i][0].upper(), at / body[i], a, depth])
    spec = edge_slots(parts, returns, edges) if edges else {"parts": parts}
    item = {
        "spec": spec,
        "first": 0,
        "insets": returns,
        "tuck": {},
        "rails": [],
        "body": body,
    }
    brief = {
        "subject": ["練習", "細長いカド", *body, rows],
        "profile": {k: [[0, 18]] for k, *_ in rows},
        "arch": ["y", -12],
        "branches": [["先端", "内枝"], ["脇の先端", "脇の内枝"]]
        if layout == "fork"
        else [],
    }
    return item, brief


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    from creative_design import save
    from dotfold import verify_flat
    from reachable_design import make

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    cli.add_argument("--flat-folder-dir", type=Path, required=True)
    cli.add_argument("--ratio", type=float, default=2)
    cli.add_argument("--depth", type=int, default=32)
    cli.add_argument(
        "--layout", choices=("corner", "cross", "interior", "fork"), default="corner"
    )
    args = cli.parse_args()
    item, brief = practice(args.ratio, args.layout, args.depth)
    row = make(item, brief, args.out, verify_flat(args.flat_folder_dir), timeout=30)
    save(args.out / "brief.json", brief)
    print(row["status"], row.get("reason"), row.get("parts"), row.get("max_layers"))
