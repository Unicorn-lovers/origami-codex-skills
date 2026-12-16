"""Plan opposed roots, local tapers and empty trunk folds in one frame."""

from itertools import product
from math import ceil, floor

from delta_plan import Bank, _place
from edge_return import _margin
from limb_plan import eligible
from practice_search import digest
from sheet_plan import AXES, Route, Wing, alignments, overlap
from spoke_fold import RAYS

# Half of a ridge gives maximum room, but the returned leaves overlap
# inside the tapered tip. At 72% the three-ray pattern tested thinner.
# Both are hypotheses until the closed states have been reconstructed.
OPEN_LIP = 0.72


def _pairings(rows, axis):
    """Share one return, or pay for another station when the roots conflict."""
    grouped = list(alignments(rows, axis))
    yield from grouped
    for k, g in enumerate(grouped[0]):
        if len(g) < 2:
            continue
        a, b = g
        if abs(a[2] - b[2]) <= 0.16 and max(a[3], b[3]) <= min(a[3], b[3]) * 5 / 3:
            continue
        single = [(q,) for q in sorted(g, key=lambda p: p[2])]
        yield (*grouped[0][:k], *single, *grouped[0][k + 1 :])


def _tapers(b, turned):
    # A ray of slope s terminates at lip/s. Reject incompatible decimal
    # intersections before asking the mesh builder to split the square.
    lip = b * turned
    yield 2 * lip, ()
    for rays in (
        [0.5],
        [0.375],
        [1 / 3],
        RAYS[2],
        RAYS[2.5],
        [0.125, 0.375, 2 / 3],
        RAYS[4],
    ):
        if rays[0] >= lip / b:
            continue
        coords = []
        for s in rays:
            stop = lip / s
            coords.extend([stop, b * s, 2 * b / (1 + s)])
            if lip < b:
                if 2 * lip / (1 + s) > b:
                    coords.append((2 * lip - b) / s)
                else:
                    coords.extend(
                        [2 * lip / (1 + s), min(stop, (2 * b - 2 * lip) / (1 - s))]
                    )
        if all(abs(u - round(u, 7)) < 1e-8 for u in coords):
            yield round(2 * b * rays[0], 7), rays


def _fans(slots, axis, b, dims, fold, options):
    """Optimize both ends of each station with a common material width."""
    sides = AXES[axis]
    wings = []
    widths = {}
    ends = {}
    rays = {}
    clear = [0, 0]
    for g in slots:
        best = None
        for turned in (fold, 1) if fold != 1 else (1,):
            if turned != 1 and any(
                z
                and (
                    z * z <= b * b * (1 - turned)
                    or abs(
                        z
                        - b * b * (1 - turned) / z
                        - round(z - b * b * (1 - turned) / z, 6)
                    )
                    > 1e-8
                )
                for z in dims
            ):
                continue
            cost = 0.11 * (turned != 1)
            records = []
            for n, s, _, w, l in g:
                j = sides.index(s)
                z = dims[j]
                choices = options[turned] if z == b else options[turned][:1]
                winner = None
                for r, angles in choices:
                    y = z
                    if z == b and not angles and l < z * 0.8:
                        y = max(l, z * 0.5625)
                    dx, dy = abs(r / w - 1), abs(y / l - 1)
                    fit = max(dx, dy) <= 0.25
                    extra = 1.5 * (l >= 4 * w and y >= 4 * r) + 0.28 * (
                        l >= 2 * w and y >= 2 * r
                    )
                    risk = (
                        0.055 * len(angles)
                        + 0.13 * (y < z)
                        + 0.36 * (turned != fold and l >= 4 * w)
                    )
                    price = 0.25 * min(3, dx + dy) + risk - fit * (1 + extra)
                    if winner is None or price < winner[0]:
                        winner = price, n, j, y, r, angles
                cost += winner[0]
                records.append(winner)
            if best is None or cost < best[0]:
                best = cost, turned, records
        _, turned, records = best
        for _, n, j, y, r, angles in records:
            widths[n] = r
            ends[n] = y
            if angles:
                rays[n] = angles
                clear[j] = max(clear[j], round(b * turned / angles[0] - b, 6))
        wings.append(Wing(g, 2 * b, round(2 * b * turned, 7), 0, b, 3))
    returned = any(o.w > o.root for o in wings)
    return Bank(
        Route(max(dims), dims, wings, 400 - 4 * b * len(slots), 3, 0),
        ends,
        widths,
        rays,
        tuple(clear),
        "mixed" if returned else "local",
    )


