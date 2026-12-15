"""Learn separate shape rankings from audited, anonymous two-way comparisons."""

from __future__ import annotations

import argparse
import json
import math
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import aesthetic_blind as blind
import numpy as np
from aesthetic import check, points, silhouette
from scipy.optimize import minimize
from scipy.special import expit

FEATURES = ("compactness", "solidity", "fill", "width_share", "centroid_offset")
MIN_GROUPS = 5
MARGIN = 0.02


def features(outline):
    """Use only the filled projection that participants actually saw."""
    pts = points(outline, 2)
    x, y = zip(*pts)
    x0, y0 = min(x), min(y)
    width, height = max(x) - x0, max(y) - y0
    check(min(width, height) > 0, "empty silhouette")
    scale = max(width, height)
    w, h = width / scale, height / scale
    p = silhouette([[(a - x0) / scale, (b - y0) / scale] for a, b in pts])
    return (
        4 * math.pi * p.area / p.length**2,
        p.area / p.convex_hull.area,
        p.area / (w * h),
        w / (w + h),
        math.hypot(p.centroid.x - w / 2, p.centroid.y - h / 2),
    )


def _work_groups(pairs):
    """Keep every view together. Also merge renamed works sharing an outline signature."""
    parent = list(range(len(pairs)))
    first = {}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, pair in enumerate(pairs):
        if "outline" not in pair:
            continue
        title = unicodedata.normalize("NFKC", pair.get("subject", "")).casefold()
        keys = ["".join(title.split())]
        for side in pair["outline"].values():
            for outline in side.values():
                keys.append(tuple(round(x, 8) for x in features(outline)))
        for key in keys:
            parent[find(i)] = find(first.setdefault(key, i))
    return [find(i) for i in range(len(pairs))]


def _observations(folder, paths, expected):
    """Use the same form verification and vote audit as aesthetic_blind.audit.

    Preserve block identity here. Aggregate vote totals alone cannot distinguish
    an unanswered question confined to one side of a comparison.
    """
    check(
        isinstance(expected, str) and len(expected) == 64, "supply the original sha256"
    )
    config, slots, stamp = blind.verify(folder, expected)
    accepted, status, errors = blind.classify(paths, slots)
    check(not errors, f"invalid response batch, audit first: {dict(errors)}")
    pairs = config["pairs"]
    groups = _work_groups(pairs)
    cells = defaultdict(list)
    for ticket, slot in slots.items():
        cells[slot["pair"], slot["view"], slot["block"]].append(ticket)
    summary = {
        "sha256": stamp,
        "tickets": dict(Counter(status.values())),
        "excluded_blocks": Counter(),
        "answers": {dim: Counter() for dim in blind.DIMS},
    }
    rows = {dim: [] for dim in blind.DIMS}
    for (i, view, _), tickets in cells.items():
        pair = pairs[i]
        if "outline" not in pair or "subject" not in pair:
            summary["excluded_blocks"]["need_outline_and_subject"] += 1
            continue
        if any(ticket not in accepted for ticket in tickets):
            summary["excluded_blocks"]["incomplete"] += 1
            continue
        votes = [
            (slots[t]["left"], accepted[t])
            for t in tickets
            if slots[t]["condition"] == "blind"
        ]
        counts = blind.tally(votes)
        a, b = (features(pair["outline"][k][view]) for k in ("a", "b"))
        for dim, choices in counts.items():
            stats = summary["answers"][dim]
            stats.update(choices)
            if choices["tie"] or choices["unknown"]:
                stats["nonbinary_blocks"] += 1
                continue
            rows[dim].append((groups[i], a, b, choices["a"] / 2))
    return summary, rows


