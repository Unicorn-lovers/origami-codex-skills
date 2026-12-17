"""Co-design the attachment stations and the unobstructed runs behind the tips."""

from itertools import chain, islice, permutations, product
from math import floor
from typing import NamedTuple

from edge_return import _margin, proposals, split_depths
from limb_plan import eligible
from limb_plan import propose as single
from practice_search import digest
from sheet_plan import AXES, Route, Wing, overlap
from spoke_fold import RAYS
from workshop_form import SIDES


class Bank(NamedTuple):
    route: Route
    ends: dict
    widths: dict
    rays: dict
    clear: tuple
    mode: str


def _banks(rows, axis):
    from reachable_design import match

    sides = AXES[axis]
    slots = match(rows, sides)
    if not slots:
        yield Bank(Route(0, (0, 0), [], 400, 1, 0), {}, {}, {}, (0, 0), "open")
        return
    active = [any(r[1] == s for r in rows) for s in sides]
    widths = [
        9,
        12,
        13.5,
        15,
        16.5,
        18,
        19.5,
        21,
        22.5,
        24,
        27,
        30,
        31.5,
        33,
        36,
        40.5,
        45,
        48,
    ]
    if any(s in sides and l >= 4 * w for _, s, _, w, l in rows):
        widths.extend([11.25, 15.75, 20.25, 24.75, 29.25, 33.75, 38.25])
    for b in widths:
        free = 400 - 4 * b * len(slots)
        if free < max(40, 2 * b * len(slots) + 1):
            continue
        ends = [b * a for a in active]
        depths = [tuple(ends)]
        if all(active):
            for d in [b * 0.75, b * 2 / 3, b * 0.5, b * 1.25]:
                if abs(d * d / b - round(d * d / b, 5)) < 1e-8:
                    depths.extend([(b, d), (d, b)])
        for margins in depths:
            options = [(2 * b, [])]
            if b % 0.75 == 0:
                options.extend([(b, [0.5]), (b / 2, RAYS[2])])
            if b % 2.25 == 0:
                options.append((b / 4, RAYS[4]))
            for target in (None, 0, 1):
                if target is not None and margins[target] != b:
                    continue
                rays = {}
                reach = [0, 0]
                widths = {}
                wings = []
                for g in slots:
                    for n, s, _, w, l in g:
                        j = sides.index(s)
                        d = margins[j]

                        # Opposite ends need not use the same angular intervals.
                        def price(option, w=w, l=l, d=d):
                            r, turns = option
                            ok = abs(r / w - 1) <= 0.25 and abs(d / l - 1) <= 0.25
                            return (
                                abs(r / w - 1)
                                + 0.06 * len(turns)
                                - ok
                                * (
                                    1
                                    + 0.4 * (l >= 2 * w and d >= 2 * r)
                                    + 2 * (l >= 4 * w and d >= 4 * r)
                                )
                            )

                        r, turns = (
                            min(options, key=price)
                            if b == d and target in (None, j)
                            else options[0]
                        )
                        widths[n] = r
                        if turns:
                            reach[j] = max(reach[j], d / turns[0] - d)
                            rays[n] = turns
                    wings.append(Wing(g, 2 * b, 2 * b, 0, b, 3))
                if not rays and target is not None:
                    continue
                if (
                    target is not None
                    and not reach[1 - target]
                    and (not active[1 - target] or margins[1 - target] != b)
                ):
                    continue
                yield Bank(
                    Route(max(margins), margins, wings, free, 3, 0),
                    {},
                    widths,
                    rays,
                    tuple(reach),
                    "spoke" if rays else "open",
                )
        route, folds, roots = _margin(rows, axis, sides[0], b, b, b)
        if min(roots.values()) < 2 * b:
            yield Bank(route, folds, roots, {}, (0, 0), "rail")

    for side, d, b in split_depths(rows, axis):
        bank, ends, roots = _margin(rows, axis, side, d, b, b)
        if any(
            s == side
            and l >= 4 * w
            and d >= 4 * roots[n]
            and abs(roots[n] / w - 1) <= 0.25
            for n, s, _, w, l in rows
        ):
            yield Bank(bank, ends, roots, {}, (0, 0), "rail")


