"""Fit separate fans to the paper remaining between actual ray intersections."""

from copy import deepcopy
from functools import lru_cache
from itertools import islice, pairwise, product
from math import ceil, floor

from delta_plan import Bank, _place
from joint_plan import _item, _pairings
from limb_plan import eligible
from sheet_plan import AXES, Route, Wing, overlap
from split_plan import propose as previous
from weave_plan import _corner_groups, _locate, _near, _prepare, fold_corner


def _grid(x):
    return abs(x - round(x, 7)) < 1e-9


def _spacing(bank):
    # The two outer rays consume one interval on the edge. The projected
    # roots consume another interval in the closed state. Take the larger
    # of the two sums, not the sum of the individual maxima.
    d = max(bank.route.margins)
    out = []
    wings = bank.route.wings
    for a, b in pairwise(wings):
        ha, hb = a.w / 2, b.w / 2
        rays = d * d / ha - ha + d * d / hb - hb
        out.append(a.guard + b.guard + max(0, rays - ha - hb))
    return out


def _match(rows, axis):
    seen = set()
    for slots in _pairings(rows, AXES[axis]):
        choices = [slots]
        if 1 <= len(slots) <= 2:
            choices.extend((*slots[:j], (), *slots[j:]) for j in range(len(slots) + 1))
        for groups in choices:
            key = tuple(tuple(r[0] for r in g) for g in groups)
            if key not in seen:
                seen.add(key)
                yield groups


def _error(width, length, w, l):
    e = abs(width / w - 1) + abs(length / l - 1)
    ok = _near(width, w) and _near(length, l)
    return (
        4 * int(not ok)
        + min(e, 2)
        + int(ok and (l < 2 * w) != (length < 2 * width)) * 0.45
    )


@lru_cache(maxsize=4096)
def _rays(d, b):
    # A taper has to cover the reflected edge, meet the free ridge
    # and land its two inverse images on the material grid.
    if not b <= d:
        return ()
    out = []
    for s in (1 / 3, 4 / 9, 0.5, 4 / 7, 0.6, 2 / 3, 0.4, 0.375, 0.3):
        if not (d * d - b * b) / (2 * b * d) < s < b / d:
            continue
        h = (d * d + b * b) / (d + b * s)
        if all(_grid(x) for x in (s * d, b / s, h, s * h)):
            out.append(s)
    return tuple(out)


def _ports(g, axis, dims, b, raw=0, finish=0, slopes=None):
    # Choose each end separately. A return across the trunk subtracts
    # exactly the same amount from the roots, even when a tip is clipped.
    out = []
    for n, s, u, w, l in g:
        idx = AXES[axis].index(s)
        d = dims[idx]
        delta = raw - finish
        if raw and (l >= 4 * w or len(g) == 1):
            slope = round(raw / (2 * d) * 6) / 6
            length = d
        else:
            length = d
            if d > 1.25 * l:
                if abs(d - b) < 1e-8:
                    length = max(l, round(0.625 * d, 7))
                elif _near(0.75 * d, l):
                    length = round(0.75 * d, 7)
                elif raw and _near(2 * d / 3, l):
                    length = round(2 * d / 3, 7)
            opts = slopes if slopes is not None else _rays(d, b)
            slope = min(
                (0, *opts),
                key=lambda a: (
                    _error((2 * d * a if a else 2 * b) - delta, length, w, l)
                    + (0.5 if delta else 0.035) * bool(a)
                ),
            )
        width = round((2 * d * slope if slope else 2 * b) - delta, 7)
        out.append((n, idx, round(length, 7), width, slope))
    return out


def _pack(slots, dims, items, mode):
    rails = {}
    widths = {}
    rays = {}
    ends = {}
    wings = []
    clear = [0, 0]
    for j, (g, (b, raw, final, ports)) in enumerate(zip(slots, items, strict=True)):
        for n, k, l, w, s in ports:
            ends[n] = l
            widths[n] = w
            if s:
                rays[n] = [s]
                clear[k] = max(clear[k], round(b / s - dims[k], 7))
        if raw:
            rails[j] = raw, final
        wings.append(Wing(g, 2 * b, 2 * b, 0, b - (raw - final) / 2, 1))
    free = round(
        400 - 2 * sum(o.w for o in wings) - sum(a - z for a, z in rails.values()), 7
    )
    return Bank(
        Route(max(dims), dims, wings, free, 1, 0),
        ends,
        widths,
        rays,
        tuple(clear),
        mode,
    ), rails


