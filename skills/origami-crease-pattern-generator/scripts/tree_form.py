"""Separate a free tree-metric placement from a realizable two-level shoulder study."""

from itertools import pairwise
from statistics import mean

from branch_fold import plan
from creative_design import optimize
from field_design import require
from workshop_form import check


def _id(base, used):
    while base in used:
        base += "_"
    used.add(base)
    return base


def pack(b):
    """Place terminal circles and internal river requests; no crease claim."""
    subject = b["subject"]
    check(subject)
    _, title, _, h, parts = subject
    by = {r[0]: r for r in parts}
    names = set(by)
    groups = b.get("branches", [])
    if len(parts) < 2:
        return {
            "status": "too_few_leaves",
            "groups": groups,
            "cp_status": "not_generated",
            "tree": None,
            "layout": None,
        }
    nodes = [
        {
            "id": r[0],
            "kind": "flap",
            "priority": "essential"
            if r[0] in b.get("intent", {}).get("keep", [])
            else "supporting",
            "width": r[3],
        }
        for r in parts
    ]
    edges = []

    def connect(a, z, d):
        edges.append({"a": a, "b": z, "length": d})

    def joint():
        name = _id("節" + str(len(nodes)), names)
        nodes.append({"id": name, "kind": "junction"})
        return name

    def level(row):
        return {"T": 0, "B": 1}.get(row[1], row[2])

    attachments = []
    grouped = set()
    for g in groups:
        require(
            len(set(g)) == len(g) >= 2
            and set(g) <= by.keys()
            and grouped.isdisjoint(g),
            "invalid branch group",
        )
        joint_id = joint()
        stem = min(by[k][4] for k in g) * 0.45
        for k in g:
            connect(joint_id, k, by[k][4] - stem)
        attachments.append((mean(level(by[k]) for k in g), joint_id, stem))
        grouped.update(g)
    attachments.extend((level(p), p[0], p[4]) for p in parts if p[0] not in grouped)
    if len(attachments) > 1:
        axis = {t: joint() for t in sorted({t for t, _, _ in attachments})}
        for a, z in pairwise(axis):
            connect(axis[a], axis[z], (z - a) * h)
        for t, n, d in attachments:
            connect(axis[t], n, d)
    tree = {
        "subject": title,
        "paper": {"shape": "square", "sheets": 1, "cuts": False, "glue": False},
        "nodes": nodes,
        "edges": edges,
        "surfaces": [],
    }
    options = optimize(tree, seed=17, restarts=2)
    best = options[0] if options else None
    return {
        "status": best["audit"]["status"] if best else "unresolved",
        "tree": tree,
        "groups": groups,
        "layout": best,
        "cp_status": "not_generated",
    }


def _laterals(parts):
    """Opposed limbs may share a pleat; no two on one side can share."""
    slots = []
    for row in sorted((p for p in parts if p[1] in "LR"), key=lambda p: p[2]):
        if (
            slots
            and len(slots[-1]) == 1
            and slots[-1][0][1] != row[1]
            and row[2] - slots[-1][0][2] < 0.12
        ):
            slots[-1].append(row)
        else:
            slots.append([row])
    return slots