def _shortlist(subject, i):
    """Bound the joint search while preserving depth and clearance alternatives."""
    ranks = []
    sides = AXES[i]
    for bank in _banks(subject[4], i):
        merit = -0.008 * abs(bank.route.free - 42 - subject[i + 2])
        for n, s, _, w, l in subject[4]:
            if s not in sides:
                continue
            width = bank.widths[n]
            d = bank.ends.get(n, bank.route.margins[sides.index(s)])
            err = abs(width / w - 1), abs(d / l - 1)
            if max(err) <= 0.25:
                merit += (
                    1
                    + 0.5 * (l >= 2 * w and d >= 2 * width)
                    + 2.4 * (l >= 4 * w and d >= 4 * width)
                )
            merit -= 0.18 * min(3, sum(err))
        ranks.append((merit, bank))
    counts = {}
    seen = set()
    for _, bank in sorted(ranks, key=lambda a: a[0], reverse=True):
        mode = bank.mode
        key = mode, bank.route.free, bank.clear, bank.route.margins
        if key in seen:
            continue
        seen.add(key)
        counts[mode] = counts.get(mode, 0) + 1
        if counts[mode] <= {"rail": 26, "open": 11, "spoke": 26}[mode]:
            yield bank


def _place(bank, i, margins, clear, first, *, separations=None):
    route, ends, widths, rays, _, _mode = bank
    span = route.free - sum(margins)
    if span < 40 or (not first and span <= sum(margins)):
        return
    if not route.wings:
        return span, [], {}, {}, 0, [], [], []
    lo, hi = [max(x, 0 if first else d) for x, d in zip(clear, margins)]
    gap = (
        span
        - lo
        - hi
        - sum(2 * o.guard for o in route.wings)
        - 0.5 * (1 + len(route.wings))
    )
    if gap < 0:
        return
    # Allocate ordered slack. A binding exclusion on one edge may displace
    # several downstream stations. Consider the limits of each fit interval.
    base = []
    x = lo
    for o in route.wings:
        x += o.guard + 0.5
        base.append(x)
        x += o.guard
    if separations is not None:
        # The two outer rays share the same free edge interval.
        # Compute their total reach before allocating the ordered slack.
        base = [base[0]]
        for step in separations:
            base.append(base[-1] + step + 0.5)
        gap = span - hi - base[-1] - route.wings[-1].guard - 0.5
        if gap < 0:
            return
    starts = {0, gap}
    data = []
    for x, o in zip(base, route.wings):
        goal = []
        for n, s, t, w, l in o.group:
            r = widths[n]
            d = ends.get(n, route.margins[AXES[i].index(s)])
            err = abs(d / l - 1) + abs(r / w - 1)
            ok = max(abs(d / l - 1), abs(r / w - 1)) <= 0.25
            four = l >= 4 * w and d >= 4 * r
            two = l >= 2 * w and d >= 2 * r
            credit = ok * (1 + 0.38 * two + 2.4 * four + 0.14 * (l >= 2 * w))
            goal.append((n, t, err, credit, two, four))
            for k in (0, -0.0799, 0.0799):
                z = round((t + k) * span - x, 3)
                if 0 < z < gap:
                    starts.add(z)
        data.append(goal)
    offsets = sorted(starts)
    dp = [(0, ())] * len(starts)
    for mid, goal in zip(base, data):
        best = (-float("inf"), ())
        for j, offset in enumerate(offsets):
            pos = round(mid + offset, 4)
            cost, path = dp[j]
            for _, t, err, credit, _, _ in goal:
                dist = abs(pos / span - t)
                cost += credit * (dist <= 0.08) - 0.18 * min(3, err) - 0.85 * dist
            best = max(best, (cost, path + (pos,)))
            dp[j] = best
    merit, stations = dp[-1]
    parts = []
    tuck = {}
    turns = {}
    hits = []
    two = []
    four = []
    for j, (pos, o, goal) in enumerate(zip(stations, route.wings, data)):
        for n, t, _, credit, x, y in goal:
            if credit and abs(pos / span - t) <= 0.08:
                hits.append(n)
                if x:
                    two.append(n)
                if y:
                    four.append(n)
        for side, d in zip(AXES[i], route.margins):
            if not d:
                continue
            n = next((k for k, s, *_ in o.group if s == side), None)
            if n is None:
                n = f"__return_{side}_{j}"
                tuck[n] = 0
            if ends.get(n, d) < d:
                tuck[n] = ends[n]
            if o.root < o.w:
                turns[n] = [
                    round(o.root * k / 2, 7)
                    for k in range(1, 33, 2)
                    if o.root * k < o.w - 1e-8
                ]
            parts.append(
                {"side": SIDES[side], "id": n, "at": pos, "length": d, "width": o.w}
            )
    merit -= (
        0.048 * sum(map(len, rays.values()))
        + 0.055 * sum(map(len, turns.values()))
        + 0.12 * len(tuck)
    )
    return span, parts, tuck, turns, merit, hits, two, four


