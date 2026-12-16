"""Choose strip widths and paired edge returns in a common body frame."""

import math
from collections import namedtuple
from functools import lru_cache
from heapq import nsmallest
from itertools import product
from statistics import mean

from flap_design import groupings, widths
from pleated_limb import candidates
from practice_search import digest
from workshop_form import SIDES, check

Option = namedtuple("Option", "width root extent reaches penalty load")
Bank = namedtuple("Bank", "depth margins groups options free span loss load")


def tip(d, l):
    if d <= 1.24 * l:
        return d
    return min([d * k / 8 for k in (5, 6, 7, 8)], key=lambda v: abs(v - l))


@lru_cache(maxsize=1024)
def roots(w, d):
    # Equality puts the outer intersection back on the boundary and
    # degenerates the material triangle. Match pleated_limb.rails strictly.
    return tuple(
        r
        for r, n in candidates(w, (d,))
        if n == 1 and r < w - 1 and 4 * d * d > w * (w - r)
    )


@lru_cache(maxsize=8192)
def fit_tuck(w, d, root):
    """Move the rail very slightly so the base tuck intersects at a finite decimal.

    z is the distance of the turn inside a half-band b. The intersection
    in paper coordinates is (b+z*(d²-b²)/(d²+b²), d-2bd*z/(d²+b²)).
    The other two intersections must stay on the same decimal lattice.
    """
    # Widths and depths are integral, work in half-units.
    b, h = int(w), 2 * d
    denom = b * b + h * h
    stride = 1
    for x, y in [(h, b), (b, h), (h * h - b * b, denom), (2 * h * b, denom)]:
        stride = math.lcm(stride, y // math.gcd(y, x * 500))
    step = stride / 1000
    z = step * min(math.floor(w / (3 * step) + 1e-9), round((w - root) / (2 * step)))
    r = round(w - 2 * z, 6)
    return r if r < w and r >= root - 0.35 and abs(r - root) < 0.7 else None


def offsets(width, root):
    """Feed the outside packet into the next one before it reaches the body."""
    return [round(root * k / 2, 7) for k in (1, 3, 5) if root * k < width - 1e-8]


def options(group, d, thin, inset, needs_tuck):
    lengths = [tip(d, r[4]) for r in group]
    variants = []
    for w in widths(d, 0):
        if w % 1 or w > min(3 * d, 112) or w < 10:
            continue
        extent = max(w / 2, 2 * d * d / w - w / 2)
        choices = [w]
        if inset and any(w > 1.20 * r[3] for r in group):
            feasible = roots(w, d)
            if w == 2 * d and all(l == d for l in lengths):
                # On a 45-degree fan the intercepts are exact at every rank.
                # Additional pairs make sense only for very slim tips.
                feasible = [r for r, n in candidates(w, (d,)) if r < w - 1]
            elif needs_tuck:
                feasible = sorted(
                    {
                        k
                        for v in feasible
                        if (k := fit_tuck(w, d, v)) is not None
                        and k >= min(roots(w, d))
                    }
                )
            choices.extend(
                v for v in feasible if all(l >= d * (1 - v / w) + 1e-6 for l in lengths)
            )

        def price(root):
            err = 0
            for row, reach in zip(group, lengths):
                a = abs(root / row[3] - 1)
                b = abs(reach / row[4] - 1)
                err += (1.18 if row[0] in thin else 1) * (
                    (a > 0.25 or b > 0.25) + 0.26 * (min(1, a) + min(1, b))
                )
            return err

        # Different stack classes are kept separate even at equal score.
        for tier in [0, 1, 2]:
            sizes = [
                r for r in choices if (0 if r == w else 1 if 2 * r >= w else 2) == tier
            ]
            if not sizes:
                continue
            r = min(sizes, key=price)
            load = (w - r) / w + 0.35 * (tier == 2) + max(0, len(offsets(w, r)) - 1)
            penalty = price(r) + 0.14 * load
            variants.append(Option(w, r, extent, lengths, penalty, load))
    return variants


def banks(rows, axis, thin, inset, wanted):
    sides = {r[1] for r in rows if r[1] in axis}
    if not sides:
        return [Bank(0, (0, 0), [], [], 400, 0, 0, 0)]
    groups = groupings(rows, axis)
    # Avoid imposing the same root on parts with incompatible locations.
    from reachable_design import match

    aligned = tuple(tuple(g) for g in match(rows, axis))
    groups = [aligned] + [g for g in groups if g != aligned][:3]
    ds = sorted(
        set(range(10, 61, 2))
        | {
            v
            for _, side, _, _, length in rows
            if side in axis
            for v in (math.ceil(length * 0.75), round(length))
            if 8 <= v <= 60
        }
    )
    result = []
    cache = {}
    for grouped in groups:
        for d in ds:
            if 3 * len(grouped) * d / 0.86 >= 400:
                continue
            margins = tuple(d if s in sides else 0 for s in axis)
            beam = [(0, 400, 0, 0, ())]
            for j, group in enumerate(grouped):
                key = (d, tuple(r[0] for r in group))
                if key not in cache:
                    cache[key] = options(group, d, thin, inset, len(group) < len(sides))
                pool = {}
                for cost, free, span, load, seq in beam:
                    for o in cache[key]:
                        f = free - 2 * o.width
                        pitch = span + 2 * o.extent + 2
                        remaining = len(grouped) - j - 1
                        if f < pitch + remaining * 3 * d / 0.86 or f < 44:
                            continue
                        p = cost + o.penalty
                        level = load + o.load
                        k = (round(f / 10), int(level > 0), int(level >= 0.8))
                        if k not in pool or p < pool[k][0]:
                            pool[k] = (p, f, pitch, level, seq + (o,))
                ideal = 400 - (400 - wanted - 48) * (j + 1) / len(grouped)
                beam = nsmallest(
                    14, pool.values(), key=lambda v: v[0] + abs(v[1] - ideal) * 0.008
                )
                if not beam:
                    break
            for cost, free, span, load, seq in beam:
                if len({o.width for o in seq}) > 3:
                    continue
                loss = cost + 0.06 * (
                    len(grouped) * len(sides) - sum(map(len, grouped))
                )
                result.append(Bank(d, margins, grouped, seq, free, span, loss, load))

    def quality(b):
        return b.loss + 0.009 * abs(b.free - wanted - 48)

    seen = set()
    best = []
    # Preserve compact layouts when the other edge needs an unusually deep margin.
    for bank in sorted(result, key=quality):
        k = (bank.depth, round(bank.free / 12), bool(bank.load))
        if k in seen:
            continue
        seen.add(k)
        best.append(bank)
        if len(best) >= 76:
            break
    # Keep shallow transverse margins available even when this bank alone
    # would prefer a much deeper layout. Its neighbour may need that span.
    compact = {}
    for b in result:
        if b.depth <= 24:
            k = b.depth, round(b.free / 50)
            if k not in compact or quality(b) < quality(compact[k]):
                compact[k] = b
    for b in compact.values():
        if (b.depth, round(b.free / 12), bool(b.load)) not in seen:
            best.append(b)
    return best


def place(bank, axis, other, first, thin):
    span = bank.free - sum(other)
    lo, hi = (0, span) if first else (other[0], span - other[1])
    if span < 44 or hi - lo < bank.span or (not first and span <= sum(other)):
        return
    pieces = []
    tuck = {}
    returns = {}
    error = 0
    missing = 0
    fits = []
    ends = bank.span
    for j, (group, o) in enumerate(zip(bank.groups, bank.options)):
        left = math.ceil(lo + o.extent + 1)
        right = math.floor(hi - ends + o.extent + 1)
        if left > right:
            return
        targets = [r[2] * span for r in group]
        # Also test the interval boundaries where one more root can fit.
        centers = {round(mean(targets))}
        for target in targets:
            centers.update(
                (
                    round(target),
                    math.ceil(target - 0.0799 * span),
                    math.floor(target + 0.0799 * span),
                )
            )

        def errors(x, group=group, o=o):
            loss = 0
            count = 0
            for (name, _, u, w, l), reach in zip(group, o.reaches):
                e = abs(o.root / w - 1), abs(reach / l - 1), abs(x / span - u) * 3.125
                miss = max(e) > 0.25
                loss += (1.18 if name in thin else 1) * (
                    miss + 0.26 * sum(min(1, v) for v in e)
                )
                count += not miss
            return (
                loss,
                -count,
                abs(x / span - sum(r[2] for r in group) / len(group)),
                x,
            )

        cost, _, _, at = min(errors(max(left, min(right, x))) for x in centers)
        error += cost

        # The unused end shares both folds. Skip the pair
        # when neither end can gain a match or a near-target silhouette.
        def useful(row, reach, o=o, at=at):
            _, _, u, w, l = row
            return (
                abs(at / span - u) <= 0.09
                and abs(reach / l - 1) <= 0.32
                and abs(o.root / w - 1) <= 0.25
                and abs(o.width / w - 1) > 0.25
            )

        if o.root != o.width and not any(
            useful(row, l) for row, l in zip(group, o.reaches)
        ):
            o = o._replace(root=o.width)
        for (name, _, u, w, l), reach in zip(group, o.reaches):
            if (
                abs(o.root / w - 1) <= 0.25
                and abs(reach / l - 1) <= 0.25
                and abs(at / span - u) <= 0.08
            ):
                fits.append(name)
        lo = at + o.extent + 1
        ends -= 2 * o.extent + 2
        for side, d in zip(axis, bank.margins):
            if not d:
                continue
            who = next(
                ((r[0], reach) for r, reach in zip(group, o.reaches) if r[1] == side),
                None,
            )
            if who:
                name, reach = who
            else:
                name, reach = f"__return_{side}_{j}", 0
                missing += 1
            pieces.append(
                {
                    "id": name,
                    "side": SIDES[side],
                    "at": at,
                    "width": o.width,
                    "length": d,
                }
            )
            if reach != d:
                tuck[name] = reach
            if o.root != o.width:
                returns[name] = offsets(o.width, o.root)
    return span, error + 0.08 * len(tuck) + 0.05 * missing, pieces, tuck, returns, fits


def redistribute(item, subject):
    """Refit thick rails to the 5:4 slope at constant reach and root order.

    Restrict this move to an unobstructed axis. Moving a crossing requires
    a new transverse plan. At b=4d/5, r >= d^2/b-b = 9d/20.
    """
    from copy import deepcopy

    if item.get("tuck") or item["rails"] or not item.get("insets"):
        return
    axis = item["first"]
    if any(
        (p["side"] in ("left", "right")) != bool(axis) for p in item["spec"]["parts"]
    ):
        return
    goal = {name: w for name, _, _, w, _ in subject[4]}
    plan = deepcopy(item)
    groups = {}
    for p in plan["spec"]["parts"]:
        groups.setdefault(p["at"], []).append(p)
    gains = []
    cuts = 0
    for _, group in sorted(groups.items()):
        part = group[0]
        rail = plan["insets"].get(part["id"], [])
        if len(rail) < 2:
            continue
        d = part["length"]
        names = [p["id"] for p in group]
        w = round(1.6 * d, 6)
        r = rail[0] * 2
        if w >= part["width"]:
            continue
        # Make both diagonals land on the decimal lattice and keep
        # the footprint within tolerance at both ends of the strip.
        proposed = round(min(0.5 * d, 1.24 * min(goal[k] for k in names)), 4)
        if proposed < 0.45 * d or any(
            not 0.75 <= proposed / goal[k] <= 1.25 for k in names
        ):
            continue
        cuts += 2 * (part["width"] - w)
        for p in group:
            p["width"] = w
            plan["insets"][p["id"]] = offsets(w, proposed)
        gains.append({"tips": names, "from": r, "to": proposed, "strip": w})
    if not gains:
        return
    before = plan["body"][axis]
    after = round(before + cuts, 6)
    plan["body"][axis] = after
    for old, group in groups.items():
        for p in group:
            p["at"] = round(old * after / before)
    # Costs and hit forecasts describe the earlier allocation only.
    for key in (
        "loss",
        "pressure",
        "body_error",
        "forecast",
        "fine_branches",
        "branch_fit",
        "slim_fit",
        "planned_groups",
    ):
        plan.pop(key, None)
    plan.update(
        priority="redistribute", repair="repack on 5:4 slope", alterations=gains
    )
    return plan


def propose(subject, thin=None, *, insets=True, groups=()):
    check(subject)
    rows = subject[4]
    thin = set(thin if thin is not None else [n for n, s, u, w, l in rows if l > w])
    n = len(rows)
    branches = {name for g in groups for name in g["tips"]}
    slender = {name for name, _, _, w, l in rows if l > w}
    axes = ("TB", "LR")
    banks_by_axis = {}
    candidates_ = []
    for first in range(2):
        if not any(r[1] in axes[first] for r in rows):
            continue
        choices = []
        for i, axis in enumerate(axes):
            k = (i, i == first and insets)
            if k not in banks_by_axis:
                banks_by_axis[k] = banks(rows, axis, thin, k[1], subject[2 + i])
            choices.append(banks_by_axis[k])
        cache = {}
        for (j, x), (k, y) in product(*map(enumerate, choices)):
            if (x, y)[first].free <= 2 * sum((y, x)[first].margins):
                continue
            pair = []
            for i, b, other, id_ in [(0, x, y, j), (1, y, x, k)]:
                key = i, id_, other.margins
                if key not in cache:
                    cache[key] = place(b, axes[i], other.margins, first == i, thin)
                pair.append(cache[key])
            if not all(pair):
                continue
            a, b = pair
            body = [a[0], b[0]]
            contour = sum(abs(math.log(v / w)) for v, w in zip(body, subject[2:4]))
            pressure = x.load + y.load
            item = {
                "spec": {"parts": a[2] + b[2]},
                "body": body,
                "first": first,
                "tuck": {**a[3], **b[3]},
                "insets": {**a[4], **b[4]},
                "rails": [],
                "forecast": len(a[5] + b[5]),
                "branch_fit": len(branches.intersection(a[5] + b[5])),
                "fine_branches": len((branches & slender).intersection(a[5] + b[5])),
                "slim_fit": len(slender.intersection(a[5] + b[5])),
                "pressure": pressure,
                "loss": a[1] + b[1] + 0.14 * pressure,
                "body_error": contour * n,
            }
            candidates_.append(item)
    seen = set()
    revised = None
    for mode, weight, load in [
        ("balance", 0.42, 0.12),
        ("form", 0.17, 0.04),
        ("light", 0.82, 1.7),
        ("more", 0.38, 0.22),
    ]:
        # Spend the form trial on a lighter variant of the same branches.
        # Leave the light trial independent if this variant fails.
        if mode == "form" and revised is not None:
            key = digest([revised["spec"], revised["tuck"], revised["insets"]])
            if key not in seen:
                seen.add(key)
                yield revised
                continue

        def price(t, weight=weight, load=load, mode=mode):
            bonus = 0.0 if mode == "light" else (1.6 if mode == "form" else 0.5)
            return (
                (-8 if mode == "form" and t["fine_branches"] else 0)
                + t["loss"]
                + weight * t["body_error"]
                + load * t["pressure"]
                - bonus * (t["branch_fit"] + 0.4 * t["slim_fit"])
            )

        options = sorted(candidates_, key=price)
        subset = []
        for item in options:
            key = digest([item["spec"], item["tuck"], item["insets"]])
            if key in seen:
                continue
            count = reserve(item, groups)
            candidate = (key, dict(item, priority=mode, planned_groups=count))
            if mode == "more":
                seen.add(key)
                yield candidate[1]
                continue
            subset.append(candidate)
            if count == len(groups) or len(subset) >= 20:
                break
        if subset:
            key, item = max(subset, key=lambda p: p[1]["planned_groups"])
            seen.add(key)
            if mode == "balance":
                revised = redistribute(item, subject)
                if revised is not None:
                    revised["planned_groups"] = reserve(revised, groups)
            yield item


def requests(b):
    if b.get("shoulders"):
        return b["shoulders"]
    return [
        {"id": f"shared-{j}", "tips": list(g), "degrees": 22 if j % 2 == 0 else -19}
        for j, g in enumerate(b.get("branches", []))
    ]


def reserve(item, groups):
    """Reject a shoulder prediction if its hinge cuts another projected limb."""
    from shoulder import plan

    if not groups:
        return 0
    w, h = item["body"]
    anchors = [(0, 0), (w, 0), (0, h), (w, h)]
    parts = {}
    for p in item["spec"]["parts"]:
        k = p["id"]
        reach = item["tuck"].get(k, p["length"])
        if not reach:
            continue
        x = p["at"]
        a = item["insets"].get(k, [p["width"] / 2])[0]
        edge = min(a, p["width"] * (1 - reach / p["length"]) / 2)

        def point(t, d, side=p["side"]):
            return {
                "top": (t, -d),
                "bottom": (t, h + d),
                "left": (-d, t),
                "right": (w + d, t),
            }[side]

        parts[k] = {
            "roots": [point(x + i * a, 0) for i in (-1, 1)],
            "end": [point(x + i * edge, reach) for i in (-1, 1)],
        }
    profile = {name: [[0, 1]] for name in parts}
    found = []
    for g in sorted(groups, key=lambda v: -len(v["tips"])):
        try:
            plan(anchors, parts, found + [g], profile)
            found.append(g)
        except ValueError:
            continue
    return len(found)


def joint_hits(row):
    """Count a slim child only when both the parent and its own hinge survived."""
    if row["status"] != "verified":
        return []
    attached = {k for group in row["completed_groups"] for k in group}
    return [
        p["name"]
        for p in row["part_details"]
        if p["slender"] and p["within"] and p["name"] in attached
    ]


def eligible(case, row):
    if row["status"] != "verified":
        return False
    limit = case.get("peak_limit")
    if (
        limit is not None
        and max(row["intermediate_peak"], row["layer_budget"]["peak"]) > limit
    ):
        return False
    if case.get("require_joint"):
        return bool(joint_hits(row)) and {
            frozenset(g) for g in row["completed_groups"]
        } == {frozenset(g) for g in case["requested_groups"]}
    return True


def select_motion(case, seconds=None):
    """Rank complete trajectories. Keep the relative priority of requested branches."""

    children = {k for g in case.get("requested_groups", []) for k in g}

    def quality(i):
        row = case["trials"][i]
        budget = row["layer_budget"]
        narrow = [p["within"] for p in row["part_details"] if p["slender"]]
        combined = [
            p["within"]
            for p in row["part_details"]
            if p["name"] in children and p["slender"]
        ]
        fit = (
            0.65 * row["parts"]
            + (0.24 * mean(combined) if combined else 0)
            + 0.17 * (mean(narrow) if narrow else row["parts"])
            + 0.29 * row["iou"]
        )
        cost = (
            0.115 * budget["concentration"]
            + 0.30 * max(0, 0.73 - row["iou"])
            + 0.003 * row["intermediate_peak"]
            + 0.006 * max(0, row["intermediate_peak"] - 20)
            + 0.003 * budget["fragile_peak"]
        )
        return (len(row["completed_groups"]), fit - cost + 0.08 * budget["coverage"])

    return max(
        (
            i
            for i, row in enumerate(case["trials"])
            if eligible(case, row) and (seconds is None or row["finished_s"] <= seconds)
        ),
        key=quality,
        default=None,
    )


def frontier(case):
    """Include branch membership, slender matches and peak before the final pose."""
    from economy import _objectives

    vectors = {}
    for i, r in enumerate(case["trials"]):
        if not eligible(case, r):
            continue
        tips = {p for g in r["completed_groups"] for p in g}
        slim = {p["name"] for p in r["part_details"] if p["slender"] and p["within"]}
        vectors[i] = (
            *_objectives(r),
            len(r["completed_groups"]),
            len(slim),
            len(tips & slim),
            -r["intermediate_peak"],
        )
    return [
        i
        for i, v in vectors.items()
        if not any(
            v != w and all(a <= b for a, b in zip(v, w)) for w in vectors.values()
        )
    ]
