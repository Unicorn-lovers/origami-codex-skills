"""Opposite margins with independent depths, exposed end turns and a shared strip.

The two ends of an asymmetric bank move at different angular rates. All
stations must have the same open strip width so their rate ratios agree.
An unpinched transverse bank leaves room for the long bank's returns.
"""

from math import ceil, floor

from narrow_flap import tangent
from needle import edge_slots
from sheet_plan import AXES, Route, Wing, alignments, arrange, overlap


def _margin(rows, axis, side, d, b, e, *, groups=None, prefer=None, aspect=False):
    from reachable_design import match

    pairs = groups or match(rows, AXES[axis])
    dims = {
        s: ((d if s == side else e) if any(p[1] == s for p in rows) else 0)
        for s in AXES[axis]
    }
    caps = []
    ends = {}
    root = {}
    speed = max(dims.values())
    for group in pairs:
        choices = [2 * b, b] + [b * k / 16 for k in range(3, 16)]
        if aspect and b < speed:
            # For a compressed strip the target ratio depends on depth,
            # whereas the traditional grid uses the strip's half-width.
            choices.append(speed / 4)
        if b == 22.5 and d == 24:
            choices.extend([6, 4.5])

        # A terminating ray on the square can still put the reflected rail
        # off the coordinate lattice. Check all turns on both ends.
        def usable(r):
            if r == 2 * b:
                return True
            if (speed**2 / b - b) > r + 1e-7:
                return False
            for z in dims.values():
                if not z:
                    continue
                for k in range(1, 33, 2):
                    a = k * r / 2
                    if a >= b:
                        break
                    if z * z <= b * (b - a):
                        return False
                    for x in (a * z / b, z - b * (b - a) / z):
                        if abs(x - round(x, 6)) > 1e-8:
                            return False
            return True

        choices = [r for r in choices if usable(r)]
        for n, s, _, _, l in group:
            z = dims[s]
            # A tip returned toward a 45-degree base has a terminating
            # inverse map even when the opposite side has another depth.
            ends[n] = max(round(l, 2), z * 0.5625) if z == b and l < 0.8 * z else z

        def loss(r, group=group):
            value = 0.047 * ceil(2 * b / r - 1e-8)
            for n, _, _, u, l in group:
                err = abs(r / u - 1)
                ok = max(err, abs(ends[n] / l - 1)) <= 0.25
                value += min(err, 2) * 0.2 - ok
                if prefer and ok and n in prefer:
                    value -= 0.6
                if l >= 4 * u and ok and ends[n] >= 4 * r:
                    value -= 4
            return value

        r = min(choices, key=loss)
        root.update({p[0]: r for p in group})
        caps.append(Wing(group, 2 * b, r, 0, max(b, speed**2 / b - b), 1))
    return (
        Route(speed, tuple(dims.values()), caps, 400 - 4 * b * len(caps), 1, 0),
        ends,
        root,
    )


def _cross(rows, axis):
    from reachable_design import match

    pairs = match(rows, AXES[axis])
    if not pairs:
        yield Route(0, (0, 0), [], 400, 1, 0)
        return
    for d in [8, 12, 15, 18, 20, 24, 28, 30, 36, 40]:
        margins = tuple(d if any(p[1] == s for p in rows) else 0 for s in AXES[axis])
        wings = [Wing(g, 2 * d, 2 * d, 0, d, 3) for g in pairs]
        yield Route(d, margins, wings, 400 - 4 * d * len(wings), 3, 0)


def split_depths(rows, axis):
    """Only use offsets that survive reflection on both end slopes."""
    for side in AXES[axis]:
        if not any(s == side and l >= 4 * w for _, s, _, w, l in rows):
            continue
        for d, b in [(24.5, 21.875), (22.5, 20.25), (30.25, 27.5), (24, 22.5)]:
            for k in (0.5, 0.75, 1, 1.25, 1.5, 2):
                if any(
                    s == side and l >= 4 * w and abs(d * k / l - 1) <= 0.25
                    for _, s, _, w, l in rows
                ):
                    yield side, d * k, b * k


