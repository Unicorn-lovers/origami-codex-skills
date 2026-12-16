"""Spend spare trunk length in unoccupied intervals of a one-axis fan layout.

A full-width Z fold consumes 3a in the open sheet and leaves a in the
projection. Plan in the short frame first, then restore 2a before passing
the stations and two crease positions to the motion verifier.
"""

from copy import deepcopy
from itertools import groupby
from math import ceil, floor


def _stations(parts):
    def at(p):
        return p["at"]

    return [(x, list(group)) for x, group in groupby(sorted(parts, key=at), key=at)]


def _compact(item, axis, target):
    """Find empty landing intervals without changing normalised root positions."""
    span = item["body"][axis]
    stations = _stations(item["spec"]["parts"])
    # End the outer rays of every edge fan outside of a passive strip.
    bounds = []
    for x, group in stations:
        b = group[0]["width"] / 2
        radius = max([b] + [p["length"] ** 2 / b - b for p in group])
        bounds.append((x / span, radius))
    for extra in range(floor(span - target), 3, -1):
        if extra % 2:
            continue
        dest = round(span - extra, 6)
        intervals = []
        last = 0
        for t, r in bounds:
            x = round(t * dest, 3)
            gap = x - r - last
            if gap < 1:
                break
            intervals.append((last, gap))
            last = x + r
        if len(intervals) != len(bounds) or last > dest - 1:
            continue
        intervals.append((last, dest - last))
        need = extra // 2
        amounts = [0] * len(intervals)
        # An interior pleat swings one complete packet over another.
        # Use only the empty ends to avoid stacking two banks of tips.
        for j in sorted((0, len(intervals) - 1), key=lambda k: -intervals[k][1]):
            size = min(need, max(0, floor(intervals[j][1] - 2)))
            if size >= 2:
                amounts[j] = size
                need -= size
            if not need:
                break
        if need:
            continue
        offset = 0
        for j, ((left, gap), a) in enumerate(zip(intervals, amounts)):
            if a:
                center = round(left + gap / 2 + offset + a, 3)
                item["rails"].append([axis, center, 3 * a, a])
                offset += 2 * a
            if j < len(stations):
                for p in stations[j][1]:
                    p["at"] = round(bounds[j][0] * dest + offset, 3)
        item["body"][axis] = dest
        return


def _open(item, subject):
    """Avoid multiplying a second return by three when one still fits."""
    widths = {n: w for n, _, _, w, _ in subject[4]}
    for _, group in _stations(item["spec"]["parts"]):
        p = group[0]
        rails = item.get("insets", {}).get(p["id"], [])
        if len(rails) < 2 or p["width"] != round(1.6 * p["length"], 6):
            continue
        root = ceil(p["width"] * 1000 / 3 - 1e-8) / 1000
        if all(0.75 < root / widths[q["id"]] < 1.25 for q in group):
            for q in group:
                item["insets"][q["id"]] = [root / 2]


def _depth(item, subject):
    """Trade unused reach for one fewer pair of returns before multiplying the stack.

    On a 5:4 fan a single return needs root width >= 1.6*d/3.
    Preserve every width and length already within tolerance, including
    the opposite tip. If necessary change neighbouring fans to 45 degrees.
    """
    turns = item.get("insets", {})
    tight = [k for k, v in turns.items() if len(v) > 1]
    if not tight:
        return
    parts = item["spec"]["parts"]
    depths = {p["length"] for p in parts}
    if len(depths) != 1:
        return
    sizes = {k: (w, l) for k, _, _, w, l in subject[4]}
    old = depths.pop()
    d = floor(4 * 3 * 1.25 * min(sizes[k][0] for k in tight) / 1.6) / 4
    if (
        d <= 0
        or d >= old
        or any(0.75 * l <= old <= 1.25 * l and d < 0.75 * l for w, l in sizes.values())
    ):
        return
    groups = _stations(parts)
    changes = []
    for x, group in groups:
        base = group[0]
        width = base["width"]
        foot = 2 * turns.get(base["id"], [width / 2])[0]
        fitted = [
            sizes[p["id"]][0]
            for p in group
            if 0.75 * sizes[p["id"]][0] <= foot <= 1.25 * sizes[p["id"]][0]
        ]
        # Both slopes intersect a decimal lattice. Choose the closer strip.
        for arm in sorted([round(1.6 * d, 4), 2 * d], key=lambda u: abs(u - width)):
            low = ceil(arm * 1000 / 3 - 1e-8) / 1000
            high = min([arm] + [1.25 * w for w in fitted])
            root = round(max(low, min(foot, high)), 3)
            if root <= arm and all(0.75 * w <= root <= 1.25 * w for w in fitted):
                changes.append((arm, root))
                break
        else:
            return
    i = item["first"]
    span = item["body"][i]
    dest = round(400 - 2 * sum(w for w, _ in changes), 6)
    stations = [round(x * dest / span) for x, _ in groups]
    last = 0
    for x, (w, r) in zip(stations, changes):
        if x - w / 2 < last + 1 or x + w / 2 > dest - 1:
            return
        last = x + w / 2
    item["body"][i] = dest
    item["body"][1 - i] = round(400 - d * len({p["side"] for p in parts}), 6)
    for x, (_, group), (w, r) in zip(stations, groups, changes):
        for p in group:
            p.update(width=w, at=x, length=d)
            if r < w:
                turns[p["id"]] = [r / 2]
            else:
                turns.pop(p["id"], None)


def shape(item, subject):
    """Yield a trunk-fitted proposal, leaving the source available as a thin option."""
    if item.get("rails") or not item.get("body"):
        return
    i = item["first"]
    j = 1 - i
    parts = item["spec"]["parts"]
    if not parts or any(int(p["side"] in ("left", "right")) != i for p in parts):
        return
    plan = deepcopy(item)
    standard = "edge_fans" not in plan["spec"]
    if standard and not plan["tuck"]:
        _open(plan, subject)
        _depth(plan, subject)
    if standard and plan["body"][i] > 1.10 * subject[i + 2]:
        _compact(plan, i, subject[i + 2])
    height = plan["body"][j]
    # Leave the landing outside both end packets, including any hidden tabs.
    clearance = max(p["length"] for p in parts) + 1
    a = floor(min((height - subject[j + 2]) / 2, (height - 2 * clearance) / 3))
    if a >= 2:
        plan["rails"].append([j, round(height / 2, 6), 3 * a, a])
        plan["body"][j] = round(height - 2 * a, 6)
    if plan["rails"]:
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
        plan.update(priority="trunk", original_body=list(item["body"]))
        if "alterations" in plan:
            plan["prior_alterations"] = plan.pop("alterations")
        plan["repair"] = "fit trunk using spare intervals"
        yield plan
