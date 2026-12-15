"""Invert flap geometry before spending solver calls on a one-square design."""

import argparse
import math
import subprocess
from bisect import bisect_left
from collections import Counter
from copy import deepcopy
from functools import lru_cache
from heapq import nsmallest
from itertools import pairwise, product
from pathlib import Path

from compose_parts import layout
from creative_design import load, save
from dotfold import verify_flat
from field_design import require
from narrow_flap import narrow, plan, tangent
from practice_search import digest
from workshop import outcome
from workshop_form import SIDES, attempt, check, classify, proposals, score


def groupings(parts, axis):
    """Try separate returns and matching opposite flaps, in edge order."""
    rows = sorted((p for p in parts if p[1] in axis), key=lambda p: p[2])
    groups = [()]
    for row in rows:
        extended = []
        for g in groups:
            if (
                g
                and len(g[-1]) == 1
                and g[-1][0][1] != row[1]
                and row[2] - g[-1][0][2] < 0.31
            ):
                extended.append(g[:-1] + (g[-1] + (row,),))
            extended.append(g + ((row,),))
        groups = sorted(extended, key=len)[:16]
    return groups


@lru_cache(maxsize=4096)
def widths(a, b):
    # r = 2d²/w. Require finite decimal endpoints. Above sqrt(3)/2
    # the outside face extends beyond the nominal foot of the triangle.
    x, y = int(a * 4), int(b * 4)
    return tuple(
        w / 4
        for w in range(max(24, math.ceil(2 * max(x, y) / math.sqrt(3))), 601)
        if not (x * x * 500000 % w or y * y * 500000 % w)
    )


def deviation(x, wanted):
    r = abs(x / wanted - 1)
    return min(1.5, r) + min(0.90, max(0, r - 0.22) * 20)


def depths(parts, side, pleated=False):
    rows = [p for p in parts if p[1] == side]
    if not rows:
        return [0]

    def cost(d):
        return sum(
            deviation(max(0.625 * d, min(d, l)), l)
            + deviation(max(d * (0.53 if pleated else 1.16), w), w)
            for _, _, _, w, l in rows
        )

    limit = min(120, max(6, max(p[4] for p in rows) * 1.08))
    candidates = {d for d in range(4, round(limit) + 1)}
    for p in rows:
        for v in (p[3] * 0.85, p[3], p[3] * 1.06, p[4] * 0.76, p[4] * 0.8):
            candidates.add(max(4, min(120, round(v * 4) / 4)))
    if pleated:
        # Keep efficient rational slopes, including depths that only serve
        # one group. The shortest part should not set the whole edge depth.
        candidates |= {
            d
            for d in (
                8,
                10,
                12,
                15,
                16,
                18,
                20,
                24,
                25,
                30,
                32,
                36,
                40,
                45,
                48,
                50,
                60,
                64,
                72,
            )
            if d <= 1.1 * limit
        }
        return sorted(
            {max(4, min(120, math.ceil(p[4] * 0.76))) for p in rows}
            | set(nsmallest(10, sorted(candidates), key=cost))
            | {
                d
                for d in (
                    10,
                    15,
                    18,
                    20,
                    24,
                    25,
                    30,
                    32,
                    36,
                    40,
                    45,
                    48,
                    50,
                    60,
                    64,
                    72,
                )
                if d <= limit and d >= 0.56 * min(p[4] for p in rows)
            }
        )
    return sorted(
        set(nsmallest(15, sorted(candidates), key=cost))
        | {
            min(120, max(4, round(min(p[3] for p in rows) * r)))
            for r in (0.4, 0.5, 0.65, 0.8, 1)
        }
    )


def reach(d, l):
    # Discrete ratios keep the inverse image of a shortened tip representable.
    return min(
        [d, 0.875 * d, 0.75 * d, 0.625 * d],
        key=lambda v: abs(l - v) + (0.045 * l if v < d else 0),
    )


