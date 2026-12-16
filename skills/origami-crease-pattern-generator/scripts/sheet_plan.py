"""Allocate opposing tips, free corners and trunk jointly before building the mesh."""

from collections import namedtuple
from itertools import islice, product
from math import ceil, floor, log

from limb_plan import eligible
from needle import edge_offsets
from practice_search import digest
from workshop_form import SIDES

AXES = ("TB", "LR")
Wing = namedtuple("Wing", "group w root edge guard layers")
Route = namedtuple("Route", "depth margins wings free peak loss")
Side = namedtuple("Side", "length parts tuck turns edges hits doubles exact error peak")


def overlap(goal, body):
    area = min(goal[0], body[0]) * min(goal[1], body[1])
    return area / (goal[0] * goal[1] + body[0] * body[1] - area)


def alignments(rows, axis):
    """A short opposite tip can borrow a long tip's corridor, but only in order."""
    from itertools import combinations

    from reachable_design import match

    first = tuple(tuple(g) for g in match(rows, axis))
    yield first
    a, b = [
        sorted([tuple(r) for r in rows if r[1] == s], key=lambda p: p[2]) for s in axis
    ]
    if len(a) < len(b):
        a, b = b, a
    if not b or len(a) == len(b):
        return
    opts = []
    for ix in combinations(range(len(a)), len(b)):
        pairs = dict(zip(ix, b))
        r = tuple((v, pairs[i]) if i in pairs else (v,) for i, v in enumerate(a))
        if r != first:
            loss = sum(
                abs(a[i][2] - v[2]) + 0.25 * abs(log(a[i][3] / v[3]))
                for i, v in pairs.items()
            )
            opts.append((loss, r))
    if opts:
        yield min(opts)[1]


def choose_root(g, d, w, edge, capped, missing):
    """Prefer a single exposed turn to an extra pair when both ends still fit."""
    if edge:
        values = {d, d / 2, d / 4, round(d / 8, 6), round(d / 16, 6)}
        for _, _, _, u, _ in g:
            for v in (u, 1.24 * u, d / ceil(d / (1.24 * u))):
                if d / 17 <= v <= d:
                    values.add(ceil(v * 1e5 - 1e-7) / 1e5)
    else:
        b = w / 2
        lo = max(
            w / (33 if w == 2 * d else 7), d * d / b - b, b * 2 - 2 * d * d / b + 1e-5
        )
        values = {w}
        if capped is not True:
            # Axial endpoints and the reflected rays must survive decimal CP
            # serialization. Use a 1/20 grid, or a compatible tuck lattice.
            step = 0.05
            if abs(w - 1.6 * d) < 1e-7 and missing:
                step = 0.082
            if abs(w - 1.5 * d) < 1e-7:
                step = 0.15
            if abs(w - 1.4 * d) < 1e-7:
                step = 0.14
            if abs(w - 1.25 * d) < 1e-7:
                step = 0.4
            for v in [
                lo,
                w / 2,
                w / 3,
                w / 4,
                d / 2,
                d / 4,
                d / 8,
                d / 16,
                *[k * m for _, _, _, k, _ in g for m in (1, 1.23)],
            ]:
                r = round(w - floor((w - max(v, lo)) / step + 1e-7) * step, 5)
                if (
                    r >= lo - 1e-7
                    and r < w - 0.2
                    and (r * 3 >= w - 1e-7 or w in (2 * d, round(1.6 * d, 6)))
                ):
                    if missing and r * 3 < w - 1e-7 and w != 2 * d:
                        continue
                    if missing and w in (round(1.25 * d, 6), round(1.4 * d, 6)):
                        continue
                    values.add(r)

    def cost(r):
        level = ceil((d if edge else w) / r - 1e-7)
        return (
            sum(
                (2 if l >= 2 * u else 1)
                * (abs(r / u - 1) > 0.25 or abs(d / l - 1) > 0.25)
                + 0.22 * abs(r / u - 1)
                + 0.2 * (d < 2 * r and l >= 2 * u)
                for _, _, _, u, l in g
            )
            + 0.095 * level,
            level,
            r,
        )

    if capped == "slim":
        retain = [
            v
            for v in values
            if 2 * v <= d
            and any(
                l >= 2 * u and abs(d / l - 1) <= 0.25 and abs(v / u - 1) <= 0.25
                for _, _, _, u, l in g
            )
        ]
        if retain:
            values = retain
    _, n, r = min(map(cost, values))
    if not edge and not any(
        abs(d / l - 1) <= 0.25 and abs(r / u - 1) <= 0.25 and w > u * 1.25
        for _, _, _, u, l in g
    ):
        return w, 3
    return r, (2 * n if edge else 2 * n + 1)