def _depths(longs):
    # The first common feasible depth can disappear between coarse
    # grid ticks. Include interval boundaries, then sample compatible
    # pitches for 1:3, 4:9 and 1:2 rays and for hidden 5:8 fans.
    values = set()
    for n, s, u, w, l in longs:
        low = max(0.75 * l, 3 * w)
        high = min(1.25 * l, 5 * w, 48)
        for step in (0.01008, 0.93744, 0.5544, 0.002016 * 89, 0.756):
            first = ceil(low / step - 1e-8)
            last = floor(high / step + 1e-8)
            for k in {first, first + 1} if step < 0.2 else range(first, last + 1):
                if k <= last:
                    values.add(round(k * step, 6))
    return sorted(values)


def _multiple(d, pitch):
    return abs(d / pitch - round(d / pitch)) < 1e-7


def _feed(g, axis, dims, d):
    long = any(l >= 4 * w for _, s, u, w, l in g)
    if long:
        b = round(0.75 * d, 7)
        raw = round(2 * d / 3, 7)
        finish = round(d / 4, 7)
        slopes = [4 / 7]
        if _multiple(d, 0.11088):
            slopes.append(0.5)
        if _multiple(d, 0.93744):
            slopes.append(4 / 9)
        ports = _ports(g, axis, dims, b, raw, finish, slopes)
        for j, (n, side, l, w, s) in enumerate(ports):
            # Snap the extra crease to the common pitch of both
            # inverse reflections (24 * 25 grid units).
            if l < d and _multiple(d, 0.002016 * 89):
                ports[j] = (
                    n,
                    side,
                    round(d - ceil((d - l) / 0.00006 - 1e-8) * 0.00006, 7),
                    w,
                    s,
                )
        yield b, raw, finish, ports
        return
    for k in (5 / 8, 0.6, 7 / 12, 2 / 3, 0.75, 1):
        b = round(k * d, 7)
        if not _grid(d * d / b) or (k == 7 / 12 and not _multiple(d, 0.002016 * 89)):
            continue
        if k == 5 / 8 and len(g) == 1 and _multiple(d, 0.002016 * 89):
            # One half of a clipped 5:8 fan can serve a medium-width tip.
            # 17,39 and 89 occur in the reflected segment denominators.
            pitch = 17 * 39 * 89 * 4e-6
            w = g[0][3]
            delta = round(pitch * ceil((d - 1.25 * w) / (4 * pitch)), 7)
            if 0 < delta <= d / 6 and w < 0.7 * d:
                finish = round(d - 4 * delta, 7)
                yield b, d, finish, _ports(g, axis, dims, b, d, finish)
        if k == 7 / 12 or k in (0.6, 5 / 8):
            ports = _ports(g, axis, dims, b, slopes=[])
        elif k not in (0.75, 1) and any(1.25 * r[4] < d for r in g):
            continue
        else:
            ports = _ports(g, axis, dims, b, slopes=[1 / 3, 4 / 7] if k == 0.75 else [])
        if any(length < d for _, _, length, _, _ in ports) and k not in (0.75, 1):
            continue
        yield b, 0, 0, ports


def _primary(rows, axis):
    longs = [r for r in rows if r[1] in AXES[axis] and r[4] >= 4 * r[3]]
    active = [any(r[1] == s for r in rows) for s in AXES[axis]]
    pitches = _depths(longs)
    for slots in _match(rows, axis):
        if not slots or len(slots) > 4:
            continue
        for d in pitches:
            dims = tuple(d * a for a in active)
            options = [list(_feed(g, axis, dims, d)) for g in slots]
            for items in product(*options):
                bank, rails = _pack(slots, dims, items, "relief")
                if bank.route.free < 70 or not rails:
                    continue
                yield bank, rails


def _profiles(n):
    if not n or n > 5:
        return
    for k in (0.75, 1, 0.8, 2 / 3, 11 / 16):
        yield (k,) * n
    for k in (0.75, 1):
        for h in (0.75, 1, 0.8, 2 / 3, 11 / 16):
            if k == h:
                continue
            for j in range(n):
                yield tuple(k if j == i else h for i in range(n))