def options(parts, axis, pleated=False):
    """Generate materially different tradeoffs along one direction of the sheet."""
    from pleated_limb import match

    orders = groupings(parts, axis)
    pool = {}
    for d1, d2 in product(*(depths(parts, s, pleated) for s in axis)):
        dep = dict(zip(axis, (d1, d2)))
        for groups in orders:
            variants = [(0, 0, ())]
            for group in groups:
                ds = [dep[p[1]] for p in group]
                span = widths(max(ds), min(ds))
                if not span:
                    variants = []
                    break
                # Vary the price of paper so narrow designs survive until
                # the perpendicular margin consumption is known.

                members = []
                for name, s, t, w, l in group:
                    d = dep[s]
                    length = reach(d, l)
                    members.append(
                        (
                            name,
                            s,
                            t,
                            length,
                            deviation(length, l) + (0.04 if length < d else 0),
                        )
                    )

                def loss(w, group=group, members=members, depths_=tuple(ds), dep=dep):
                    if pleated:
                        _, turns = match(w, depths_, tuple(p[3] for p in group))
                    else:
                        turns = ()
                    effective = 2 * turns[0] if turns else w
                    total = 0.22 * len(turns)
                    for p, m in zip(group, members):
                        dl = m[-1]
                        dw = deviation(effective, p[3])
                        if pleated:
                            err = max(abs(m[3] / p[4] - 1), abs(effective / p[3] - 1))
                            total += (
                                2.8 * (err > 0.25)
                                + min(1, err)
                                + 0.15 * (dl + dw)
                                + 0.04 * (m[3] != dep[p[1]])
                            )
                        else:
                            total += max(dl, dw) + 0.27 * min(dl, dw)
                    return total

                probes = {span[0]}
                for _, _, _, target, _ in group:
                    for frac in (0.77, 0.79, 1, 1.21):
                        i = bisect_left(span, target * frac)
                        probes.update(span[max(0, i - 1) : i + 1])
                if pleated:
                    for ratio in (1.5625, 1.6, 5 / 3, 2):
                        i = bisect_left(span, ratio * max(ds) - 1e-7)
                        probes.update(span[i : i + 1])
                choices = [(loss(w), w) for w in sorted(probes)]
                small = sorted(
                    {
                        min(choices, key=lambda t: t[0] + t[1] * k)
                        for k in (0, 0.055, 0.115, 1)
                    }
                )
                trials = [
                    (cost + dw, used + 2 * w, g + ((w, tuple(members)),))
                    for cost, used, g in variants
                    for dw, w in small
                    if used + 2 * w < 400
                ]
                variants = []
                min_used = 401
                for t in sorted(trials):
                    if t[1] < min_used:
                        variants.append(t)
                        min_used = t[1]
                    if len(variants) >= 6:
                        break
            for cost, used, g in variants:
                if any(
                    dep[s]
                    and not any(p[1] == s and p[3] == dep[s] for _, m in g for p in m)
                    for s in axis
                ):
                    continue
                key = (d1, d2, g)
                pool[key] = (cost, used, d1 + d2, g)
    # Diversify widths, margin costs and alignments before joining the axes.
    selected = {}
    for pw, pd in ((0, 0), (0.012, 0), (0.033, 0.02), (0.05, 0.05), (0.098, 0.002)):
        for item in nsmallest(
            42, pool.values(), key=lambda t: t[0] + t[1] * pw + t[2] * pd
        ):
            selected[item] = None
    if pleated:
        # Preserve the best alternative at several material budgets, even
        # when dominated by near-duplicates in the unconstrained beam.
        for cap in range(60, 321, 16):
            fit = (t for t in pool.values() if t[1] <= cap)
            for t in nsmallest(3, fit, key=lambda t: t[0] + t[2] * 0.008):
                selected[t] = None
    return list(selected)