def routes(subject, axis):
    rows = tuple(tuple(r) for r in subject[4])
    span = subject[2 + axis]
    sides = AXES[axis]
    active = [any(r[1] == s for r in rows) for s in sides]
    if not any(active):
        return [Route(0, (0, 0), [], 400, 1, 0)]
    free = [not any(r[1] == s for r in rows) for s in AXES[1 - axis]]
    depths = {12, 15, 16, 18, 20, 21, 24, 25, 27, 28, 30, 32, 36, 40, 45, 48}
    for _, s, _, _, l in rows:
        if s in sides:
            depths.update((ceil(0.75 * l), round(l), round(0.75 * l, 2)))
    cache = {}
    best = {}
    for aligned in alignments(rows, sides):
        size = len(aligned)
        use = [(0, 0)]
        if free[0]:
            use.append((-1, 0))
        if free[1]:
            use.append((0, 1))
        if all(free) and size >= 2:
            use.append((-1, 1))
        for left, right in use:
            for d in sorted(depths):
                if (
                    d < 6
                    or d > 70
                    or (size - 0.5 * (bool(left) + bool(right))) * 4 * d >= 400
                ):
                    continue
                margins = tuple(d * v for v in active)
                # A 45-degree shoulder can be reserved for one narrow station;
                # adjacent wide pairs may use a shallower pitch on the same rail.
                ratios = (1.25, 1.5, 1.6, 2, 2.5)
                layouts = [(r,) * size for r in ratios if r != 1.5 or (d * 4) % 3 == 0]
                if d % 7 == 0:
                    layouts.append((1.4,) * size)
                for j, g in enumerate(aligned):
                    if not any(
                        l >= 2 * u and abs(d / l - 1) <= 0.25 for _, _, _, u, l in g
                    ):
                        continue
                    for pitch in (2, 1.6):
                        for base in (1.6, 1.5) if (d * 4) % 3 == 0 else (1.6,):
                            if base != pitch:
                                layouts.append(
                                    tuple(
                                        pitch if k == j else base for k in range(size)
                                    )
                                )
                for layout in dict.fromkeys(layouts):
                    if max(layout) * d > 120:
                        continue
                    for cap in [True, False, "slim"]:
                        wings = []
                        spare = 400
                        cost = 0
                        for j, g in enumerate(aligned):
                            w = round(layout[j] * d, 6)
                            edge = (left if j == 0 else 0) or (
                                right if j == size - 1 else 0
                            )
                            key = g, d, w, edge, cap
                            if key not in cache:
                                cache[key] = choose_root(
                                    g, d, w, edge, cap, len(g) < sum(active)
                                )
                            r, level = cache[key]
                            guard = r / 2 if edge else max(w / 2, 2 * d * d / w - w / 2)
                            spare -= 2 * d - r if edge else 2 * w
                            wings.append(
                                Wing(g, 2 * d if edge else w, r, edge, guard, level)
                            )
                            for _, _, _, u, l in g:
                                e = abs(r / u - 1)
                                a = abs(d / l - 1)
                                cost += (1 + int(l >= 2 * u)) * (
                                    max(e, a) > 0.25
                                ) + 0.18 * (e + a)
                        if spare <= max(42, sum(2 * v.guard + 1 for v in wings)):
                            continue
                        peak = max(v.layers for v in wings)
                        loss = (
                            cost
                            + 0.01 * abs(spare - span - (0 if all(free) else 48))
                            + 0.045 * peak
                        )
                        item = Route(d, margins, wings, round(spare, 6), peak, loss)
                        k = (d, left, right, round(spare / 14), peak, cap == "slim")
                        if k not in best or best[k].loss > loss:
                            best[k] = item
    # Keep different pitches and landings, even when their local scores tie.
    chosen = {}
    for v in sorted(best.values(), key=lambda r: r.loss):
        k = (v.depth, v.peak > 3, bool(v.wings[0].edge), bool(v.wings[-1].edge))
        if k not in chosen:
            chosen[k] = v
    special = []
    for v in best.values():
        if any(
            l >= 2 * u and abs(v.depth / l - 1) <= 0.25 and abs(o.root / u - 1) <= 0.25
            for o in v.wings
            for _, _, _, u, l in o.group
        ):
            special.append(v)
    retained = [
        v
        for v in special
        if any(
            l >= 2 * u
            and abs(v.depth / l - 1) <= 0.25
            and abs(o.root / u - 1) <= 0.25
            and v.depth >= 2 * o.root
            for o in v.wings
            for _, _, _, u, l in o.group
        )
    ]
    return (
        list(chosen.values())[:48]
        + sorted(retained, key=lambda v: v.loss)[:27]
        + sorted(special, key=lambda v: v.loss)[:40]
        + [
            v
            for v in sorted(best.values(), key=lambda r: r.loss)
            if v not in chosen.values()
        ][:18]
    )


