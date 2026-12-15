"""Allocate one square with independent budgets for form, area and stacks.

The search ranks sketches by nominal footprint, overlapping returns and
full-depth margins. After the solver finishes, selection is based only on
observed parts, outline and measured Flat-Folder cells. No motion, thickness
in mm, collision or physical feasibility claim follows from this search.
"""

import math
import time
from functools import lru_cache
from heapq import nsmallest
from itertools import product
from pathlib import Path

from compose_parts import layout
from creative_design import save
from field_design import require
from flap_design import groupings, place, produce, reach, widths
from layer_budget import inspect
from pleated_limb import candidates
from practice_search import digest
from workshop_form import check, proposals


def _policy(subject, thin, allow):
    check(subject)
    ids = {p[0] for p in subject[4]}
    if thin is None:
        thin = [n for n, _, _, w, l in subject[4] if l > w]
    thin, allow = set(thin), set(allow or ())
    require((thin | allow) <= ids, "unknown part")
    return thin, allow


def _depths(rows, side):
    # Keep inexpensive slopes, and the lowest depth which can still meet
    # each requested length. Include widths which avoid a narrowing return.
    group = [p for p in rows if p[1] == side]
    if not group:
        return [0]
    upper = min(120, max(8, 1.2 * max(p[4] for p in group)))
    depths = {
        d
        for d in (
            6,
            8,
            10,
            12,
            15,
            16,
            18,
            20,
            24,
            25,
            27,
            30,
            32,
            36,
            40,
            45,
            48,
            50,
            54,
            60,
            64,
            72,
            80,
            90,
            96,
        )
        if d <= upper
    }
    for _, _, _, w, l in group:
        depths.update(
            d
            for d in (math.ceil(l * 0.75), round(w * 0.8), round(l))
            if 4 <= d <= upper
        )
    return sorted(depths)


def _axis(rows, axis, fragile, allow):
    """Trade the width of a returning band against its reach and stacked strips."""
    orders = groupings(rows, axis)
    # Excessive branching of the pairing tree is expensive. Retain an
    # independent-root option even when many close opposite pairs exist.
    orders = orders[:3] + [orders[-1]] if len(orders) > 3 else orders

    @lru_cache(maxsize=8192)
    def offers(group, depths):
        spans = widths(max(depths), min(depths))
        desired = [p[3] for p in group]
        if not spans:
            return ()
        probes = {spans[0]}
        for v in [
            *desired,
            *(w * 0.8 for w in desired),
            *(max(depths) * r for r in (1.5, 1.6, 2)),
        ]:
            probes.add(min(spans, key=lambda w: abs(w - v)))
        members = []
        for (name, s, t, w, l), d in zip(group, depths):
            # Remove a tip fold whenever the full extension remains within
            # tolerance. A cut-back tip increases the local layer count.
            length = d if d <= l * 1.25 else reach(d, l)
            members.append((name, s, t, length, 0))
        choices = []
        for w in sorted(probes):
            variants = [(w, 0)]
            if w > min(desired) * 1.25:
                # At most one pair of internal rails per root. Both ends
                # of a shared band must use exactly the same return.
                variants.extend(
                    (v, n)
                    for v, n in candidates(w, depths)
                    if n == 1 and any(0.75 * u <= v <= 1.25 * u for u in desired)
                )
            for effective, turn in variants:
                cost = 0
                for (_, _, _, u, l), m, d in zip(group, members, depths):
                    error = max(abs(effective / u - 1), abs(m[3] / l - 1))
                    cost += (error > 0.25) + 0.32 * min(error, 1) + 0.04 * (m[3] < d)
                    cost += turn * (
                        0.11 if m[0] in allow else 0.20 if m[0] in fragile else 0.16
                    )
                choices.append((cost, w, effective if turn else 0, tuple(members)))
        return tuple(
            min(choices, key=lambda x: x[0] + price * x[1] + weight * bool(x[2]))
            for price, weight in ((0.008, 0), (0.015, 2), (0.039, 0.08))
        )

    beam = {}
    for pair in product(*(_depths(rows, s) for s in axis)):
        dep = dict(zip(axis, pair))
        for order in orders:
            bid = [
                offers(tuple(tuple(p) for p in g), tuple(dep[p[1]] for p in g))
                for g in order
            ]
            if not all(bid):
                continue
            for mode in range(3):
                chosen = [t[mode] for t in bid]
                used = 2 * sum(x[1] for x in chosen)
                if used >= 400:
                    continue
                slots = tuple((w, m) for _, w, _, m in chosen)
                if any(
                    dep[s]
                    and not any(
                        p[3] == dep[s] and p[1] == s
                        for _, members in slots
                        for p in members
                    )
                    for s in axis
                ):
                    continue
                rails = tuple((p[0], v / 2) for _, _, v, m in chosen if v for p in m)
                loss = sum(x[0] for x in chosen)
                beam[slots, rails] = (loss, used, sum(pair), slots, rails)
    # Keep different paper budgets before joining axes, including small
    # depths which leave more space for the perpendicular band.
    selected = {}
    for width, depth, turn in (
        (0, 0, 0),
        (0.005, 0.009, 0),
        (0.012, 0.004, 0),
        (0.007, 0.01, 1),
        (0.018, 0.02, 0.4),
    ):
        for x in nsmallest(
            20,
            beam.values(),
            key=lambda x: x[0] + width * x[1] + depth * x[2] + turn * len(x[4]),
        ):
            selected[x] = None
    return list(selected)