@lru_cache(maxsize=8192)
def place(slots, span):
    """Propagate clearance bounds backwards, then move each root only as needed."""
    if not slots:
        return (), 0
    depth = {}
    for _, group in slots:
        for _, s, _, length, _ in group:
            depth[s] = max(length, depth.get(s, 0))
    offsets = []
    wanted = []
    for w, group in slots:
        # Compare the two rays on each edge separately. Opposing roots can
        # pass one another in projection while staying apart on the square.
        extent = {s: 2 * depth[s] ** 2 / w - w / 2 for _, s, *_ in group}
        offsets.append((w, extent))
        wanted.append(sum(p[2] for p in group) * span / len(group))
    gaps = []
    for (w, e), (v, f) in pairwise(offsets):
        clearance = max(
            e.get(k, -w / 2) + f.get(k, -v / 2) for k in e.keys() | f.keys()
        )
        if e.keys() & f.keys():
            clearance = max(clearance, (w + v) / 2)
        gaps.append(math.ceil(max(1, clearance + 0.75) * 2) / 2)

    def bound(i):
        w, e = offsets[i]
        return math.ceil(max(w / 2, *e.values()) * 2 + 1) / 2

    lo = bound(0)
    hi = [span - bound(-1)]
    for g in reversed(gaps):
        hi.append(hi[-1] - g)
    hi.reverse()
    if lo > hi[0]:
        return None
    # Pool adjacent violations to move both sides of a narrow valley.
    for j in range(len(slots) - 1, 0, -1):
        shift = max(0, gaps[j - 1] - wanted[j] + wanted[j - 1]) / 2
        wanted[j - 1] -= shift
        wanted[j] += shift
    result = []
    loss = 0
    for (w, group), t, limit, g in zip(slots, wanted, hi, gaps + [0]):
        at = min(limit, max(lo, round(t * 2) / 2))
        lo = at + g
        for name, s, t, l, _ in group:
            loss += abs(at / span - t) * 4 + min(
                0.67, max(0, abs(at / span - t) - 0.066) * 25
            )
            result.append((name, SIDES[s], at, w, l))
    return tuple(result), loss


def generate(subject, *, pleated=False):
    check(subject)
    _, _, w, h, rows = subject
    plans = [options(rows, axis, pleated) for axis in ("TB", "LR")]
    count = Counter()
    pending = []
    for x, y in product(*plans):
        span = (400 - x[1] - y[2], 400 - y[1] - x[2])
        if min(span) <= 0:
            count["paper"] += 1
            continue
        for a, b in product(
            *[
                sorted({float(n), min(n, max(0.5, round(k * 2) / 2))})
                for n, k in zip(span, (w, h))
            ]
        ):
            u, v = place(x[3], a), place(y[3], b)
            if not u or not v:
                count["root_clearance"] += 1
                continue
            cost = (
                x[0]
                + y[0]
                + u[1]
                + v[1]
                + len(rows)
                * sum(
                    (2.1 * d + 3.0 * max(0, d - 0.24))
                    if pleated
                    else 0.9 * d + 2.1 * max(0, d - 0.14)
                    for d in (abs(a / w - 1), abs(b / h - 1))
                )
            )
            pending.append((cost, (a, b), u[0] + v[0]))
    count["allocated"] = len(pending)
    results = []
    for cost, body, parts in sorted(pending):
        spec = {
            "body": list(body),
            "parts": [
                {"id": n, "side": s, "at": t, "width": u, "length": l}
                for n, s, t, u, l in parts
            ],
        }
        try:
            layout(spec)
        except ValueError as exc:
            count[str(exc)] += 1
            continue
        item = {"spec": spec, "prior": cost, "key": digest(spec)}
        if pleated:
            from pleated_limb import choose

            turns = choose(spec, subject)
            if turns:
                item.update(returns=turns, key=digest([spec, turns]))
        results.append(item)
        if len(results) >= (64 if pleated else 30):
            break
    return results, dict(count)


