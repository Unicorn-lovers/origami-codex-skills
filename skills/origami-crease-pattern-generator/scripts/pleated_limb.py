"""Route a pair of pleats through the diagonal rays of each flap, on the original sheet."""

import hashlib
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from compose_parts import foldback, layout
from creative_design import save
from dotfold import FLAT_REV, verify_flat
from edge_layers import check_square
from field_design import EPS, HALF, Graph, clean, fixed_state, require, solve
from narrow_flap import _frame, measure, tangent
from shapely import Polygon, box, union_all


def rails(b, d, a):
    """Distances from the paper edge at the two intersections of a reflected rail."""
    require(0 < a < b and d * d > b * (b - a), "rail would leave the sheet")
    return clean([a * d / b, d - b * (b - a) / d])


def pattern(spec, returns):
    """Use the actual material centre; equal intervals at opposite edges are coupled."""
    flat, meta = layout(spec)
    graph = Graph()
    for (i, j), mark in zip(
        flat["edges_vertices"], flat["edges_assignment"], strict=True
    ):
        graph.add(flat["vertices_coords"][i], flat["vertices_coords"][j], mark)
    groups = defaultdict(list)
    for p in spec["parts"]:
        groups[tangent(p["side"]), p["at"], p["width"]].append(p)
    require(returns.keys() <= meta["parts"].keys(), "missing limb")
    for (axis, _, w), group in groups.items():
        if not any(p["id"] in returns for p in group):
            continue
        require(
            all(p.get("sweep", 0) == 0 for p in group), "a pleated limb must be centred"
        )
        b = w / 2
        require(all(p["id"] in returns for p in group), "missing opposite return")
        offsets = returns[group[0]["id"]]
        require(
            1 <= len(offsets) <= 16
            and offsets == sorted(set(offsets))
            and all(returns.get(p["id"]) == offsets for p in group),
            "opposite or unordered returns",
        )
        tip = meta["parts"][group[0]["id"]]["tip"]
        center = tip[axis]

        def point(x, y, axis=axis, center=center):
            return clean((center + x, y) if axis == 0 else (y, center + x))

        for sign in (-1, 1):
            for a in offsets:
                x, y = sign * a, sign * (2 * b - a)
                ends = [[point(x, j * HALF), point(y, j * HALF)] for j in (-1, 1)]
                for p in group:
                    part = meta["parts"][p["id"]]
                    d = meta["depths"][p["side"]]
                    e = part["tip"][1 - axis]
                    s = 1 if e < 0 else -1
                    at, outer = rails(b, d, a)
                    u, v = point(x, e + s * at), point(y, e + s * outer)
                    graph.add(u, v)
                    ends[int(e > 0)] = [u, v]
                    if a == offsets[0]:
                        part["roots"][int(sign > 0)] = point(y, e + s * d)
                for u, v in zip(*ends):
                    graph.add(u, v)
    return graph.fold(), meta


def verify(f, meta, spec, returns):
    _, vertices, poly = _frame(f, meta, meta["body"])
    measured = measure(poly, meta["body"], spec["parts"], meta["parts"], vertices)
    shapes = [box(0, 0, *meta["body"])]
    for p in spec["parts"]:
        name = p["id"]
        m = measured[name]
        a = returns[name][0] if name in returns else p["width"] / 2
        require(
            abs(m["at"] - p["at"]) < EPS and abs(m["width"] - 2 * a) < EPS, "wrong foot"
        )
        t = tangent(p["side"])
        d = meta["depths"][p["side"]]
        reach = p["length"]
        base = m["roots"][0][1 - t]
        s = -1 if p["side"] in ("top", "left") else 1

        def pt(offset, l, p=p, t=t, base=base, s=s):
            q = [p["at"] + offset, base + s * l]
            return q if t == 0 else q[::-1]

        require(
            all(
                abs(x - y) < EPS
                for x, y in zip(m["material_tip"], pt(0, 2 * reach - d))
            ),
            "tip material moved",
        )
        # The visible upper region is a triangle, capped laterally by the two rails.
        shoulder = d * (1 - 2 * a / p["width"])
        end = min(a, p["width"] / 2 * (1 - reach / d))
        pieces = [pt(-a, 0), pt(a, 0)]
        if shoulder > EPS and shoulder < reach:
            pieces.append(pt(a, shoulder))
        pieces.extend([pt(end, reach), pt(-end, reach)])
        if shoulder > EPS and shoulder < reach:
            pieces.append(pt(-a, shoulder))
        shapes.append(Polygon(pieces))
    delta = poly.symmetric_difference(union_all(shapes, grid_size=1e-7)).area
    require(delta < EPS, "excess paper outside the intended shoulder")
    return measured, list(poly.exterior.coords), delta


