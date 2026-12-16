"""Decouple the two mouths of a shared pleat before shortening its carrier."""

from itertools import islice
from math import ceil, floor

from delta_plan import Bank, _place
from joint_plan import _fans, _item, _pairings, _tapers
from sheet_plan import AXES, Route, Wing, overlap
from weave_plan import (
    _corner_groups,
    _cross,
    _locate,
    _near,
    _prepare,
    _representable,
    fold_corner,
    select,
)
from weave_plan import propose as woven

__all__ = ["propose", "select"]


def _layouts(rows, axis):
    for slots in _pairings(rows, AXES[axis]):
        if slots:
            yield slots
            # Cover an oversized trunk with a blind return rather than
            # consuming a visible tip to make the transverse bank deeper.
            if len(slots) == 1:
                yield ((), *slots)
                yield (*slots, ())


def _opposite(rows, axis):
    if not any(side in AXES[axis] for _, side, *_ in rows):
        yield Bank(Route(0, (0, 0), [], 400, 0, 0), {}, {}, {}, (0, 0), "open")
        return
    yield from _cross(rows, axis)
    for slots in _pairings(rows, AXES[axis]):
        if not slots:
            continue
        active = [any(s == k for _, s, *_ in rows) for k in AXES[axis]]
        # 0.462 is divisible on the design grid by 3, 7 and 11.
        # Keep the 45-degree chart too: it can store more spare paper.
        for tick in range(25, 52):
            d = round(tick * 0.462, 6)
            dims = tuple(d * a for a in active)
            b = round(0.75 * d, 7)
            opts = [(2 * b, ()), (d, [0.5]), (round(2 * d / 3, 7), [1 / 3])]
            bank = _fans(slots, axis, d, dims, 1, {1: opts})
            if bank.rays:
                wings = [
                    w._replace(w=2 * b, root=2 * b, guard=b) for w in bank.route.wings
                ]
                clear = tuple(
                    max(
                        (
                            round(b / bank.rays[n][0] - d, 7)
                            for n, s, *_ in rows
                            if s == side and n in bank.rays
                        ),
                        default=0,
                    )
                    for side in AXES[axis]
                )
                yield bank._replace(
                    route=bank.route._replace(
                        wings=wings, free=round(400 - 4 * b * len(wings), 7)
                    ),
                    clear=clear,
                    mode="oblique",
                )
        for d in sorted(
            {1.5 * k for k in range(6, 22)}
            | {0.7 * k for k in range(22, 31)}
            | {0.21 * k for k in range(82, 99, 2)}
            | {1.35 * k for k in range(10, 16)}
        ):
            d = round(d, 6)
            dims = tuple(d * a for a in active)
            choices = [(w, r) for w, r in _tapers(d, 1) if not r or r[0] >= 0.4]
            if d % 1.5 or any(r and r[0] < 0.5 for w, r in choices):
                yield _fans(slots, axis, d, dims, 1, {1: choices})
            if len(slots) == 2:
                yield _fans((slots[0], (), slots[1]), axis, d, dims, 1, {1: choices})