def remedy(subject, first):
    """Move a missed shoulder and its coupled folds. Price the final shape,
    after any parallel return has also shortened the body and shifted neighbours.
    """
    spec = first["spec"]
    goals = {r[0]: r for r in subject[4]}
    wanted = subject[2:4]
    old = spec["parts"]
    depths = {
        p["side"]: max(q["length"] for q in old if p["side"] == q["side"]) for p in old
    }

    def loss(parts, body):
        total = 0
        for p in parts:
            _, _, t, w, l = goals[p["id"]]
            a = tangent(p["side"])
            relative = abs(p["at"] / body[a] - t)
            errors = [
                relative * 3.125,
                abs(p["width"] / w - 1),
                abs(p["length"] / l - 1),
            ]
            total += sum(errors) * 0.38 + deviation(1 + max(errors), 1)
        return total + len(old) * sum(abs(x / y - 1) for x, y in zip(body, wanted))

    initial = loss(old, spec["body"])
    seen = set()
    missed = {p["name"] for p in first["part_details"] if not p["within"]}
    for i, focus in enumerate(old):
        if focus["id"] not in missed:
            continue
        side = focus["side"]
        axis = tangent(side)
        other = 1 - axis
        name = focus["id"]
        _, _, _, width, length = goals[name]
        # Use a three-to-four fan to simplify inverse rail intersections.
        for k in sorted({round(length * r / 3) for r in (0.76, 0.83, 0.91, 1)}):
            if not 1 <= k <= 40:
                continue
            span = 4 * k
            # Offsets divisible by three halves avoid a repeating third
            # when a rail crosses the sloping side of a 3:4 fan.
            for final in sorted(
                {span}
                | {
                    span - 1.5 * round((span - z) / 1.5)
                    for z in (width, width * 1.18, span / 2)
                }
            ):
                if not span / 3 <= final <= span:
                    continue
                diff = span - final
                ds = depths.copy()
                ds[side] = 3 * k
                revised = deepcopy(old)
                slots = {}
                for j, p in enumerate(revised):
                    if tangent(p["side"]) != axis:
                        continue
                    slots.setdefault((p["at"], p["width"]), []).append(j)
                # Reprice the rest of this edge when the new depth exceeds
                # the old margin. Leave independent intervals unchanged.
                for (at, u), ids in slots.items():
                    members = [revised[j] for j in ids]
                    if i in ids:
                        size = span
                    elif not any(p["side"] == side for p in members):
                        continue
                    else:
                        dd = [ds[p["side"]] for p in members]
                        size = min(
                            widths(max(dd), min(dd)),
                            key=lambda v: abs(v - u),
                            default=0,
                        )
                    for p in members:
                        p["width"] = size
                        if p["side"] == side:
                            p["length"] = reach(ds[side], goals[p["id"]][4])
                revised[i]["length"] = ds[side]
                room = [400, 400]
                for s, d in ds.items():
                    room[1 - tangent(s)] -= d
                for a, x, u in {
                    (tangent(p["side"]), p["at"], p["width"]) for p in revised
                }:
                    room[a] -= 2 * u
                room[axis] -= diff
                body = [min(round(x * 2) / 2, y) for x, y in zip(wanted, room)]
                if any(y < 0.66 * x for x, y in zip(wanted, body)):
                    continue
                final_parts = deepcopy(revised)
                for p, q, orig in zip(revised, final_parts, old):
                    a = tangent(p["side"])
                    q["at"] = round(orig["at"] / spec["body"][a] * body[a] * 2) / 2
                    p["at"] = q["at"]
                    if a == other:
                        continue
                    if orig["at"] == focus["at"]:
                        q["width"] -= diff
                        p["at"] += diff / 2
                    elif orig["at"] > focus["at"]:
                        p["at"] += diff
                cost = loss(final_parts, body) + (0.18 if diff else 0)
                if cost >= initial - 0.05:
                    continue
                body[axis] += diff
                patch = {"parts": revised, "body": body}
                try:
                    layout(patch)
                    if diff:
                        plan(revised, name, final)
                except ValueError:
                    continue
                action = {"part": name, "width": final} if diff else None
                key = digest([patch, action]) if action else digest(patch)
                if key in seen:
                    continue
                seen.add(key)
                yield {
                    "spec": patch,
                    "key": key,
                    "repair": name,
                    "pleat": action,
                    "prior": cost,
                    "estimated_gain": initial - cost,
                }