def arrange(bank, axis, margins, first):
    d = bank.depth
    span = round(bank.free - sum(margins), 6)
    if span < 40 or (not first and span <= sum(margins)):
        return
    if not d:
        return Side(span, [], {}, {}, {}, [], [], [], 0, 1)
    low, high = (0, span) if first else (margins[0], span - margins[1])
    room = high - low - sum(2 * o.guard for o in bank.wings)
    if room < 0.5 * (len(bank.wings) + 1):
        return
    pieces = []
    edges = {}
    tuck = {}
    turns = {}
    hits = []
    doubles = []
    exact = []
    loss = 0
    # Subtract minimum spacings. The remaining variables are ordered slack
    # distances. A displacement upstream can release a distal attachment.
    base = []
    x = low
    for o in bank.wings:
        x += o.guard + 0.5
        base.append(x)
        x += o.guard
    cap = high - x - 0.5
    stops = {0.0, cap}
    for mid, o in zip(base, bank.wings):
        if o.edge:
            continue
        for _, _, v, _, _ in o.group:
            for k in (0, 0.07995, -0.07995):
                z = round((v + k) * span - mid, 3)
                if 0 < z < cap:
                    stops.add(z)
    dp = [(0, ())] * len(stops)
    stops = sorted(stops)
    for mid, o in zip(base, bank.wings):
        best = (float("inf"), ())
        for idx, z in enumerate(stops):
            center = (
                round(mid + z, 3)
                if not o.edge
                else (o.root / 2 if o.edge < 0 else span - o.root / 2)
            )
            extra = 0
            for _, _, v, u, l in o.group:
                dist = abs(center / span - v)
                extra += dist + (1 + int(l >= 2 * u)) * (
                    dist > 0.08
                    and abs(d / l - 1) <= 0.25
                    and abs(o.root / u - 1) <= 0.25
                )
            cost, path = dp[idx]
            best = min(best, (cost + extra, path + (center,)))
            dp[idx] = best
    for j, (center, (grp, w, root, edge, guard, level)) in enumerate(
        zip(dp[-1][1], bank.wings)
    ):
        for n, s, t, u, l in grp:
            a, b, c = abs(center / span - t), abs(root / u - 1), abs(d / l - 1)
            if a <= 0.08 and b <= 0.25 and c <= 0.25:
                hits.append(n)
                if l >= 2 * u:
                    doubles.append(n)
                    if d >= 2 * root:
                        exact.append(n)
            loss += min(2, 2 * a + b + c)
        for side, md in zip(AXES[axis], bank.margins):
            if not md:
                continue
            name = next((k for k, s, *_ in grp if s == side), None)
            if name is None:
                name = f"__return_{side}_{j}"
                tuck[name] = 0
            pieces.append(
                {"id": name, "at": center, "side": SIDES[side], "width": w, "length": d}
            )
            if edge:
                edges[name] = edge
                if root < d:
                    turns[name] = edge_offsets(d, root)
            elif root != w:
                turns[name] = [
                    round(root * k / 2, 7)
                    for k in range(1, 33, 2)
                    if root * k < w - 1e-8
                ]
    return Side(span, pieces, tuck, turns, edges, hits, doubles, exact, loss, bank.peak)


def candidates(subject):
    banks = [routes(subject, i) for i in range(2)]
    for first in (0, 1):
        if not banks[first] or not banks[first][0].wings:
            continue
        cache = {}
        for x, y in product(*map(enumerate, banks)):
            if (x, y)[first][1].free <= 2 * sum((y, x)[first][1].margins):
                continue
            q = []
            for i, ((j, v), (_, other)) in enumerate([(x, y), (y, x)]):
                k = i, j, other.margins
                if k not in cache:
                    cache[k] = arrange(v, i, other.margins, i == first)
                q.append(cache[k])
            a, b = q
            if not a or not b:
                continue
            peak = a.peak * b.peak
            # Calibration on single-ended strips: folding the far margin
            # doubles the isolated stack. Crossing strips instead multiply
            # their local loads. These are estimates, never acceptance tests.
            if (not a.parts or not b.parts) and len(
                {p["side"] for p in a.parts + b.parts}
            ) == 1:
                peak *= 2
            if peak > 55 and not (a.exact and b.exact or not a.parts or not b.parts):
                continue
            body = [a.length, b.length]
            area = overlap(subject[2:4], body)
            hits = a.hits + b.hits
            doubles = a.doubles + b.doubles
            kept = a.exact + b.exact
            yield (
                len(hits)
                + 1.15 * len(doubles)
                + 1.22 * len(kept)
                + 2.6 * area
                - 0.09 * (a.error + b.error)
                - 0.038 * min(peak, 55)
                - 0.013 * max(0, peak - 55),
                bool(a.doubles and b.doubles),
                bool(a.exact and b.exact),
                peak,
                area,
                first,
                a,
                b,
            )


