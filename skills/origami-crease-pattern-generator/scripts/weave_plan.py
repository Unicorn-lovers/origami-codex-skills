"""Allocate space for the whole fan, its final pleat and the transverse trunk."""

from itertools import product
from math import ceil, floor

from delta_plan import Bank, _place
from joint_plan import _fans, _item, _pairings, _tapers, competing_ends
from sheet_plan import AXES, Route, Wing, overlap


def _near(actual, target):
    return abs(actual - target) <= target * 0.25 + 1e-8


def _cross(rows, axis):
    sides = AXES[axis]
    active = [any(s == k for _, s, *_ in rows) for k in sides]
    for slots in _pairings(rows, sides):
        if not slots:
            continue
        for k in range(6, 22):
            d = 1.5 * k
            dims = tuple(d * a for a in active)
            available = [(r, a) for r, a in _tapers(d, 1) if not a or a[0] >= 0.5]
            yield _fans(slots, axis, d, dims, 1, {1: available})
            # Keep a second, low-clearance option if a long oblique ray
            # monopolises the margin needed by the perpendicular bank.
            if len(available) > 1:
                yield _fans(slots, axis, d, dims, 1, {1: available[:1]})
            # The cross bank need not spend a full 45-degree width at
            # every station. Equal edge depths keep its two speeds equal.
            if len(slots) <= 5:
                for ratio in (0.75, 0.8):
                    half = round(d * ratio, 7)
                    if abs(d * d / half - round(d * d / half, 7)) > 1e-8:
                        continue
                    wings = []
                    widths = {}
                    ends = {}
                    for g in slots:
                        m = min(
                            [half, d],
                            key=lambda h: sum(
                                abs(2 * h / w - 1) + int(not _near(2 * h, w))
                                for n, s, u, w, l in g
                            ),
                        )
                        wings.append(Wing(g, 2 * m, 2 * m, 0, m, 3))
                        for n, s, u, w, l in g:
                            widths[n] = 2 * m
                            ends[n] = d
                    free = round(400 - 2 * sum(o.w for o in wings), 7)
                    yield Bank(
                        Route(d, dims, wings, free, 3, 0),
                        ends,
                        widths,
                        {},
                        (0, 0),
                        "contour",
                    )


def _representable(half, depth, width):
    from pleated_limb import rails

    if width == 2 * half:
        return True
    try:
        # The inherited cascade inverts its next turn on the seven-place
        # grid. A finer intermediate vertex alone cannot certify that turn.
        offsets = rails(half, depth, width / 2)
        if any(x != round(x, 7) for x in offsets):
            return False
    except ValueError:
        return False
    return True


def _channels(rows, axis, d, slots, scale):
    """Narrow at a ridge before contracting the whole sheet across that ridge.

    The 3:4 diagonal buys room for the trunk. Its two wings return once,
    then a Z spanning the *projected* foot contracts the station by 3:1.
    Only the last contraction also affects the already collapsed cross bank.
    """
    margins = tuple(d if any(s == k for _, s, *_ in rows) else 0 for k in AXES[axis])
    turns = {}
    widths = {}
    ends = {}
    wings = []
    for group in slots:
        narrow = any(
            l >= 4 * w and _near(d, l) and _near(d / 4, w) for n, s, u, w, l in group
        )
        half = round(d * (0.75 if narrow else scale), 7)
        if narrow:
            root = round(0.75 * d, 7)
            width = d / 4
            if not _representable(half, d, root):
                return
            turns[len(wings)] = (root, width)
        else:
            options = (
                [2 * half, half, 0.6 * d, 0.9 * d, d, 1.05 * d, 1.2 * d]
                if scale == 0.75
                else [2 * d, d, 0.75 * d, 0.625 * d, 0.5 * d]
            )

            def loss(r, group=group, half=half):
                error = 0
                for n, s, u, w, l in group:
                    error += (
                        abs(r / w - 1)
                        + 2 * (not _near(r, w))
                        + 0.4 * (l < 2 * w and d >= 2 * r)
                    )
                return error + 0.06 * ceil(2 * half / r)

            options = [r for r in options if _representable(half, d, r)]
            width = root = round(min(options, key=loss), 7)
        for n, s, u, w, l in group:
            widths[n] = width
            ends[n] = (
                l
                if l < 0.8 * d and l > 0.52 * d and half == d
                else round(0.75 * d, 7)
                if not narrow and l * 1.25 < d and _near(0.75 * d, l)
                else d
            )
        wings.append(Wing(group, 2 * half, root, 0, half, 1))
    if not turns:
        return
    free = round(
        400
        - 2 * sum(o.w for o in wings)
        - sum(old - new for old, new in turns.values()),
        7,
    )
    # In the shortened chart the two neighbouring exclusion intervals end
    # half the shortening closer to each other.
    compact = [
        o._replace(guard=o.guard - (turns[k][0] - turns[k][1]) / 2) if k in turns else o
        for k, o in enumerate(wings)
    ]
    return Bank(
        Route(d, margins, compact, free, 1, 0), ends, widths, {}, (0, 0), "cascade"
    ), turns


