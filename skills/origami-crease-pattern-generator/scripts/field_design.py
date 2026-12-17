"""Design projections on a square with alternating pleats and paired fans at its edges."""

import argparse
import json
import math
import subprocess
from itertools import combinations, pairwise
from pathlib import Path

from creative_design import load, save
from creative_exact import audit_exact, parse_exact
from dotfold import FLAT_REV, flat_source

SIZE = 400
HALF = SIZE // 2
EPS = 1e-6


def require(condition, message):
    if not condition:
        raise ValueError(message)


def value(x):
    require(
        type(x) in (int, float) and math.isfinite(x) and 0 <= x <= SIZE,
        "coordinate outside design range",
    )
    return x


def axis(rows, start, end, depths, requested=None):
    """Invert the folded midpoints of the returning intervals into sheet coordinates."""
    require(0 < len(rows) <= 20, "use 1 to 20 intervals per axis")
    widths = []
    for mid, low, high in rows:
        value(mid)
        active = [2 * d for d, part in zip(depths, (low, high)) if part is not None]
        require(
            not active or min(active) == max(active) > 0,
            "shared interval must fit both margins",
        )
        widths.append(active[0] if active else 0)
    return interval_cuts(rows, start, end, widths, requested)


def interval_cuts(rows, start, end, widths, requested=None):
    """Map explicitly sized returning intervals back to the uncreased paper."""
    require(len(rows) == len(widths) <= 20, "provide up to 20 interval widths")
    widths = list(widths)
    projected = end - start - 2 * sum(widths)
    if 0 in widths:
        require(
            widths.count(0) == 1 and requested is not None,
            "one free interval requires a body dimension",
        )
        widths[widths.index(0)] = (projected - value(requested)) / 2
        projected = requested
    require(
        projected > 0 and (requested is None or projected == value(requested)),
        "insufficient span or wrong body dimension",
    )
    cuts = [start]
    shift = 0
    for (mid, _, _), width in zip(rows, widths):
        lo = mid - width / 2
        hi = mid + width / 2
        require(width > 0 and 0 <= lo < hi <= projected, "return fold leaves the body")
        cuts.extend([start + shift + hi, start + shift + hi + width])
        shift += 2 * width
    cuts.append(end)
    require(all(a < b for a, b in pairwise(cuts)), "overlapping or reversed folds")
    return cuts, projected


class Graph:
    def __init__(self):
        self.index = {}
        self.edges = []
        self.assignments = []

    def add(self, p, q, m="U"):
        require(p != q, "collapsed crease")
        self.edges.append(
            [self.index.setdefault(tuple(t), len(self.index)) for t in (p, q)]
        )
        self.assignments.append(m)

    def fold(self):
        return {
            "file_spec": 1.1,
            "frame_classes": ["creasePattern"],
            "vertices_coords": list(self.index),
            "edges_vertices": self.edges,
            "edges_assignment": self.assignments,
        }


def geometry(design):
    l, r, t, b = map(value, design["margins"])
    x, w = axis(design["x"], l - HALF, HALF - r, (t, b), design.get("body_width"))
    y, h = axis(design["y"], t - HALF, HALF - b, (l, r), design.get("body_height"))
    return fan_grid(design, x, y, w, h, equal_depth_fan)


def equal_depth_fan(u, v, d, m):
    require(0 < value(m) < 2, "slope must be strictly between 0 and 2")
    return u + d * m, u - d / m, v + d / (2 - m)


def fan_grid(design, x, y, w, h, fan):
    """Connect the shared pleats and boundary fans on one uncut square."""
    graph = Graph()
    parts = {}

    def draw(a, other, rows, vertical):
        def point(x, y):
            return (x, y) if vertical else (y, x)

        for k in a[1:-1]:
            graph.add(point(k, other[0]), point(k, other[-1]))
        for col, edge, root in [(1, -HALF, other[0]), (2, HALF, other[-1])]:
            d = abs(edge - root)
            if d == 0:
                continue
            last = -HALF
            reached = -HALF
            for j, row in enumerate(rows):
                u, v = a[2 * j + 1 : 2 * j + 3]
                if row[col] is None:
                    require(reached < u, "side rays cross a passive crease")
                    for k in (u, v):
                        graph.add(point(k, root), point(k, edge))
                    reached = v
                    continue
                name, m = row[col]
                require(
                    isinstance(name, str) and name.strip() and name not in parts,
                    "part names must be unique",
                )
                tip, left, right = fan(u, v, d, m)
                require(
                    reached < left and right < HALF,
                    "fan rays exceed free margin, reduce tilt or move roots",
                )
                reached = right
                graph.add(point(last, root), point(u, root))
                last = v
                for k, stop in [(u, left), (u, tip), (v, tip), (v, right)]:
                    graph.add(point(k, root), point(stop, edge))
                parts[name] = {
                    "tip": point(tip, edge),
                    "roots": [point(k, root) for k in (u, v)],
                }
            graph.add(point(last, root), point(HALF, root))

    draw(x, y, design["x"], True)
    draw(y, x, design["y"], False)
    for side in (-HALF, HALF):
        graph.add((-HALF, side), (HALF, side), "B")
    for side in (-HALF, HALF):
        graph.add((side, -HALF), (side, HALF), "B")
    return graph.fold(), {
        "parts": parts,
        "body": [w, h],
        "anchors": [clean([x[i], y[j]]) for j in (0, -1) for i in (0, -1)],
    }