def candidate(b, compact=False):
    """Synthesize a central return. Adjacent terminal tips share one stem per end.
    A stem inferred solely from placement is a design option, not observed anatomy.
    """
    subject = b["subject"]
    check(subject)
    _, _, width, height, parts = subject
    terminals = {
        s: sorted((p for p in parts if p[1] == s), key=lambda p: p[2]) for s in "TB"
    }
    n = max(map(len, terminals.values()))
    if n < 2:
        return None
    labels = {p[0] for p in parts}
    names = {s: _id(k, labels) for s, k in [("T", "上幹"), ("B", "下幹")]}
    lateral = _laterals(parts)
    count = len(lateral)
    hand_count = len({p[1] for g in lateral for p in g})
    systems = []
    for span in [8, 10, 12, 14, 16, 18, 20, 24, 28]:
        # Identical offset sets nest precisely in the same original strips.
        pitch = span * 1.5
        team = {}
        for s, rows in terminals.items():
            if not rows:
                continue
            start = (n - len(rows)) // 2
            team[s] = [
                (p, (j + start - (n - 1) / 2) * pitch) for j, p in enumerate(rows)
            ]
        for side in [12, 16, 20, 24, 28, 32, 36, 40, 48, 56, 64, 80] if count else [0]:
            length = side * (0.5 if compact else 0.75)
            d = span * (0.5 if compact else 0.75)
            available = 400 - 2 * span * n - hand_count * length
            inset = 8 if compact else 12
            least = (n - 1) * pitch + span + 2 * inset + 4
            trunk = min((available - 20) // 3, (available - width) / 2)
            wide = max(least, 2 * round(trunk / 2))
            w = available - 2 * wide
            if w < wide + 12:
                continue
            slot = {"at": w / 2, "width": wide}
            depths = []
            error = abs(w / width - 1) * len(parts) * 0.9
            for s, group in team.items():
                goal = mean(r[4] for r, x in group) - d
                depth = min(
                    ([8, 12, 16, 20] if compact else [12, 24]),
                    key=lambda a: abs(a - goal),
                )
                depths.append(depth)
                tips = []
                for r, x in group:
                    tips.append({"id": r[0], "offset": x, "width": span, "length": d})
                    error += (
                        abs((depth + d) / r[4] - 1)
                        + abs(span / r[3] - 1)
                        + 3 * abs(0.5 + x / w - r[2])
                    )
                slot["top" if s == "T" else "bottom"] = {
                    "id": names[s],
                    "inset": [inset, inset],
                    "length": depth,
                    "tips": tips,
                }
            maximum = 400 - sum(depths) - len(depths) * d - 2 * count * side
            # Suppress the centre return when it would intersect an active ray.
            for h in sorted({maximum, min(round(height), maximum)}):
                gap = side * (1.375 if not compact else 1) + 1
                if h < max(max(depths) + 2, gap * count):
                    continue
                positions = []
                loss = error + abs(h / height - 1) * len(parts) * 0.9
                for j, group in enumerate(lateral):
                    at = min(
                        h - gap * (count - j - 0.5),
                        max(gap / 2 + j * gap, round(h * mean(p[2] for p in group))),
                    )
                    if positions:
                        at = max(at, positions[-1]["at"] + gap)
                    for name, s, t, u, l in group:
                        positions.append(
                            {
                                "id": name,
                                "side": "left" if s == "L" else "right",
                                "at": at,
                                "width": side,
                                "length": length,
                            }
                        )
                        loss += (
                            abs(side / u - 1)
                            + abs(length / l - 1)
                            + 3 * abs(at / h - t)
                        )
                spare = min(
                    [h / 2, (w - wide) / 2]
                    + [min(p["at"], h - p["at"]) - side / 2 for p in positions]
                )
                corner = max(0, min(16, int(spare) - 1))
                systems.append(
                    (
                        loss,
                        {
                            "forks": [slot],
                            "height": h,
                            "sides": positions,
                            "corners": [corner, corner],
                        },
                    )
                )
    for _, spec in sorted(systems, key=lambda s: s[0]):
        try:
            plan(spec)
            return spec
        except ValueError:
            continue
    return None


def separated(b, compact=False):
    """Keep neighbouring groups on distinct shoulders. Empty stations carry passive returns."""
    from copy import deepcopy
    from itertools import zip_longest

    parts = b["subject"][4]
    lookup = {k: (s, t) for k, s, t, _, _ in parts}
    groups = {"T": [], "B": []}
    used = set()
    for g in b["branches"]:
        sides = {lookup[k][0] for k in g}
        side = lookup[g[0]][0]
        if len(sides) != 1 or side not in groups or used.intersection(g):
            continue
        groups[side].append(sorted(g, key=lambda k: lookup[k][1]))
        used.update(g)
    if not used:
        return None
    for k, (side, _) in lookup.items():
        if side in groups and k not in used:
            groups[side].append([k])
    for g in groups.values():
        g.sort(key=lambda group: mean(lookup[k][1] for k in group))
    pairs = list(zip_longest(*groups.values(), fillvalue=[]))
    if len(pairs) < 2:
        return None
    one = candidate(b, compact)
    if not one:
        return None
    n = [max(len(a), len(z)) for a, z in pairs]
    names = set(lookup)
    labels = [
        [_id(prefix + str(j + 1), names) for prefix in ("上幹", "下幹")]
        for j in range(len(n))
    ]
    margins = sum(
        max((p["length"] for p in one["sides"] if p["side"] == side), default=0)
        for side in ("left", "right")
    )
    inset = 6 if compact else 8
    for span in [8, 6, 4] if compact else [14, 12, 10, 8]:
        widths = [span * (1 + 1.5 * (m - 1)) + 2 * inset + 4 for m in n]
        w = 400 - margins - 2 * sum(widths) - 2 * sum(n) * span
        gap = (w - sum(widths)) / (len(n) + 1)
        if gap < 8:
            continue
        spec = deepcopy(one)
        spec["corners"] = [min(6, x) for x in one["corners"]]
        spec["forks"] = []
        offset = 0
        for j, (width, pair) in enumerate(zip(widths, pairs)):
            at = round(offset + gap + width / 2)
            slot = {"at": at, "width": width}
            offset = at + width / 2
            for i, g in enumerate(pair):
                if not g:
                    continue
                tips = [
                    {
                        "id": k,
                        "offset": (m - (n[j] - 1) / 2) * span * 1.5,
                        "width": span,
                        "length": span / 2,
                    }
                    for m, k in enumerate(g)
                ]
                slot[("top", "bottom")[i]] = {
                    "id": labels[j][i],
                    "inset": [inset] * 2,
                    "length": inset if compact else 2 * inset,
                    "tips": tips,
                }
            spec["forks"].append(slot)
        try:
            plan(spec)
            return spec
        except ValueError:
            continue
    return None