def _locate(bank, axis, cross, turns, *, separations=None):
    p = _place(
        bank, axis, cross.route.margins, cross.clear, True, separations=separations
    )
    if not p or not p[7]:
        return
    shift = 0.0
    rails = []
    n = sum(bool(v) for v in bank.route.margins)
    for j in range(len(bank.route.wings)):
        parts = p[1][n * j : n * (j + 1)]
        change = 0.0
        if j in turns:
            raw, final = turns[j]
            change = raw - final
        center = round(parts[0]["at"] + shift + change / 2, 6)
        for row in parts:
            row["at"] = center
        if change:
            rails.append([axis, center, raw, round(final, 7)])
        shift += change
    return p, rails


def _primary(rows, axis):
    for slots in _pairings(rows, AXES[axis]):
        # The inverse of a 3:4 ray also crosses a 7-denominator diagonal.
        # Use pitches for which both intersections terminate on the CP grid.
        for k in range(28, 73):
            d = round(0.525 * k, 6)
            if not any(
                s in AXES[axis] and l >= 4 * w and _near(d, l) and _near(d / 4, w)
                for n, s, u, w, l in rows
            ):
                continue
            for scale in [1, 0.75]:
                q = _channels(rows, axis, d, slots, scale)
                if q:
                    yield q


def candidates(subject, groups):
    rows = subject[4]
    shorts = {n for n, s, t, w, l in rows if l < 2 * w}
    for i in (0, 1):
        j = 1 - i
        main = list(_primary(rows, i))
        if not main:
            continue
        cross = list(_cross(rows, j))
        cache = {}
        for (q, turns), t in product(main, cross):
            dims = [
                q.route.free - sum(t.route.margins),
                t.route.free - sum(q.route.margins),
            ]
            if min(dims) <= 0:
                continue
            fit = overlap(subject[2:4], dims[::-1] if i else dims)
            if fit < 0.75:
                continue
            key = (id(t), q.route.margins)
            if key not in cache:
                cache[key] = _place(t, j, q.route.margins, q.clear, False)
            y = cache[key]
            if not y:
                continue
            key = id(q), t.route.margins, t.clear
            if key not in cache:
                cache[key] = _locate(q, i, t, turns)
            if not cache[key]:
                continue
            x, rails = cache[key]
            hits = set(x[5] + y[5])
            short = {
                n
                for b in (q, t)
                for n in b.ends
                if n in shorts & hits and b.ends[n] < 2 * b.widths[n]
            }
            if shorts and not short:
                continue
            pair = (
                (0, i, (t, q), y, x, None, False)
                if i
                else (0, i, (q, t), x, y, None, False)
            )
            item = _item(pair)
            item.update(rails=rails, coordinated=True, priority="cascade")
            yield item, fit, len(short), sum(set(g["tips"]) <= hits for g in groups)


def offers(subject, groups):
    pool = []
    for p, fit, short, complete in candidates(subject, groups):
        rank = (
            p["forecast"]
            + 2 * len(p["long_shapes"])
            + 5 * fit
            + 0.14 * short
            + 0.25 * complete
            - 0.08 * len(p["tuck"])
        )
        pool.append((rank, p))
    yield from (p for _, p in sorted(pool, key=lambda z: -z[0]))


