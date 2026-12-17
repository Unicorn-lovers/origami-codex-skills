"""Route opposed fans by their open footprints and closed root intervals."""

from itertools import islice, product
from math import ceil, lcm

from relief_plan import (
    _expected,
    _feed,
    _grid,
    _item,
    _locate,
    _pack,
    _place,
    _ports,
    _prepare,
    _reserve,
    _spacing,
    select,
)
from relief_plan import propose as previous
from sheet_plan import AXES, overlap

__all__ = ["propose", "select"]


def _layouts(rows, axis, window=0.16):
    """Align two ordered margins, allowing either side to skip a station."""
    a, b = (
        sorted((r for r in rows if r[1] == s), key=lambda r: r[2]) for s in AXES[axis]
    )
    if not 0 < max(len(a), len(b)) <= 4:
        return

    def merge(i, j, groups, last):
        if i == len(a) and j == len(b):
            yield groups
            return
        if len(groups) + max(len(a) - i, len(b) - j) > 4:
            return
        for di, dj in ((1, 1), (1, 0), (0, 1)):
            if i + di > len(a) or j + dj > len(b):
                continue
            g = tuple(a[i : i + di] + b[j : j + dj])
            left = max(last, max(r[2] for r in g) - window / 2)
            if left <= min(r[2] for r in g) + window / 2 + 1e-10:
                yield from merge(i + di, j + dj, groups + (g,), left)

    for groups in merge(0, 0, (), 0):
        yield groups
        if len(groups) <= 2:
            for i in range(len(groups) + 1):
                yield (*groups[:i], (), *groups[i:])


def _edge(bank):
    # A fan extends to d^2/b-b on the open edge but only b at the
    # hinge. Extra space at the two ends must clear the other pass.
    d = max(bank.route.margins)
    return tuple(
        max(0, d * d / (o.w / 2) - o.w)
        for o in (bank.route.wings[0], bank.route.wings[-1])
    )


def _ticks(low, pitches, n):
    return sorted(
        {
            round(step * (ceil(low / step - 1e-8) + i), 6)
            for step in pitches
            for i in range(n)
        }
    )


def _cost(item, g):
    ports = item[-1]
    return sum(
        abs(l / r[4] - 1) + abs(w / r[3] - 1) + 0.08 * bool(s)
        for (_, _, l, w, s), r in zip(ports, g, strict=True)
    )


def _shaft(g, axis, dims, d):
    # A rail may end at different widths on neighbouring shafts. The
    # same contraction must be charged to both ends of its own strip.
    for item in _feed(g, axis, dims, d):
        b, raw, final, ports = item
        yield item
        if (
            raw
            and final == round(d / 4, 7)
            and abs(d / 0.756 - round(d / 0.756)) < 1e-7
        ):
            z = round(2 * d / 9, 7)
            yield (
                b,
                raw,
                z,
                [(n, k, l, round(w + z - final, 7), s) for n, k, l, w, s in ports],
            )


def _main(rows, axis, room):
    local = [r for r in rows if r[1] in AXES[axis]]
    shafts = [r for r in local if r[4] >= 4 * r[3]]
    if not shafts:
        return
    low = max([0.75 * r[4] for r in local] + [3 * r[3] for r in shafts])
    high = min(min(1.25 * r[4], 5.625 * r[3]) for r in shafts)
    active = [any(r[1] == s for r in local) for s in AXES[axis]]
    layouts = list(_layouts(rows, axis))
    for d in _ticks(low, (0.756, 0.11088, 0.93744, 0.002016 * 89, 0.01008), 5):
        if d > high:
            continue
        dims = tuple(a * d for a in active)
        memo = {}
        for slots in layouts:
            if 400 - 2.3 * d * len(slots) < room:
                continue
            choices = []
            for g in slots:
                key = tuple(r[0] for r in g)
                if key not in memo:
                    opts = []
                    for item in _shaft(g, axis, dims, d):
                        _, raw, _, ports = item
                        if not all(
                            0.75 * r[4] <= l <= 1.25 * r[4]
                            and (
                                0.75 * r[3] <= w <= 1.25 * r[3]
                                or (not raw and len(g) == 1 and w > 1.25 * r[3])
                            )
                            for (_, k, l, w, s), r in zip(ports, g, strict=True)
                        ):
                            continue
                        opts.append(item)
                    memo[key] = opts
                choices.append(memo[key])
            for items in product(*choices):
                q, turns = _pack(slots, dims, items, "strata")
                if q.route.free < room or not turns:
                    continue
                hits, cost = _expected(q)
                if hits >= len(local) - 1:
                    yield q, turns, cost


