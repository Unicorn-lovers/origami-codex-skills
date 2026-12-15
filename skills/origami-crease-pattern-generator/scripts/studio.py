"""Grow and test a local memory of reversible design experiments."""

import argparse
from pathlib import Path
from statistics import mean

from creative_design import load, save
from packet_fold import require
from practice_geometry import lookahead, pose, program, replay
from practice_notes import suggestions
from practice_search import Goal, design, digest, explore, refit, restore


def export(folder, row):
    case, cp = replay(program(row["plan"]))
    require(case["cp_sha256"] == row["cp_sha256"], "inconsistent CP")
    (folder / "candidate.cp").write_text(cp, encoding="utf-8")
    save(folder / "steps.json", case["steps"])


def practice(out, count, seed, resume=None, imports=()):
    previous, old = restore(resume) if resume else ([], {})
    return update(out, count, seed, previous, imports, old)


def update(out, count, seed, previous, imports, old):
    rows, log = explore(count, seed, previous, imports, old)
    knowledge = refit(rows)
    out.mkdir(parents=True, exist_ok=False)
    save(
        out / "practice.json",
        {
            "basis": "simulated",
            "seed": seed,
            "requested_new": count,
            "prior": digest(previous),
            "records": rows,
            "digest": digest(rows),
            "attempts": log,
            "new": sum(
                r["edit"] != "import" and r["status"] == "accepted" for r in log
            ),
        },
    )
    save(out / "memory.json", knowledge)
    (out / "suggestions.md").write_text(suggestions(knowledge), encoding="utf-8")

    # Keep one representative from an underexplored part of the archive.
    def nearest(row):
        here = row["states"][-1]
        return min(
            (
                sum(
                    abs(here[k] - other["states"][-1][k])
                    for k in ("width", "height", "reverse", "symmetry", "compactness")
                )
                for other in rows
                if other is not row
            ),
            default=0,
        )

    representative = max(rows[:500], key=nearest)
    export(out, representative)
    save(
        out / "discovery.json",
        {
            "plan": representative["plan"],
            "cp_sha256": representative["cp_sha256"],
            "distance_to_nearest": nearest(representative),
        },
    )
    return knowledge