def _banks(subject, i):
    rows = subject[4]
    sides = AXES[i]
    active = [any(s == k for _, s, *_ in rows) for k in sides]
    if not any(active):
        yield Bank(Route(0, (0, 0), [], 400, 1, 0), {}, {}, {}, (0, 0), "local")
        return
    wants = [r for r in rows if r[1] in sides]
    lengths = {l for _, _, _, _, l in wants}
    slender = [r for r in wants if r[4] >= 4 * r[3]]
    sizes = set(range(10, 46, 2)) | {1.5 * k for k in range(7, 31)}
    sizes.update(2.25 * k for k in range(5, 19))
    sizes.update(2.475 * k for k in range(5, 18))
    sizes.update(1.575 * k for k in range(7, 27))
    sizes.update(
        0.86625 * k
        for k in range(12, 48)
        if any(0.75 * l <= 0.86625 * k <= 1.25 * l for *_, l in slender)
    )
    # A regular pitch misses feasible slivers where the long-tip minimum
    # almost fills the sheet. Round outward to the first admissible ray.
    for _, _, _, w, l in slender:
        for step in (0.2475, 0.3465):
            sizes.add(step * ceil(max(3 * w, 0.75 * l) / step))
    for slots in _pairings(rows, sides):
        for b in sorted({round(d, 6) for d in sizes}):
            if len(slots) * (6 * b + 0.5) + 0.5 > 400:
                continue
            dims = tuple(k * b for k in active)
            opts = {k: list(_tapers(b, k)) for k in (1, 0.5, OPEN_LIP)}
            for f, options in opts.items():
                if f == OPEN_LIP and not any(
                    ang and ang[0] == 0.125 for _, ang in options
                ):
                    continue
                yield _fans(slots, i, b, dims, f, opts)
                if f != OPEN_LIP and all(active) and b % 1.5 == 0:
                    for j in range(2):
                        for m in (0.75, 1.25):
                            if (
                                m * b < min(lengths) * 0.75
                                or m * b > max(lengths) * 1.25
                            ):
                                continue
                            pair = (b, m * b) if j else (m * b, b)
                            yield _fans(slots, i, b, pair, f, opts)
            if b % 1.5 == 0:
                yield Bank(
                    *_margin(rows, i, sides[0], b, b, b, groups=slots),
                    {},
                    (0, 0),
                    "rail",
                )
        if not all(active):
            # A shallow, wide projection can share a margin with narrower
            # fans if only one edge opens. Reserve its reflected overhang.
            for m in (1.25, 1.4):
                for b in (1.25 * k for k in range(6, 29)):
                    d = round(b * m, 6)
                    if not any(
                        0.75 * l <= d <= 1.25 * l and 0.75 * w <= 2 * b <= 1.25 * w
                        for _, _, _, w, l in wants
                    ):
                        continue
                    route, ends, widths = _margin(
                        rows, i, sides[active.index(True)], d, b, b, groups=slots
                    )
                    if all(o.root == o.w for o in route.wings):
                        yield Bank(route, ends, widths, {}, (0, 0), "local")
        # A longer exposed end uses a narrower band. The reflected extension
        # d²/b and the two inset intersections must remain on the CP lattice.
        for side in sides:
            short = {n for n, s, _, w, l in wants if s != side and l < 2 * w}
            for k in range(10, 56):
                d, b = round(0.9 * k, 2), round(0.81 * k, 2)
                if 6 * b * len(slots) >= 400 or not any(
                    s == side and 0.75 * l <= d <= 1.25 * l for _, s, _, _, l in slender
                ):
                    continue
                yield Bank(
                    *_margin(rows, i, side, d, b, b, groups=slots, prefer=short),
                    {},
                    (0, 0),
                    "rail",
                )