def build(spec, returns, folder, source, *, timeout=12):
    source = verify_flat(source)
    folder = Path(folder)
    graph, meta = pattern(spec, returns)
    folder.mkdir(parents=True)
    if meta["foldbacks"]:
        stage = solve(source, folder, "base", graph, timeout=timeout, fine=True)
        check_square(stage)
        graph = foldback(stage["fold"], meta)
    cp, state = fixed_state(graph, folder, source, timeout=timeout, fine=True)
    layers = check_square(state)
    projected, outline, delta = verify(state["fold"], meta, spec, returns)
    report = {
        "source_design": spec,
        "material": meta,
        "body": meta["body"],
        "projected": projected,
        "outline": outline,
        "layers": layers,
        "silhouette_error_area": delta,
        "returns": returns,
        "frame": "Body top left, positive right and down",
        "cp_sha256": hashlib.sha256(cp.read_bytes()).hexdigest(),
        "flat_folder": FLAT_REV,
        "motion": "unknown",
        "physical": "unknown",
    }
    save(folder / "report.json", report)
    return report


@lru_cache(maxsize=12000)
def candidates(span, depths):
    """Feasible half-widths and pleat counts on a quarter-unit lattice."""
    b = span / 2
    lo = max(max((d * d - b * b) / (2 * b), b - d * d / b) for d in depths)
    result = []
    for n in range(1, 4):
        for i in range(
            max(4, int(max(lo, b / (2 * n + 1)) * 8 - 0.001)), int(b * 8) + 1
        ):
            a = i / 8
            if a * (2 * n - 1) >= b:
                break
            if a < lo or a * (2 * n + 1) < b:
                continue
            # 1e-6 lattice, with integer arithmetic to rule out a repeating slope.
            h = int(span * 4)
            if any(
                (i * int(d * 8) * 125000) % h or (h * (h - i) * 125000) % int(d * 8)
                for d in depths
            ):
                continue
            result.append((2 * a, n))
    return tuple(result)


@lru_cache(maxsize=30000)
def match(w, depths, targets):
    """Choose internal returns only when the gain pays for more stacked paper."""
    from flap_design import deviation

    def cost(width):
        return sum(deviation(width, t) for t in targets)

    base = cost(w)
    if w < 1.19 * min(targets):
        return base, ()
    options = candidates(w, depths)
    if not options:
        return base, ()
    v, n = min(options, key=lambda opt: cost(opt[0]) + 0.22 * opt[1])
    c = cost(v) + 0.22 * n
    if base <= c:
        return base, ()
    return c, tuple((2 * i + 1) * v / 2 for i in range(n))


def choose(spec, subject):
    goals = {p[0]: p[3] for p in subject[-1]}
    slots = defaultdict(list)
    depth = defaultdict(float)
    for p in spec["parts"]:
        slots[tangent(p["side"]), p["at"], p["width"]].append(p)
        depth[p["side"]] = max(p["length"], depth[p["side"]])
    result = {}
    for (_, _, w), members in slots.items():
        _, rails_ = match(
            w,
            tuple(depth[p["side"]] for p in members),
            tuple(goals[p["id"]] for p in members),
        )
        if rails_:
            for p in members:
                result[p["id"]] = list(rails_)
    return result
