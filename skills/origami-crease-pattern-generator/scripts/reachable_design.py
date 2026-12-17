"""Design coupled fans with a replay from the square for the same named parts."""

import argparse
import math
import time
from itertools import combinations, product
from pathlib import Path
from statistics import mean

from articulate import source_cache
from compose_parts import layout
from create_origami import FAILURES, finish
from creative_design import load, save
from dotfold import verify_flat
from economy import _select
from fan_finish import refine
from fan_motion import configure, replay
from field_design import require
from layer_budget import inspect
from practice_search import digest
from subject_form import brief
from workshop_form import SIDES, check, classify, score


def match(rows, axis):
    """Pair ordered opposite stations. Missing projections become tucked tabs."""
    a, b = [sorted((r for r in rows if r[1] == s), key=lambda r: r[2]) for s in axis]
    if len(a) < len(b):
        a, b = b, a
    if not a:
        return []
    require(len(a) <= 10, "more than ten stations on one axis")

    def difference(ix):
        return sum(
            3 * abs(a[j][2] - r[2]) + abs(math.log(a[j][3] / r[3])) * 0.18
            for j, r in zip(ix, b)
        )

    idx = min(combinations(range(len(a)), len(b)), key=difference)
    pairs = dict(zip(idx, b))
    return [[r] + ([pairs[i]] if i in pairs else []) for i, r in enumerate(a)]


def choices(groups, axis):
    if not groups:
        return [(0, 0, [0, 0])]
    sides = {p[1] for g in groups for p in g}
    opts = []
    for w in [*range(12, 73, 4), 80, 88, 96, 104, 112]:
        if (3 * len(groups) + 0.15) * w > 400:
            continue
        for d in [w / 2, 0.75 * w]:
            opts.append((w, d, [d if s in sides else 0 for s in axis]))
    return opts


def _band(groups, opt, axis, idx, span, margins, first, thin):
    """Fit stations with reserves for the other bank and for the sweeping edge."""
    if not groups:
        return 0, [], {}, []
    w, d, active = opt
    extent = max(w / 2, 2 * d * d / w - w / 2)
    pitch = 2 * extent + 2
    start = math.ceil(extent + (margins[0] if idx != first else 0) + 1)
    stop = math.floor(span - extent - (margins[1] if idx != first else 0) - 1)
    if start + pitch * (len(groups) - 1) > stop:
        return
    pieces = []
    tuck = {}
    cost = 0
    rows = []
    # Equal and opposite projections use the same material interval.
    targets = [span * mean(r[2] for r in g) for g in groups]
    for j in range(len(groups) - 1, 0, -1):
        diff = max(0, (targets[j - 1] + pitch - targets[j]) / 2)
        targets[j - 1] -= diff
        targets[j] += diff
    for j, g in enumerate(groups):
        at = max(
            start,
            min(round(targets[j]), math.floor(stop - (len(groups) - j - 1) * pitch)),
        )
        start = math.ceil(at + pitch)
        rows.append((idx, at, w, g))
        for side, depth in zip(axis, active):
            if not depth:
                continue
            goal = next((r for r in g if r[1] == side), None)
            if goal:
                name, _, u, width, length = goal
                reach = min(
                    [depth, 0.875 * depth, 0.75 * depth, 0.625 * depth],
                    key=lambda x: abs(x - length) + (0.1 * length if x != depth else 0),
                )
                if reach != depth:
                    tuck[name] = reach
                errors = [
                    abs(w / width - 1),
                    abs(reach / length - 1),
                    3.125 * abs(at / span - u),
                ]
                price = 1.15 if name in thin else 1
                cost += price * (
                    0.87 * (max(errors) > 0.25) + 0.34 * sum(min(1, x) for x in errors)
                )
            else:
                name = f"__return_{side}_{j}"
                tuck[name] = 0
            pieces.append(
                {"id": name, "side": SIDES[side], "at": at, "width": w, "length": depth}
            )
    return cost + len(tuck) * 0.07, pieces, tuck, rows