def _transverse(rows, axis, goal):
    """Size each transverse fan before matching the other pass."""
    local = [r for r in rows if r[1] in AXES[axis]]
    if not local:
        return
    lower = max(0.75 * r[4] for r in local)
    active = [any(r[1] == s for r in local) for s in AXES[axis]]
    for slots in _layouts(rows, axis):
        n = len(slots)
        if not 0.5 * lower <= goal / (4 * n) <= 40:
            continue

        def profiles(n=n):
            ticks = set(_ticks(lower, (0.462, 0.231, 0.033, 1.617, 1.5), 4))
            for k in (0.75, 1, 2 / 3):
                ticks.update(_ticks(max(lower, goal / (4 * n * k)), (0.462, 1.617), 1))
            for t in sorted(ticks):
                if t > 36:
                    continue
                dims = tuple(a * t for a in active)
                widths = [round(k * t, 7) for k in (0.75, 0.625, 2 / 3, 0.6, 1)]
                yield dims, [b for b in widths if _grid(t * t / b)]
            if all(active):
                for b in _ticks(goal / (4 * n) - 0.6, (0.3,), 5):
                    if not 9 <= b <= 32:
                        continue
                    for k in (1.1, 1.2, 4 / 3):
                        d = round(k * b, 7)
                        if _grid(d * d / b):
                            yield (b, d), [b]
                            yield (d, b), [b]

        for dims, widths in profiles():
            if (
                not widths
                or not 0.68 * goal <= 4 * n * max(widths)
                or 4 * n * min(widths) > 1.37 * goal
            ):
                continue
            options = []
            for g in slots:
                opts = []
                for b in widths:
                    ports = _ports(g, axis, dims, b)
                    if any(l < dims[k] and b != dims[k] for _, k, l, _, s in ports):
                        continue
                    if any(
                        not (
                            0.75 * r[4] <= l <= 1.25 * r[4]
                            and 0.75 * r[3] <= w <= 1.25 * r[3]
                        )
                        for (_, k, l, w, s), r in zip(ports, g, strict=True)
                    ):
                        continue
                    opts.append((b, 0, 0, ports))
                if not opts:
                    break
                options.append(opts)
            if len(options) != n:
                continue
            for items in product(*options):
                yield (
                    _pack(slots, dims, items, "strata")[0],
                    sum(_cost(item, g) for item, g in zip(items, slots, strict=True)),
                )


def _join(q, turns, t, axis):
    # Protect the first pass in the reopened sheet. The transverse
    # fans are folded after closing it, so their overhang starts at
    # its margins, not at the edge of the original square.
    clear = tuple(max(x, y) for x, y in zip(t.clear, _edge(q)))
    a = _locate(q, axis, t._replace(clear=clear), turns, separations=_spacing(q))
    if not a:
        return
    x, rails = a
    clear = tuple(max(x, d + y) for x, d, y in zip(q.clear, q.route.margins, _edge(t)))
    y = _place(t, 1 - axis, q.route.margins, clear, False, separations=_spacing(t))
    if not y:
        return
    p = _item(
        (0, axis, (t, q), y, x, None, False)
        if axis
        else (0, axis, (q, t), x, y, None, False)
    )
    p.update(rails=rails, coordinated=True, priority="strata")
    return p


