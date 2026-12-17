"""Return a doubled wing locally on rays from its tip to the folded ridge."""

import math

import numpy as np
from field_design import Graph, clean, require
from narrow_flap import _frame, measure, tangent
from shapely import Polygon, box, union_all

# slope relative to the axis of the projection; rational endpoints help
# preserve exact incidences when the CP is exported as decimal coordinates.
RAYS = {2: [0.25, 0.6], 2.5: [0.2, 0.6], 4: [0.125, 1 / 3, 9 / 16, 0.8]}


def _narrow(g, pt, d, side, lip, slope):
    """Trace a ray on both sides of a previously returned ridge."""

    def line(x, y, a, b):
        if abs(x - a) + abs(y - b) > 1e-7:
            g.add(pt(side * x, y), pt(side * a, b))

    # In the flattened half-wing let u measure transverse paper and v
    # distance from the tip. The two preimages of the ray are u = s*v
    # and u = 2*lip - s*v. Clip each at u=v, u+v=2*d and the ridge.
    for u, m in [(0, slope), (2 * lip, -slope)]:
        start = u / (1 - m)
        stop = lip / slope
        elbow = min(stop, (2 * d - u) / (1 + m))
        if start > d + 1e-7:
            # The second branch meets the ridge behind the shoulder.
            # There is no image of this segment on the diagonal margin.
            seam = (d - u) / m
            line(d, seam, lip, stop)
            line(d, seam, 2 * d - lip, stop)
            continue
        line(start, start, lip, stop)
        line(start, start, elbow, u + m * elbow)
        if stop > d:
            line(2 * d - u - m * d, d, 2 * d - u - m * elbow, 2 * d - elbow)
            line(2 * d - u - m * d, d, 2 * d - lip, stop)


def _oblique(g, pt, d, b, side, lip, slope):
    """Invert the central strip, reflected edge and doubly folded outside."""

    def line(x, y, a, c):
        if abs(a - x) + abs(c - y) > 1e-7:
            g.add(pt(side * x, y), pt(side * a, c))

    # u is distance from the centre, v from the tip in the flat chart.
    # Reflect y=x*d/b to map the middle chart back to the margin.
    A = (b * b - d * d) / (b * b + d * d)
    B = 2 * b * d / (b * b + d * d)
    stop = lip / slope
    for intercept, m in [(0, slope), (2 * lip, -slope)]:
        start = intercept / (b / d - m)
        if start > d + 1e-7:
            seam = (b - intercept) / m
            line(b, seam, lip, stop)
            line(b, seam, 2 * b - lip, stop)
            continue
        elbow = min(stop, (b * b + d * d - b * intercept) / (d + b * m))
        u = intercept + m * elbow
        x0 = b * start / d
        line(x0, start, lip, stop)
        line(x0, start, A * u + B * elbow, B * u - A * elbow)
        if stop > d:
            foot = 2 * b - intercept - m * d
            line(foot, d, 2 * b - u, 2 * d - elbow)
            line(foot, d, 2 * b - lip, stop)