def _menu(subject, i):
    candidates = {}
    for q in _banks(subject, i):
        route = q.route
        score = -0.006 * abs(route.free - 45 - subject[i + 2])
        if route.free - 45 < subject[i + 2]:
            score *= 2
        hits = []
        for o in route.wings:
            if len(o.group) == 2 and abs(o.group[0][2] - o.group[1][2]) > 0.16:
                score -= 0.96
            for n, s, _, w, l in o.group:
                d = q.ends[n]
                r = q.widths[n]
                dx, dy = abs(r / w - 1), abs(d / l - 1)
                if max(dx, dy) <= 0.25:
                    hits.append(n)
                    score += (
                        1
                        + 0.3 * (l >= 2 * w and d >= 2 * r)
                        + 1.6 * (l >= 4 * w and d >= 4 * r)
                    )
                score -= 0.21 * min(3, dx + dy)
            score -= 0.035 * o.w / o.root
        score -= 0.002 * sum(q.clear)
        if q.mode == "mixed":
            score += 0.65 * any(o.root == round(o.w * OPEN_LIP, 7) for o in route.wings)
        key = (
            q.mode,
            tuple(hits),
            len(route.wings),
            round(route.free / 8),
            tuple(round(v / 9) for v in q.clear),
            route.margins[0] > route.margins[1],
        )
        if key not in candidates or score > candidates[key][0]:
            candidates[key] = score, q
    buckets = {}
    for _, bank in sorted(candidates.values(), key=lambda r: -r[0]):
        key = (
            bank.mode,
            bool(sum(bank.clear)),
            len(bank.route.wings),
            any(ang[0] == 0.125 for ang in bank.rays.values()),
        )
        buckets[key] = buckets.get(key, 0) + 1
        if buckets[key] <= ({"rail": 14, "local": 12, "mixed": 10}[bank.mode]):
            yield bank