def clean(p):
    q = [round(v, 7) for v in p]
    if not math.dist(p, q) < 1e-8:
        # A through-crease can hit an exact eighth decimal after an
        # oblique return. Require a correspondingly tighter residual.
        q = [round(v, 8) for v in p]
        require(math.dist(p, q) < 1e-9, "numeric intersection requires more precision")
    return q


def corners(f, anchors, amounts):
    """Pull back diagonals restricted to the four trunk corners through every folded face."""
    v = [clean(p) for p in f["V"]]
    vf = [clean(p) for p in f["Vf"]]
    g = Graph()
    for i, (a, b) in enumerate(f["EV"]):
        g.add(v[a], v[b], "B" if f["EA"][i] == "B" else "U")
    tl, tr, bl, br = [vf[v.index(p)] for p in anchors]
    require(
        tl[1] == tr[1] and tl[0] == bl[0] and br == [tr[0], bl[1]],
        "unresolved body alignment",
    )
    for (x, y), length in zip((tl, tr, bl, br), amounts[:1] * 2 + amounts[1:] * 2):
        if not value(length):
            continue
        require(
            2 * length < min(math.dist(tl, tr), math.dist(tl, bl)),
            "corner folds overlap",
        )
        for face in f["FV"]:
            ds = []
            for i in face:
                u, z = vf[i]
                dx = (u - x) * (1 if x == min(tl[0], tr[0]) else -1)
                dy = (z - y) * (1 if y == min(tl[1], bl[1]) else -1)
                ds.append((dx, dy, dx + dy - length))
            if min(d[2] for d in ds) >= -EPS or max(d[2] for d in ds) <= EPS:
                continue
            hits = []
            for j, i in enumerate(face):
                p, q = ds[j - 1], ds[j]
                if abs(q[2]) <= EPS or p[2] * q[2] < 0 and abs(p[2]) > EPS:
                    t = 0 if abs(q[2]) <= EPS else q[2] / (q[2] - p[2])
                    if all(q[k] * (1 - t) + p[k] * t >= -EPS for k in (0, 1)):
                        hits.append(
                            clean(
                                [
                                    a * (1 - t) + b * t
                                    for a, b in zip(v[i], v[face[j - 1]])
                                ]
                            )
                        )
            if hits:
                require(len(hits) == 2, "corner fold crosses another region")
                g.add(*hits)
    return g.fold()


def rows(f):
    for (a, b), m in zip(f["EV"], f["EA"]):
        yield ({"B": 1, "M": 2, "V": 3}[m], *clean(f["V"][a]), *clean(f["V"][b]))


def signature(lines):
    return sorted((m, *sorted(((x, y), (u, v)))) for m, x, y, u, v in lines)


def solve(src, folder, key, graph, *, timeout=60, fine=False):
    initial = folder / (key + ".fold")
    result = folder / (key + ".json")
    save(initial, graph)
    subprocess.run(
        [
            "node",
            str(Path(__file__).with_name("field_layers.mjs")),
            str(src),
            str(initial),
            str(result),
            *(["fine"] if fine else []),
        ],
        check=True,
        timeout=timeout,
    )
    state = load(result)
    check_isometry(state["fold"])
    return state


def check_isometry(f):
    # An order witness for numerically damaged faces cannot validate a shape.
    for face in f["FV"]:
        for a, b in combinations(face, 2):
            before = math.dist(f["V"][a], f["V"][b])
            after = math.dist(f["Vf"][a], f["Vf"][b])
            require(abs(before - after) < 1e-6, "solver projection distorted a face")


def build(design, folder, source, *, timeout=60):
    unassigned, meta = geometry(design)
    lengths = design["corners"]
    require(
        isinstance(lengths, list) and len(lengths) == 2,
        "provide front and rear corner depths",
    )
    folder.mkdir(parents=True, exist_ok=False)
    if any(lengths):
        base = solve(source, folder, "base", unassigned, timeout=timeout)
        unassigned = corners(base["fold"], meta["anchors"], lengths)
    cp, verified = fixed_state(unassigned, folder, source, timeout=timeout)
    from field_measure import measure

    report = measure(cp, meta, verified)
    save(folder / "report.json", dict(report, flat_folder=FLAT_REV, design=design))
    return report


def fixed_state(unassigned, folder, source, *, timeout, fine=False):
    """Require local validity and a second solver witness with every crease fixed."""
    state = solve(source, folder, "search", unassigned, timeout=timeout, fine=fine)
    lines = list(rows(state["fold"]))
    cp = folder / "candidate.cp"
    cp.write_text(
        "".join(
            " ".join(str(int(x)) if int(x) == x else str(x) for x in row) + "\n"
            for row in lines
        )
    )
    audit = audit_exact(parse_exact(cp))
    save(folder / "local.json", audit)
    require(
        audit["interior_vertex_status"] == "pass",
        "local gate unresolved, see local.json",
    )
    fixed = Graph()
    for m, x, y, u, v in lines:
        fixed.add((x, y), (u, v), " BMV"[m])
    verified = solve(source, folder, "state", fixed.fold(), timeout=timeout, fine=fine)
    require(
        signature(rows(verified["fold"])) == signature(lines),
        "fixed solution changed CP",
    )
    return cp, verified


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("recipe", type=Path)
    a.add_argument("variant")
    a.add_argument("out", type=Path)
    a.add_argument("--flat-folder-dir", type=Path, required=True)
    args = a.parse_args()
    try:
        source = flat_source(args.out.parent, args.flat_folder_dir)
        result = build(load(args.recipe)[args.variant], args.out, source)
        print(json.dumps(result["summary"], ensure_ascii=False))
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        IndexError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        a.error(str(exc))


if __name__ == "__main__":
    main()