def produce(subject, item, path, source, timeout):
    if item.get("returns"):
        from pleated_limb import build

        try:
            report = build(item["spec"], item["returns"], path, source, timeout=timeout)
            result = dict(
                item,
                status="verified",
                **score(subject, report, load(path / "state.json")),
            )
        except (ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            stage, reason = classify(exc, path)
            result = dict(item, status="unresolved", stage=stage, reason=reason)
        save(path / "trial.json", result)
        return result
    if not item.get("pleat"):
        return attempt(subject, item, path, source, timeout, fine=True)
    base = path.with_name(path.name + "-base")
    row = attempt(subject, {"spec": item["spec"]}, base, source, timeout, fine=True)
    if row["status"] != "verified":
        result = dict(
            item, status="unresolved", stage=row["stage"], reason=row["reason"]
        )
    else:
        try:
            report = narrow(
                base, out=path, source=source, timeout=timeout, **item["pleat"]
            )
            metrics = score(subject, report, load(path / "state.json"))
            result = dict(item, status="verified", **metrics)
        except (subprocess.SubprocessError, ValueError, RuntimeError) as exc:
            stage, reason = classify(exc, path)
            result = dict(item, status="unresolved", stage=stage, reason=reason)
    save(path / "trial.json", result)
    return result


def design(subject, out, source, *, budget=3, timeout=12, repair=True):
    source = verify_flat(source)
    require(type(budget) is int and 0 < budget <= 30, "expected 1–30 trials")
    check(subject)
    out.mkdir(parents=True, exist_ok=False)
    choices, counts = generate(subject)
    if len(choices) < budget:
        seen = {x["key"] for x in choices}
        choices.extend(c for c in proposals(subject)[0] if c["key"] not in seen)
    case = {
        "subject": subject,
        "planning": counts,
        "budget": budget,
        "timeout": timeout,
        "repair_enabled": repair,
        "trials": [],
        "status": "unresolved",
        "best": None,
    }
    save(out / "case.json", case)
    tried = set()
    for i in range(budget):
        c = next((r for r in choices if r["key"] not in tried), None)
        if repair and i and case["best"] is not None:
            parent = case["trials"][case["best"]]
            if not parent.get("pleat"):
                alternate = max(
                    (r for r in remedy(subject, parent) if r["key"] not in tried),
                    key=lambda r: r["estimated_gain"],
                    default=None,
                )
                if alternate:
                    c = dict(alternate, parent=case["best"])
        if c is None:
            break
        tried.add(c["key"])
        row = produce(subject, c, out / f"trial-{i}", source, timeout)
        case["trials"].append(row)
        best = case["best"]
        if row["status"] == "verified" and (
            best is None or outcome(row) > outcome(case["trials"][best])
        ):
            case.update(best=i, status="verified")
        save(out / "case.json", case)
    return case


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("subject", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--flat-folder-dir", type=Path, required=True)
    parser.add_argument("--budget", type=int, default=3)
    parser.add_argument("--no-repair", action="store_true")
    args = parser.parse_args()
    try:
        result = design(
            load(args.subject),
            args.out,
            args.flat_folder_dir,
            budget=args.budget,
            repair=not args.no_repair,
        )
        print(result["status"], result["best"])
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError) as exc:
        parser.error(str(exc))