def _offset(rows, axis, target, other):
    """Move a shoulder away from the shaft without moving its tip.

    Two opposite edges use one strip. A 1:3 / 3:5 pair gives a
    displacement of 2d/15, while the shaft on the reverse end stays
    centred. Reversing the two rays reverses the displacement.
    """
    local = [r for r in rows if r[1] in AXES[axis]]
    if not any(r[4] >= 4 * r[3] for r in local):
        return
    low = max(max(0.75 * r[4], 3 * r[3] if r[4] >= 4 * r[3] else 0) for r in local)
    # Common pitch of the inverse images of the oblique shoulder
    # and the neighbouring clipped 3:4 fan on the seven-place grid.
    pitch = lcm(85680, 100800) * 1e-7
    for groups in _layouts(rows, axis, window=0.25):
        if not all(any(r[4] >= 4 * r[3] for r in g) for g in groups):
            continue
        for d in _ticks(low, (pitch,), 6):
            dims = (d, d)
            items = []
            flanks = {}
            shifts = {}
            for g in groups:
                shaft = next(r for r in g if r[4] >= 4 * r[3])
                b, raw, final, ports = next(_feed(g, axis, dims, d))
                for j, r in enumerate(g):
                    name, edge, t, w, l = r
                    if l >= 4 * w:
                        continue
                    k = AXES[axis].index(edge)
                    if not (
                        0.75 * l <= d <= 1.25 * l
                        and 0.75 * w <= 31 * d / 60 <= 1.25 * w
                    ):
                        continue
                    if (
                        abs(t - shaft[2]) <= 0.16
                        and 0.75 * w <= ports[j][3] <= 1.25 * w
                    ):
                        continue
                    left, right = (1 / 3, 0.6) if t >= shaft[2] else (0.6, 1 / 3)
                    flanks[name] = right
                    shifts[name] = d * (right - left) / 2
                    ports[j] = (name, k, d, round(31 * d / 60, 7), left)
                    b = d
                items.append((b, raw, final, ports))
            if not shifts:
                continue
            main, turns = _pack(groups, dims, items, "offset")
            if _expected(main)[0] != len(local):
                continue
            clear = list(main.clear)
            for n, s, t, w, l in local:
                if n in shifts:
                    k = AXES[axis].index(s)
                    clear[k] = max(clear[k], 2 * d)
            main = main._replace(clear=tuple(clear))
            # Search the opposite direction too: a shorter trunk needs
            # less absolute displacement at the same normalized gap.
            transverse = [r for r in rows if r[1] in AXES[1 - axis]]
            for slots in _layouts(rows, 1 - axis):
                n = len(slots)
                size = (400 - 2 * d - other) / (3 * n)
                lower = max(max(0.75 * r[4] for r in transverse), size * 0.95)
                for t in _ticks(lower, (0.462,), 8):
                    span = main.route.free - 2 * t
                    fit = overlap((target, other), (span, 400 - 2 * d - 3 * n * t))
                    if fit < 0.75:
                        continue
                    adjusted = []
                    for wing in main.route.wings:
                        g = [
                            (name, s, u - shifts.get(name, 0) / span, w, l)
                            for name, s, u, w, l in wing.group
                        ]
                        if max(r[2] for r in g) - min(r[2] for r in g) > 0.16:
                            break
                        adjusted.append(wing._replace(group=g))
                    if len(adjusted) != len(groups):
                        continue
                    b = round(0.75 * t, 7)
                    cross = (t, t)
                    arms = [
                        (b, 0, 0, _ports(g, 1 - axis, cross, b, slopes=[0.5, 1 / 3]))
                        for g in slots
                    ]
                    bank, _ = _pack(slots, cross, arms, "offset")
                    if _expected(bank)[0] != len(transverse):
                        continue
                    q = main._replace(route=main.route._replace(wings=adjusted))
                    p = _join(q, turns, bank, axis)
                    if not p or p["forecast"] != len(rows):
                        continue
                    p["spec"]["flanks"] = flanks
                    yield fit, p


