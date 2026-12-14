"""Local correction of a one-axis turn, conditional on prior independent trials.

The angle features, distance scales, ridge penalty and abstention thresholds are engineering
choices. No stiffness constants, forces, or paper-specific priors are supplied.
"""

from collections import Counter
from math import log2, sqrt
from scipy.optimize import minimize
import numpy as np

PHASES = ("held_deg", "release_deg", "later_deg")
MATCH = ("protocol", "structure", "crease", "support", "grain", "surface", "contact", "grip", "read_s")
NUMERIC = ("thickness_mm", "layers", "width_mm", "arm_mm", "passes", "hold_s", "start_deg", "turn_deg")
REQUIRED = ("stock",) + MATCH + NUMERIC
# Scales used only in the analogue distance. A mismatch never imputes an unknown value.
SCALES = {
    "thickness": 0.8,
    "layers": 1.0,
    "width": 1.0,
    "arm_ratio": 0.7,
    "stack_ratio": 0.65,
    "history": 1.3,
    "hold": 1.3,
    "start": 30.0,
    "turn": 30.0,
}
MIN_GROUPS = 4
MAX_NEIGHBORS = 32


def vector(c):
    width = c["width_mm"]
    vals = [
        log2(c["thickness_mm"]),
        log2(c["layers"]),
        log2(width),
        log2(c["arm_mm"] / width),
        log2(c["thickness_mm"] * c["layers"] / width),
        log2(1 + c["passes"]),
        log2(1 + c["hold_s"]),
        c["start_deg"],
        c["turn_deg"],
    ]
    return np.array(vals) / np.array(list(SCALES.values()))


def distance(a, b):
    return float(np.linalg.norm(a - b))


def tight_stack(c):
    return all(c.get(k) is not None for k in ("thickness_mm", "layers", "gap_mm")) and (
        c["thickness_mm"] * c["layers"] > c["gap_mm"] + 1e-9
    )


def guarded(rows, spec):
    flags = []
    for r in rows:
        s = r["spec"]
        if (
            spec["basis"] == s["basis"]
            and spec["specimen"] == s["specimen"]
            and r["reason"] in ("stopped", "unsafe", "pending_unsafe")
        ):
            flags.append(dict(id=s["id"], reason=r["reason"], distance=0.0, same_sheet=True))
    return flags


def approach(rows, spec, sense=None, *, match_cues=True):
    """Select at most one episode per specimen. Outcome is not used to choose between repeats."""
    c = spec["context"]
    unknown = [k for k in REQUIRED if c.get(k) is None]
    counts = Counter()
    eligible = []
    cautions = guarded(rows, spec)
    if unknown:
        return [], dict(missing=unknown), guarded(rows, spec)
    q = vector(c)
    for r in rows:
        trial = r["spec"]
        h = trial["context"]
        if trial["basis"] != spec["basis"]:
            counts["other_basis"] += 1
            continue
        if trial["specimen"] == spec["specimen"]:
            counts["same_specimen"] += 1
            continue
        if any(h.get(k) is None for k in REQUIRED):
            counts["incomplete"] += 1
            continue
        conflicts = [k for k in MATCH if h[k] != c[k]]
        if conflicts:
            counts.update("different_" + k for k in conflicts)
            continue
        d = distance(vector(h), q)
        if d > 2.5:
            counts["distant"] += 1
            continue
        if not r["usable"]:
            cautions.append(dict(id=trial["id"], reason=r["reason"], distance=round(d, 4)))
            counts[r["reason"]] += 1
            continue
        if sense is not None:
            other = r["sense"]
            if not other or other.get("held_deg") is None or sense.get("held_deg") is None:
                counts["no_matching_pause"] += 1
                continue
            if (match_cues and sorted(other["signs"]) != sorted(sense["signs"])) or (
                trial.get("observer") != spec.get("observer")
            ):
                counts["different_report_or_observer"] += 1
                continue
            diff = (other["held_deg"] - h["turn_deg"]) - (sense["held_deg"] - c["turn_deg"])
            d = sqrt(d * d + (diff / 12.0) ** 2)
            if d > 2.5:
                counts["different_pause"] += 1
                continue
        eligible.append((d, r))
    # A recent contradicting observation must not disappear under an arbitrary ID cutoff.
    eligible.sort(key=lambda pair: pair[1].get("at", ""), reverse=True)
    eligible.sort(key=lambda pair: pair[0])
    seen = set()
    picked = []
    for d, row in eligible:
        group = row["spec"]["specimen"]
        if group in seen or len(picked) >= MAX_NEIGHBORS:
            counts["repeat_or_cap"] += 1
            continue
        seen.add(group)
        picked.append((d, row))
    return picked, dict(counts), cautions


def regress(X, y, q):
    """Fit residual at q by distance-weighted local linear regression with a free intercept."""
    dx = X - q
    design = np.column_stack([np.ones(len(y)), dx])
    weights = 1 / (1 + np.sum(dx * dx, axis=1))
    penalty = np.eye(design.shape[1]) * 0.25
    penalty[0, 0] = 0.0
    coef = np.linalg.solve((design.T * weights) @ design + penalty, design.T @ (weights * y))
    return float(coef[0]), coef[1:]