def _cross(rows, axis, goal, memo=None):
    # Different widths synchronize at equal depths. Different depths
    # synchronize at equal widths. Both choices admit separate tip turns.
    active = tuple(any(r[1] == s for r in rows) for s in AXES[axis])
    lengths = [0.75 * l for n, s, u, w, l in rows if s in AXES[axis]]
    if not lengths:
        yield _pack([], (0, 0), [], "open")[0]
        return
    lower = max(lengths)
    # Consecutive main pitches often induce exactly the same transverse
    # geometry. Cache by ordered source rows only within one axis of
    # this design. Never reuse positions across different body spans.
    if memo is None:
        memo = {}
    for slots in _match(rows, axis):
        n = len(slots)
        if any(len(g) == 2 and abs(g[0][2] - g[1][2]) > 0.16 for g in slots):
            continue
        names = tuple(tuple(r[0] for r in g) for g in slots)
        for profile in dict.fromkeys(_profiles(n)):
            value = goal / (4 * sum(profile))
            if not 7 <= value <= 36:
                continue
            ticks = set()
            for step in (0.033, 0.231, 0.462, 1.5, 1.617):
                for ref in (value, lower):
                    ticks.add(round(step * ceil(ref / step - 1e-7), 6))
                    if ref == value:
                        ticks.add(round(step * floor(ref / step + 1e-7), 6))
            for t in sorted(ticks):
                # A nearly exact body is sometimes too shallow for one
                # endpoint. Also try the limiting depth for the longest tip.
                if abs(t - value) > max(3, 0.22 * value) and not (
                    lower <= t <= lower + 0.5 and t < 1.4 * value
                ):
                    continue
                key = names, profile, t
                if key in memo:
                    yield memo[key]
                    continue
                hs = tuple(round(k * t, 7) for k in profile)
                if any(not _grid(t * t / h) for h in hs):
                    continue
                dims = tuple(t * a for a in active)
                items = [(b, 0, 0, _ports(g, axis, dims, b)) for g, b in zip(slots, hs)]
                memo[key] = _pack(slots, dims, items, "variable")[0]
                yield memo[key]
        if n and all(active):
            h = goal / (4 * n)
            for b in {round(1.5 * round(h / 1.5), 6), round(0.3 * round(h / 0.3), 6)}:
                if not 10 <= b <= 32:
                    continue
                for ratios in ((1, 1.1), (1.1, 1), (1, 4 / 3), (4 / 3, 1)):
                    dims = tuple(round(b * k, 7) for k in ratios)
                    if any(not _grid(d * d / b) for d in dims):
                        continue
                    items = [(b, 0, 0, _ports(g, axis, dims, b)) for g in slots]
                    yield _pack(slots, dims, items, "unequal")[0]


def _expected(bank):
    count = cost = 0
    for wing in bank.route.wings:
        for n, s, u, w, l in wing.group:
            actual = bank.ends[n]
            width = bank.widths[n]
            count += int(_near(actual, l) and _near(width, w))
            cost += _error(width, actual, w, l)
    return count, cost


def _pool(rows, axis, target, margins, memo):
    goal = 400 - sum(margins) - target
    best = {}
    for b in _cross(rows, axis, goal, memo):
        span = b.route.free - sum(margins)
        if span <= 0:
            continue
        fit = min(span / target, target / span)
        if fit < 0.75:
            continue
        hits, cost = _expected(b)
        # Reserve interior waste strips between live roots if this
        # preserves both ends of the trunk for the contour.
        gaps = [k for k, g in enumerate(b.route.wings) if not g.group]
        for k in gaps:
            if k == 0 or k == len(b.route.wings) - 1:
                cost += 0.1
        status = b.mode, len(b.route.wings), round(sum(b.route.margins) / 2), hits
        score = hits + 9 * fit - 0.12 * cost - 0.04 * len(b.rays)
        if status not in best or score > best[status][0]:
            best[status] = score, b
    return [b for _, b in sorted(best.values(), key=lambda z: -z[0])[:16]]