def _banks(groups, axis, thin):
    """Allocate the two margins independently around common pleat widths.

    A common strip angle does not imply equal angles on opposite margins.
    Precompute choices for a narrowing pleat at each station. Its actual
    benefit also depends on the final span and displaced neighbours.
    """
    profiles = []
    if not groups:
        return [((0, 0, [0, 0]), {})]
    for w, d, active in choices(groups, axis):
        depths = [active]
        if all(active) and d == w * 0.75:
            depths.extend(([w / 2, d], [d, w / 2]))
        for edge in depths:
            offer = {}
            for j, group in enumerate(groups):

                def loss(final, group=group, w=w, edge=edge):
                    error = 0
                    for name, s, _, width, length in group:
                        r = edge[axis.index(s)] / length
                        gap = abs(final / width - 1)
                        error += (1.25 if name in thin else 1) * (
                            (0.75 <= r <= 2 and gap > 0.25) + 0.3 * min(1, gap)
                        )
                    return error

                # A 3:2 ray intersects an offset at thirds. Choose a grid
                # where both crossings have finite decimal coordinates.
                step = 2.25 if d > w / 2 else 1
                if d > w / 2 and w % 12:
                    continue
                final = min(
                    (w - step * k for k in range(int(2 * w / (3 * step)) + 1)), key=loss
                )
                if loss(w) - loss(final) > 0.63:
                    offer[j] = final
            profiles.append(((w, d, edge), offer))
    return profiles


def _tailor(groups, axis, index, bank, span, margins, first, thin):
    """Reserve the displaced width before positioning any shared roots."""
    opt, offer = bank
    w, d, edge = opt
    preliminary = _band(groups, opt, axis, index, span, margins, first, thin)
    if not preliminary:
        return []
    _, pieces, tuck, rows = preliminary
    extent = max(w / 2, 2 * d * d / w - w / 2) if w else 0
    pitch = 2 * extent + 2
    high = math.floor(span - extent - (margins[1] if index != first else 0) - 1)
    results = []
    for count in range(min(2, len(offer)) + 1):
        for chosen in combinations(offer, count):
            total = sum(w - offer[j] for j in chosen)
            end = span - total
            if end < 40:
                continue
            low = math.ceil(extent + (margins[0] if index != first else 0) + 1)
            debt = 0
            cost = 0
            updated = []
            rails = []
            for j, (_, base, _, group) in enumerate(rows):
                final = offer[j] if j in chosen else w
                shift = debt + (w - final) / 2
                target = sum(row[2] for row in group) / len(group)
                right = math.floor(high - (len(rows) - j - 1) * pitch)
                at = (
                    max(low, min(round(target * end + shift), right)) if total else base
                )
                low = math.ceil(at + pitch)
                if w > final:
                    rails.append([index, at, w, final])
                debt += w - final
                for name, side, u, width, length in group:
                    reach = tuck.get(name, edge[axis.index(side)])
                    err = (
                        abs(final / width - 1),
                        abs(reach / length - 1),
                        abs((at - shift) / end - u) * 3.125,
                    )
                    cost += (1.25 if name in thin else 1) * (
                        (max(err) > 0.25) + 0.29 * sum(min(1, z) for z in err)
                    )
                n = sum(bool(k) for k in edge)
                updated.extend(dict(p, at=at) for p in pieces[j * n : j * n + n])
            results.append(
                (cost + 0.09 * len(tuck) + 0.57 * count, end, updated, tuck, rails)
            )
    return results


def coupled(subject, thin):
    """Fit the projected body and the two opposed banks together."""
    from functools import lru_cache

    axes = ("TB", "LR")
    groups = [match(subject[4], axis) for axis in axes]
    profiles = [_banks(g, a, thin) for g, a in zip(groups, axes)]
    n = len(subject[4])

    @lru_cache(None)
    def fit(i, key, margins, first):
        bank = profiles[i][key]
        span = 400 - 2 * len(groups[i]) * bank[0][0] - sum(margins)
        if span < 40:
            return []
        return _tailor(groups[i], axes[i], i, bank, span, margins, first, thin)

    for x, y in product(*[range(len(p)) for p in profiles]):
        opt = [profiles[i][j][0] for i, j in enumerate((x, y))]
        for first in range(2):
            if not groups[first]:
                continue
            pairs = [
                fit(i, j, tuple(opt[1 - i][2]), first) for i, j in enumerate((x, y))
            ]
            for a, b in product(*pairs):
                rails = a[4] + b[4]
                # Crossing two compression bands multiplies the local stack
                # by nine. Retain parallel bands and an uncompressed option.
                if a[4] and b[4]:
                    continue
                body = [a[1], b[1]]
                pressure = sum(max(0, 2 * d / w - 1) for w, d, _ in opt if w)
                loss = sum(abs(v / u - 1) for v, u in zip(body, subject[2:4]))
                yield {
                    "spec": {"parts": a[2] + b[2]},
                    "body": body,
                    "first": first,
                    "rails": rails,
                    "tuck": {**a[3], **b[3]},
                    "pressure": pressure,
                    "cost": a[0] + b[0] + 0.66 * n * loss + 0.18 * pressure,
                }


