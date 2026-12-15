"""Exploration, inverse search and reconstruction of practice histories."""

import json
from collections import Counter
from hashlib import sha256
from math import isfinite, pi
from pathlib import Path
from random import Random
from statistics import mean
from time import monotonic

from creative_design import load
from packet_fold import point, require
from practice_geometry import METRICS, changes, pose, program, replay
from practice_learning import (
    envelope,
    forecast,
    learn,
    learn_support,
    mine,
    predict_support,
    rotate,
)
from shapely import Polygon
from shapely.affinity import scale


def digest(value):
    return sha256(
        json.dumps(
            value, allow_nan=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def sample(rng):
    return (rng.randrange(8), rng.randint(1, 4), rng.randrange(2))


def edit(rng, plan):
    i = rng.randrange(len(plan))
    d, f, u = plan[i]
    kind = rng.choice(["rotate", "depth", "side", "add", "delete"])
    if kind == "delete" and len(plan) > 1:
        return kind, plan[:i] + plan[i + 1 :]
    if kind == "add" or kind == "delete":
        return "add", plan[:i] + (sample(rng),) + plan[i:]
    move = {
        "rotate": ((d + rng.choice((-1, 1))) % 8, f, u),
        "depth": (d, (f + rng.randrange(3)) % 4 + 1, u),
        "side": (d, f, 1 - u),
    }[kind]
    return kind, plan[:i] + (move,) + plan[i + 1 :]


def niche(row):
    y = row["states"][-1]
    return (
        int(y["reverse"] * 4),
        int(y["symmetry"] * 4),
        int(y["width"] * 3),
        int(y["height"] * 3),
    )


def refit(rows):
    return {**learn(rows), "support": learn_support(rows), "techniques": mine(rows)}


def restore(folder):
    """Reconstruct from programs, never execute a supplied model as instructions."""
    archive = load(Path(folder) / "practice.json")
    rows = []
    seen = set()
    for r in archive["records"]:
        row, _ = replay(program(r["plan"]))
        token = row["cp_sha256"]
        require(
            token == r["cp_sha256"] and token not in seen, "changed or duplicate CP"
        )
        rows.append(row)
        seen.add(token)
    require(archive["digest"] == digest(archive["records"]), "changed trajectory")
    return rows, refit(rows)


def explore(count, seed, previous=(), imports=(), memory=None):
    require(type(count) is int and 0 <= count <= 10000, "expected count in [0,10000]")
    rng = Random(seed)
    rows = list(previous)
    log = []
    seen = {r["cp_sha256"] for r in rows}
    techniques = [t for t in (memory or {}).get("techniques", []) if t["active"]]

    def add(plan, origin, expected=None):
        item = {"plan": plan, **origin}
        log.append(item)
        try:
            row, _ = replay(plan)
        except ValueError as exc:
            if expected is not None:
                raise
            item.update(status="unknown", reason=str(exc))
            return False
        token = row["cp_sha256"]
        require(expected is None or token == expected, "changed imported program")
        item["cp_sha256"] = token
        if token in seen:
            item["status"] = "duplicate"
            return False
        item["status"] = "accepted"
        rows.append(row)
        seen.add(token)
        return True

    for folder in imports:
        report = load(Path(folder) / "design.json")
        for entry in report["trials"]:
            if entry["status"] == "pass":
                add(program(entry["plan"]), {"edit": "import"}, entry["cp_sha256"])
    target = len(rows) + count
    for attempt in range(count * 12):
        if len(rows) >= target:
            break
        # Reserve half-depth first folds. They never provide mutation parents.
        parents = [r for r in rows if r["plan"][0][1] != 4]
        if len(rows) % 4 == 3 or not parents or rng.random() < 0.35:
            d, _, u = sample(rng)
            first = (d, 4 if len(rows) % 4 == 3 else rng.randint(1, 3), u)
            plan = (first,) + tuple(sample(rng) for _ in range(rng.randint(1, 3)))
            origin = {"edit": "seed"}
        else:
            counts = Counter(map(niche, parents))
            parent = rng.choices(
                parents, weights=[1 / counts[niche(r)] for r in parents]
            )[0]
            plan = program(parent["plan"])
            origin = {"parent": parent["cp_sha256"]}
            if techniques and rng.random() < 0.2:
                motif = rng.choice(techniques)["motif"]
                kind, plan = (
                    "transfer",
                    plan[:2] + rotate(motif, rng.choice((0, 2, 4, 6))),
                )
            elif rng.random() < 0.3:
                donor = rng.choice(parents)
                origin["donor"] = donor["cp_sha256"]
                kind, plan = "splice", plan[:2] + program(donor["plan"])[-2:]
            else:
                kind, plan = edit(rng, plan)
            origin["edit"] = kind
            if not 2 <= len(plan) <= 5 or plan[0][1] == 4:
                continue
        add(plan, origin)
    require(rows, "no usable experience")
    return rows, log


def positive(v):
    return type(v) in (int, float) and isfinite(v) and v > 0


class Goal:
    def __init__(self, spec, taste=None, material=None):
        require(
            isinstance(spec, dict)
            and not set(spec)
            - {
                "id",
                "outline",
                "targets",
                "paper",
                "max_stack_mm",
                "prefix",
                "dimension",
            },
            "unsupported goal field",
        )
        self.targets = spec.get("targets", {})
        require(
            isinstance(self.targets, dict)
            and all(
                k in METRICS
                and type(v) in (float, int)
                and isfinite(v)
                and (1 <= v <= 128 if k == "layers" else 0 <= v <= 1)
                for k, v in self.targets.items()
            ),
            "invalid targets",
        )
        self.prefix = program(spec.get("prefix", []))
        require(len(self.prefix) <= 8, "prefix too long")
        self.shape = None
        self.envelope = None
        self.proxy = {}
        if "outline" in spec:
            pts = spec["outline"]
            require(isinstance(pts, list) and len(pts) >= 3, "invalid outline")
            self.shape = Polygon([point(p) for p in pts])
            require(self.shape.is_valid and self.shape.area > 1e-10, "invalid outline")
            x, y, u, v = self.shape.bounds
            self.envelope = envelope(self.shape)
            mirror = scale(self.shape, xfact=-1, origin="center")
            self.proxy = {
                "width": u - x,
                "height": v - y,
                "area": self.shape.area,
                "symmetry": self.shape.intersection(mirror).area / self.shape.area,
                "compactness": 4 * pi * self.shape.area / self.shape.length**2,
            }
        require(self.targets or self.proxy, "supply targets or outline")
        self.proxy.update(self.targets)
        self.paper = spec.get("paper", {})
        require(isinstance(self.paper, dict), "invalid paper")
        self.thickness = self.paper.get("thickness_mm")
        self.limit = spec.get("max_stack_mm")
        require(self.thickness is None or positive(self.thickness), "invalid thickness")
        require(
            self.limit is None or (positive(self.limit) and self.thickness),
            "supply thickness and positive limit",
        )
        self.dimension = spec.get("dimension", "beauty")
        require(self.dimension in ("beauty", "natural"), "unknown preference")
        self.taste, self.material = taste, material

    def errors(self, state, targets):
        return {
            k: abs(state[k] - v) / (max(1, v) if k == "layers" else 1)
            for k, v in targets.items()
        }

    def evaluate(self, row):
        state = row["states"][-1]
        errors = self.errors(state, self.targets)
        if self.shape is not None:
            actual = Polygon(row["outline"])
            errors["outline"] = (
                1 - self.shape.intersection(actual).area / self.shape.union(actual).area
            )
        loss = mean(errors.values())
        layers = max(s["layers"] for s in row["states"])
        stack = layers * self.thickness if self.thickness else None
        feasible = self.limit is None or stack <= self.limit + 1e-12
        taste = risk_score = None
        if self.taste:
            from preference import score_outline

            taste = score_outline(self.taste, row["outline"], self.dimension)
        if self.material:
            from material_experience import risk

            risk_score = risk(self.material, self.paper, layers)
        rank = loss
        return {
            "loss": loss,
            "rank": rank,
            "errors": errors,
            "largest_gap": max(errors, key=errors.get),
            "within_stack_limit": feasible,
            "stack_mm": stack,
            "preference": taste,
            "failure_risk": risk_score,
        }


def rank_pool(pool):
    # Do not reward a lack of observations or extrapolate outside calibration.
    use_taste = all(t["preference"] is not None for t in pool)
    use_risk = all(t["failure_risk"] is not None for t in pool)
    for t in pool:
        t["rank"] = (
            t["loss"]
            - 0.2 * (t["preference"] if use_taste else 0)
            + 0.2 * (t["failure_risk"] if use_risk else 0)
        )
    return {
        "preference_used": bool(pool) and use_taste,
        "failure_risk_used": bool(pool) and use_risk,
    }


def propose(rng, goal, parents, memory, seen):
    available = [r for r in parents if r["within_stack_limit"]] or parents
    rank_pool(available)
    pool = sorted(available, key=lambda r: r["rank"])[:4]
    parent = (
        pool[0] if pool and rng.random() < 0.6 else rng.choice(pool) if pool else None
    )
    base = goal.prefix
    current = parent["states"][-1] if parent else pose(base)[2]
    plan = parent["plan"] if parent else base

    def note(kind):
        return {"edit": kind, "parent": parent["cp_sha256"] if parent else None}

    if parent and rng.random() < 0.35:
        kind, suffix = edit(rng, plan[len(base) :])
        return base + suffix, note(kind)
    techniques = [
        t
        for t in memory.get("techniques", [])
        if t["active"]
        and t["metric"] in goal.proxy
        and t["sign"] * (goal.proxy[t["metric"]] - current[t["metric"]]) > 0.02
    ]
    use_pair = rng.random() < 0.2
    if use_pair:
        if techniques:
            t = rng.choice(techniques)
            return plan + rotate(t["motif"], rng.choice((0, 2, 4, 6))), {
                **note("transfer"),
                "source": t["source"],
            }
        return plan + (sample(rng), sample(rng)), note("pair")
    proposals = []
    before = envelope(pose(plan)[3])
    for _ in range(12):
        op = sample(rng)
        if plan + (op,) in seen:
            continue
        predicted = forecast(memory, current, op)
        distance = mean(goal.errors({**current, **predicted}, goal.proxy).values())
        spatial = predict_support(memory, before, op)
        if goal.envelope:
            # Missing support remains a no-change forecast, never a perfect match.
            shape_error = mean(
                abs(a - b) for a, b in zip(goal.envelope, spatial or before)
            )
            distance = shape_error + 0.2 * distance
        proposals.append((distance, op, predicted, spatial))
    if not proposals:
        return base + (sample(rng),), note("restart")
    # Narrow the ranking window without changing random draws or the trial budget.
    pool_size = memory.get("ranking_window", len(proposals))
    _, op, predicted, spatial = min(proposals[:pool_size], key=lambda r: r[0])
    return plan + (op,), {
        **note("extend"),
        "predicted": predicted,
        "support_prediction": spatial,
    }


def design(spec, budget, seed, memory=None, taste=None, material=None, seconds=60):
    require(
        type(budget) is int and 1 <= budget <= 10000 and positive(seconds),
        "invalid budget",
    )
    goal = Goal(spec, taste, material)
    rng = Random(seed)
    start = monotonic()
    parents, trials, seen = [], [], set()
    for _ in range(budget):
        if monotonic() - start >= seconds:
            break
        for retry in range(60):
            # Regularly return to the same starting paper, even after a promising turn.
            source = [] if len(trials) % 4 == 0 or retry >= 40 else parents
            plan, info = propose(rng, goal, source, memory or {}, seen)
            if plan not in seen and len(plan) <= len(goal.prefix) + 4:
                break
        else:
            break
        seen.add(plan)
        entry = {"plan": plan, **info}
        trials.append(entry)
        try:
            row, _ = replay(plan)
        except ValueError as exc:
            entry.update(status="unknown", reason=str(exc))
            continue
        if monotonic() - start > seconds:
            entry["status"] = "late"
            break
        prior = row["states"][-2]
        observed = row["states"][-1]
        entry.update(
            status="pass",
            **row,
            **goal.evaluate(row),
            last_effect=changes(prior, observed),
            residual={k: observed[k] - v for k, v in info.get("predicted", {}).items()},
        )
        if info.get("support_prediction"):
            actual = envelope(Polygon(row["outline"]))
            entry["support_residual"] = [
                a - b for a, b in zip(actual, info["support_prediction"])
            ]
        parents.append(entry)
    valid = [e for e in parents if e["within_stack_limit"]]
    learned = rank_pool(valid)
    best = min(valid, key=lambda e: e["rank"]) if valid else None
    # Retain a surprising direction independently of the chosen target.
    others = [e for e in valid if e is not best and e["residual"]]
    alternative = max(
        others,
        key=lambda e: sum(abs(v) for k, v in e["residual"].items() if k != "layers"),
        default=None,
    )
    elapsed = monotonic() - start
    return {
        **learned,
        "goal": spec,
        "budget": budget,
        "seconds": seconds,
        "seed": seed,
        "trials": trials,
        "completed": elapsed <= seconds
        and len(trials) == budget
        and all(t["status"] != "late" for t in trials),
        "best": best,
        "alternative": alternative,
        "elapsed": elapsed,
    }