def materialize(candidate, subject, mode):
    from needle import edge_slots

    _, both, exact, peak, area, first, a, b = candidate
    edges = {**a.edges, **b.edges}
    turns = {**a.turns, **b.turns}
    parts = a.parts + b.parts
    spec = edge_slots(parts, turns, edges) if edges else {"parts": parts}
    item = {
        "spec": spec,
        "first": first,
        "body": [a.length, b.length],
        "insets": turns,
        "rails": [],
        "tuck": {**a.tuck, **b.tuck},
        "priority": mode,
        "forecast": len(a.hits + b.hits),
        "long_targets": a.doubles + b.doubles,
        "long_shapes": a.exact + b.exact,
        "crossed": both,
        "crossed_shape": exact,
        "corridor_peak": peak,
        "initial_body_iou": area,
        "corners": edges,
    }
    return item


def combined(subject, groups=()):
    pool = list(candidates(subject))
    # Weight a fit on a shared branch, but still check every actual hinge in assembly.
    children = {name for g in groups for name in g["tips"]}
    seen = set()
    for mode in ["balanced", "long", "low", "wide"]:

        def order(t, mode=mode):
            score, both, exact, peak, area, _, a, b = t
            score += 0.15 * len(children.intersection(a.hits + b.hits))
            if mode == "long":
                return (
                    score
                    + 3 * both
                    + 2 * exact
                    + 3 * (len(a.doubles) + len(b.doubles))
                    + 1.7 * (len(a.exact) + len(b.exact))
                    - 0.5 * area
                )
            if mode == "low":
                return score + 0.7 * both + area - 0.09 * peak
            if mode == "wide":
                return score + 2 * area
            return score + 1.6 * both + 1.3 * exact + 0.45 * area

        for t in sorted(pool, key=order, reverse=True):
            try:
                item = materialize(t, subject, mode)
            except ValueError:
                continue
            key = digest([item["spec"], item["insets"], item["tuck"]])
            if key in seen:
                continue
            seen.add(key)
            yield item
            break


def select(case, seconds=None):
    def quality(r):
        goal = case["subject"]
        ds = {n: s for n, s, _, w, l in goal[4] if l >= 2 * w}
        hit = [p["name"] for p in r["part_details"] if p["within"] and p["name"] in ds]
        both = len({ds[n] in "LR" for n in hit}) == 2
        exact = r.get("retained_long", [])
        budget = r["layer_budget"]
        peak = r["intermediate_peak"]
        trunk = overlap(goal[2:4], r["body"])
        return (
            len(r["completed_groups"]),
            r["parts"]
            + 0.62 * r["iou"]
            + 0.18 * trunk
            + 0.16 * len(hit)
            + 0.07 * len(exact)
            + 0.22 * both
            - 0.004 * peak
            - 0.009 * max(0, peak - 24)
            - 0.26 * budget["concentration"],
        )

    return max(
        (
            i
            for i, r in enumerate(case["trials"])
            if eligible(case, r) and (seconds is None or r["finished_s"] <= seconds)
        ),
        key=lambda i: quality(case["trials"][i]),
        default=None,
    )