def fold_corner(item, subject, groups):
    """Leave a diagonal gap between adjacent end runs on the *same* trunk."""
    from copy import deepcopy

    rows = subject[4]
    conflict = competing_ends(rows, groups)
    if not conflict or item.get("corner"):
        return item
    k = conflict[0]
    size = item["body"].copy()
    for a, _, w, r in item["rails"]:
        size[a] += w - r
    gap = min(item["body"]) * 0.14
    for row in item["spec"]["parts"]:
        x = row["side"]
        axis = int(x in ("left", "right"))
        if x != (("top", "bottom")[k // 2], ("left", "right")[k % 2])[axis]:
            continue
        at = row["at"]
        run = size[axis] - at if (k >> axis) & 1 else at
        name = row["id"]
        lip = item.get("insets", {}).get(name, [row["width"] / 2])[0]
        slope = item["spec"].get("spokes", {}).get(name)
        if slope:
            lip = slope[0] * row["length"]
        gap = min(gap, run - lip - 1)
    for a, at, w, _ in item["rails"]:
        gap = min(gap, (size[a] - at if (k >> a) & 1 else at) - w / 2 - 1)
    if gap < 3:
        return item
    out = deepcopy(item)
    out["corner"] = [k, min(floor(gap), round(min(item["body"]) * 0.115))]
    return out


def trim(item, subject):
    """Fold back a wide end, retaining the other side's full reach."""
    from copy import deepcopy

    targets = {n: (w, l) for n, _, _, w, l in subject[4]}
    result = deepcopy(item)
    for p in item["spec"]["parts"]:
        n = p["id"]
        if n not in targets or n in item["tuck"] or n in item["spec"].get("spokes", {}):
            continue
        w, l = targets[n]
        d = p["length"]
        if d <= l * 1.25 or not _near(0.75 * d, l) or abs(p["width"] - 1.5 * d) > 1e-7:
            continue
        root = item.get("insets", {}).get(n, [p["width"] / 2])[0]
        if _near(2 * root, w):
            result["tuck"][n] = round(0.75 * d, 7)
            result["forecast"] += 1
    return result


def _metrics(item, subject, groups):
    """Predict competition before splitting a single face. No names in features."""
    from paper_flow import forecast

    sheet = forecast(item)
    parts = subject[4]
    sets = [set(g["tips"]) for g in groups]
    reach = len(item.get("long_shapes", []))
    count = len(parts)
    lanes = sheet["shared"]
    ratios = {n: l / w for n, _, _, w, l in parts}
    mismatch = sum(
        1
        for a, b in lanes
        if min(ratios.get(a, 0), ratios.get(b, 0))
        < 2
        <= max(ratios.get(a, 0), ratios.get(b, 0))
    )
    high = max(map(len, item.get("insets", {}).values()), default=0)
    dims = item["body"]
    fit = overlap(subject[2:4], dims)
    return [
        item.get("forecast", 0) / count,
        fit,
        min(1, reach / 2),
        high / 4,
        len(item.get("rails", [])) / 2,
        len(sheet["hidden_ends"]) / count,
        len(lanes) / count,
        mismatch / count,
        float(any(a < b for a in sets for b in sets)),
        float(bool(item.get("corner"))),
        len(item["spec"].get("spokes", {})) / count,
        max(sheet["reserved_run"]) / 400,
        min(sheet["reserved_run"]) / 400,
        sum(min(0, min(p["root_slack"])) for p in sheet["parts"].values()) / 400,
        len(item.get("tuck", {})) / count,
    ]


def train(cases):
    """Empirical residuals and adverse outcomes, including failed trials."""
    examples = []
    for c in cases:
        groups = [{"tips": q} for q in c["requested_groups"]]
        for j, r in enumerate(c["trials"]):
            x = _metrics(r, c["subject"], groups)
            if r.get("status") != "verified":
                y = [-x[0], -x[1], 1.0, 1.0]
            else:
                missed = (len(groups) - len(r["completed_groups"])) / max(
                    1, len(groups)
                )
                layers = max(r["intermediate_peak"], r["max_layers"])
                y = [
                    r["parts"] - x[0],
                    r["iou"] - x[1],
                    missed,
                    float(
                        layers > 51
                        or r["layer_budget"]["thin_peak"] > 17
                        or not r.get("spine")
                    ),
                ]
            examples.append([x, y])
    if not examples:
        raise ValueError("no training trials")
    return {"observations": examples}


def _estimate(x, memory):
    """Shrink noisy nearest-neighbour residuals toward the geometric estimate."""
    from math import dist

    weights = 0
    corrections = [0.0] * 4
    for distance, y in sorted((dist(x, z), v) for z, v in memory["observations"])[:5]:
        w = 1 / (0.05 + distance**2)
        weights += w
        for i, value in enumerate(y):
            corrections[i] += w * value
    return [r / (weights + 3) for r in corrections]


def _prepare(item, subject, groups, stock, memory):
    from paper_flow import forecast

    x = _metrics(item, subject, groups)
    response = _estimate(x, memory) if memory else [0.0] * 4
    sheet = forecast(item, **stock)
    live = sheet["risk_count"]
    # Protect an entire long/short pair while predicting the rest of the
    # outline. No estimate substitutes for the checks after folding.
    gain = (
        (x[0] + response[0]) * len(subject[4]) + 4.5 * (x[1] + response[1]) + 2 * x[2]
    )
    gain -= 3 * response[2] + 2 * response[3] + 0.16 * x[5]
    gain -= 0.45 * live + 0.32 * max(0, -sheet["min_margin_mm"])
    return dict(
        item,
        allocation={
            "body_fit": x[1],
            "hidden_ends": sheet["hidden_ends"],
            "shared": sheet["shared"],
            "reserved_run": sheet["reserved_run"],
            "margin_mm": sheet["min_margin_mm"],
            "at_risk": live,
            "expected_gain": gain,
            "residuals": response,
        },
        coordinated=item.get("coordinated", False),
        integrated=True,
    )


def _corner_groups(groups):
    return [
        dict(
            g,
            root_carrier=True,
            clearance_fraction=0.40
            if any(set(c["tips"]) < set(g["tips"]) for c in groups)
            else 0.99,
        )
        for g in groups
    ]


def propose(subject, thin=None, *, insets=True, groups=(), stock=None, memory=None):
    """Keep one established design and one independent supply route before reranking."""
    from itertools import islice

    from joint_plan import propose as previous
    from practice_search import digest

    base = previous(subject, thin, insets=insets, groups=groups)
    if not insets or not any(l >= 4 * w for n, s, u, w, l in subject[4]):
        yield from base
        return
    choices = list(islice(base, 3))
    if not choices or not all("body" in p and "spec" in p for p in choices):
        yield from choices
        yield from base
        return

    def prepare(p):
        return _prepare(p, subject, groups, stock or {}, memory)

    def key(p):
        return digest(
            [p.get(k) for k in ("spec", "first", "rails", "tuck", "corner", "insets")]
        )

    def merit(p):
        return p["allocation"]["expected_gain"]

    seen = set()
    # New diagonal end returns leave the other end of a deep channel intact.
    legacy = [prepare(trim(p, subject)) for p in choices]
    new = []
    families = set()
    for item in offers(subject, groups):
        shape = (tuple(item["banks"]), tuple(item["long_shapes"]), tuple(item["body"]))
        if shape in families:
            continue
        families.add(shape)
        q = fold_corner(item, subject, groups)
        if q.get("corner") and not any(
            "depth" in g or "clearance_fraction" in g for g in groups
        ):
            q["shoulders"] = _corner_groups(groups)
        new.append(prepare(q))
        if len(new) >= 12:
            break
    # Sample independent designs before exploiting predicted adjustments.
    primary = legacy[0]
    if new:
        # Reorder only within the high-coverage alternatives. Apply the same
        # information to the third slot so learning can change which CPs run.
        new.sort(key=merit, reverse=True)
        anchor = new[0]
        first = anchor if merit(anchor) >= merit(primary) - 0.25 else primary
        for p in [first, primary if first is anchor else anchor]:
            if key(p) not in seen:
                seen.add(key(p))
                yield p
    else:
        seen.add(key(primary))
        yield primary

    def reserve(p):
        # If an analogous layout lost branches or exceeded the layer
        # envelope, avoid spending the last slot on a near-duplicate.
        prediction = merit(p)
        if not memory:
            return prediction
        for other in [primary, *new[:1]]:
            if (
                p.get("banks") == other.get("banks")
                and len(p.get("rails", [])) == len(other.get("rails", []))
                and overlap(p["body"], other["body"]) >= 0.9
            ):
                _, _, disconnected, overloaded = other["allocation"]["residuals"]
                return prediction - 2 * max(disconnected, overloaded)
        return prediction

    for p in sorted(legacy[1:] + new[1:], key=reserve, reverse=True):
        if key(p) not in seen:
            seen.add(key(p))
            yield p
    for p in base:
        if key(p) not in seen:
            seen.add(key(p))
            yield p


def select(case, seconds=None):
    from limb_plan import eligible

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
        count = r["parts"] * len(case["subject"][4])
        balance = (
            1.28 * count
            + 1.6 * long
            + 0.2 * short
            + 3.5 * r["iou"]
            + 1.5 * fit
            - 0.045 * peak
            - 0.075 * thin
            - 0.5 * r["layer_budget"]["concentration"]
            - 0.13 * r.get("allocation", {}).get("at_risk", 0)
        )
        return complete, groups, bool(long and short), bool(r["spine"]), balance

    return max(
        (
            i
            for i, r in enumerate(case["trials"])
            if eligible(case, r) and (seconds is None or r["finished_s"] <= seconds)
        ),
        key=merit,
        default=None,
    )


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    from creative_design import load, save

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    save(args.out, train(load(args.cases)))