def _layout(bank, i, other, first, goal):
    """Place in shortened coordinates, then undo the Z on the material sheet."""
    margins = other.route.margins
    plain = _place(bank, i, margins, other.clear, first)
    if not plain:
        return
    yield plain, None
    span = plain[0]
    diff = span - goal
    if diff < 6:
        return
    guards = [max(a, b) for a, b in zip(other.clear, margins)]
    gap = span - sum(guards) - sum(2 * o.guard + 0.5 for o in bank.route.wings) - 3
    top = floor(min(gap / 3, diff / 2))
    # An entire bank moves by 2a. The first and last landing are distinct
    # even at equal width; one of them may displace a branch root.
    for edge in (0, 1):
        for a in sorted({top, top * 3 // 4, top // 2}, reverse=True):
            if a < 2:
                break
            bounds = list(other.clear)
            bounds[edge] = guards[edge] + a + 0.5
            fit = bank._replace(route=bank.route._replace(free=bank.route.free - 2 * a))
            placed = _place(fit, i, margins, bounds, first)
            if not placed or len(placed[5]) < len(plain[5]):
                continue
            mid = guards[edge] + 0.25 + 1.5 * a
            center = span - mid if edge else mid
            if not edge:
                for p in placed[1]:
                    p["at"] = round(p["at"] + 2 * a, 5)
            yield placed, [i, round(center, 6), 3 * a, a]
            break


def _pairs(subject, groups):
    banks = [list(_menu(subject, i)) for i in (0, 1)]
    cache = {}
    short = {n for n, _, _, w, l in subject[4] if l < 2 * w}
    for (j, a), (k, b) in product(*map(enumerate, banks)):
        if a.mode != "local" and b.mode != "local":
            continue
        if sum(a.clear) >= b.route.free - sum(a.route.margins) or sum(
            b.clear
        ) >= a.route.free - sum(b.route.margins):
            continue
        for first in (0, 1):
            if not (a, b)[first].route.wings or (b, a)[first].mode != "local":
                continue
            choices = []
            for i, t, q, other in ((0, j, a, b), (1, k, b, a)):
                key = i, t, other.route.margins, other.clear, first
                if key not in cache:
                    cache[key] = list(_layout(q, i, other, i == first, subject[2 + i]))
                if not cache[key]:
                    break
                choices.append(cache[key])
            if len(choices) < 2:
                continue
            for (x, u), (y, v) in product(*choices):
                if u and v:
                    continue
                hits = x[5] + y[5]
                four = x[7] + y[7]
                pair = bool(four and short.intersection(hits))
                fit = overlap(subject[2:4], [x[0], y[0]])
                rail = u or v
                thick = bool(rail and (x if v else y)[3])
                reward = sum(set(g["tips"]).issubset(hits) for g in groups)
                rank = (
                    len(hits)
                    + 0.25 * len(x[6] + y[6])
                    + 0.91 * len(four)
                    + 0.94 * pair
                    + 5 * fit
                    + 0.85 * (fit >= 0.75)
                    + 0.25 * reward
                    + 0.2 * (x[4] + y[4])
                    - 0.22 * bool(rail)
                    - 0.36 * thick
                    - 0.55 * (thick and rail[1] > ((x, y)[rail[0]][0] / 2 + rail[3]))
                    + 1.30
                    * any(
                        o.root == round(o.w * OPEN_LIP, 7)
                        and any(t[0] in four for t in o.group)
                        for q in (a, b)
                        for o in q.route.wings
                    )
                    - 0.25 * sum(len(r) > 3 for q in (a, b) for r in q.rays.values())
                    - 0.11 * (bool(x[2]) + bool(y[2]))
                )
                yield rank, first, (a, b), x, y, rail


def _item(pair):
    _, first, (a, b), x, y, rail = pair
    rays = {**a.rays, **b.rays}
    spec = {"parts": x[1] + y[1]}
    if rays:
        spec["spokes"] = rays
    return {
        "spec": spec,
        "first": first,
        "body": [x[0], y[0]],
        "insets": {**x[3], **y[3]},
        "tuck": {**x[2], **y[2]},
        "rails": [rail] if rail else [],
        "depths": [a.route.margins, b.route.margins],
        "clearance": [a.clear, b.clear],
        "priority": "landing" if rail else "joint",
        "method": "joint",
        "banks": [a.mode, b.mode],
        "forecast": len(x[5] + y[5]),
        "long_shapes": x[7] + y[7],
        "double_shapes": x[6] + y[6],
    }


def nested_carrier(subject, groups):
    """Keep one deep, uninterrupted strip under a compound branch.

    A compact landing can sever the material path to the inner hinge.
    Reserve the opposite-depth or corner construction and only sharpen
    independent transverse tips whose width would otherwise be excessive.
    """
    from edge_return import proposals
    from narrow_flap import tangent

    sets = [set(g["tips"]) for g in groups]
    if not any(a < b for a in sets for b in sets):
        return None
    plan = next(proposals(subject, groups), None)
    if not plan:
        return None
    targets = {k: (t, w, l) for k, _, t, w, l in subject[4]}
    rays = {}
    for part in plan["spec"]["parts"]:
        name = part["id"]
        axis = tangent(part["side"])
        if axis == plan["first"] or name not in targets or name in plan["tuck"]:
            continue
        at, width, length = targets[name]
        d = part["length"]
        if (
            part["width"] == 2 * d
            and d % 0.75 == 0
            and abs(part["at"] / plan["body"][axis] - at) <= 0.08
            and abs(d / length - 1) <= 0.25
            and abs(d / width - 1) <= 0.25 < abs(2 * d / width - 1)
        ):
            rays[name] = [0.5]
    if rays:
        plan["spec"]["spokes"] = rays
        plan["forecast"] += len(rays)
    return dict(plan, priority="carrier")


def propose(subject, thin=None, *, insets=True, groups=()):
    from delta_plan import propose as previous

    fallback = previous(subject, thin, insets=insets, groups=groups)
    if not insets:
        yield from fallback
        return
    carrier = nested_carrier(subject, groups)
    if carrier:
        yield carrier
    winners = {}
    for candidate in _pairs(subject, groups):
        score, _, banks, x, y, rail = candidate
        key = (
            tuple(q.mode for q in banks),
            bool(rail),
            tuple(x[7] + y[7]),
            bool(x[2] or y[2]),
        )
        if key not in winners or score > winners[key][0]:
            winners[key] = candidate
    ranked = sorted(winners.values(), key=lambda r: -r[0])
    # Keep a construction without a transverse landing and a non-hybrid
    # route available when the highest forecast fails its motion check.
    modes = {}
    landings = {}
    seen = set()

    def identity(item):
        return digest(
            [item.get(k, {}) for k in ("spec", "first", "insets", "tuck", "rails")]
        )

    if carrier:
        seen.add(identity(carrier))
    while ranked:

        def priority(c):
            return (
                c[0]
                - 1.15 * modes.get(c[2][c[1]].mode, 0)
                - 0.65 * landings.get(bool(c[5]), 0)
            )

        candidate = ranked.pop(
            max(range(len(ranked)), key=lambda k: priority(ranked[k]))
        )
        item = _item(candidate)
        key = identity(item)
        if key in seen:
            continue
        mode = item["banks"][item["first"]]
        z = bool(item["rails"])
        modes[mode] = modes.get(mode, 0) + 1
        landings[z] = landings.get(z, 0) + 1
        seen.add(key)
        yield item
    for item in fallback:
        key = identity(item)
        if key not in seen:
            seen.add(key)
            yield item


def select(case, seconds=None):
    def merit(r):
        peak = max(r["layer_budget"]["peak"], r["intermediate_peak"])
        tip = r["layer_budget"]["thin_peak"]
        fit = overlap(case["subject"][2:4], r["body"])
        four = len(r["retained_four"])
        short = len(r["retained_short"])
        arch = bool(r.get("spine"))
        mixed = bool(four and short)
        light = peak <= 51 and tip <= 17
        quality = (
            len(case["subject"][4]) * r["parts"]
            + four
            + 0.08 * short
            + 1.48 * mixed
            + 1.8 * r["iou"]
            + 1.5 * fit
            + 0.57 * arch
            + 0.31 * light
            + 0.8 * (light and arch and mixed and fit >= 0.75)
            + 0.24 * (mixed and fit >= 0.75)
            - 0.009 * peak
            - 0.032 * tip
        )
        return len(r["completed_groups"]), quality

    return max(
        (
            i
            for i, r in enumerate(case["trials"])
            if eligible(case, r) and (seconds is None or r["finished_s"] <= seconds)
        ),
        key=lambda i: merit(case["trials"][i]),
        default=None,
    )


def revise(case, brief):
    """Shorten an overlong trunk without replacing a working nested strip.

    Keep both fan banks and their taper sequence. If there is only one
    transverse station, slide it in the free interval of the unfolded
    trunk. A quarter of its half-width at each end is a placement margin,
    not evidence that the resulting folded stack will clear the carrier.
    """
    from limb_plan import requests
    from narrow_flap import tangent

    if brief.get("shoulders") or not brief.get("arch"):
        return None
    groups = requests(brief)
    ids = [set(g["tips"]) for g in groups]
    if not any(a < b for a in ids for b in ids):
        return None
    goal = brief["subject"][2:4]
    choices = []
    for index, r in enumerate(case["trials"]):
        if not eligible(case, r) or not r["retained_four"] or not r["retained_short"]:
            continue
        fit = overlap(goal, r["body"])
        if len(r["completed_groups"]) == len(groups) and r["spine"] and fit >= 0.75:
            return None
        if r.get("method") != "joint" or r["rails"] or not r.get("clearance"):
            continue
        axis = 1 - r["first"]
        span = r["body"][axis]
        cross = [p for p in r["spec"]["parts"] if tangent(p["side"]) == axis]
        if len({p["at"] for p in cross}) != 1 or any(
            p["id"] in r["tuck"] for p in cross
        ):
            continue
        lo, hi = [
            ceil(max(d, c))
            for d, c in zip(
                r["depths"][1 - axis], r["clearance"][1 - axis], strict=True
            )
        ]
        half = max(p["width"] / 2 for p in cross)
        a = floor(min((span - goal[axis]) / 2, (span - lo - hi - 2.5 * half) / 3))
        if a < 2:
            continue
        size = list(r["body"])
        size[axis] -= 2 * a
        if overlap(goal, size) <= fit:
            continue
        # The fold closes toward the low end. Keep the active station
        # exactly between the landing and the far side's protected run.
        at = round((lo + 3 * a + span - hi) / 2, 4)
        wanted = {p[0]: p[2] for p in brief["subject"][4]}
        matched = {p["name"] for p in r["part_details"] if p["within"]}
        if any(
            p["id"] in matched
            and abs((at - 2 * a) / size[axis] - wanted[p["id"]]) > 0.08
            for p in cross
        ):
            continue
        item = {
            k: r[k] for k in ("first", "insets", "tuck", "banks", "depths", "clearance")
        }
        parts = [dict(p, at=at) if p in cross else p for p in r["spec"]["parts"]]
        item.update(
            spec=dict(r["spec"], parts=parts),
            body=size,
            rails=[[axis, lo + 1.5 * a, 3 * a, a]],
            method="joint",
            parent=index,
            priority="repair",
            repair="shorten trunk and deepen nested hinges",
            shoulders=reserve_depth(groups),
        )
        choices.append(
            (len(r["retained_four"]), len(matched), overlap(goal, size), index, item)
        )
    return max(choices)[-1] if choices else None


def reserve_depth(groups):
    sets = [set(g["tips"]) for g in groups]
    return [
        dict(g, clearance_fraction=0.95 if any(t < ids for t in sets) else 0.8)
        for g, ids in zip(groups, sets, strict=True)
    ]