def paired_options(parts, width, height, thin):
    axes = ["TB", "LR"]
    groups = [match(parts, axis) for axis in axes]
    pool = []
    for x, y in product(*(choices(g, a) for a, g in zip(axes, groups))):
        size = [
            400 - 2 * len(g) * o[0] - sum(other[2])
            for g, o, other in zip(groups, (x, y), (y, x))
        ]
        if min(size) < 40:
            continue
        for first in range(2):
            if not groups[first]:
                continue
            bands = [
                _band(g, opt, axis, i, sz, margins, first, thin)
                for i, (g, opt, axis, sz, margins) in enumerate(
                    zip(groups, (x, y), axes, size, (y[2], x[2]))
                )
            ]
            if not all(bands):
                continue
            spec = {"parts": bands[0][1] + bands[1][1]}
            tuck = {**bands[0][2], **bands[1][2]}
            penalty = sum(b[0] for b in bands)
            n = len(parts)

            def loss(dims, n=n):
                return (
                    sum(abs(1 - v / u) for v, u in zip(dims, [width, height]))
                    * 0.78
                    * n
                )

            pressure = sum(max(0, 2 * d / w - 1) for w, d, _ in (x, y) if w)
            cost = penalty + loss(size) + 0.24 * pressure
            base = {
                "spec": spec,
                "first": first,
                "tuck": tuck,
                "rails": [],
                "cost": cost,
                "pressure": pressure,
                "body": size,
            }
            pool.append(base)
            for i, at, w, g in bands[0][3] + bands[1][3]:
                final = max(math.ceil(w / 3), round(mean(k[3] for k in g)))
                if (x, y)[i][1] != w / 2:
                    if w % 12:
                        continue
                    # Both inverse intersections on a 3:2 slope must be
                    # representable as finite decimals on the source CP.
                    wanted = final
                    final = min(
                        (w - 2.25 * k for k in range(1, 1 + int(w * 2 / 6.75))),
                        key=lambda a, t=wanted: abs(a - t),
                    )
                if final >= 0.88 * w:
                    continue
                dims = size.copy()
                dims[i] -= w - final
                saving = 0
                for k, s, pos, target, reach in g:
                    d = (x, y)[i][1]
                    l = tuck.get(k, d)
                    saving += 0.4 * (
                        min(1, abs(w / target - 1)) - abs(final / target - 1)
                    )
                    if abs(l / reach - 1) <= 0.25 and abs(
                        final / target - 1
                    ) <= 0.25 < abs(w / target - 1):
                        saving += 0.88
                if saving > 0.4:
                    pool.append(
                        dict(
                            base,
                            rails=[[i, at, w, final]],
                            body=dims,
                            cost=penalty + loss(dims) + 0.54 - saving + 0.24 * pressure,
                        )
                    )
    return pool


def propose(subject, thin=None, *, paired=False):
    check(subject)
    _, _, width, height, parts = subject
    thin = set(thin if thin is not None else [k for k, _, _, w, l in parts if l > w])
    if not paired:
        pool = list(coupled(subject, thin))
    else:
        pool = paired_options(parts, width, height, thin)
    # Different priorities get their own trial; do not spend every attempt
    # on nearly identical stiff returns.
    seen = set()
    modes = [
        ("form", lambda x: x["cost"]),
        (
            "light",
            lambda x: (
                x["cost"]
                + 0.32 * len(x["tuck"])
                + 0.35 * x["pressure"]
                + 10 * len(x["rails"])
            ),
        ),
        (
            "access",
            lambda x: (
                x["pressure"]
                + x["cost"] * 0.18
                + len(x["rails"])
                + 0.25 * len(x["tuck"])
            ),
        ),
    ]
    for index, (mode, price) in enumerate(modes + [modes[0]]):
        for item in sorted(pool, key=price):
            key = digest([item["spec"], item["rails"], item["tuck"]])
            if key in seen:
                continue
            try:
                _, meta = layout(item["spec"])
                # On the last pass, opposite, simultaneous edge returns
                # need separate landing space on a common unbroken panel.
                # If they meet with equal depth, z cannot determine order.
                i = item["first"]
                sides = (("left", "right"), ("top", "bottom"))[i]
                d, e = (meta["depths"][s] for s in sides)
                if not paired and d == e and d + e > meta["body"][i]:
                    continue
            except ValueError:
                continue
            seen.add(key)
            yield dict(item, priority=mode)
            if index < len(modes):
                break