def local(subject, groups=()):
    branches = {n for g in groups for n in g["tips"]}
    banks = [list(_shortlist(subject, i)) for i in range(2)]
    cache = {}
    pool = []
    for (j, a), (k, b) in product(*map(enumerate, banks)):
        if not a.rays and not b.rays:
            continue
        if sum(a.clear) >= b.route.free - sum(a.route.margins) or sum(
            b.clear
        ) >= a.route.free - sum(b.route.margins):
            continue
        for first in (0, 1):
            if not (a, b)[first].route.wings or (b, a)[first].mode == "rail":
                continue
            placed = []
            for i, t, bank, other in ((0, j, a, b), (1, k, b, a)):
                key = i, t, other.route.margins, other.clear, first
                if key not in cache:
                    cache[key] = _place(
                        bank, i, other.route.margins, other.clear, i == first
                    )
                if not cache[key]:
                    break
                placed.append(cache[key])
            if len(placed) != 2:
                continue
            x, y = placed
            body = [x[0], y[0]]
            hits = x[5] + y[5]
            dual = bool(x[6] and y[6])
            score = (
                x[4]
                + y[4]
                + 0.6 * dual
                + 0.12 * len(branches.intersection(hits))
                + 3.2 * overlap(subject[2:4], body)
            )
            unequal = any(
                0 < min(q.route.margins) < max(q.route.margins) for q in (a, b)
            )
            for q in (a, b):
                if not min(q.route.margins):
                    continue
                long_side = max(q.route.margins)
                if any(
                    p["id"] in x[7] + y[7]
                    and p["length"] == long_side
                    and long_side > min(q.route.margins)
                    for p in (x[1] if q is a else y[1])
                ):
                    score += 0.28
            score += 0.16 * unequal
            hybrid = "rail" in (a.mode, b.mode)
            pool.append((score - 0.15 * hybrid, first, hybrid, unequal, a, b, placed))
    for _, first, hybrid, unequal, a, b, (x, y) in sorted(
        pool, key=lambda r: r[0], reverse=True
    ):
        yield {
            "spec": {"parts": x[1] + y[1], "spokes": {**a.rays, **b.rays}},
            "body": [x[0], y[0]],
            "tuck": {**x[2], **y[2]},
            "insets": {**x[3], **y[3]},
            "rails": [],
            "first": first,
            "priority": "clearance",
            "method": "spoke-rail" if hybrid else "spoke",
            "forecast": len(x[5] + y[5]),
            "long_shapes": x[7] + y[7],
            "double_shapes": x[6] + y[6],
            "depths": [list(q.route.margins) for q in (a, b)],
            "clearance": [list(q.clear) for q in (a, b)],
            "unequal": unequal,
        }