def _carrier(slots, axis, margins, d, ratio, taper, wide=False):
    """A 3:4 fan occupies 3d/2. Its 1:3 ray leaves 2d/3 at one end.
    A common Z removes 2d/3 - target from BOTH ends. The far end can
    have a different ray or no ray, and a separate transverse tip fold.
    """
    wings, widths, lengths, rays, rails = [], {}, {}, {}, {}
    clear = [0.0, 0.0]
    b = round(0.75 * d, 7)
    raw = round(2 * d / 3, 7)
    final = round(d * ratio, 7)
    for j, g in enumerate(slots):
        half = b
        long = {
            n for n, s, u, w, l in g if l >= 4 * w and _near(d, l) and _near(final, w)
        }
        reduction = 0
        local = {}
        if long:
            rails[j] = raw, final
            reduction = raw - final
            root = 2 * b
        else:

            def price(r, group=g):
                return sum(
                    abs(r / w - 1) + 2 * (not _near(r, w)) for n, s, u, w, l in group
                ) + 0.06 * ceil(2 * b / r)

            root = min(
                (
                    r
                    for k in (1.5, 1.2, 1.05, 1, 0.9, 0.75, 0.6, 0.5)
                    if _representable(b, d, r := round(k * d, 7))
                ),
                key=price,
            )
            # On the 3:4 fan a reflected edge extends 7d/24 past
            # the axis. A d/4 half-root cannot cover it. Switch to
            # a 4:5 or square wing. A blind 4:5 return intersects a
            # reflected edge with denominator 4²+5² = 41.
            if abs(root - 0.5 * d) < 1e-7:
                if wide:
                    half = d
                elif (
                    len(g) < sum(bool(v) for v in margins)
                    and abs(d / 0.0082 - round(d / 0.0082)) > 1e-7
                ):
                    root = round(0.6 * d, 7)
                else:
                    half = round(0.8 * d, 7)
            if len(g) == 2 and any(not _near(root, w) for _, _, _, w, _ in g):
                # A shared inset couples the lips. Replace it by two
                # separate rays only when they recover both widths.
                menu = [(2 * b, 0), (raw, 1 / 3)]
                if taper:
                    menu.append((d, 0.5))
                matches = {
                    n: min(menu, key=lambda t, w=w: abs(t[0] - w))
                    for n, _, _, w, _ in g
                }
                if all(_near(matches[n][0], w) for n, _, _, w, _ in g):
                    local = matches
                    root = 2 * b
                    half = b
        for n, s, u, w, l in g:
            length = d
            angle = 0
            if n in long:
                angle = 1 / 3
                width = final
            else:
                width, angle = local.get(n, (round(root - reduction, 7), 0))
                if d > 1.25 * l and _near(b, l):
                    length = b
                if long and taper and _near(d - reduction, w) and not _near(width, w):
                    angle = 0.5
                    width = round(d - reduction, 7)
            if angle:
                rays[n] = [angle]
                side = AXES[axis].index(s)
                clear[side] = max(clear[side], round(b / angle - d, 7))
            lengths[n] = length
            widths[n] = width
        wings.append(Wing(g, 2 * half, root, 0, half - reduction / 2, 1))
    if rails:
        free = round(400 - 2 * sum(o.w for o in wings) - len(rails) * (raw - final), 7)
        return Bank(
            Route(d, margins, wings, free, 1, 0),
            lengths,
            widths,
            rays,
            tuple(clear),
            "split",
        ), rails


def _main(rows, i):
    active = tuple(any(s == side for _, s, *_ in rows) for side in AXES[i])
    # Lattices for the intersections of the wing, ray and through-pleat
    # in the square's seven-decimal coordinate chart. Every 11th
    # pitch also supports a 1:2 ray. Interleave a finer lattice
    # for mixed mouths and one for the 4:5 hidden return (41/5).
    for slots in _layouts(rows, i):
        visited = set()
        for step, ratio, period in (
            (0.252, 0.25, 11),
            (0.756, 2 / 9, 11),
            (0.5544, 0.25, 1),
            (1.6632, 2 / 9, 1),
            (2.0664, 0.25, 11),
        ):
            if period == 1 and not any(len(slot) > 1 for slot in slots):
                continue
            for k in range(ceil(14 / step), floor(38 / step) + 1):
                d = round(step * k, 6)
                if (d, ratio) in visited:
                    continue
                visited.add((d, ratio))
                if not any(
                    s in AXES[i] and l >= 4 * w and _near(d, l) and _near(d * ratio, w)
                    for n, s, u, w, l in rows
                ):
                    continue
                q = _carrier(
                    slots, i, tuple(d * a for a in active), d, ratio, k % period == 0
                )
                if q:
                    yield q
                    if any(
                        len(w.group) == 2 and abs(w.w - 1.6 * d) < 1e-7
                        for w in q[0].route.wings
                    ):
                        yield _carrier(
                            slots,
                            i,
                            tuple(d * a for a in active),
                            d,
                            ratio,
                            k % period == 0,
                            True,
                        )


