"""Choose guidance by paired performance on other goals. Never reuse the test set."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean

from creative_design import load, save
from packet_fold import require
from practice_geometry import pose
from practice_search import Goal, design, digest, restore


def family(spec):
    return (
        ("shape" if "outline" in spec else "metrics")
        + "/"
        + ",".join(sorted(spec.get("targets", {})))
    )


def candidates(memory):
    return {
        "free": {},
        "spatial": {"support": memory.get("support", {})},
        "rules": {"rules": memory.get("rules", {})},
        "light": {
            "rules": memory.get("rules", {}),
            "techniques": memory.get("techniques", []),
            "ranking_window": 3,
        },
        "all": memory,
    }


def select(scores):
    if len(scores) < 6:
        return {"choice": "free", "evidence": {}}
    evidence = {}
    for key in scores[0]:
        changes = [r["free"] - r[key] for r in scores]
        gain = mean(changes)
        wins = sum(v > 1e-8 for v in changes)
        losses = sum(v < -1e-8 for v in changes)
        evidence[key] = {
            "gain": gain,
            "wins": wins,
            "losses": losses,
            "eligible": key == "free" or (gain > 0.01 and wins > losses),
        }
    best = max(v["gain"] for v in evidence.values() if v["eligible"])
    choice = next(
        k for k, v in evidence.items() if v["eligible"] and v["gain"] >= best - 0.005
    )
    return {"choice": choice, "evidence": evidence}


def key(spec):
    # Ignore labels and ring ordering when detecting duplicated calibration goals.
    data = {k: v for k, v in spec.items() if k != "id"}
    if "outline" in data:
        data["outline"] = Goal(spec).shape.simplify(0).normalize().wkb_hex
    return digest(data)


def route(memory, spec, policy=None):
    options = candidates(memory)
    if policy is not None:
        require(
            policy["model"] == digest(memory), "memory changed, recalibrate the policy"
        )
        require(key(spec) not in policy["goals"], "calibration goal reused")
        scores = policy["scores"].get(family(spec), [])
        winner = select(scores)["choice"]
        return options[winner], winner
    # For a pure silhouette preserve position. A proxy may guide an explicitly
    # requested attribute, never a substitute such as circularity for shape.
    goals = spec.get("targets", {})
    if not goals:
        return options["spatial"], "spatial"
    selected = {
        "rules": {k: v for k, v in memory.get("rules", {}).items() if k in goals},
        "techniques": [t for t in memory.get("techniques", []) if t["metric"] in goals],
        "ranking_window": 3,
    }
    if "outline" in spec:
        selected.update(options["spatial"])
    return selected, "requested"


def calibrate(memory, specs, out, budget=12, seed=271):
    require(isinstance(specs, list) and specs, "empty curriculum")
    keys = set()
    shapes = []
    for spec in specs:
        g = Goal(spec)
        token = key(spec)
        require(token not in keys, "duplicate goal")
        if g.shape is not None:
            require(not any(g.shape.equals(t) for t in shapes), "duplicate outline")
            shapes.append(g.shape)
        keys.add(token)
    out.mkdir(parents=True)
    scores = defaultdict(list)
    arms = list(candidates(memory).items())
    for i, spec in enumerate(specs):
        trials = {}
        for name, model in arms[i % len(arms) :] + arms[: i % len(arms)]:
            pose.cache_clear()
            r = design(spec, budget, seed + i, model)
            trials[name] = {
                "loss": r["best"]["loss"] if r["completed"] and r["best"] else None,
                "trials": [
                    {
                        k: t[k]
                        for k in ("plan", "status", "loss", "reason", "cp_sha256")
                        if k in t
                    }
                    for t in r["trials"]
                ],
            }
        losses = {k: trials[k]["loss"] for k, _ in arms}
        if None not in losses.values():
            scores[family(spec)].append(losses)
        save(
            out / f"case-{i}.json",
            {"goal": spec, "seed": seed + i, "budget": budget, "outcomes": trials},
        )
    policy = {
        "model": digest(memory),
        "goals": sorted(keys),
        "scores": dict(scores),
        "selection": {k: select(v) for k, v in scores.items()},
    }
    save(out / "policy.json", policy)
    return policy


def evaluate(memory, policy, specs, out, budget, seed, practice=()):
    """Score new silhouettes in four arms after policy selection is frozen."""
    from shapely import Polygon

    require(isinstance(specs, list) and specs, "missing evaluation goals")
    shapes = [Polygon(r["outline"]) for r in practice]
    ids = set()
    for spec in specs:
        goal = Goal(spec)
        require(
            set(spec) == {"id", "outline"} and spec["id"] not in ids,
            "expected unique silhouette tasks",
        )
        ids.add(spec["id"])
        require(
            not any(goal.shape.equals(p) for p in shapes),
            "duplicate or practiced outline",
        )
        shapes.append(goal.shape)
        route(memory, spec, policy)
    out.mkdir(parents=True)
    save(out / "targets.json", specs)
    save(
        out / "lock.json",
        {
            "policy": digest(policy),
            "budget": budget,
            "seed": seed,
            "targets": digest(specs),
        },
    )
    full = []
    for i, g in enumerate(specs):
        active, name = route(memory, g, policy)
        record = {"id": g["id"], "seed": seed + i, "choice": name}
        arms = [
            ("before", {}),
            (
                "effects",
                {
                    "rules": memory.get("rules", {}),
                    "techniques": memory.get("techniques", []),
                },
            ),
            ("selected", active),
            ("all", memory),
        ]
        for arm, model in arms[i % 4 :] + arms[: i % 4]:
            pose.cache_clear()
            case = design(g, budget, record["seed"], model)
            record[arm] = {
                "completed": case["completed"],
                "iou": 1 - case["best"]["loss"] if case["best"] else None,
                "trials": [
                    {
                        k: t[k]
                        for k in ("plan", "status", "reason", "loss", "cp_sha256")
                        if k in t
                    }
                    for t in case["trials"]
                ],
            }
        full.append(record)
        save(out / f"case-{i}.json", record)
    pairs = [
        p
        for p in full
        if all(p[k]["completed"] and p[k]["iou"] is not None for k, _ in arms)
    ]
    summary = {
        a: {
            "iou": mean(r[a]["iou"] for r in pairs) if pairs else None,
            "better": sum(r[a]["iou"] > r["before"]["iou"] + 1e-9 for r in pairs),
            "worse": sum(r[a]["iou"] < r["before"]["iou"] - 1e-9 for r in pairs),
            "paired": len(pairs),
            "excluded": len(full) - len(pairs),
        }
        for a, _ in arms
    }
    save(out / "summary.json", summary)
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("memory", type=Path)
    p.add_argument("goals", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--budget", type=int, default=12)
    p.add_argument("--seed", type=int, default=271)
    p.add_argument(
        "--evaluate", type=Path, help="use a frozen policy on separate silhouettes"
    )
    a = p.parse_args()
    records, memory = restore(a.memory)
    if a.evaluate:
        evaluate(
            memory, load(a.evaluate), load(a.goals), a.out, a.budget, a.seed, records
        )
    else:
        calibrate(memory, load(a.goals), a.out, a.budget, a.seed)


if __name__ == "__main__":
    main()