def shorter(item, subject):
    """Fit a Z fold between occupied runs. Preserve every fitted attachment."""
    best = None
    size = item["body"]
    price = overlap(subject[2:4], size) + 0.04
    positions = {n: t for n, _, t, *_ in subject[4]}
    for i, span in enumerate(size):
        if span <= subject[i + 2] + 4:
            continue
        clear = item["clearance"][1 - i]
        ends = item["depths"][1 - i]
        lo, hi = (max(x, y) + 1 for x, y in zip(clear, ends))
        stations = {}
        for p in item["spec"]["parts"]:
            if int(p["side"] in ("left", "right")) == i:
                stations.setdefault(p["at"], []).append(p)
        # No pleat across the longitudinal returns of a thick band. Its
        # entire stack would be tripled by the trunk correction.
        if any(
            p["id"] in item["insets"]
            for p in item["spec"]["parts"]
            if int(p["side"] in ("left", "right")) != i
        ):
            continue
        gaps = []
        for x, parts in sorted(stations.items()):
            b = parts[0]["width"] / 2
            guard = max([b] + [p["length"] ** 2 / b - b for p in parts]) + 1
            gaps.append((lo, x - guard))
            lo = x + guard
        gaps.append((lo, span - hi))
        for left, right in gaps:
            mid = round((left + right) / 2, 5)
            for a in range(
                floor(min((right - left) / 3, (span - subject[i + 2]) / 2)), 1, -1
            ):
                body = size.copy()
                body[i] -= 2 * a
                merit = overlap(subject[2:4], body)
                if merit <= price:
                    break
                if any(
                    abs(x / span - positions[n])
                    <= 0.08
                    < abs((x - (2 * a if x > mid else 0)) / body[i] - positions[n])
                    for x, g in stations.items()
                    for p in g
                    if (n := p["id"]) in positions
                ):
                    continue
                price = merit
                best = dict(
                    item,
                    body=body,
                    rails=[[i, mid, 3 * a, a]],
                    original_body=size,
                    priority="trunk",
                )
                break
    return best


def landing(subject):
    """Design a vacant landing before placing the second bank.

    Use opposite depths 10:9. The normal projection d²/b is integral when
    d=0.9k, b=0.81k. A transverse pleat needs 3a in the open trunk and
    leaves a. Reserve that a, then lift the stations back by 2a.
    """
    rows = subject[4]
    menu = []
    for side in sorted({s for _, s, _, w, l in rows if l >= 4 * w}):
        i = int(side in "LR")
        sides = AXES[i]
        short = {n for n, s, *_ in rows if s in sides and s != side}
        if not short:
            continue
        cross = [b for b in _shortlist(subject, 1 - i) if b.rays and b.mode == "spoke"]
        for k in range(12, 56):
            d, b = round(k * 0.9, 2), round(k * 0.81, 2)
            if not any(
                s == side and l >= 4 * w and 0.75 * l <= d <= 1.25 * l
                for _, s, _, w, l in rows
            ):
                continue
            route, ends, widths = _margin(rows, i, side, d, b, b, prefer=short)
            bank = Bank(route, ends, widths, {}, (0, 0), "rail")
            for other in cross:
                x = _place(bank, i, other.route.margins, other.clear, True)
                if not x or not x[7] or not short.intersection(x[5]):
                    continue
                original = other.route.free - sum(route.margins)
                gap = original - subject[3 - i]
                for edge in (0, 1):
                    for a in range(min(100, floor(gap / 2)), 1, -2):
                        clear = [0, 0]
                        clear[edge] = route.margins[edge] + a + 2
                        fit = other._replace(
                            route=other.route._replace(free=other.route.free - 2 * a)
                        )
                        y = _place(fit, 1 - i, route.margins, clear, False)
                        if not y:
                            continue
                        size = [x[0], y[0]][:: 1 - 2 * i]
                        center = route.margins[edge] + 1 + 1.5 * a
                        if edge:
                            center = original - center
                        pieces = x[1] + [
                            dict(p, at=round(p["at"] + (0 if edge else 2 * a), 5))
                            for p in y[1]
                        ]
                        score = x[4] + y[4] + 4 * overlap(subject[2:4], size)
                        menu.append(
                            (
                                score,
                                {
                                    "spec": {"parts": pieces, "spokes": other.rays},
                                    "body": size,
                                    "tuck": {**x[2], **y[2]},
                                    "insets": x[3],
                                    "rails": [[1 - i, round(center, 5), 3 * a, a]],
                                    "first": i,
                                    "method": "spoke-rail",
                                    "priority": "landing",
                                    "depths": [
                                        list(route.margins),
                                        list(other.route.margins),
                                    ][:: 1 - 2 * i],
                                    "forecast": len(x[5] + y[5]),
                                    "long_shapes": x[7],
                                },
                            )
                        )
                        if len(y[5]) == sum(len(w.group) for w in other.route.wings):
                            break
    for _, item in sorted(menu, key=lambda t: t[0], reverse=True):
        yield item