def offers(subject, groups):
    rows = subject[4]
    count = len(rows)
    top = {}
    for axis in range(2):
        if not any(s in AXES[axis] and l >= 4 * w for n, s, u, w, l in rows):
            continue
        j = 1 - axis
        cache = {}
        memo = {}
        primary = {}
        for b, turns in _primary(rows, axis):
            span = b.route.free
            if span < 0.75 * subject[2 + axis] + 14:
                continue
            hits, cost = _expected(b)
            key = b.route.margins, len(turns), len(b.route.wings), round(span / 4), hits
            value = cost + 0.03 * len(b.rays)
            if key not in primary or value < primary[key][0]:
                primary[key] = value, b, turns
        for cost, q, turns in primary.values():
            d = q.route.margins
            if d not in cache:
                cache[d] = _pool(rows, j, subject[2 + j], d, memo)
            gaps = _spacing(q)
            for t in cache[d]:
                body = [q.route.free - sum(t.route.margins), t.route.free - sum(d)]
                fit = overlap(subject[2:4], body[::-1] if axis else body)
                if fit < 0.75:
                    continue
                result = _locate(q, axis, t, turns, separations=gaps)
                if not result:
                    continue
                x, rails = result
                y = _place(t, j, d, q.clear, False, separations=_spacing(t))
                if not y:
                    continue
                hits = x[5] + y[5]
                long = len(x[7] + y[7])
                quality = (
                    len(hits) == count,
                    long,
                    len(hits),
                    fit + 0.0025 * (x[4] + y[4]) - 0.002 * len(t.rays),
                )
                key = (
                    axis,
                    len(q.route.wings),
                    len(t.route.wings),
                    len(rails),
                    t.mode,
                    len(q.rays),
                )
                if key in top and quality <= top[key][0]:
                    continue
                p = _item(
                    (0, axis, (t, q), y, x, None, False)
                    if axis
                    else (0, axis, (q, t), x, y, None, False)
                )
                p.update(rails=rails, coordinated=True, priority="relief")
                top[key] = quality, p
    for _, item in sorted(top.values(), key=lambda z: z[0], reverse=True):
        if (
            len(item["rails"]) > 1
            and any(set(a["tips"]) < set(b["tips"]) for a in groups for b in groups)
            and not any("depth" in g or "clearance_fraction" in g for g in groups)
        ):
            _reserve(item, rows, groups)
        if len(item["rails"]) == 1:
            item = fold_corner(item, subject, groups)
            if item.get("corner") and not any(
                "depth" in g or "clearance_fraction" in g for g in groups
            ):
                item["shoulders"] = _corner_groups(groups)
        yield item


def _free_corner(item, rows, sets):
    """Move whole stations away from two shoulders competing for a corner."""
    axis = item["first"]

    def edge(side):
        return [n for n, s, t, w, l in sorted(rows, key=lambda r: r[2]) if s == side]

    # When the nested strip is on the transverse pass, translating it
    # cannot free its hinge. Move only the first station on the live rail.
    for a, side in enumerate(AXES[1 - axis]):
        run = edge(side)
        for child in sets:
            if not any(child < parent <= set(run) for parent in sets):
                continue
            for b, across in enumerate(AXES[axis]):
                end = run[-len(child) :] if b else run[: len(child)]
                if set(end) == child and set(edge(across)) in sets:
                    return _shift(item, rows, axis, 1 - 2 * a, 0.08, outer=True)
    for a, side in enumerate(AXES[axis]):
        run = edge(side)
        for child in sets:
            if not any(child < parent <= set(run) for parent in sets):
                continue
            for b, across in enumerate(AXES[1 - axis]):
                end = run[-len(child) :] if b else run[: len(child)]
                if set(end) != child or set(edge(across)) not in sets:
                    continue
                _shift(item, rows, axis, 1 - 2 * b, 0.03)
                _shift(item, rows, 1 - axis, 1 - 2 * a, 0.04)
                return


def _shift(item, rows, i, direction, share, *, outer=False):
    span = item["body"][i]
    target = {n: t for n, s, t, w, l in rows}
    rails = [r for r in item["rails"] if r[0] == i]
    parts = [r for r in item["spec"]["parts"] if r["side"][0].upper() in AXES[i]]
    end = int(direction > 0)
    reserve = item["clearance"][1 - i][end]
    if i != item["first"]:
        reserve = max(reserve, item["depths"][1 - i][end])
    slack = span * share if outer else round(span * share)
    if outer:
        ordered = sorted(parts, key=lambda r: direction * r["at"])
        if not ordered:
            return
        root = ordered[0]
        parts = [r for r in ordered if r["at"] == root["at"]]
        following = ordered[len(parts) :]
        if not following or not any(r[1] == root["at"] for r in rails):
            return
        other = following[0]
        d = max(item["depths"][i])
        a, b = root["width"] / 2, other["width"] / 2
        reach = max(a + b, d * d / a + d * d / b - a - b)
        slack = min(slack, abs(other["at"] - root["at"]) - reach - 0.5)
    for part in parts:
        x = part["at"]
        half = part["width"] / 2
        for _, center, raw, final in rails:
            if center == part["at"]:
                x -= (raw - final) / 2
                half -= (raw - final) / 2
            elif center < part["at"]:
                x -= raw - final
        slack = min(slack, (span - x if end else x) - half - reserve - 0.5)
        if part["id"] in target:
            slack = min(
                slack, 0.0799 * span + direction * (target[part["id"]] * span - x)
            )
    step = direction * max(0, floor(slack * 1e6) / 1e6)
    if outer:
        rails = [r for r in rails if r[1] == root["at"]]
    for part in parts:
        part["at"] = round(part["at"] + step, 6)
    for rail in rails:
        rail[1] = round(rail[1] + step, 6)
    return bool(step)