def _pitches(minimum, limit):
    """Intersect the decimal lattices of two oblique creases and a pinch.

    D, b, lip and clip are in 1e-7 units. For b/D=3/4, s=3/10
    the rail intersects both sides of the reflected ray. Substitution
    of the two straight lines in the inverse reflections gives
    D=64092 n and 10*quarter = 694050 n (mod 3712800).
    """
    unit = 10**7
    step = lcm(64092, 28 * 43)
    start = ceil(minimum * unit / step)
    for i in range(start, start + 6):
        depth = step * i
        remainder = 694050 * (depth // 64092) % 3712800
        rail = remainder + ceil((0.875 * depth - remainder) / 3712800) * 3712800
        if rail > depth or rail % 10:
            continue
        # The line that clips the broad end also crosses the 3:4
        # triangle. Keep both of its inverse images on the grid.
        cut = ceil(depth / 48) * 12
        while (-7 * (rail // 10) + 24 * cut) % 25:
            cut += 12
        half = depth * 28 // 43
        step_lip = 28 * 43
        lip = half - max(1, ceil((half - limit * unit) / step_lip)) * step_lip
        # The returned edge may not protrude beyond the new support.
        while 2 * lip * half > depth**2 - half**2:
            if (2 * 28 * 43 * depth + (28**2 - 43**2) * lip) % (28**2 + 43**2) == 0:
                yield (
                    depth / unit,
                    rail / 1e8,
                    (depth - cut) / unit,
                    half / unit,
                    lip / unit,
                )
                break
            lip -= step_lip


def _bridge(rows, axis, target, other):
    """Pinch an intervening strip locally instead of shortening the trunk."""
    local = [r for r in rows if r[1] in AXES[axis]]
    across = [r for r in rows if r[1] in AXES[1 - axis]]
    if len(across) > 2 or len({r[1] for r in across}) != len(across):
        return
    for slots in _layouts(rows, axis):
        if len(slots) != 3 or not slots[1]:
            continue
        if not all(any(r[4] >= 4 * r[3] for r in g) for g in slots[::2]):
            continue
        limit = min(r[3] * 0.625 for r in slots[1])
        for d, u, clip, b, lip in _pitches(max(r[4] * 0.75 for r in local), limit):
            items = []
            for i, g in enumerate(slots):
                ports = []
                for n, s, _, w, l in g:
                    k = AXES[axis].index(s)
                    if i == 1:
                        ports.append((n, k, d, 2 * lip, 0))
                    elif l >= 4 * w:
                        ports.append((n, k, d, round(0.6 * d - 4 * u, 7), 0.3))
                    else:
                        ports.append(
                            (
                                n,
                                k,
                                clip if d > 1.25 * l else d,
                                round(1.5 * d - 4 * u, 7),
                                0,
                            )
                        )
                items.append(
                    (b, 0, 0, ports)
                    if i == 1
                    else (
                        round(0.75 * d, 7),
                        round(0.6 * d, 7),
                        round(0.6 * d - 4 * u, 7),
                        ports,
                    )
                )
            main, turns = _pack(slots, (d, d), items, "pinch")
            if _expected(main)[0] != len(local):
                continue
            wings = list(main.route.wings)
            wings[1] = wings[1]._replace(root=2 * lip)
            main = main._replace(route=main.route._replace(wings=wings))
            # Both depths meet a common transverse half-width. Taking
            # multiples of 29^2 keeps d^2/b exact at either edge.
            h = round((400 - 2 * d - other) / 12 * 1e7 / 29**2)
            if h <= 0:
                continue
            half = h * 29**2 / 1e7
            for ratios in ((40, 42), (42, 40), (40, 40), (42, 42)):
                dims = tuple(h * 29 * k / 1e7 for k in ratios)
                ends = [
                    (n, j, dims[j], 2 * half, 0)
                    for n, s, *_ in across
                    for j in [AXES[1 - axis].index(s)]
                ]
                pad = (half, 0, 0, [])
                cross, _ = _pack(
                    [[], across, []], dims, [pad, (half, 0, 0, ends), pad], "pinch"
                )
                if _expected(cross)[0] != len(across):
                    continue
                body = (main.route.free - sum(dims), cross.route.free - 2 * d)
                fit = overlap((target, other), body)
                if fit < 0.75:
                    continue
                p = _join(main, turns, cross, axis)
                if p and p["forecast"] == len(rows):
                    yield fit, p


def offers(subject, groups=()):
    rows = subject[4]
    best = {}
    for axis in range(2):
        target = subject[2 + axis]
        transverse = subject[3 - axis]
        other = [r for r in rows if r[1] in AXES[1 - axis]]
        if not other:
            continue
        for fit, p in _bridge(rows, axis, target, transverse):
            rank = (p["forecast"], len(p["long_shapes"]), fit - 0.05)
            key = (axis, "pinch", tuple(p["depths"][axis]))
            if key not in best or rank > best[key][0]:
                best[key] = rank, p
        for fit, p in _offset(rows, axis, target, transverse):
            rank = (p["forecast"], len(p["long_shapes"]), fit - 0.05)
            key = (axis, "offset", tuple(p["depths"][axis]))
            if key not in best or rank > best[key][0]:
                best[key] = rank, p
        reserve = sum(
            max((0.75 * r[4] for r in other if r[1] == s), default=0)
            for s in AXES[1 - axis]
        )
        primary = {}
        for q, turns, cost in _main(rows, axis, 0.75 * target + reserve):
            key = (
                q.route.margins,
                tuple(tuple(r[0] for r in w.group) for w in q.route.wings),
                round(q.route.free / 4),
            )
            if key not in primary or cost < primary[key][0]:
                primary[key] = (cost, q, turns)
        if not primary:
            continue
        middle = sum(min(primary.values(), key=lambda a: a[0])[1].route.margins)
        catalog = {}
        for t, cost in _transverse(rows, 1 - axis, 400 - middle - transverse):
            span = t.route.free - middle
            if span < 0.7 * transverse:
                continue
            score = abs(span / transverse - 1) + 0.025 * cost
            # Retain different end clearances and alignments even when
            # their predicted dimensions are nearly indistinguishable.
            key = (
                round(sum(t.route.margins)),
                round(span / 4),
                tuple(tuple(r[0] for r in w.group) for w in t.route.wings),
            )
            if key not in catalog or score < catalog[key][0]:
                catalog[key] = (score, t, cost)
        pool = sorted(catalog.values(), key=lambda a: a[0])[:64]
        trials = []
        for c, q, turns in primary.values():
            for _, t, e in pool:
                body = [
                    q.route.free - sum(t.route.margins),
                    t.route.free - sum(q.route.margins),
                ]
                fit = overlap([target, transverse], body)
                if fit < 0.75:
                    continue
                score = fit - 0.018 * (c + e) - 0.003 * (len(t.rays) + len(q.rays))
                trials.append((score, q, turns, t))
        for score, q, turns, t in sorted(trials, key=lambda a: -a[0])[:160]:
            p = _join(q, turns, t, axis)
            if not p or p["forecast"] < len(rows) - 1:
                continue
            key = (
                axis,
                len(q.route.wings),
                len(t.route.wings),
                tuple(round(v, 2) for v in q.route.margins),
            )
            rank = (p["forecast"], len(p["long_shapes"]), score)
            if key not in best or rank > best[key][0]:
                best[key] = rank, p
    for rank, p in sorted(best.values(), key=lambda a: a[0], reverse=True):
        if (
            len(p["rails"]) > 1
            and any(set(a["tips"]) < set(b["tips"]) for a in groups for b in groups)
            and not any("depth" in g or "clearance_fraction" in g for g in groups)
        ):
            _reserve(p, rows, groups)
        yield p


def propose(
    subject, thin=None, *, insets=True, groups=(), stock=None, memory=None, observed=()
):
    base = previous(
        subject, thin, insets=insets, groups=groups, stock=stock, memory=memory
    )
    first = next(base, None)
    if first is None:
        if insets:
            for p in offers(subject, groups):
                yield _prepare(p, subject, groups, stock or {}, memory)
        return
    yield first
    count = len(subject[4])
    if not insets or any(
        r.get("status") == "verified"
        and r.get("parts") == 1
        and len(r.get("completed_groups", ())) == len(groups)
        and r.get("spine")
        and r.get("max_layers", 52) <= 51
        and r.get("intermediate_peak", 52) <= 51
        and r.get("layer_budget", {}).get("thin_peak", 18) <= 17
        and overlap(subject[2:4], r["body"]) >= 0.75
        for r in observed
    ):
        yield from base
        return
    # If all dimensions already match, retain the original branch
    # recovery before spending a trial on another sheet allocation.
    if observed and observed[0].get("parts") == 1:
        fallback = next(base, None)
        if fallback is not None:
            yield fallback
    extra = list(islice(offers(subject, groups), 2))
    old = list(islice(base, 2))
    if extra and (
        extra[0]["forecast"] == count
        or extra[0]["forecast"] > first.get("forecast", 0)
        or (observed and observed[0].get("parts", 0) * count < extra[0]["forecast"])
    ):
        new = [_prepare(p, subject, groups, stock or {}, memory) for p in extra]
        yield new[0]
        if len(old) > 1 and (
            first.get("corner") or old[1].get("forecast", 0) > old[0].get("forecast", 0)
        ):
            old.reverse()
        # With an already verified fallback, test a second independent
        # depth if the first alternative failed at the material stage.
        if (
            len(observed) == 2
            and observed[0].get("status") == "verified"
            and observed[1].get("status") != "verified"
            and len(new) > 1
            and new[1]["forecast"] == count
            and all(p.get("forecast", 0) < count for p in old)
        ):
            yield new[1]
            yield from old
        else:
            yield from old
            yield from new[1:]
    else:
        yield from old
    yield from base