def propose(subject, thin=None, *, insets=True, groups=()):
    """Retain a low-pressure fallback and vary the actual fold construction."""
    from limb_plan import propose as singles
    from waist import shape

    fallback = singles(subject, thin, insets=insets, groups=groups)
    if not insets:
        yield from fallback
        return
    one = len({s in "LR" for _, s, *_ in subject[4]}) == 1
    seen = set()

    def distinct(options):
        for item in options:
            k = digest([item[p] for p in ("spec", "first", "tuck", "insets", "rails")])
            if k not in seen:
                seen.add(k)
                axes = {
                    int(p["side"] in ("left", "right"))
                    for p in item["spec"]["parts"]
                    if p["id"] in item["insets"]
                }
                mode = "cross" if len(axes) == 2 else "inset" if axes else "fan"
                if "edge_fans" in item["spec"]:
                    mode = "corner-" + mode
                if item["rails"]:
                    mode += "-compact"
                yield dict(item, method=mode)

    plans = list(combined(subject, groups))
    if plans and (not one or plans[0]["corners"] or not groups):
        yield from distinct([next(shape(plans[0], subject), plans[0])])
    old = list(islice(fallback, 3))
    if one:
        reused = next((p for p in old if p.get("priority") == "redistribute"), None)
        options = ([reused] if reused else []) + old + plans
        fitted = [q for p in options for q in shape(p, subject)]
        yield from distinct(
            fitted[:1] + options[:1] + fitted[1:2] + plans + old + fitted
        )
    else:
        # One-axis returns remain valuable when a second bank would stack
        # two narrow packets, or a hinge would be buried by a crossing.
        low = sorted(
            old,
            key=lambda x: (
                -x.get("planned_groups", 0),
                -x.get("forecast", 0)
                - 2 * overlap(subject[2:4], x["body"])
                + 0.08 * x.get("pressure", 0),
            ),
        )
        yield from distinct(low[:1])
        alternative = [
            p
            for p in plans[1:]
            if p["crossed_shape"]
            or len(p["long_targets"]) > len(plans[0]["long_targets"])
            or len(p["long_shapes"]) > len(plans[0]["long_shapes"])
        ]
        yield from distinct(
            alternative + [p for p in plans if p["priority"] == "low"] + low + plans
        )
    yield from distinct(fallback)


def load_signature(item):
    """Count the reversals at the heaviest station, independently on each axis."""
    from narrow_flap import tangent

    banks = [0, 0]
    occupied = set()
    for p in item["spec"]["parts"]:
        k = p["id"]
        axis = tangent(p["side"])
        occupied.add(p["side"])
        b = p["width"] / 2
        edges = item["spec"].get("edge_fans")
        corner = bool(edges and abs(edges[axis][p["slot"]][0]) == 200)
        offsets = item["insets"].get(k, [])
        width = offsets[0] if offsets else b
        layers = ceil(b / width - 1e-7)
        banks[axis] = max(banks[axis], 2 * layers + (not corner))
    x, y = sorted(banks)
    pressure = (x or 1) * y * (2 if len(occupied) == 1 else 1)
    if item["rails"]:
        pressure *= 3
    return (pressure, x, y, len(occupied), len(item["rails"]), len(item["tuck"]))


def rehearse(plans, paths, limit):
    """Estimate excess load and unresolved risk from previous real solver runs.

    Match geometry only. A failed path supplies a risk label, never a low
    peak. Keep out-of-support predictions close to the geometric estimate.
    """
    import hashlib

    from creative_design import load
    from field_design import require

    observations = {}
    for path in paths:
        r = load(path)
        sig = load_signature(r)
        verified = r["status"] == "verified"
        if verified:
            cp = path.with_name("candidate.cp").read_bytes()
            require(
                hashlib.sha256(cp).hexdigest() == r["cp_sha256"], "practice CP mismatch"
            )
            value = max(r["max_layers"], r["intermediate_peak"])
        else:
            value = None
        observations[
            digest([r["spec"], r["insets"], r["tuck"], r["rails"], r["first"]])
        ] = (sig, value)
    require(observations, "empty practice archive")

    def estimate(item):
        a = load_signature(item)

        def distance(b):
            return sum(abs(log((1 + x) / (1 + y))) for x, y in zip(a, b))

        nearest = sorted(observations.values(), key=lambda t: distance(t[0]))[:5]
        residual = failures = 0
        scale = total = 1
        for sig, peak in nearest:
            weight = 1 / (1 + distance(sig)) ** 3
            total += weight
            if peak is None:
                failures += weight
            else:
                residual += weight * log(peak / sig[0])
                scale += weight
        from math import exp

        return a[0] * exp(residual / scale), failures / total

    menu = []
    plans = iter(plans)
    for rank, item in enumerate(islice(plans, 6)):
        peak, risk = estimate(item)
        excess = max(0, peak - limit) if limit else 0
        cost = rank + 5 * risk + 0.02 * peak + 0.75 * excess
        menu.append(
            (
                cost,
                rank,
                dict(
                    item,
                    practice_load={
                        "peak": peak,
                        "risk": risk,
                        "initial_rank": rank,
                        "samples": len(observations),
                    },
                ),
            )
        )
    for _, _, item in sorted(menu):
        yield item
    yield from plans
