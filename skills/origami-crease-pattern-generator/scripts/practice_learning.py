"""Induce local change rules, screen reusable two-step edits by intervention."""

from collections import defaultdict
from functools import lru_cache
from statistics import mean, median

from practice_geometry import (
    DIRECTIONS,
    METRICS,
    changes,
    forecast_features,
    pose,
    program,
    replay,
)


def transitions(rows):
    # No prefix crosses the group boundary. Remove identical observations before fitting.
    seen = set()
    fit, check = [], []
    for row in rows:
        plan = program(row["plan"])
        for i, move in enumerate(plan):
            if plan[: i + 1] in seen:
                continue
            seen.add(plan[: i + 1])
            before, after = row["states"][i : i + 2]
            output = check if plan[0][1] == 4 else fit
            output.append(
                (forecast_features(before, move), changes(before, after), plan[: i + 1])
            )
    return fit, check


def leaves(rows, key, conditions=()):
    ys = [r[1][key] for r in rows]
    value = median(ys)
    loss = sum(abs(y - value) for y in ys)
    best = None
    if len(rows) >= 16 and len(conditions) < 3 and loss > 1e-7:
        for feature in rows[0][0]:
            unique = sorted({r[0][feature] for r in rows})
            n = len(unique) - 1
            for i in sorted({int(q * n / 6) for q in range(6)}) if n else ():
                cut = (unique[i] + unique[i + 1]) / 2
                groups = [[], []]
                for r in rows:
                    groups[int(r[0][feature] > cut)].append(r)
                if min(map(len, groups)) < 8:
                    continue
                error = 0
                for part in groups:
                    target = median(r[1][key] for r in part)
                    error += sum(abs(r[1][key] - target) for r in part)
                if error < loss * 0.94 and (best is None or error < best[0]):
                    best = (error, feature, cut, groups)
    if best:
        _, feature, cut, groups = best
        for group, op in zip(groups, ("<=", ">")):
            yield from leaves(group, key, conditions + ((feature, op, cut),))
    else:
        yield {"if": conditions, "delta": value, "support": len(rows)}


def applies(rule, x):
    return all((x[k] <= t if op == "<=" else x[k] > t) for k, op, t in rule["if"])


def learn(rows):
    fit, check = transitions(rows)
    rules = defaultdict(list)
    if fit:
        for k in METRICS:
            null = median(r[1][k] for r in fit)
            for rule in leaves(fit, k):
                matches = [r for r in check if applies(rule, r[0])]
                rule.update(
                    {"active": False, "checks": len(matches), "baseline_delta": null}
                )
                if matches:
                    loss = lambda r, key=k, value=rule["delta"]: abs(r[1][key] - value)
                    error = mean(map(loss, matches))
                    baseline = mean(abs(r[1][k] - null) for r in matches)
                    worst = max(matches, key=loss)
                    rule.update(
                        {
                            "mae": error,
                            "baseline_mae": baseline,
                            "largest_error_plan": worst[2],
                            "observed_at_largest_error": worst[1][k],
                            "active": len(matches) >= 5
                            and len({r[2][0] for r in matches}) >= 2
                            and rule["support"] >= 8
                            and error + 1e-6 < baseline * 0.95,
                        }
                    )
                rules[k].append(rule)
    return {
        "train_transitions": len(fit),
        "check_transitions": len(check),
        "rules": dict(rules),
    }


def forecast(memory, state, move):
    x = forecast_features(state, move)
    result = {
        k: state[k] + rule["delta"]
        for k, items in memory.get("rules", {}).items()
        for rule in items
        if rule["active"] and applies(rule, x)
    }
    return {
        k: v
        for k, v in result.items()
        if (1 <= v <= 128 if k == "layers" else 0 <= v <= 1)
    }


# Preserve cardinal vs diagonal on a square. Only rotations by 90 degrees are symmetries.
def rotate(plan, amount):
    return tuple(((d + amount) % 8, f, u) for d, f, u in plan)


def canonical(plan):
    return min(rotate(plan, i) for i in (0, 2, 4, 6))