def propose(subject, thin=None, allow=None):
    """Yield unique proposals for flap_design.produce, without calling a solver."""
    thin, allow = _policy(subject, thin, allow)
    _, _, w, h, rows = subject
    axes = [_axis(rows, axis, thin - allow, allow) for axis in ("TB", "LR")]
    goals = {p[0]: p for p in rows}

    @lru_cache(maxsize=12000)
    def fit(option, span, spare):
        placed = place(option[3], span)
        if not placed:
            return None
        parts, _ = placed
        rails = dict(option[4])
        hits = penalty = area = 0
        # Two extra sheets accumulate wherever the passive central
        # accordion overlaps an active fold. The orthogonal folds multiply
        # this excess. Estimate overlap only, leaving measurement to inspect.
        intervals = set()
        depth = {}
        for _, s, _, _, l in parts:
            depth[s] = max(l, depth.get(s, 0))
        for name, s, t, u, l in parts:
            _, _, center, width, length = goals[name]
            effective = 2 * rails[name] if name in rails else u
            worst = max(
                abs(effective / width - 1),
                abs(l / length - 1),
                abs(t / span - center) * 3.125,
            )
            hits += worst <= 0.25
            penalty += min(1, worst) * 0.20 + 0.055 * (l < depth[s])
            if name in rails:
                penalty += 0.09 if name in allow else 0.18 if name in thin else 0.14
            d = depth[s]
            # Integrate the triangle truncated at the end and shoulders.
            shoulder = d * (1 - effective / u)
            cap = min(l, shoulder)
            area += effective * cap + u * ((l - cap) - (l * l - cap * cap) / (2 * d))
            intervals.add((t - u / 2, t + u / 2))
        overlap = sum(
            max(0, min(b, d) - max(a, c))
            for a, b in intervals
            for c, d in intervals
            if (a, b) < (c, d)
        )
        central = sum(
            max(0, min(b, span / 2 + spare / 4) - max(a, span / 2 - spare / 4))
            for a, b in intervals
        )
        return (
            parts,
            hits,
            penalty + 0.8 * overlap / span,
            area,
            (overlap + central) / span,
        )

    pending = []
    for x, y in product(*axes):
        free = (400 - x[1] - y[2], 400 - y[1] - x[2])
        if min(free) <= 0:
            continue
        # A passive band centred on the body wastes two layers. Prefer a
        # slightly larger trunk, but keep a closer silhouette as an option.
        sizes = [
            [r] if r <= g * 1.08 else [r, round(2 * g) / 2]
            for r, g in zip(free, (w, h))
        ]
        for a, b in product(*sizes):
            if min(a, b) <= 0 or a > 1.22 * w or b > 1.22 * h:
                continue
            u, v = fit(x, a, free[0] - a), fit(y, b, free[1] - b)
            if not u or not v:
                continue
            hits = (u[1] + v[1]) / len(rows)
            error = (u[2] + v[2]) / len(rows)
            cover = (a * b + u[3] + v[3]) / 160000
            overlap = min(w, a) * min(h, b)
            similarity = overlap / (a * b + w * h - overlap)
            turns = x[4] + y[4]
            trim = sum(p != q for p, q in zip(free, (a, b)))
            value = (
                hits
                - error
                + 0.68 * similarity
                + 0.95 * cover
                - 0.026 * trim
                - 0.025 * bool(turns)
                - 0.50 * (u[4] + v[4])
            )
            pending.append((value, cover, hits, (a, b), u[0] + v[0], turns, similarity))
    # Interleave high fidelity, inexpensive and broad alternatives. Do
    # not let tiny changes of a single width exhaust the first three calls.
    lists = [
        iter(sorted(pending, key=f, reverse=True))
        for f in (
            lambda p: p[0],
            lambda p: p[0] + 1.65 * p[1] - 0.24 * bool(p[5]),
            lambda p: p[0] + 0.72 * p[2] + 0.22 * p[6],
        )
    ]
    seen = set()
    emitted = 0
    for i in range(45):
        for _, cover, hits, body, parts, rails, _ in lists[i % 3]:
            spec = {
                "body": list(body),
                "parts": [
                    {"id": n, "side": s, "at": t, "width": u, "length": l}
                    for n, s, t, u, l in parts
                ],
            }
            returns = {n: [v] for n, v in rails}
            key = digest([spec, returns]) if returns else digest(spec)
            if key in seen:
                continue
            seen.add(key)
            try:
                layout(spec)
            except ValueError:
                continue
            item = {
                "key": key,
                "spec": spec,
                "estimated": {"coverage": cover, "parts": hits},
            }
            if returns:
                item["returns"] = returns
            emitted += 1
            yield item
            break
        else:
            if not emitted:
                yield from proposals(subject)[0]
            break