@source_cache()
def assembly(path, b, r, *, relocate=False, joint=False):
    """Keep unachieved groups explicit even if a reduced pose is reachable."""
    from create_origami import aim
    from limb_plan import requests
    from shoulder import finish as carry
    from shoulder import plan as shoulder_plan

    req = requests(b)
    attempts = []
    if req:
        targets = aim(path, b["profile"], None, b.get("z_gt"))

        def alternatives():
            yield req
            if (
                joint
                and not b.get("shoulders")
                and not any("depth" in g or g.get("root_carrier") for g in req)
            ):
                # Previously raised tips follow their own roots, even if
                # a tip would have crossed the axis while still flat.
                yield [dict(g, root_carrier=True) for g in req]
                # For adjacent edges a common carrier may need to reach
                # the next pleat, even with no parent joint.
                sets = [set(g["tips"]) for g in req]
                if not any("clearance_fraction" in g for g in req) and not any(
                    child < parent for child in sets for parent in sets
                ):
                    yield [
                        dict(g, root_carrier=True, clearance_fraction=0.9) for g in req
                    ]
            if relocate and not b.get("shoulders"):
                from delta_plan import shoulders

                sets = [set(g["tips"]) for g in req]
                if joint and any(child < parent for child in sets for parent in sets):
                    # Reserve the inner hinge on the actual moving panel,
                    # recomputing the available gap for each arch axis.
                    from joint_plan import reserve_depth

                    yield reserve_depth(req)
                yield from shoulders(req, r["projected"], r["body"], targets)
            if joint and b.get("integrated") and b.get("arch"):
                from itertools import islice

                from articulate import _source
                from recover_branch import _repairs

                # This is still the same CP. Test a different carrier only
                # before dropping a requested group, never after selection.
                variant = [dict(g, root_carrier=True) for g in req]
                for proposal, _ in islice(_repairs(_source(path), b, variant), 2):
                    yield proposal
            for count in range(len(req) - 1, 0, -1):
                yield from combinations(req, count)

        for subset in alternatives():
            if len(attempts) >= 12:
                break
            # A body hinge changes the separating normal and hence the
            # space available to every later shoulder. Test those layouts
            # with their actual panels inside carry(), even when the
            # unbent greedy placement would reject this ordering.
            if not (
                joint and (b.get("arch") or r.get("material", {}).get("corner_return"))
            ):
                w, h = r["body"]
                try:
                    shoulder_plan(
                        [(0, 0), (w, 0), (0, h), (w, h)],
                        r["projected"],
                        subset,
                        targets,
                    )
                except ValueError as exc:
                    attempts.append({"shoulders": list(subset), "reason": str(exc)})
                    continue
            for factor in (1, 0.45):
                chosen = [dict(x, degrees=x["degrees"] * factor) for x in subset]
                try:
                    result = carry(
                        path, dict(b, profile=targets, shoulders=chosen), joint=joint
                    )
                except FAILURES as exc:
                    attempts.append({"shoulders": chosen, "reason": str(exc)})
                    if joint and all(
                        token not in str(exc)
                        for token in (
                            "unseparated panels",
                            "distorted",
                            "displaced hinge",
                            "angle",
                            "mismatch",
                            "discontinuous",
                        )
                    ):
                        # Smaller angles cannot create room in the flat
                        # layout or join disjoint pieces of material.
                        break
                else:
                    result["previous"] = attempts
                    return result
    result = (
        carry(path, dict(b, shoulders=[]), joint=True)
        if joint
        else finish(path, b, r, 3)
    )
    result["previous"] = attempts
    return result