def propose(subject, thin=None, *, insets=True, groups=()):
    fallback = single(subject, thin, insets=insets, groups=groups)
    isolated = local(subject, groups) if insets else iter(())
    opposite = proposals(subject, groups) if insets else iter(())
    radial = next(isolated, None)
    deep = next(opposite, None)
    # Reserve one trial for a different construction, not another small
    # adjustment to an identical set of ribs.
    first = (
        [deep, radial]
        if deep and (not radial or not radial["long_shapes"])
        else [radial, deep]
    )
    if radial and not deep:
        for alt in islice(isolated, 260):
            if (
                alt["method"] != radial["method"]
                and alt["forecast"] >= radial["forecast"] - 1
            ):
                first[1] = alt
                break
            if (
                not first[1]
                and alt["unequal"] != radial["unequal"]
                and alt["body"] != radial["body"]
            ):
                first[1] = alt
    if radial and radial["long_shapes"]:
        compact = shorter(radial, subject)
        if compact and (not deep or compact["forecast"] >= deep["forecast"]):
            first = [radial, compact]
    seen = set()
    if len({s in "LR" for _, s, *_ in subject[4]}) == 1:
        from waist import shape

        standard = next(fallback, None)
        if standard:
            fitted = next(shape(standard, subject), None)
            fallback = chain([fitted, standard], fallback)
    for item in chain(first, fallback, opposite, isolated):
        if not item:
            continue
        key = digest([item[k] for k in ("spec", "first", "insets", "tuck", "rails")])
        if key not in seen:
            seen.add(key)
            yield dict(item, method=item.get("method", "single"))
            if insets and len(seen) == 3:
                yield from islice(landing(subject), 3)


def select(case, seconds=None):
    goal = case["subject"]
    axes = {n: s in "LR" for n, s, *_ in goal[4]}

    def quality(i):
        r = case["trials"][i]
        peak = max(r["intermediate_peak"], r["layer_budget"]["peak"])
        trunk = overlap(goal[2:4], r["body"])
        four = r["retained_four"]
        both = len({axes[n] for n in r["retained_long"]}) == 2
        return (
            len(r["completed_groups"]),
            1.55 * r["parts"]
            + 0.65 * r["iou"]
            + 0.45 * trunk
            + 0.09 * len(r["retained_long"])
            + 0.40 * len(four)
            + 0.10 * both
            - 0.004 * peak
            - 0.18 * r["layer_budget"]["concentration"],
        )

    return max(
        (
            i
            for i, r in enumerate(case["trials"])
            if eligible(case, r) and (seconds is None or r["finished_s"] <= seconds)
        ),
        key=quality,
        default=None,
    )


def shoulders(req, projected, body, targets):
    """Before dropping a branch, change how much paper adjacent groups reserve."""
    from shoulder import plan

    if not 2 <= len(req) <= 4 or any("depth" in g for g in req):
        return
    w, h = body
    anchors = [(0, 0), (w, 0), (0, h), (w, h)]
    choices = []
    for variant in permutations(req):
        for scale in (1, 0.45, 0.14):
            if list(variant) == req and scale == 1:
                continue
            selected = []
            try:
                for g in variant:
                    depth = (
                        min(
                            min(projected[n]["length"] for n in g["tips"]), w / 4, h / 4
                        )
                        * 0.4
                        * scale
                    )
                    selected.append(dict(g, depth=depth))
                test = plan(anchors, projected, selected, targets)
            except ValueError:
                continue
            choices.append(
                (min(r["clearance"] - r["depth"] for r in test) * scale, selected)
            )
    for _, selected in sorted(choices, key=lambda pair: pair[0], reverse=True)[:2]:
        yield selected