def _objectives(r):
    """All six objectives are oriented so higher is better."""
    z = r["layer_budget"]
    return (
        r["parts"],
        r["iou"],
        z["coverage"],
        -z["concentration"],
        -z["peak"],
        -z["fragile_peak"],
    )


def _select(case, timed):
    eligible = {}
    for i, r in enumerate(case["trials"]):
        late = r["finished_s"] > case["seconds"] if timed else i >= case["budget"]
        if late:
            continue
        if r["status"] == "verified" and "layer_budget" in r:
            eligible[i] = _objectives(r)
    frontier = [
        i
        for i, v in eligible.items()
        if not any(
            v != w and all(a <= b for a, b in zip(v, w)) for w in eligible.values()
        )
    ]

    def preference(i):
        parts, iou, area, density, peak, thin = eligible[i]
        return (
            0.5 * (parts + iou)
            + 0.30 * area
            + 0.20 * density
            + 0.003 * peak
            + 0.004 * thin
        )

    return max(frontier, key=preference, default=None), frontier


def assess(case, folder, thin=None, allow=None):
    """Common, untimed postprocessing for adaptive and economy trajectories.

    Preserve native shape-only choices for audit. Each trial needs both
    a flat witness and a consistent partition to enter the Pareto set.
    """
    thin, allow = _policy(case["subject"], thin, allow)
    folder = Path(folder)
    case["thin"] = sorted(thin)
    case["allow"] = sorted(allow)
    case["selection"] = (
        "(parts+iou)/2 + .30*coverage - .20*concentration - .003*peak - .004*fragile_peak"
    )
    for i, row in enumerate(case["trials"]):
        if row["status"] != "verified":
            continue
        path = folder / f"trial-{i}"
        row.pop("layer_budget", None)
        row.pop("layer_error", None)
        try:
            stats = inspect(path, case["subject"], thin, allow)
        except (ValueError, KeyError, IndexError, OSError) as exc:
            row["layer_error"] = str(exc)
            continue
        save(path / "layer_budget.json", stats)
        row["layer_budget"] = stats
    for prefix in ["", "timed_"] if case.get("seconds") else [""]:
        key = prefix + "best"
        if key in case:
            case.setdefault(prefix + "native_best", case[key])
        case[key], case[prefix + "pareto"] = _select(case, bool(prefix))
    case["status"] = "verified" if case["best"] is not None else "unresolved"
    save(folder / "case.json", case)
    return case


def plan(
    subject, folder, source, budget=3, seconds=None, timeout=12, thin=None, allow=None
):
    """Collect both cutoffs in one run. Only completed trials qualify."""
    require(
        type(budget) is int
        and 1 <= budget <= 30
        and (seconds is None or 0 < seconds <= 600)
        and timeout > 0,
        "invalid budget",
    )
    thin, allow = _policy(subject, thin, allow)
    folder = Path(folder)
    folder.mkdir(parents=True)
    start = time.monotonic()
    choices = list(propose(subject, thin, allow))
    trials = []
    case = {
        "subject": subject,
        "method": "economy",
        "budget": budget,
        "seconds": seconds,
        "planning_s": time.monotonic() - start,
        "trials": trials,
    }
    for i, item in enumerate(choices):
        if i >= budget and (seconds is None or time.monotonic() - start >= seconds):
            break
        trial = produce(subject, item, folder / f"trial-{i}", source, timeout)
        trial["finished_s"] = time.monotonic() - start
        trials.append(trial)
        save(folder / "case.json", case)
    return assess(case, folder, thin, allow)