def _variants(rows, axis, side):
    for aligned in alignments(rows, AXES[axis]):
        options = [
            (x, x)
            for x in [
                *range(12, 49, 2),
                15,
                17,
                21,
                22.5,
                24.75,
                26.25,
                27,
                31.5,
                33,
                35,
                37.5,
                39,
            ]
        ]
        options.extend((d, b) for s, d, b in split_depths(rows, axis) if s == side)
        for d, b in options:
            if not any(
                s == side and l >= 4 * w and abs(d / l - 1) <= 0.25
                for _, s, _, w, l in rows
            ):
                continue
            bank, ends, roots = _margin(rows, axis, side, d, b, b, groups=aligned)
            yield bank, ends, roots, d, b
            # At a free edge one half-fan can release two open strip widths
            # for the next long station. Keep the opposite end at the same corner.
            if d != b or len(aligned) < 2:
                continue
            free = [not any(s == e for _, s, *_ in rows) for e in AXES[1 - axis]]
            for left, right in [(True, False), (False, True), (True, True)]:
                if left and not free[0] or right and not free[1]:
                    continue
                widths = roots.copy()
                wings = list(bank.wings)
                span = bank.free
                for j, edge in [(0, -int(left)), (-1, int(right))]:
                    if not edge:
                        continue
                    wing = wings[j]
                    r = min(wing.root, b)
                    wings[j] = wing._replace(edge=edge, root=r, guard=r / 2)
                    widths.update({row[0]: r for row in wing.group})
                    span += 2 * b + r
                yield bank._replace(wings=wings, free=span), ends, widths, d, b


def proposals(subject, groups=()):
    """Prioritize one measured long aspect and keep a shorter opposing tip."""
    rows = subject[4]
    parent = {n for g in groups for n in g["tips"]}
    goal = {n: (s, u, w, l) for n, s, u, w, l in rows}
    menu = []
    for side in sorted({s for _, s, _, w, l in rows if l >= 4 * w}):
        i = int(side in "LR")
        cross = list(_cross(rows, 1 - i))
        # Finite rational slopes. A square shoulder also lets us return
        # individual ends on either side, even on the same edge.
        for bank, ends, roots, d, b in _variants(rows, i, side):
            if not any(
                goal[n][0] == side
                and goal[n][3] >= 4 * goal[n][2]
                and d >= 4 * r
                and abs(r / goal[n][2] - 1) <= 0.25
                for n, r in roots.items()
            ):
                continue
            for other in cross:
                a = arrange(bank, i, other.margins, True)
                z = arrange(other, 1 - i, bank.margins, False)
                if not a or not z:
                    continue
                parts = [dict(p) for p in a.parts + z.parts]
                tuck = {**a.tuck, **z.tuck}
                dims = [a.length, z.length][:: 1 - 2 * i]
                hits = []
                long = []
                error = 0
                for p in parts:
                    n = p["id"]
                    if n not in goal:
                        if tangent(p["side"]) == i:
                            p["length"] = bank.margins[
                                AXES[i].index(p["side"][0].upper())
                            ]
                        continue
                    s, at, w, l = goal[n]
                    if s in AXES[i]:
                        p["length"] = bank.margins[AXES[i].index(s)]
                        if ends[n] < p["length"]:
                            tuck[n] = ends[n]
                    width = roots.get(n, p["width"])
                    reach = tuck.get(n, p["length"])
                    u, v, t = (
                        abs(width / w - 1),
                        abs(reach / l - 1),
                        abs(p["at"] / dims[tangent(p["side"])] - at),
                    )
                    error += min(4, u + v + 2 * t)
                    if max(u, v) <= 0.25 and t <= 0.08:
                        hits.append(n)
                        if l >= 4 * w and reach >= 4 * width:
                            long.append(n)
                if not long:
                    continue
                plan = {
                    "spec": edge_slots(parts, a.turns, a.edges)
                    if a.edges
                    else {"parts": parts},
                    "body": dims,
                    "insets": a.turns,
                    "tuck": tuck,
                    "rails": [],
                    "first": i,
                    "method": "opposing-corner" if a.edges else "opposing",
                    "priority": "aspect",
                    "long_shapes": long,
                    "forecast": len(hits),
                    "depths": list(bank.margins),
                }

                rank = (
                    len(hits)
                    + 1.3 * len(long)
                    + 0.12 * len(parent.intersection(hits))
                    - 0.14 * error
                    - 0.035 * sum(map(len, a.turns.values()))
                    - 0.04 * len(tuck)
                    + 0.15 * (d != b)
                )
                menu.append((rank + 3.8 * overlap(subject[2:4], dims), plan))
                if not z.parts:
                    h = z.length
                    r = floor(min((h - subject[3 - i]) / 2, (h - 2 * d - 2) / 3))
                    if r >= 2:
                        size = dims.copy()
                        size[1 - i] -= 2 * r
                        menu.append(
                            (
                                rank + 3.8 * overlap(subject[2:4], size),
                                dict(
                                    plan,
                                    body=size,
                                    rails=[[1 - i, h / 2, 3 * r, r]],
                                    method=plan["method"] + "-compact",
                                ),
                            )
                        )
    for _, item in sorted(menu, key=lambda v: v[0], reverse=True):
        yield item