def pattern(spec, returns):
    from needle import edge_pattern
    from pleated_limb import pattern as plain

    raw = {k: v for k, v in spec.items() if k not in ("spokes", "flanks")}
    graph, meta = (edge_pattern if "edge_fans" in raw else plain)(raw, returns)
    g = Graph()
    for (i, j), m in zip(
        graph["edges_vertices"], graph["edges_assignment"], strict=True
    ):
        g.add(graph["vertices_coords"][i], graph["vertices_coords"][j], m)
    flanks = spec.get("flanks", {})
    require(flanks.keys() <= spec["spokes"].keys(), "missing paired slope")
    ribs = []
    anchors = []
    for p in spec["parts"]:
        k = p["id"]
        if k not in spec["spokes"]:
            continue
        axis = tangent(p["side"])
        tip = meta["parts"][k]["tip"]
        c = tip[axis]
        d = p["length"]
        b = p["width"] / 2
        e = tip[1 - axis]
        sign = 1 if e < 0 else -1
        require(
            0.5 * d <= b <= d
            and abs(c) < 200
            and (
                k not in returns
                or (len(returns[k]) == 1 and b / 2 <= returns[k][0] < b)
            ),
            "need a free ridge with at most one return",
        )
        slopes = spec["spokes"][k]
        require(
            slopes
            and list(slopes) == sorted(set(slopes))
            # A narrow unreturned margin projects past the central
            # axis at its outer end. Keep this paper within the taper.
            and (d * d - b * b) / (2 * b * d) < slopes[0] <= slopes[-1] < b / d,
            "invalid spoke fan",
        )

        # The ridge reverses the transverse axis. The negative
        # material half controls the positive projected shoulder.
        plus = flanks.get(k, slopes[0])
        if k in flanks:
            require(
                len(slopes) == 1
                and k not in returns
                and (d * d - b * b) / (2 * b * d) < plus < b / d,
                "invalid independent flank",
            )

        def pt(u, v, c=c, e=e, sign=sign, axis=axis):
            q = [c + u, e + sign * v]
            return clean(q[::-1] if axis else q)

        lip = returns[k][0] if k in returns else b
        runs = [round(lip / s, 7) for s in slopes]
        require(all(lip < v <= 400 - d for v in runs), "spoke leaves the free ridge")
        extra = round(lip / plus, 7)
        require(lip < extra <= 400 - d, "flank leaves the free ridge")
        for side in (-1, 1):
            for v in [extra] if side < 0 and k in flanks else runs:
                if b != d and lip < b:
                    _oblique(g, pt, d, b, side, lip, lip / v)
                    continue
                if b != d:
                    slope = b / v
                    g.add(pt(0, 0), pt(side * b, v))
                    t = (d * d + b * b) / (d + b * slope)
                    elbow = pt(side * (2 * b - slope * t), 2 * d - t)
                    g.add(pt(0, 0), elbow)
                    foot = pt(side * (2 * b - d * slope), d)
                    g.add(elbow, foot)
                    g.add(foot, pt(side * b, v))
                    continue
                if lip < d:
                    _narrow(g, pt, d, side, lip, lip / v)
                    continue
                g.add(pt(0, 0), pt(side * d, v))
                u = 2 * d * v / (v + d)
                elbow = pt(side * u, 2 * d - u)
                g.add(pt(0, 0), elbow)
                foot = pt(side * (2 * d - d * d / v), d)
                g.add(elbow, foot)
                g.add(foot, pt(side * d, v))
        roots = [pt(-d * plus, d), pt(d * slopes[0], d)]
        anchors.extend(roots)
        meta["parts"][k]["roots"] = roots
        ribs.append(
            {"name": k, "axis": axis, "c": c, "b": b, "e": e, "runs": runs, "lip": lip}
        )
        if k in flanks:
            ribs[-1]["positive_run"] = extra
        if b != d:
            ribs[-1]["depth"] = d
    require(len(ribs) == len(spec["spokes"]), "unknown spoke")
    meta.update(spoke_roots=anchors, ribs=ribs)
    return g.fold(), meta


def register(f, meta, vertices):
    """A root on a straight crease may have no vertex after simplification."""
    for root in meta["spoke_roots"]:
        key = tuple(clean(root))
        if key in vertices:
            continue
        candidates = []
        for (i, j), m in zip(f["EV"], f["EA"], strict=True):
            if m == "B":
                continue
            a, b = [np.array(clean(f["V"][k])) for k in (i, j)]
            v = b - a
            t = (key - a) @ v / (v @ v)
            if 0 < t < 1 and np.max(abs(a + t * v - key)) < 1e-8:
                x, y = (np.array(vertices[tuple(q)]) for q in (a, b))
                candidates.append(clean((x + (y - x) * t).tolist()))
        require(len(candidates) == 1, "ambiguous material spoke")
        vertices[key] = candidates[0]


def confirm(f, meta, spec, returns):
    _, vertices, poly = _frame(f, meta, meta["body"])
    measured = measure(poly, meta["body"], spec["parts"], meta["parts"], vertices)
    shapes = [box(0, 0, *meta["body"])]
    for p in spec["parts"]:
        name = p["id"]
        axis = tangent(p["side"])
        m = measured[name]
        d = p["length"]
        a = returns.get(name, [p["width"] / 2])[0]
        corner = abs(meta["parts"][name]["tip"][axis]) == 200
        slope = spec["spokes"].get(name)
        center = p["at"]
        width = a * (1 if corner else 2)
        if slope:
            plus = spec.get("flanks", {}).get(name, slope[0])
            width = d * (plus + slope[0])
            center += d * (plus - slope[0]) / 2
        require(
            abs(center - m["at"]) < 1e-6 and abs(width - m["width"]) < 1e-6,
            "spoke support changed",
        )
        tip = m["material_tip"]
        u, v = m["roots"]
        if slope or (not corner and abs(a - p["width"] / 2) < 1e-9):
            require(abs(tip[axis] - p["at"]) < 1e-6, "off-axis spoke tip")
            shapes.append(Polygon([u, v, tip]))
        else:
            y = tip[1 - axis] + (u[1 - axis] - tip[1 - axis]) * 2 * a / p["width"]
            z = [
                (u[axis], u[1 - axis]),
                (v[axis], v[1 - axis]),
                (v[axis], y),
                (tip[axis], tip[1 - axis]),
                (u[axis], y),
            ]
            shapes.append(Polygon([q[::-1] if axis else q for q in z]))
    delta = poly.symmetric_difference(union_all(shapes, grid_size=1e-7)).area
    require(delta < 1e-6, "spoke outline excess")
    return measured, list(poly.exterior.coords), delta