def _reserve(item, rows, groups):
    sets = [set(g["tips"]) for g in groups]
    moved = _free_corner(item, rows, sets)
    item["shoulders"] = [
        dict(
            g,
            root_carrier=True,
            clearance_fraction=0.35
            if any(s < t for s in sets)
            else 0.999
            if any(t < s for s in sets)
            else 0.9999,
        )
        for g, t in zip(groups, sets)
    ]
    return moved


def propose(subject, thin=None, *, insets=True, groups=(), stock=None, memory=None):
    base = previous(
        subject, thin, insets=insets, groups=groups, stock=stock, memory=memory
    )
    new = list(islice(offers(subject, groups), 3)) if insets else []
    if not new:
        yield from base
        return
    old = list(islice(base, 3))
    new = [_prepare(p, subject, groups, stock or {}, memory) for p in new]
    # Keep existing successful allocations available. When two long
    # shafts meet a transverse compound joint try freeing its hinge on
    # the old chart as well. Never mutate the untouched fallback.
    extra = []
    if (
        old
        and len(old[0]["rails"]) > 1
        and not any("depth" in g or "clearance_fraction" in g for g in groups)
    ):
        changed = deepcopy(old[0])
        if _reserve(changed, subject[4], groups):
            changed["priority"] = "relief"
            extra.append(_prepare(changed, subject, groups, stock or {}, memory))
    if old and old[0].get("corner"):
        # A corner return under a nested joint may cut a material path.
        # Preserve both the deep carrier and the released lip.
        choices = [new[0], *old[1:], old[0], *new[1:]]
    elif old:
        alternatives = extra + old[1:] + new[1:]

        def backup(p):
            return (
                p in extra,
                len(p.get("long_shapes", [])),
                p.get("forecast", 0),
                p["allocation"]["expected_gain"],
            )

        if alternatives:
            alternatives.sort(key=backup, reverse=True)
        first = [new[0], old[0]]
        if old[0].get("forecast", 0) > new[0]["forecast"] and len(
            old[0].get("long_shapes", ())
        ) >= len(new[0]["long_shapes"]):
            first.reverse()
        choices = [*first, *alternatives]
    else:
        choices = new
    yield from choices
    yield from base


def select(case, seconds=None):
    from split_plan import select as previous_select

    rows = case["subject"][4]
    if not any(l >= 4 * w for _, _, _, w, l in rows):
        return previous_select(case, seconds)

    def merit(i):
        r = case["trials"][i]
        peak = max(r["intermediate_peak"], r["max_layers"])
        thin = r["layer_budget"]["thin_peak"]
        fit = overlap(case["subject"][2:4], r["body"])
        long = len(r["retained_four"])
        short = len(r["retained_short"])
        groups = len(r["completed_groups"])
        complete = bool(
            long
            and short
            and groups == len(case["requested_groups"])
            and fit >= 0.75
            and r["spine"]
            and peak <= 51
            and thin <= 17
        )
        whole = r["parts"] == 1
        # Prefer one verified solution satisfying all constraints over
        # stronger single metrics on incompatible sheets.
        return (
            complete,
            groups,
            whole,
            long,
            bool(short),
            bool(r["spine"]),
            r["parts"],
            short,
            r["iou"]
            + 0.12 * fit
            - 0.002 * peak
            - 0.004 * thin
            - 0.05 * r["layer_budget"]["concentration"],
        )

    return max(
        (
            i
            for i, r in enumerate(case["trials"])
            if eligible(case, r) and (seconds is None or r["finished_s"] <= seconds)
        ),
        key=merit,
        default=None,
    )
