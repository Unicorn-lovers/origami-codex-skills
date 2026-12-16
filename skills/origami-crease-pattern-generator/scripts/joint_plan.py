"""Plan opposed roots, local tapers and empty trunk folds in one frame."""

from itertools import combinations, product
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
        [0.6],
        [2 / 3],
        [0.75],
        [0.4],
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
        if all(abs(u - round(u, 7)) < 1e-9 for u in coords):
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
                        + (0.13 * (turned / angles[0] - 1) if angles and not fit else 0)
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


def _graduated(rows, axis, slots, slender):
    """Use independent strip widths with a shared rate on the opposite ends.

    Equal active depths make the half-angle rate ratio one for *every*
    carrier. Outer rays still need d²/b of paper. At hidden ends the
    reflected tuck must also terminate on the decimal mesh. Try 1:1 and
    3:4, whose reflection matrix has denominator 1 or 25.
    """
    if not slender or not 2 <= len(slots) <= 5:
        return
    sides = AXES[axis]
    active = [any(r[1] == side for r in rows) for side in sides]
    depths = set()
    for _, _, _, w, l in slender:
        for step in (0.9, 0.45, 0.75, 1.125, 0.2475, 0.3465):
            for lower in (max(3 * w, 0.75 * l), max(3 * w / 0.9, 0.75 * l)):
                depths.add(round(step * ceil(lower / step - 1e-9), 6))
    for d in sorted(depths):
        if 6 * d * (0.9 + 0.72 * (len(slots) - 1)) > 400:
            continue
        dims = tuple(d * i for i in active)
        opts = {k: list(_tapers(d, k)) for k in (1, OPEN_LIP)}
        pools = []
        for g in slots:
            choices = {}
            for fraction in (0.72, 0.75, 0.8, 0.875, 0.9, 1):
                b = round(fraction * d, 6)
                if fraction < 1 and (
                    (len(g) < sum(active) and fraction != 0.75)
                    or abs(d * d / b - round(d * d / b, 7)) > 1e-8
                ):
                    continue
                q = Bank(
                    *_margin(rows, axis, sides[0], d, b, d, groups=[g], aspect=True),
                    {},
                    (0, 0),
                    "rail",
                )
                options = [q]
                if fraction == 1:
                    options.append(_fans([g], axis, d, dims, OPEN_LIP, opts))
                for q in options:
                    long_fit = any(
                        l >= 4 * w
                        and d >= 4 * q.widths[n]
                        and abs(q.widths[n] / w - 1) <= 0.25
                        and abs(d / l - 1) <= 0.25
                        for n, _, _, w, l in g
                    )
                    won = sum(
                        max(abs(q.ends[n] / l - 1), abs(q.widths[n] / w - 1)) <= 0.25
                        for n, _, _, w, l in g
                    )
                    key = long_fit, won, bool(q.rays)
                    choices.setdefault(key, q)
            pools.append(sorted(choices.items(), reverse=True, key=lambda c: c[0])[:3])
        for selected in product(*pools):
            if not any(k[0] for k, _ in selected):
                continue
            qs = [q for _, q in selected]
            wings = [q.route.wings[0] for q in qs]
            if len({o.w for o in wings}) < 2:
                continue
            free = round(400 - 2 * sum(o.w for o in wings), 7)
            if free < sum(2 * o.guard + 0.5 for o in wings) + 0.5:
                continue
            route = Route(d, dims, wings, free, 1, 0)
            yield Bank(
                route,
                {n: v for q in qs for n, v in q.ends.items()},
                {n: v for q in qs for n, v in q.widths.items()},
                {n: v for q in qs for n, v in q.rays.items()},
                tuple(map(max, zip(*(q.clear for q in qs)))),
                "graduated",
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
        yield from _graduated(rows, i, slots, slender)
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


def _off_grid(q, i):
    """Can a hidden end return through its reflected rails on the CP grid?"""
    for o in q.route.wings:
        b = o.w / 2
        for side, d in zip(AXES[i], q.route.margins):
            if not d or d == b or o.root == o.w or any(r[1] == side for r in o.group):
                continue
            # With a hidden end the base crease intersects every inverse
            # rail. Reflection of the offset involves d²+b², even if the
            # two outer intersections both happen to terminate.
            for k in range(1, 33, 2):
                z = b - o.root * k / 2
                if z <= 1e-8:
                    break
                if any(
                    abs(v - round(v, 7)) > 1e-8
                    for v in (
                        z * (d * d - b * b) / (d * d + b * b),
                        z * 2 * b * d / (d * d + b * b),
                    )
                ):
                    return True
    return False


def _menu(subject, i, pool=None):
    candidates = {}
    for q in _banks(subject, i) if pool is None else pool:
        if _off_grid(q, i):
            continue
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
        if (
            buckets[key]
            <= ({"graduated": 14, "rail": 14, "local": 12, "mixed": 10}[bank.mode])
        ):
            yield bank


def _layout(bank, i, other, first, goal):
    """Place in shortened coordinates, then undo the Z on the material sheet."""
    margins = other.route.margins
    plain = _place(bank, i, margins, other.clear, first)
    if not plain:
        return
    yield plain, None, False
    span = plain[0]
    diff = span - goal
    if diff < 6:
        return
    guards = [max(a, b) for a, b in zip(other.clear, margins)]
    if not first and bank.route.wings and other.mode != "local":
        lo, hi = map(ceil, guards)
        half = max(o.guard for o in bank.route.wings)
        needed = sum(2 * o.guard + 0.5 for o in bank.route.wings) - 0.5
        a = floor(min(diff / 2, (span - lo - hi - needed - 0.5 * half) / 3))
        if a >= 2:
            fit = bank._replace(route=bank.route._replace(free=bank.route.free - 2 * a))
            bounds = [lo + a + 0.25 * half - 0.5, hi + 0.25 * half - 0.5]
            placed = _place(fit, i, margins, bounds, first)
            if placed and set(plain[5]) <= set(placed[5]):
                # Preserve good transverse roots. Otherwise centre a single
                # station to balance the exposed runs on either side.
                mid = round((lo + 3 * a + span - hi) / 2, 4)
                targets = {r[0]: r[2] for o in bank.route.wings for r in o.group}
                center = len(bank.route.wings) == 1 and all(
                    abs((mid - 2 * a) / placed[0] - targets[n]) <= 0.08
                    for n in placed[5]
                )
                for p in placed[1]:
                    p["at"] = mid if center else round(p["at"] + 2 * a, 5)
                yield placed, [i, lo + 1.5 * a, 3 * a, a], True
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
            yield placed, [i, round(center, 6), 3 * a, a], False
            break


def _exposure(bank):
    """Predict the *risk* of a heavy stop, never a certificate of thinness."""
    folded = {n: o.root / o.w for o in bank.route.wings for n, *_ in o.group}
    narrow = [folded[n] for n, angles in bank.rays.items() if angles[0] <= 0.125]
    # A long longitudinal accordion crosses the second pass. An extra
    # transverse fold can reflect the entire stack onto a loaded station.
    full = any(o.w > 7 * o.root for o in bank.route.wings)
    thick = any(
        len(angles) > 3 or (angles[0] <= 0.125 and folded[n] < 0.71)
        for n, angles in bank.rays.items()
    )
    return full, thick, any(0.71 <= a < 1 for a in narrow)


def _spread(subject, i, pool, cross):
    """Store spare length in separate transverse folds during the second pass.

    Each extra station consumes twice its strip width on the original sheet.
    Both ends are real tabs. They are turned inside before raising branches,
    and left out of the semantic inventory only after the packet check.
    """
    rows = subject[4]
    if not any(s in AXES[i] and l >= 4 * w for _, s, _, w, l in rows):
        return
    target = subject[2:4]
    short = {n for n, _, _, w, l in rows if l < 2 * w}
    alternatives = []
    candidates = list(cross)
    # In addition to the coarse grid, sample the short tips' admissible
    # width/length interval and the depth which uses the body surplus.
    sides = AXES[1 - i]
    slots = next(alignments(rows, sides))
    if len(slots) == 1:
        active = [any(r[1] == k for r in slots[0]) for k in sides]
        depths = {max(0.75 * l, 0.375 * w) for _, _, _, w, l in slots[0]}
        for q in pool:
            if q.mode != "graduated" or q.rays:
                continue
            spare = 400 - sum(q.route.margins) - target[1 - i]
            for count in (2, 3):
                depths.add(round(0.03 * floor(spare / (4 * count * 0.03)), 6))
        for d in sorted(depths):
            if 6 <= d <= 45:
                candidates.append(
                    _fans(
                        slots,
                        1 - i,
                        d,
                        tuple(d * t for t in active),
                        1,
                        {1: list(_tapers(d, 1))},
                    )
                )
    for t in candidates:
        base = t.route.wings
        if not 1 <= len(base) <= 2 or t.mode != "local":
            continue
        o = base[0]
        if any(d and d != o.w / 2 for d in t.route.margins):
            continue
        for count in range(len(base) + 1, 4):
            free = 400 - 2 * o.w * count
            if free < 0.75 * target[1 - i]:
                continue
            for positions in combinations(range(count), len(base)):
                assigned = dict(zip(positions, base))
                wings = [assigned.get(k, o._replace(group=())) for k in range(count)]
                alternatives.append(
                    t._replace(
                        route=t.route._replace(free=free, wings=wings), mode="spread"
                    )
                )
    if not alternatives:
        return
    cache = {}
    for q in pool:
        if (
            q.mode not in ("rail", "graduated")
            or _off_grid(q, i)
            or q.rays
            or q.route.free < 0.75 * target[i]
        ):
            continue
        if not any(
            n in q.ends
            and q.ends[n] >= 4 * q.widths[n]
            and l >= 4 * w
            and abs(q.ends[n] / l - 1) <= 0.25
            and abs(q.widths[n] / w - 1) <= 0.25
            for n, _, _, w, l in rows
        ):
            continue
        stations = {}
        for j, t in enumerate(alternatives):
            span = q.route.free - sum(t.route.margins)
            other = t.route.free - sum(q.route.margins)
            fit = overlap(target, [span, other] if i == 0 else [other, span])
            if fit < 0.75:
                continue
            key = t.route.margins, t.clear
            if key not in stations:
                stations[key] = _place(q, i, *key, True)
            p = stations[key]
            if not p or not p[7]:
                continue
            key = j, q.route.margins
            if key not in cache:
                cache[key] = _place(t, 1 - i, q.route.margins, q.clear, False)
            w = cache[key]
            if not w:
                continue
            hits = p[5] + w[5]
            if not any(
                n in short and bank.ends[n] < 2 * bank.widths[n]
                for bank in (q, t)
                for n in bank.ends
                if n in hits
            ):
                continue
            x, y = (p, w) if i == 0 else (w, p)
            score = len(hits) + 2.1 * len(p[7]) + fit * 2 + 0.2 * (p[4] + w[4])
            yield score, i, (q, t) if i == 0 else (t, q), x, y, None, False


def _pairs(subject, groups, banks=None, *, focus=False):
    if banks is None:
        banks = [list(_menu(subject, i)) for i in (0, 1)]
    risks = {id(q): _exposure(q) for axis in banks for q in axis}
    viable = set()
    if focus:
        for axis in banks:
            for q in axis:
                if any(
                    l >= 4 * w
                    and n in q.ends
                    and q.ends[n] >= 4 * q.widths[n]
                    and max(abs(q.widths[n] / w - 1), abs(q.ends[n] / l - 1)) <= 0.25
                    for n, _, _, w, l in subject[4]
                ):
                    viable.add(id(q))
    cache = {}
    short = {n for n, _, _, w, l in subject[4] if l < 2 * w}
    for (j, a), (k, b) in product(*map(enumerate, banks)):
        if focus and id(a) not in viable and id(b) not in viable:
            continue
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
                key = (
                    i,
                    t,
                    other.route.margins,
                    other.clear,
                    other.mode == "local",
                    first,
                )
                if key not in cache:
                    cache[key] = list(_layout(q, i, other, i == first, subject[2 + i]))
                if not cache[key]:
                    break
                choices.append(cache[key])
            if len(choices) < 2:
                continue
            full, thick, open_lip = risks[id((a, b)[first])]
            valid_short = {
                k
                for q in (a, b)
                for k in short
                if k in q.ends and q.ends[k] < 2 * q.widths[k]
            }
            for (x, u, buffered_x), (y, v, buffered_y) in product(*choices):
                if u and v:
                    continue
                hits = x[5] + y[5]
                four = x[7] + y[7]
                pair = bool(four and valid_short.intersection(hits))
                fit = overlap(subject[2:4], [x[0], y[0]])
                rail = u or v
                guarded = buffered_x or buffered_y
                crossing = bool(rail and full and rail[0] != first)
                ready = pair and fit >= 0.75 and not thick
                compact = ready and not crossing
                reward = sum(set(g["tips"]).issubset(hits) for g in groups)
                rank = (
                    len(hits)
                    + 0.25 * len(x[6] + y[6])
                    + 1.25 * len(four)
                    + 0.94 * pair
                    + 6.5 * fit
                    + 0.85 * (fit >= 0.75)
                    + 0.25 * reward
                    + 0.2 * (x[4] + y[4])
                    - 0.22 * bool(rail)
                    + 0.28 * (open_lip and bool(four))
                    + 0.64 * len(four)
                    + 1.75 * ready
                    + 1.16 * compact
                    + 0.45 * (guarded and pair)
                    - 0.35 * crossing
                    - 0.40 * thick
                    - 0.11 * (bool(x[2]) + bool(y[2]))
                )
                yield rank, first, (a, b), x, y, rail, guarded


def _item(pair):
    _, first, (a, b), x, y, rail, guarded = pair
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
        "priority": "buffered" if guarded else "landing" if rail else "joint",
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


def _transverse(subject, i, banks):
    """Leave a short return behind the roots when the long bank is crowded."""
    sides = AXES[i]
    rows = subject[4]
    if not any(s not in sides and l >= 4 * w for _, s, _, w, l in rows):
        return
    seen = {
        (
            q.route.margins,
            tuple((k, tuple(v)) for k, v in sorted(q.rays.items())),
            tuple(tuple(p[0] for p in o.group) for o in q.route.wings),
        )
        for q in banks
        if q.mode == "local"
    }
    for slots in _pairings(rows, sides):
        if not slots:
            continue
        groups = tuple(tuple(p[0] for p in g) for g in slots)
        active = [int(any(s == c for _, s, *_ in rows)) for c in sides]
        # Slopes 1/2 and 2/5 need 2d/(1+s) to terminate. Their
        # middle intersections use denominators three and seven.
        for d, slope in [(k * 1.5, 0.5) for k in range(8, 20)] + [
            (round(k * 0.7, 2), 0.4) for k in range(17, 34)
        ]:
            dims = tuple(d * a for a in active)
            opt = {1: [a for a in _tapers(d, 1) if not a[1] or a[1][0] >= slope]}
            q = _fans(slots, i, d, dims, 1, opt)
            if not any(
                max(abs(q.ends[n] / l - 1), abs(q.widths[n] / w - 1)) <= 0.25
                for n, s, _, w, l in rows
                if s in sides
            ):
                continue
            key = dims, tuple((k, tuple(v)) for k, v in sorted(q.rays.items())), groups
            if key not in seen:
                seen.add(key)
                yield q


def _shortlist(subject, groups, menus):
    """Bound the first search by possible reach before solving each layout."""
    if any(l >= 4 * w for _, _, _, w, l in subject[4]):
        n = 0
        for item in _pairs(subject, groups, menus, focus=True):
            if item[3][7] or item[4][7]:
                n += 1
                yield item
        if n >= 3:
            return
    yield from _pairs(subject, groups, menus)


def competing_ends(rows, groups):
    """Two independent straight hinges cannot take the same body corner.

    When only an end run of a side moves, the sign of its separating
    line at the excluded neighbour forces the corner into that run.
    """
    owners = {}
    for side in "TBLR":
        order = [p[0] for p in sorted(rows, key=lambda r: r[2]) if p[1] == side]
        for g in groups:
            ids = set(g["tips"])
            count = len(ids)
            if count >= len(order):
                continue
            for end, run in enumerate((order[:count], order[-count:])):
                if ids != set(run):
                    continue
                k = {"T": end, "B": 2 + end, "L": 2 * end, "R": 2 * end + 1}[side]
                owners.setdefault(k, {})[side] = ids
    return next(((k, p) for k, p in owners.items() if len(p) == 2), None)


def corner_plans(subject, groups, conflict, pools):
    """Reserve a diagonal return and the two material paths alongside it."""
    corner, sides = conflict
    rows = subject[4]
    sets = [set(g["tips"]) for g in groups]
    short = {n for n, _, _, w, l in rows if l < 2 * w}
    options = []
    long_required = any(l >= 4 * w for _, _, _, w, l in rows)
    for i in (0, 1):
        j = 1 - i
        end = (corner % 2, corner // 2)
        edge = AXES[j][end[i]]
        # Allocate the transverse roots after the long return. Keep
        # oblique rays short enough to leave both hinge corridors free.
        slots = next(alignments(rows, AXES[j]))
        active = [int(any(s == c for _, s, *_ in rows)) for c in AXES[j]]
        for q in pools[i]:
            if q.rays or q.mode not in ("rail", "graduated") or _off_grid(q, i):
                continue
            if long_required and not any(
                n in q.ends
                and l >= 4 * w
                and q.ends[n] >= 4 * q.widths[n]
                and max(abs(q.widths[n] / w - 1), abs(q.ends[n] / l - 1)) <= 0.25
                for n, _, _, w, l in rows
            ):
                continue
            for d in (1.5 * k for k in range(7, 18)):
                dims = tuple(d * a for a in active)
                size = [
                    q.route.free - sum(dims),
                    400 - 4 * d * len(slots) - sum(q.route.margins),
                ]
                if i:
                    size.reverse()
                if min(size) <= 0:
                    continue
                fit = overlap(subject[2:4], size)
                if fit < 0.75:
                    continue
                rays = [a for a in _tapers(d, 1) if not a[1] or a[1][0] >= 0.5]
                t = _fans(slots, j, d, dims, 1, {1: rays})
                a = _place(q, i, dims, t.clear, True)
                b = _place(t, j, q.route.margins, q.clear, False)
                if not a or not b or (long_required and not a[7]):
                    continue
                # Give an inner hinge a longer run than its parent. The
                # outermost root must leave the bare corner untouched.
                last = 0
                for w in list(reversed(t.route.wings)) if end[j] else t.route.wings:
                    names = {n for n, *_ in w.group}
                    station = [p for p in b[1] if p["id"] in names]
                    old = station[0]["at"]
                    at = size[j] - old if end[j] else old
                    if names & sides[edge]:
                        at = min(
                            at, max(last + d, (0.23 if not last else 0.40) * size[j])
                        )
                        new = round(size[j] - at if end[j] else at, 4)
                        for p in b[1]:
                            if p["at"] == old:
                                p["at"] = new
                    last = at + d + 0.5
                pair = (
                    (0, i, (q, t), a, b, None, False)
                    if i == 0
                    else (0, i, (t, q), b, a, None, False)
                )
                item = _item(pair)
                # Compute clearance from the exposed base before any
                # hidden tabs are tucked. Reject a clipped material root.
                gap = min(
                    (p["at"] if not end[k] else size[k] - p["at"])
                    - (bank.widths.get(p["id"], p["width"]) / 2)
                    for bank, station, k in ((q, a, i), (t, b, j))
                    for p in station[1]
                    if p["side"]
                    == (("top", "bottom"), ("left", "right"))[k][end[1 - k]]
                )
                depth = min(floor(gap - 1), round(0.16 * min(size)))
                if depth < d:
                    continue
                by_id = {p["id"]: p for p in b[1]}
                hit = set(a[5]) | {
                    n
                    for n, s, u, w, l in rows
                    if n in by_id
                    and abs(by_id[n]["at"] / size[j] - u) <= 0.08
                    and max(abs(t.ends[n] / l - 1), abs(t.widths[n] / w - 1)) <= 0.25
                }
                if short and not short.intersection(hit):
                    continue
                item["double_shapes"] = [k for k in item["double_shapes"] if k in hit]
                fractions = [
                    0.55
                    if any(c < z for c in sets)
                    else 0.8
                    if any(z < c for c in sets)
                    else 0.45
                    for z in sets
                ]
                item.update(
                    priority="corner",
                    corner=[corner, depth],
                    forecast=len(hit),
                    shoulders=[
                        dict(g, root_carrier=True, clearance_fraction=fr)
                        for g, fr in zip(groups, fractions)
                    ],
                )
                score = len(hit) + len(a[7]) * 2 + 5 * fit + 0.04 * depth
                options.append((score, item))
    used = set()
    for _, item in sorted(options, key=lambda p: -p[0]):
        key = (item["first"], item["depths"][1 - item["first"]])
        if key in used:
            continue
        used.add(key)
        yield item
        if len(used) == 2:
            return


def propose(subject, thin=None, *, insets=True, groups=()):
    from delta_plan import propose as previous

    fallback = previous(subject, thin, insets=insets, groups=groups)
    if not insets:
        yield from fallback
        return
    carrier = nested_carrier(subject, groups)
    pools = [list(_banks(subject, i)) for i in (0, 1)]
    menus = [list(_menu(subject, i, pools[i])) for i in (0, 1)]
    for i in (0, 1):
        menus[i].extend(_transverse(subject, i, menus[i]))
    spread = max(
        (c for i in (0, 1) for c in _spread(subject, i, pools[i], menus[1 - i])),
        key=lambda c: c[0],
        default=None,
    )
    conflict = competing_ends(subject[4], groups)
    winners = {}
    for candidate in _shortlist(subject, groups, menus):
        score, _, banks, x, y, rail, guarded = candidate
        key = (
            tuple(q.mode for q in banks),
            bool(rail),
            guarded,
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
            [
                item.get(k, {})
                for k in ("spec", "first", "insets", "tuck", "rails", "corner")
            ]
        )

    sets = [set(g["tips"]) for g in groups]
    nested = any(a < b for a in sets for b in sets)
    kept = 0
    seen_long = False
    if conflict is not None:
        for item in corner_plans(subject, groups, conflict, pools):
            seen.add(identity(item))
            yield item
            kept += 1
            seen_long |= bool(item["long_shapes"])
    # Reserve a distinct geometry when a deep longitudinal pleat would
    # otherwise be refolded, or the first layout loses a long attachment.
    if (
        not kept
        and spread
        and (
            not ranked
            or (ranked[0][5] and _exposure(ranked[0][2][ranked[0][1]])[0])
            or len(spread[3][7] + spread[4][7]) > len(ranked[0][3][7] + ranked[0][4][7])
            or overlap(subject[2:4], [ranked[0][3][0], ranked[0][4][0]]) < 0.75
        )
    ):
        item = _item(spread)
        seen.add(identity(item))
        yield dict(item, priority="spread")
        kept += 1
        seen_long = True
        spread = None
    while ranked or spread:
        if spread and (kept >= 2 or not ranked):
            item = _item(spread)
            seen.add(identity(item))
            yield dict(item, priority="spread")
            kept += 1
            seen_long = True
            spread = None
            if not ranked:
                break
        if (
            carrier
            and kept >= 2
            and (not seen_long or carrier["method"].startswith("opposing-corner"))
        ):
            if identity(carrier) not in seen:
                seen.add(identity(carrier))
                yield carrier
            carrier = None

        def priority(c):
            return (
                c[0]
                - 0.7 * modes.get(c[2][c[1]].mode, 0)
                - 0.43 * landings.get(bool(c[5]), 0)
            )

        candidate = ranked.pop(
            max(range(len(ranked)), key=lambda k: priority(ranked[k]))
        )
        item = _item(candidate)
        key = identity(item)
        if key in seen:
            continue
        kept += 1
        seen_long |= bool(item["long_shapes"])
        if candidate[-1] and nested:
            item["shoulders"] = reserve_depth(groups)
        mode = item["banks"][item["first"]]
        z = bool(item["rails"])
        modes[mode] = modes.get(mode, 0) + 1
        landings[z] = landings.get(z, 0) + 1
        seen.add(key)
        yield item
    if carrier and identity(carrier) not in seen:
        seen.add(identity(carrier))
        yield carrier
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
            + 1.9 * four
            + 0.08 * short
            + 1.48 * mixed
            + 3.8 * r["iou"]
            + 1.5 * fit
            + 0.57 * arch
            + 0.31 * light
            + 0.8 * (light and arch and mixed and fit >= 0.75)
            + 0.24 * (mixed and fit >= 0.75)
            - 0.009 * peak
            - 0.032 * tip
        )
        # Never discard a complete, replayed alternative in favour of
        # the sum of unrelated gains on a design missing a hard condition.
        complete = (
            light
            and mixed
            and arch
            and fit >= 0.75
            and len(r["completed_groups"])
            == len(case.get("requested_groups", r["completed_groups"]))
        )
        return len(r["completed_groups"]), complete, quality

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