def make(item, b, path, source, timeout=12, thin=None, allow=None, *, joint=False):
    if item.get("integrated"):
        b = dict(b, integrated=not b.get("shoulders"))
    if joint and item.get("shoulders") and not b.get("shoulders"):
        b = dict(b, shoulders=item["shoulders"])
    subject = b["subject"]
    path = Path(path)
    path.mkdir(parents=True)
    save(path / "plan.json", item)
    extra = item["tuck"] or item["rails"] or item.get("corner")
    base = path / "base" if extra else path
    if extra:
        base.mkdir()
    row = dict(
        item,
        status="unresolved",
        physical="unknown",
        aesthetic="unknown",
        motion="unknown",
    )
    stage = "base"
    try:
        if "insets" in item:
            from inset_motion import build

            r = build(
                item["spec"], item["insets"], item["first"], base, source, timeout
            )
        else:
            r = configure(
                item["spec"], base, source, first=item["first"], timeout=timeout
            )
        require(not r["order_errors"], "layer witness disagrees with collapse")
        stage = "packet"
        if extra:
            r = refine(
                base,
                path,
                source,
                item["tuck"],
                item["rails"],
                timeout,
                directed="insets" in item,
                corner=item.get("corner"),
                synchronize=joint,
                coordinated=item.get("coordinated", False),
            )
        require(
            set(r["projected"]) == {p[0] for p in subject[4]}, "lost requested part"
        )
        metrics = score(subject, r, load(path / "state.json"))
        row.update(
            **metrics, flat="verified", layer_budget=inspect(path, subject, thin, allow)
        )
        row["body"] = list(r["body"])

        def reaches(name, ratio):
            part = r["projected"][name]
            length, width = part["length"], part["width"]
            # Exact grid differences can land either side of a ratio in
            # binary arithmetic. Keep the original dimensions for scoring.
            if joint and all(abs(v - round(v, 7)) < 1e-10 for v in (length, width)):
                return round(length * 1e7) >= ratio * round(width * 1e7)
            return length >= ratio * width

        row["retained_long"] = [
            n
            for (n, _, _, w, l), detail in zip(subject[4], metrics["part_details"])
            if l >= 2 * w and detail["within"] and reaches(n, 2)
        ]
        row["retained_four"] = [
            n
            for n, _, _, w, l in subject[4]
            if l >= 4 * w and n in row["retained_long"] and reaches(n, 4)
        ]
        if joint:
            row["retained_short"] = [
                n
                for (n, _, _, w, l), detail in zip(subject[4], metrics["part_details"])
                if l < 2 * w and detail["within"] and not reaches(n, 2)
            ]
        stage = "finish"
        result = (
            assembly(
                path,
                b,
                r,
                joint=joint,
                relocate=joint
                or item.get("method")
                in ("spoke", "spoke-rail", "opposing", "opposing-compact"),
            )
            if joint or "insets" in item
            else finish(path, b, r, 3)
        )
        if joint:
            row.update(arch=result["pose"]["arch"], spine=result["pose"]["body_turns"])
        row["completed_groups"] = [x["tips"] for x in result.get("branches", [])]
        save(path / "finish.json", result)
        require(
            result.get("sweep", {}).get("status") == "separated",
            "finishing turns unresolved",
        )
        stage = "replay"
        proof = replay(path, base, item["first"])
        row.update(
            status="verified",
            motion=proof["motion"],
            frames=proof["frames"],
            intermediate_peak=max(
                step["closed"]["peak"]
                for step in proof["fan_passes"] + proof["packet_turns"]
            ),
            max_distance_error=proof["max_distance_error"],
        )
    except FAILURES as exc:
        kind, reason = classify(exc, path)
        row.update(stage=stage, kind=kind, reason=reason)
    save(path / "trial.json", row)
    return row


