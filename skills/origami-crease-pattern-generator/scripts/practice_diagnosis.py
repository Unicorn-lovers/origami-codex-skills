"""Replay a previous matched experiment, isolate rules, paired turns and ranking pressure."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean

from creative_design import load, save
from packet_fold import require
from practice_geometry import pose, program
from practice_learning import forecast
from practice_search import Goal, design, digest, restore


def rule_check(trials, goal, memory):
    """Predict on the earlier unguided arm, including moves the rules would avoid."""
    groups = defaultdict(list)
    for t in trials:
        if t["status"] != "pass":
            continue
        plan = program(t["plan"])
        before = pose(plan[:-1])[2]
        after = pose(plan)[2]
        guess = forecast(memory, before, plan[-1])
        for k, v in guess.items():
            groups[k].append((abs(before[k] - after[k]), abs(v - after[k])))
        if guess:
            estimate = mean(goal.errors({**before, **guess}, goal.proxy).values())
            actual = mean(goal.errors(after, goal.proxy).values())
            groups["proxy"].append((estimate, actual, t["loss"]))
    return groups


def concordance(rows, a, b):
    pairs = [
        (r[a] - s[a]) * (r[b] - s[b])
        for i, r in enumerate(rows)
        for s in rows[:i]
        if abs(r[a] - s[a]) > 1e-9 and abs(r[b] - s[b]) > 1e-9
    ]
    return {"n": len(pairs), "agree": sum(v > 0 for v in pairs)}


def run(folder):
    record = load(folder / "comparison/comparison.json")
    _, memory = restore(folder / "practice")
    require(
        record["basis"] == "paired_packet_search"
        and record["memory_digest"]
        == digest(load(folder / "practice/practice.json")["records"])
        and record["target_digest"] == digest(record["targets"]),
        "inconsistent experiment",
    )
    rules = {"rules": memory["rules"]}
    moves = {"techniques": memory["techniques"]}
    arms = {
        "before": {},
        "rules": rules,
        "pairs": moves,
        "effects": {**rules, **moves},
        "three": {**rules, **moves, "ranking_window": 3},
        "spatial": {"support": memory["support"]},
        "after": memory,
    }
    result = []
    for spec, ref in zip(record["targets"], record["pairs"], strict=True):
        require(spec["id"] == ref["id"], "inconsistent target order")
        details = {}
        for key, model in arms.items():
            pose.cache_clear()
            case = design(
                spec, record["budget"], ref["seed"], model, seconds=record["seconds"]
            )
            loss = case["best"]["loss"] if case["best"] else None
            if key in ("before", "effects", "after", "spatial"):
                require(
                    (
                        ref[key]["loss"] == loss
                        or (
                            isinstance(loss, (int, float))
                            and isinstance(ref[key]["loss"], (int, float))
                            and abs(ref[key]["loss"] - loss) < 1e-8
                        )
                    )
                    and [program(t["plan"]) for t in case["trials"]]
                    == [program(t["plan"]) for t in ref[key]["trials"]],
                    "different trial from archive",
                )
            details[key] = {
                "loss": loss,
                "completed": case["completed"],
                "attempts": len(case["trials"]),
                "unique_starts": len({t["plan"][0] for t in case["trials"]}),
                "moves": sum(t["edit"] == "transfer" for t in case["trials"]),
                "plans": [
                    {
                        k: t[k]
                        for k in (
                            "plan",
                            "cp_sha256",
                            "loss",
                            "edit",
                            "status",
                            "reason",
                        )
                        if k in t
                    }
                    for t in case["trials"]
                ],
            }
        audit = rule_check(ref["before"]["trials"], Goal(spec), memory)
        proxy = audit.pop("proxy", [])
        result.append(
            {
                "id": ref["id"],
                "seed": ref["seed"],
                "conditions": details,
                "predicted_vs_proxy": concordance(proxy, 0, 1),
                "actual_proxy_vs_target": concordance(proxy, 1, 2),
                "one_step": {
                    k: {
                        "n": len(v),
                        "persistence": sum(x for x, y in v),
                        "prediction": sum(y for x, y in v),
                    }
                    for k, v in audit.items()
                },
            }
        )
    return {
        "experiment": digest(record),
        "budget": record["budget"],
        "seconds": record["seconds"],
        "pairs": result,
    }


def summarize(runs):
    groups = [
        g
        for r in runs
        for g in r["pairs"]
        if all(
            c["completed"] and c["loss"] is not None for c in g["conditions"].values()
        )
    ]
    require(groups, "no complete experiment")
    summary = {
        "blocks": len(groups),
        "excluded": sum(len(r["pairs"]) for r in runs) - len(groups),
        "arms": {},
    }
    for k in groups[0]["conditions"]:
        rows = [g["conditions"][k] for g in groups]
        summary["arms"][k] = {
            "mean_loss": mean(r["loss"] for r in rows),
            "mean_starts": mean(r["unique_starts"] for r in rows),
            "transfers": sum(r["moves"] for r in rows),
        }
    for key in ("predicted_vs_proxy", "actual_proxy_vs_target"):
        summary[key] = {
            field: sum(g[key][field] for g in groups) for field in ("n", "agree")
        }
    summary["one_step"] = {}
    for k in sorted({k for g in groups for k in g["one_step"]}):
        entries = [g["one_step"][k] for g in groups if k in g["one_step"]]
        n = sum(r["n"] for r in entries)
        summary["one_step"][k] = {
            "n": n,
            **{
                field: sum(r[field] for r in entries) / n
                for field in ("persistence", "prediction")
            },
        }
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folders", type=Path, nargs="+")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.out.mkdir(parents=True)
    runs = []
    for i, path in enumerate(args.folders):
        result = run(path)
        runs.append(result)
        save(args.out / f"run-{i}.json", result)
    save(args.out / "summary.json", summarize(runs))


if __name__ == "__main__":
    main()