def _solve(rows):
    groups, a, b, y = zip(*rows)
    count = Counter(groups)
    weight = np.array([1 / (len(count) * count[k]) for k in groups])
    x = np.array(a) - b
    samples = np.array([*a, *b])

    def objective(w):
        z = x @ w
        return weight @ (np.logaddexp(0, z) - y * z) + 0.01 * (w @ w), x.T @ (
            weight * (expit(z) - y)
        ) + 0.02 * w

    result = minimize(objective, np.zeros(len(FEATURES)), jac=True, method="BFGS")
    check(result.success, "preference fit did not converge")
    return {
        "weights": result.x.tolist(),
        "center": samples.mean(axis=0).tolist(),
        "low": samples.min(axis=0).tolist(),
        "high": samples.max(axis=0).tolist(),
    }


def _utility(fit, x):
    vectors = np.array(
        [fit[name] for name in ("weights", "center", "low", "high")], dtype=float
    )
    if vectors.shape != (4, len(FEATURES)) or not np.isfinite(vectors).all():
        return None
    w, center, lower, upper = vectors
    if np.any(x < lower - MARGIN) or np.any(x > upper + MARGIN):
        return None
    return float(w @ (np.array(x) - center))


def _learn(rows):
    groups = sorted({r[0] for r in rows})
    result = {"groups": len(groups), "balanced_binary_blocks": len(rows)}
    if len(groups) < MIN_GROUPS:
        return result | {"status": "insufficient_groups"}
    losses, coverage = [], []
    for group in groups:
        fit = _solve([r for r in rows if r[0] != group])
        values, supported = [], 0
        for work, a, b, y in rows:
            if work != group:
                continue
            left, right = _utility(fit, a), _utility(fit, b)
            z = 0.0
            if left is not None and right is not None:
                supported += 1
                z = left - right
            values.append(float(np.logaddexp(0, z) - y * z))
        losses.append(float(np.mean(values)))
        coverage.append(supported / len(values))
    result["leave_work_out"] = {
        "log_loss": float(np.mean(losses)),
        "chance": math.log(2),
        "coverage": float(np.mean(coverage)),
        "groups_improved": sum(x < math.log(2) - 1e-6 for x in losses),
    }
    if (
        np.mean(losses) >= math.log(2) - 1e-6
        or result["leave_work_out"]["groups_improved"] <= len(groups) / 2
    ):
        return result | {"status": "no_transfer_gain"}
    return result | {"status": "usable", **_solve(rows)}


def fit(folder, paths, expected, *, human=False):
    """Require explicit provenance outside the forms. Empty audits never train."""
    paths = list(paths)
    check(not paths or human is True, "only use consented human responses")
    summary, rows = _observations(folder, paths, expected)
    return {
        "features": list(FEATURES),
        "basis": "human_declared" if paths else "no_responses",
        "audit": summary,
        "dimensions": {dim: _learn(data) for dim, data in rows.items()},
    }


def score_outline(model, outline, dimension="beauty"):
    """Return relative preference against the training center, or None."""
    try:
        if (
            not model
            or model["basis"] != "human_declared"
            or model["features"] != list(FEATURES)
            or dimension not in blind.DIMS
        ):
            return None
        fit = model["dimensions"][dimension]
        if fit["status"] != "usable" or fit["groups"] < MIN_GROUPS:
            return None
        z = _utility(fit, features(outline))
        return None if z is None or not math.isfinite(z) else float(expit(z))
    except (TypeError, KeyError, ValueError, ArithmeticError):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    train = commands.add_parser("fit")
    train.add_argument("folder", type=Path)
    train.add_argument("votes", nargs="*", type=Path)
    train.add_argument("--sha256", required=True)
    train.add_argument(
        "--human",
        action="store_true",
        help="I attest all responses are authorized human responses",
    )
    train.add_argument("--out", required=True, type=Path)
    score = commands.add_parser("score")
    score.add_argument("model", type=Path)
    score.add_argument("outline", type=Path)
    try:
        args = parser.parse_args()
        if args.mode == "fit":
            result = fit(args.folder, args.votes, args.sha256, human=args.human)
            with args.out.open("x", encoding="utf-8") as f:
                json.dump(result, f, indent=2, allow_nan=False)
        else:
            model, outline = blind.read(args.model), blind.read(args.outline)
            result = {dim: score_outline(model, outline, dim) for dim in blind.DIMS}
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