def comparison(targets, records, memory, budget, seed, seconds):
    require(isinstance(targets, list) and targets, "missing targets")
    known = {r["cp_sha256"] for r in records}
    old = [pose(program(r["plan"]))[3] for r in records]
    ids = set()
    forms = []
    for t in targets:
        g = Goal(t)
        require(
            isinstance(t.get("id"), str) and t["id"] and t["id"] not in ids,
            "expected unique ids",
        )
        ids.add(t["id"])
        require(
            g.shape is not None and not any(g.shape.equals(p) for p in old + forms),
            "missing, repeated or practiced outline",
        )
        forms.append(g.shape)
    conditions = {
        "before": None,
        "effects": {"rules": memory["rules"], "techniques": memory["techniques"]},
        "spatial": {"support": memory.get("support", {})},
        "after": memory,
    }
    arms = list(conditions)
    pairs = []
    for i, t in enumerate(targets):
        pair = {"id": t["id"], "seed": seed + i}
        offset = i % len(arms)
        for arm in arms[offset:] + arms[:offset]:
            pose.cache_clear()
            report = design(t, budget, seed + i, conditions[arm], seconds=seconds)
            winners = report["best"]
            pair[arm] = {
                "completed": report["completed"],
                "attempted": len(report["trials"]),
                "elapsed": report["elapsed"],
                "passed": sum(e["status"] == "pass" for e in report["trials"]),
                "reused_cp": sum(e.get("cp_sha256") in known for e in report["trials"]),
                "new_forecasts": sum(
                    bool(e.get("predicted")) for e in report["trials"]
                ),
                "spatial_forecasts": sum(
                    bool(e.get("support_prediction")) for e in report["trials"]
                ),
                "transfers": sum(e["edit"] == "transfer" for e in report["trials"]),
                "loss": winners["loss"] if winners else None,
                "winning_plan": winners["plan"] if winners else None,
                "trials": [
                    {
                        k: v
                        for k, v in e.items()
                        if k not in ("steps", "outline", "states")
                    }
                    for e in report["trials"]
                ],
            }
        a, b = pair["before"], pair["after"]
        pair["delta"] = (
            a["loss"] - b["loss"]
            if all(
                pair[arm]["completed"] and pair[arm]["loss"] is not None for arm in arms
            )
            else None
        )
        pairs.append(pair)
    differences = [p["delta"] for p in pairs if p["delta"] is not None]
    summary = {
        "pairs": len(pairs),
        "unpaired": len(pairs) - len(differences),
        "better": sum(d > 1e-9 for d in differences),
        "worse": sum(d < -1e-9 for d in differences),
        "tied": sum(abs(d) <= 1e-9 for d in differences),
        "gain": mean(differences) if differences else None,
    }
    for arm in arms:
        summary[arm] = (
            mean(p[arm]["loss"] for p in pairs if p["delta"] is not None)
            if differences
            else None
        )
    return {
        "basis": "paired_packet_search",
        "memory_digest": digest(records),
        "target_digest": digest(targets),
        "targets": targets,
        "budget": budget,
        "seconds": seconds,
        "seed": seed,
        "summary": summary,
        "pairs": pairs,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="mode", required=True)
    trial = commands.add_parser("practice")
    trial.add_argument("out", type=Path)
    trial.add_argument("--count", type=int, default=100)
    trial.add_argument("--seed", type=int, default=42)
    trial.add_argument("--resume", type=Path)
    trial.add_argument("--include", action="append", type=Path, default=[])
    look = commands.add_parser("lookahead")
    look.add_argument("sequence", type=Path)
    look.add_argument("out", type=Path)
    solve = commands.add_parser("design")
    solve.add_argument(
        "--learn",
        action="store_true",
        help="replay trials and build a new memory next to this design",
    )
    group = solve.add_mutually_exclusive_group()
    group.add_argument("--policy", type=Path)
    group.add_argument("--all-guidance", action="store_true")
    solve.add_argument("--taste", type=Path)
    solve.add_argument("--material", type=Path)
    compare = commands.add_parser("compare")
    for command in (solve, compare):
        command.add_argument("spec", type=Path)
        command.add_argument("out", type=Path)
        command.add_argument("--memory", required=command == compare, type=Path)
        command.add_argument("--seed", type=int, default=17)
        command.add_argument("--budget", type=int, default=16)
        command.add_argument("--seconds", type=float, default=60)
    a = p.parse_args()
    try:
        require(not a.out.exists(), "use a fresh output folder")
        if a.mode == "practice":
            practice(a.out, a.count, a.seed, a.resume, a.include)
        elif a.mode == "lookahead":
            report, _ = lookahead(load(a.sequence))
            a.out.mkdir(parents=True)
            save(a.out / "lookahead.json", report)
            export(a.out, report["original"])
        else:
            spec = load(a.spec)
            records, knowledge = restore(a.memory) if a.memory else ([], {})
            if a.mode == "compare":
                report = comparison(
                    spec, records, knowledge, a.budget, a.seed, a.seconds
                )
                a.out.mkdir(parents=True)
                save(a.out / "comparison.json", report)
            else:
                from practice_policy import route

                require(not a.policy or a.memory, "policy needs its training memory")
                active, selection = (
                    (knowledge, "all")
                    if a.all_guidance
                    else route(knowledge, spec, load(a.policy) if a.policy else None)
                )
                report = design(
                    spec,
                    a.budget,
                    a.seed,
                    active,
                    load(a.taste) if a.taste else None,
                    load(a.material) if a.material else None,
                    a.seconds,
                )
                report["guidance"] = selection if a.memory else "free"
                report["memory_digest"] = digest(records)
                a.out.mkdir(parents=True)
                save(a.out / "design.json", report)
                if report["best"]:
                    export(a.out, report["best"])
                if a.learn and any(row["status"] == "pass" for row in report["trials"]):
                    update(a.out / "next", 0, a.seed, records, [a.out], knowledge)
        print(a.out)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