def mine(rows, limit=8):
    """Propose motifs on one partition, replay ablations on untouched contexts."""
    proposals = defaultdict(list)
    contexts = {}
    for r in rows:
        plan = program(r["plan"])
        if plan[0][1] == 4:
            if len(plan) >= 2:
                contexts.setdefault(canonical(plan[:2]), plan[:2])
            continue
        for i in range(len(plan) - 1):
            motif = canonical(plan[i : i + 2])
            delta = changes(r["states"][i], r["states"][i + 2])
            for k in ("area", "reverse", "compactness"):
                proposals[k].append(
                    (abs(delta[k]), motif, 1 if delta[k] > 0 else -1, plan[: i + 2])
                )
    tests = []
    if len(contexts) < 5:
        return tests

    @lru_cache(maxsize=1024)
    def measure(sequence):
        return replay(sequence)[0]["states"][-1]

    selected = set()
    for k, entries in proposals.items():
        prior = len(selected)
        for effect, motif, sign, source in sorted(entries, reverse=True):
            if len(selected) - prior >= limit:
                break
            if motif in selected or effect < 0.03:
                continue
            selected.add(motif)
            trials = []
            for prefix in list(contexts.values())[:8]:
                # A rival pair matched on depth and stack direction, with the second axis rotated.
                a, b = rotate(motif, 2 * (prefix[-1][0] // 2))
                rival = (a, ((b[0] + 2) % 8, *b[1:]))
                try:
                    start = measure(prefix)
                    both = measure(prefix + (a, b))
                    controls = [
                        start[k],
                        *(measure(prefix + q)[k] for q in ((a,), (b,), rival)),
                    ]
                    gain = sign * both[k] - max(sign * y for y in controls)
                    trials.append(
                        {
                            "prefix": prefix,
                            "gain": round(gain, 9),
                            "controls": controls,
                            "observed": both[k],
                            "extra_layers": both["layers"] - start["layers"],
                        }
                    )
                except ValueError as exc:
                    trials.append({"prefix": prefix, "unresolved": str(exc)})
            wins = sum(t.get("gain", 0) > 0.01 for t in trials)
            tests.append(
                {
                    "motif": motif,
                    "source": source,
                    "metric": k,
                    "sign": sign,
                    "checks": trials,
                    "wins": wins,
                    "active": wins >= 0.625 * len(trials),
                }
            )
    return tests


# Eight directed support distances retain the position of a contour on the sheet.
# Align by rotating the sheet in quarter turns, not by changing its aspect ratio.
def envelope(shape):
    coords = list(shape.exterior.coords)
    return [max(x * u + y * v for u, v in coords) for x, y in DIRECTIONS]


def rates(before, after, shift):
    return [
        (before[i] - after[i]) / (before[i] + before[(i + 4) % 8])
        for i in [(j + shift) % 8 for j in range(8)]
    ]


def project(before, rates, shift):
    return [
        v - rates[(i - shift) % 8] * (v + before[(i + 4) % 8])
        for i, v in enumerate(before)
    ]


def profile_key(move):
    return f"{move[0] % 2}/{move[1]}"


def learn_support(rows):
    fit, check = transitions(rows)

    def grouped(obs):
        groups = defaultdict(list)
        for _, _, p in obs:
            op = p[-1]
            a, b = (envelope(pose(q)[3]) for q in (p[:-1], p))
            groups[profile_key(op)].append((rates(a, b, op[0] // 2 * 2), p))
        return groups

    validation = grouped(check)
    result = {}
    for key, records in grouped(fit).items():
        values = [median(xs) for xs in zip(*(r[0] for r in records))]
        trials = validation[key]
        errors = [
            mean(abs(x - y) for x, y in zip(actual, values)) for actual, _ in trials
        ]
        null = [mean(abs(x) for x in actual) for actual, _ in trials]
        result[key] = {
            "relative_changes": values,
            "support": len(records),
            "checks": len(trials),
            "active": len(records) >= 6
            and len(trials) >= 4
            and len({p[0] for _, p in trials}) >= 2
            and mean(errors) < 0.95 * mean(null),
            "mae": mean(errors) if errors else None,
            "baseline_mae": mean(null) if null else None,
            "largest_error_plan": trials[errors.index(max(errors))][1]
            if errors
            else None,
        }
    return result


def predict_support(memory, before, move):
    profile = memory.get("support", {}).get(profile_key(move))
    if not profile or not profile["active"]:
        return None
    predicted = project(before, profile["relative_changes"], move[0] // 2 * 2)
    return (
        predicted
        if all(predicted[i] + predicted[i + 4] > 1e-8 for i in range(4))
        else None
    )