def design(
    b,
    out,
    source,
    budget=3,
    timeout=12,
    thin=None,
    allow=None,
    *,
    paired=False,
    distributed=False,
    whole=False,
    separated=False,
    joint=False,
    experience=(),
    integrated=False,
    split=True,
    relief=True,
    strata=True,
    memory=None,
    stock=None,
    insets=True,
    peak_limit=None,
    require_joint=False,
):
    require(not memory or integrated, "memory needs integrated planning")
    joint = joint or integrated
    separated = separated or joint
    whole = whole or separated
    require(not experience or (whole and insets), "practice needs whole-sheet planning")
    distributed = distributed or whole
    require(1 <= budget <= 30, "budget 1..30")
    if peak_limit is not None:
        require(
            distributed and type(peak_limit) is int and peak_limit > 0,
            "positive peak limit requires distributed planning",
        )
    require(
        not require_joint or distributed,
        "joint selection requires distributed planning",
    )
    source = verify_flat(Path(source))
    out = Path(out)
    out.mkdir(parents=True)
    save(out / "brief.json", b)
    start = time.monotonic()
    rows = []
    case = {
        "subject": b["subject"],
        "trials": rows,
        "budget": budget,
        "best": None,
        "pareto": [],
    }
    check(b["subject"])
    names = {r[0] for r in b["subject"][4]}
    require((set(thin or ()) | set(allow or ())) <= names, "unknown part")
    if distributed:
        from limb_plan import frontier, joint_hits, requests, select_motion
        from limb_plan import propose as distribute

        if whole:
            from sheet_plan import propose as distribute
            from sheet_plan import select as select_motion

            case["whole_sheet"] = True
        if separated:
            from delta_plan import propose as distribute
            from delta_plan import select as select_motion

            case["separated_returns"] = True
            if peak_limit is None:
                peak_limit = 80
        if joint:
            from joint_plan import propose as distribute
            from joint_plan import select as select_motion

            case["joint"] = True
        require(not paired, "choose a single allocation method")
        groups = requests(b)
        require(groups or not require_joint, "joint selection needs branch groups")
        if groups:
            require(
                len({frozenset(g["tips"]) for g in groups}) == len(groups),
                "duplicate group",
            )
        case.update(peak_limit=peak_limit, require_joint=require_joint)
        for g in groups:
            require(
                len(set(g["tips"])) == len(g["tips"]) >= 2 and set(g["tips"]) <= names,
                "unknown or repeated tip",
            )
        case.update(requested_groups=[g["tips"] for g in groups], local_returns=insets)
        if integrated:
            if split and relief and strata:
                from strata_plan import propose as distribute
                from strata_plan import select as select_motion
            elif split and relief:
                from relief_plan import propose as distribute
                from relief_plan import select as select_motion
            elif split:
                from split_plan import propose as distribute
                from split_plan import select as select_motion
            else:
                from weave_plan import propose as distribute
                from weave_plan import select as select_motion

            case.update(integrated=True, learned=bool(memory), stock=stock or {})
            proposals = distribute(
                b["subject"],
                thin,
                insets=insets,
                groups=groups,
                memory=memory,
                stock=stock,
                **({"observed": rows} if split and relief and strata else {}),
            )
        else:
            proposals = distribute(b["subject"], thin, insets=insets, groups=groups)
        if experience:
            from sheet_plan import rehearse

            proposals = rehearse(proposals, experience, peak_limit)
    else:
        proposals = propose(b["subject"], thin, paired=paired)
    case["paired_depths"] = paired
    retry = None
    for i in range(budget):
        if joint and i == 3:
            from joint_plan import revise

            retry = revise(case, b)
        item = retry or next(proposals, None)
        if not item:
            break
        if i == 0:
            case["planning_s"] = time.monotonic() - start
        row = make(
            item, b, out / f"trial-{i}", source, timeout, thin, allow, joint=joint
        )
        retry = None
        if not distributed and row["status"] != "verified" and "repair" not in row:
            if (
                row["stage"] == "base"
                and len({v["side"] in ("left", "right") for v in item["spec"]["parts"]})
                > 1
            ):
                retry = dict(
                    item, first=1 - item["first"], repair="change axis order", parent=i
                )
            elif item["rails"]:
                dims = item["body"].copy()
                for ix, _, w, t in item["rails"]:
                    dims[ix] += w - t
                retry = dict(item, rails=[], body=dims, repair="release band", parent=i)
        row["finished_s"] = time.monotonic() - start
        rows.append(row)
        case["best"], case["pareto"] = _select(case, False)
        if distributed:
            row["fitted_branch_tips"] = joint_hits(row)
            case["common_best"] = case["best"]
            case["best"] = select_motion(case)
            case["pareto"] = frontier(case)
            if (
                whole
                and case["best"] is not None
                and case["best"] not in case["pareto"]
            ):
                case["pareto"].append(case["best"])
            completed = (
                rows[case["best"]]["completed_groups"]
                if case["best"] is not None
                else []
            )
            case["unresolved_groups"] = [
                g["tips"] for g in groups if g["tips"] not in completed
            ]
        if case["pareto"]:

            def shape(k):
                return rows[k]["parts"] + rows[k]["iou"]

            def light(k):
                stats = rows[k]["layer_budget"]
                return stats["peak"], stats["concentration"], stats["fragile_peak"]

            def handling_cost(k):
                order = load(out / f"trial-{k}" / "order.json")
                turns = order["packet_turns"]
                peaks = [a["closed"]["peak"] for a in order["fan_passes"] + turns]
                return (
                    max(peaks),
                    -min((a["access"]["radius"] for a in turns), default=400),
                    len(turns),
                )

            case["priorities"] = {
                "form": max(case["pareto"], key=shape),
                "light": min(case["pareto"], key=light),
                "access": min(case["pareto"], key=handling_cost),
            }
            if distributed and groups:
                case["priorities"]["joint"] = select_motion(
                    dict(case, require_joint=True)
                )
        save(out / "case.json", case)
    case["status"] = "verified" if case["best"] is not None else "unresolved"
    if whole:
        from needle import drills

        case["practice"] = drills(case)
    save(out / "case.json", case)
    return case


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("out", type=Path)
    p.add_argument("--brief", type=Path)
    p.add_argument(
        "--distributed", action="store_true", help="use the single-return-axis planner"
    )
    p.add_argument(
        "--experience",
        action="append",
        type=Path,
        help="one previous trial.json per option",
    )
    p.add_argument("--whole", action="store_true", help="allow two full crossing banks")
    p.add_argument(
        "--separated",
        action="store_true",
        help="use the prior separated-return planner",
    )
    p.add_argument("--paired", action="store_true")
    p.add_argument("--compare", action="store_true")
    p.add_argument("--common-width", action="store_true")
    p.add_argument("--no-insets", action="store_true")
    p.add_argument("--peak-limit", type=int, help="maximum layers at every closed stop")
    p.add_argument(
        "--require-joint",
        action="store_true",
        help="require all branches and a fitted slender child",
    )
    p.add_argument("--memory", type=Path, help="prior fit residuals from weave_plan.py")
    p.add_argument(
        "--legacy-joint", action="store_true", help="use the original joint planner"
    )
    p.add_argument(
        "--legacy-weave", action="store_true", help="omit independent end tapers"
    )
    p.add_argument(
        "--legacy-relief", action="store_true", help="use the relief planner"
    )
    p.add_argument(
        "--legacy-split", action="store_true", help="use the common-depth split planner"
    )
    p.add_argument("--style", default="natural")
    p.add_argument("--family")
    p.add_argument("--flat-folder-dir", type=Path, required=True)
    p.add_argument("--budget", type=int, default=3)
    a = p.parse_args()
    if a.separated and (
        a.whole or a.paired or a.common_width or a.distributed or a.no_insets
    ):
        p.error("--separated requires local returns and a single planner")
    b = load(a.brief) if a.brief else brief(a.name, a.family, a.style)
    require(b["subject"][1] == a.name, "title mismatch")
    path = a.out / "motion" if a.compare else a.out
    intent = {k: b[k] for k in ("thin", "allow") if k in b}
    integrated = not (
        a.legacy_joint
        or a.separated
        or a.whole
        or a.paired
        or a.common_width
        or a.distributed
        or a.no_insets
        or a.experience
    )
    result = design(
        b,
        path,
        a.flat_folder_dir,
        a.budget,
        integrated=integrated,
        split=not a.legacy_weave,
        relief=not a.legacy_split,
        strata=not a.legacy_relief,
        memory=load(a.memory) if a.memory else None,
        stock=b.get("stock"),
        paired=a.paired,
        distributed=not (a.paired or a.common_width),
        whole=not (a.paired or a.common_width or a.distributed or a.no_insets),
        separated=a.separated,
        joint=not (
            a.separated
            or a.whole
            or a.paired
            or a.common_width
            or a.distributed
            or a.no_insets
            or a.experience
        ),
        insets=not a.no_insets,
        experience=a.experience or (),
        peak_limit=a.peak_limit,
        require_joint=a.require_joint,
        **intent,
    )
    if a.compare:
        from economy import plan

        static = plan(
            b["subject"], a.out / "economy", a.flat_folder_dir, a.budget, **intent
        )
        print("economy", static["best"], static["pareto"])
    print(result["best"], result["pareto"])
