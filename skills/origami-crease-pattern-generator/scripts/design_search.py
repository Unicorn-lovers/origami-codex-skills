"""Plan on the source square; compare the public baseline and reflected pleats."""

import time
from math import dist
from pathlib import Path
from statistics import mean

from compose_parts import layout
from creative_design import save
from field_design import require
from flap_design import generate, produce, remedy
from practice_search import digest
from workshop import outcome
from workshop_form import check, proposals


def pressure(subject, spec):
    """Pairwise deficit of desired terminal circles at actual paper tip sites.

    This is a ranking signal only: the target skeleton need not be uniaxial.
    """
    _, meta = layout(spec)
    tips = meta["parts"]
    rows = subject[4]
    return max(
        (
            max(0, 1 - dist(tips[a[0]]["tip"], tips[b[0]]["tip"]) / (a[4] + b[4]))
            for j, a in enumerate(rows)
            for b in rows[j + 1 :]
        ),
        default=0,
    )


def utility(subject, item):
    # Predict from representative lengths and widths. Never reuse this as a score.
    spec = item["spec"]
    w, h = spec["body"]
    targets = {p[0]: p for p in subject[4]}
    quality = []
    bands = item.get("returns", {})
    for p in spec["parts"]:
        name = p["id"]
        _, s, t, span, depth = targets[name]
        wide = 2 * bands[name][0] if name in bands else p["width"]
        offset = abs(p["at"] / (h if s in "LR" else w) - t)
        e = [abs(p["length"] / depth - 1), abs(wide / span - 1), offset * 3.125]
        quality.append(0.64 * (max(e) <= 0.25) + 0.36 * (1 - min(1, mean(e))))
    return (
        mean(quality)
        - 0.53 * (abs(w / subject[2] - 1) + abs(h / subject[3] - 1))
        - 0.07 * pressure(subject, spec)
        - 0.008 * sum(map(len, bands.values()))
    )


def pool(subject):
    candidates = {}
    for mode in (False, True):
        items, _ = generate(subject, pleated=mode)
        for c in items:
            candidates[c["key"]] = c
    if not candidates:
        return proposals(subject)[0]
    return sorted(candidates.values(), key=lambda c: -utility(subject, c))


def plan(
    subject, folder, source, *, method="adaptive", budget=3, seconds=None, timeout=12
):
    """Record a common trajectory for two cutoffs. Do not use late results in a timed pick."""
    check(subject)
    folder = Path(folder)
    require(method in ("previous", "adaptive"), "unknown method")
    require(
        type(budget) is int
        and 1 <= budget <= 30
        and (seconds is None or 0 < seconds <= 600),
        "invalid budget",
    )
    folder.mkdir(parents=True)
    start = time.monotonic()
    if method == "previous":
        choices, _ = generate(subject)
        if len(choices) < budget:
            seen = {c["key"] for c in choices}
            choices.extend(c for c in proposals(subject)[0] if c["key"] not in seen)
    else:
        choices = pool(subject)
    trials = []
    case = {
        "subject": subject,
        "method": method,
        "budget": budget,
        "seconds": seconds,
        "planning_s": time.monotonic() - start,
        "trials": trials,
    }
    seen = set()

    def best(rows):
        return max(
            (i for i, x in enumerate(rows) if x["status"] == "verified"),
            key=lambda i: outcome(rows[i]),
            default=None,
        )

    while len(trials) < budget or (seconds and time.monotonic() - start < seconds):
        i = len(trials)
        row = next((c for c in choices if c["key"] not in seen), None)
        # After a heavily layered attempt, spend one attempt on an
        # independent, lighter construction. Do not retry a similar timeout.
        if method == "adaptive" and i == 1 and trials[0].get("returns"):
            row = next(
                (c for c in choices if not c.get("returns") and c["key"] not in seen),
                row,
            )
        j = best(trials)
        if j is not None and not trials[j].get("pleat"):
            parent = trials[j]
            if parent.get("returns"):
                # Only release a shared return as a unit. Verify all affected roots.
                pairs = parent["returns"]
                slots = {
                    p["id"]: (p["at"], p["width"], p["side"] in ("left", "right"))
                    for p in parent["spec"]["parts"]
                }
                slot_ids = sorted({slots[k] for k in pairs})
                for slot in slot_ids:
                    sub = {k: v for k, v in pairs.items() if slots[k] != slot}
                    key = (
                        digest([parent["spec"], sub]) if sub else digest(parent["spec"])
                    )
                    patch = {
                        "spec": parent["spec"],
                        "returns": sub,
                        "parent": j,
                        "key": key,
                        "repair": "release",
                    }
                    if (
                        key not in seen
                        and utility(subject, patch) >= utility(subject, parent) - 0.005
                    ):
                        row = patch
                        break
            else:
                patch = max(
                    (r for r in remedy(subject, parent) if r["key"] not in seen),
                    key=lambda r: r["estimated_gain"],
                    default=None,
                )
                if patch:
                    row = dict(patch, parent=j)
        if row is None:
            break
        seen.add(row["key"])
        trial = produce(subject, row, folder / f"trial-{i}", source, timeout)
        trial["finished_s"] = time.monotonic() - start
        trials.append(trial)
        case["best"] = best(trials[:budget])
        if seconds:
            case["timed_best"] = best([x for x in trials if x["finished_s"] <= seconds])
        save(folder / "case.json", case)
    case["best"] = best(trials[:budget])
    case["status"] = "verified" if case["best"] is not None else "unresolved"
    if seconds:
        case["timed_best"] = best([x for x in trials if x["finished_s"] <= seconds])
    save(folder / "case.json", case)
    return case