def stages(spec, meta, first, returns):
    from compose_parts import layout
    from fan_motion import stages as plain

    seq = []
    raw = {k: v for k, v in spec.items() if k not in ("spokes", "flanks")}
    base = plain(raw, meta if "edge_fans" in spec else layout(raw)[1], first, returns)
    for k, (axis, g) in enumerate(base):
        seq.append((axis, g))
        if k + 1 < len(base) and base[k + 1][0] == axis:
            continue
        rows = [p for p in meta["ribs"] if p["axis"] == axis]
        for rank in reversed(range(max((len(p["runs"]) for p in rows), default=0))):
            seq.append(
                (
                    axis,
                    {
                        "spokes": [
                            dict(p, run=p["runs"][rank])
                            for p in rows
                            if rank < len(p["runs"])
                        ]
                    },
                )
            )
    return seq


def turn(f, xy, axis, g, slots):
    """Rotate two opposite packets into opposite open half-spaces."""
    raw = np.array(f["V"])
    faces = f["FV"]
    blocks = np.zeros((2, len(xy), 3))
    turns = []
    for rib in g["spokes"]:
        c, b, e = (rib[k] for k in ("c", "b", "e"))
        lip = rib.get("lip", b)
        d = rib.get("depth", b)
        j = next(
            j
            for j, (l, r) in enumerate(slots)
            if abs(l - c + b) < 1e-6 and abs(r - c - b) < 1e-6
        )
        tip = xy[
            np.argmin(
                np.linalg.norm(raw - np.array([c, e] if not axis else [e, c]), axis=1)
            )
        ]
        sign = 1 if e < 0 else -1
        for side in [-1, 1]:
            h = rib.get("positive_run", rib["run"]) if side < 0 else rib["run"]
            x = side * (raw[:, axis] - c)
            y = sign * (raw[:, 1 - axis] - e)
            # Reflect the edge triangle across (b,d) into the strip.
            inside = (x >= -1e-7) & (x <= 2 * b + 1e-7)
            inner = (x <= b) & (x <= b * y / d + 1e-7)
            edge = (b * y / d <= x + 1e-7) & (x * b + y * d <= d * d + b * b + 1e-7)
            mirror = (b * b - d * d) / (b * b + d * d)
            mix = 2 * b * d / (b * b + d * d)
            u = np.where(inner, x, np.where(edge, mirror * x + mix * y, 2 * b - x))
            v = np.where(inner, y, np.where(edge, mix * x - mirror * y, d + abs(y - d)))
            mask = inside & (np.minimum(u, 2 * lip - u) >= v * lip / h - 1e-6)
            # In the collapsed frame the ridge reverses the tangential axis.
            n = np.array([-side * h, -sign * lip]) / math.hypot(h, lip)
            if axis:
                n = n[::-1]
            dist = (xy - tip) @ n
            ids = mask & (abs(dist) > 1e-6)
            require(
                ids.any() and np.min(dist[mask]) >= -1e-6, "spoke crosses earlier turn"
            )
            require(
                not np.any(abs(blocks[1, ids, 2]) > 1e-6), "spoke packets intersect"
            )
            direction = side * (-1) ** j
            blocks[0, ids, :2] = np.outer(dist[ids], n)
            blocks[1, ids, 2] = direction * dist[ids]
            moving = [k for k, face in enumerate(faces) if any(ids[v] for v in face)]
            require(
                all(all(mask[v] for v in faces[k]) for k in moving),
                "spoke leaves crease",
            )
            turns.append(
                {
                    "strip": j,
                    "tip": rib["name"],
                    "axis_at": float(tip[axis]),
                    "hinge": [
                        tip.tolist(),
                        (
                            tip
                            + np.array(
                                [-side * lip, sign * h]
                                if not axis
                                else [sign * h, -side * lip]
                            )
                        ).tolist(),
                    ],
                    "direction": direction,
                    "faces": moving,
                }
            )

    def sample(t):
        v = 2 * math.atan2(t, 1 - t)
        return (
            np.c_[xy, np.zeros(len(xy))]
            + (math.cos(v) - 1) * blocks[0]
            + math.sin(v) * blocks[1]
        )

    sample.weights = {1.0: blocks}
    sample.rates = [1.0]
    sample.turns = turns
    return sample