def estimate(picked, spec, phase, sense=None):
    c = spec["context"]
    has_sense = sense is not None
    base = sense["held_deg"] if has_sense else c["turn_deg"]
    group = [(d, r) for d, r in picked if r["values"].get(phase) is not None]
    out = dict(
        status="abstain",
        estimate_deg=None,
        base_deg=base,
        phase=phase,
        examples=[r["spec"]["id"] for _, r in group],
        specimens=len(group),
    )

    def abstain(reason):
        return dict(out, reason=reason)

    if len(group) < MIN_GROUPS:
        return abstain("few_independent_sheets")
    qs = vector(c)
    X = np.array([vector(r["spec"]["context"]) for _, r in group])
    names = list(SCALES)
    if has_sense:
        qs = np.append(qs, (base - c["turn_deg"]) / 12.0)
        X = np.column_stack(
            [X, [(r["sense"]["held_deg"] - r["spec"]["context"]["turn_deg"]) / 12.0 for _, r in group]]
        )
        names.append("felt_turn_error")
    outside = (qs < X.min(axis=0) - 1e-6) | (qs > X.max(axis=0) + 1e-6)
    if outside.any() or group[0][0] > 1.4:
        out["outside"] = [k for k, v in zip(names, outside) if v]
        return abstain("outside_experience")
    # Being inside each coordinate's range does not imply support for a combination.
    offset = X - qs
    hull = minimize(
        lambda w: float(np.sum((w @ offset) ** 2)),
        np.full(len(X), 1 / len(X)),
        jac=lambda w: 2 * offset @ (w @ offset),
        method="SLSQP",
        bounds=[(0.0, 1.0)] * len(X),
        constraints=dict(type="eq", fun=lambda w: w.sum() - 1, jac=lambda w: np.ones(len(X))),
        options=dict(ftol=1e-10, maxiter=120),
    )
    out["distance_to_hull"] = float(np.linalg.norm(hull.x @ offset))
    if not hull.success or out["distance_to_hull"] > 0.10:
        return abstain("unseen_combination")
    y = np.array(
        [
            r["values"][phase]
            - (r["sense"]["held_deg"] if has_sense else r["spec"]["context"]["turn_deg"])
            for _, r in group
        ]
    )
    groups = np.array([r["spec"]["context"]["stock"] for _, r in group])
    new_stock = c["stock"] not in groups
    out["transfer"] = "unseen_stock" if new_stock else "known_stock"
    if new_stock and len(set(groups)) < 3:
        return abstain("few_stocks_for_transfer")
    # For a new stock, no sheet of the held-out stock may enter its test prediction.
    buckets = groups if new_stock else np.arange(len(X))
    errors = []
    for k in range(len(X)):
        others = buckets != buckets[k]
        if others.sum() < 2:
            return abstain("few_training_groups")
        v, _ = regress(X[others], y[others], X[k])
        errors.append(abs(y[k] - v))
    tolerance = max([spec["resolution_deg"]] + [r["spec"]["resolution_deg"] for _, r in group])
    mae = float(np.mean(errors))
    original = float(np.mean(abs(y)))
    # Each row is one independent specimen; this diagnostic is local, not a population guarantee.
    out["check"] = dict(
        held_out="stock" if new_stock else "specimen",
        folds=len(set(buckets)),
        baseline_mae_deg=original,
        model_mae_deg=mae,
        worst_deg=float(max(errors)),
    )
    if original - mae <= max(tolerance, 0.1 * original):
        return abstain("no_reliable_gain")
    estimate, coef = regress(X, y, qs)
    guess = base + estimate
    width = max(float(max(errors)), tolerance)
    out["sensitivity"] = {name: float(v) for name, v in zip(names, coef) if abs(v) > 0.01}
    if (
        abs(guess) > 180
        or width >= abs(estimate)
        or min(y) - tolerance > estimate
        or estimate > max(y) + tolerance
    ):
        return abstain("unstable_or_extrapolated")
    return dict(
        out,
        status="conditional",
        estimate_deg=guess,
        compared_to_turn_deg=guess - c["turn_deg"],
        band_deg=[max(-180.0, guess - width), min(180.0, guess + width)],
    )


def forecast(rows, spec, sense=None, *, match_cues=True):
    """Return a baseline or a tested local correction. With a pause, predict remaining change only."""
    picked, excluded, cautions = approach(rows, spec, sense, match_cues=match_cues)
    c = spec["context"]
    phases = PHASES if not sense else PHASES[1:]
    forecasts = {k: estimate(picked, spec, k, sense) for k in phases}
    warnings = [
        v
        for v in cautions
        if v["reason"] in ("stopped", "unsafe", "pending_unsafe") and v["distance"] <= 1.4
    ]
    stopped = bool(warnings or (sense and "unsafe" in sense["signs"]))
    if stopped or tight_stack(c):
        for k, v in forecasts.items():
            forecasts[k] = dict(
                status="abstain",
                reason="stop_signal" if stopped else "negative_nominal_gap",
                estimate_deg=None,
                base_deg=v["base_deg"],
            )
    stack = None
    if all(c.get(k) is not None for k in ("thickness_mm", "layers", "width_mm")):
        h = c["thickness_mm"] * c["layers"]
        stack = dict(nominal_mm=h, relative_to_width=h / c["width_mm"])
        if c.get("gap_mm") is not None:
            stack["gap_minus_stack_mm"] = c["gap_mm"] - h
    return dict(
        basis=spec["basis"],
        stage="during" if sense else "before",
        stack=stack,
        forecasts=forecasts,
        excluded=excluded,
        cautions=cautions,
        stop=stopped,
        neighbors=[
            dict(id=r["spec"]["id"], distance=d, stock=r["spec"]["context"]["stock"]) for d, r in picked
        ],
    )