def offers(subject, groups):
    rows = subject[4]
    shorts = {n for n, s, t, w, l in rows if l < 2 * w}
    top = {}
    for i in (0, 1):
        j = 1 - i
        if not any(s in AXES[i] and l >= 4 * w for n, s, t, w, l in rows):
            continue
        cross = list(_opposite(rows, j))
        cache = {}
        for q, turns in _main(rows, i):
            placements = {}
            for t in cross:
                dims = [
                    q.route.free - sum(t.route.margins),
                    t.route.free - sum(q.route.margins),
                ]
                if min(dims) <= 0:
                    continue
                fit = overlap(subject[2:4], dims[::-1] if i else dims)
                if fit < 0.75:
                    continue
                key = id(t), q.route.margins, q.clear
                if key not in cache:
                    cache[key] = _place(t, j, q.route.margins, q.clear, False)
                y = cache[key]
                if not y:
                    continue
                key = t.route.margins, t.clear
                if key not in placements:
                    placements[key] = _locate(q, i, t, turns)
                if not placements[key]:
                    continue
                x, rails = placements[key]
                hits = set(x[5] + y[5])
                short = sum(
                    n in hits and n in shorts and b.ends[n] < 2 * b.widths[n]
                    for b in (q, t)
                    for n in b.ends
                )
                if shorts and not short:
                    continue
                complete = sum(set(g["tips"]) <= hits for g in groups)
                rank = (
                    len(hits)
                    + 2 * len(x[7])
                    + 5 * fit
                    + 0.14 * short
                    + 0.3 * complete
                    + 0.09 * (x[4] + y[4])
                    - 0.08 * (len(x[2]) + len(y[2]))
                )
                style = (
                    i,
                    len(q.route.wings),
                    len(t.route.wings),
                    len(q.rays),
                    bool(t.rays),
                    len(rails),
                )
                if style not in top or rank > top[style][0]:
                    pair = (
                        (0, i, (t, q), y, x, None, False)
                        if i
                        else (0, i, (q, t), x, y, None, False)
                    )
                    item = _item(pair)
                    item.update(rails=rails, coordinated=True, priority="split")
                    top[style] = rank, item
    for rank, item in sorted(top.values(), key=lambda z: -z[0]):
        if len(item["rails"]) == 1:
            item = fold_corner(item, subject, groups)
            if item.get("corner") and not any(
                "depth" in g or "clearance_fraction" in g for g in groups
            ):
                item["shoulders"] = _corner_groups(groups)
        yield item


def propose(subject, thin=None, *, insets=True, groups=(), stock=None, memory=None):
    base = woven(
        subject, thin, insets=insets, groups=groups, stock=stock, memory=memory
    )
    new = list(islice(offers(subject, groups), 3)) if insets else []
    if not new:
        yield from base
        return
    old = list(islice(base, 3))
    new = [_prepare(p, subject, groups, stock or {}, memory) for p in new]
    # A narrow opposite lip can sever the material path between
    # children even though every root fits. Keep one proposal that
    # releases the lip, plus the established alternative carrier.
    yield new[0]
    if old:
        fallback = next((p for p in old if p.get("long_shapes")), old[0])
        yield fallback
        old = [p for p in old if p is not fallback]
    rest = new[1:]
    if new[0].get("corner"):

        def coverage(p):
            rays = p["spec"].get("spokes", {})
            tips = {n for g in groups for n in g["tips"]}
            return (
                len(p["long_shapes"]),
                -len(tips.intersection(rays)),
                p["allocation"]["expected_gain"],
            )

        rest.sort(key=coverage, reverse=True)
    yield from rest[:1]
    yield from old
    yield from rest[1:]
    yield from base
