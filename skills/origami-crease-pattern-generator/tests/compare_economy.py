"""Pair equal-count and equal-time trajectories, then measure both offline.

python3 tests/compare_economy.py INPUT OUT --flat-folder-dir ROOT --seconds 10 --budget 3
Add --intent PATH for a map of titles to optional thin and allow label lists.
Wall time can exceed the cutoff. A late witness can count towards the
fixed trial budget only. Neither trajectory uses the post-hoc layer audit.
"""

import argparse
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import design_search
import economy
from creative_design import load, save
from flap_design import place, widths
from pleated_limb import candidates, match
from workshop import split

METRICS = (
    "parts",
    "iou",
    "max_layers",
    "utilization",
    "faces",
    "creases",
    "coverage",
    "concentration",
    "mean",
    "peak",
    "thin_peak",
    "fragile_peak",
)


def recap(case, timed):
    prefix = "timed_" if timed else ""
    best = case[prefix + "best"]
    rows = case["trials"]
    rows = (
        [r for r in rows if r["finished_s"] <= case["seconds"]]
        if timed
        else rows[: case["budget"]]
    )
    selected = None
    thin = []
    if best is not None:
        winner = rows[best]
        selected = {
            k: winner[k] if k in winner else winner["layer_budget"][k] for k in METRICS
        }
        thin = [
            int(p["within"])
            for p in winner["part_details"]
            if p["name"] in case["thin"]
        ]
    return {
        "name": case["subject"][1],
        "best": best,
        "pareto": case[prefix + "pareto"],
        "native_best": case.get(prefix + "native_best"),
        "attempted": len(rows),
        "verified": sum(r["status"] == "verified" for r in rows),
        "measured": sum("layer_budget" in r for r in rows),
        "designs": len({r["cp_sha256"] for r in rows if r["status"] == "verified"}),
        "planning_s": case["planning_s"],
        "last_completion_s": rows[-1]["finished_s"] if rows else None,
        "selected": selected,
        "thin": thin,
    }


def summarize(cases):
    result = {}
    for cutoff in ("equal_trials", "equal_time"):
        arms = {
            name: [recap(c, cutoff == "equal_time") for c in cases[name]]
            for name in cases
        }
        paired = [
            i
            for i in range(len(cases["adaptive"]))
            if all(rows[i]["best"] is not None for rows in arms.values())
        ]
        summary = {"paired_ids": paired}
        for name, rows in arms.items():
            thin = [v for i in paired for v in rows[i]["thin"]]
            summary[name] = {
                "rows": rows,
                "subjects_solved": sum(x["best"] is not None for x in rows),
                "attempts": sum(x["attempted"] for x in rows),
                "verified": sum(x["verified"] for x in rows),
                "measured": sum(x["measured"] for x in rows),
                "thin_hits": sum(thin),
                "thin_n": len(thin),
                "paired": {
                    k: mean(rows[i]["selected"][k] for i in paired) if paired else None
                    for k in METRICS
                },
            }
        summary["economy_minus_adaptive"] = {
            k: summary["economy"]["paired"][k] - summary["adaptive"]["paired"][k]
            if paired
            else None
            for k in METRICS
        }
        result[cutoff] = summary
    return result


def run(subjects, root, source, seconds=10, budget=3, intent=None, timeout=12):
    if intent is not None and set(intent) != {s[1] for s in subjects}:
        raise ValueError("intent titles and evaluation titles differ")
    for s in subjects:
        guide = intent[s[1]] if intent else {}
        economy._policy(s, guide.get("thin"), guide.get("allow"))
    root.mkdir(parents=True)
    cases = {"adaptive": [], "economy": []}
    for i, subject in enumerate(subjects):
        guide = intent[subject[1]] if intent else {}
        thin, allow = guide.get("thin"), guide.get("allow")
        for name in list(cases)[:: 1 if i % 2 == 0 else -1]:
            for cached in (place, widths, match, candidates):
                cached.cache_clear()
            folder = root / name / f"case-{i}"
            if name == "adaptive":
                c = design_search.plan(
                    subject,
                    folder,
                    source,
                    method="adaptive",
                    seconds=seconds,
                    budget=budget,
                    timeout=timeout,
                )
                economy.assess(c, folder, thin, allow)
            else:
                c = economy.plan(
                    subject, folder, source, budget, seconds, timeout, thin, allow
                )
            print(i, name, c["best"], c["timed_best"], len(c["trials"]), flush=True)
            cases[name].append(c)
        save(root / "comparison.json", summarize(cases))
    return summarize(cases)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--flat-folder-dir", type=Path, required=True)
    p.add_argument("--seconds", type=float, default=10)
    p.add_argument("--budget", type=int, default=3)
    p.add_argument("--timeout", type=float, default=12)
    p.add_argument("--intent", type=Path)
    a = p.parse_args()
    public = load(ROOT / "assets/practice/subjects.json")
    subjects = load(a.input)
    split(
        {
            "development": public["development"]
            + public["evaluation"]
            + load(ROOT / "assets/practice/transfer.json"),
            "evaluation": subjects,
        }
    )
    run(
        subjects,
        a.out,
        a.flat_folder_dir,
        a.seconds,
        a.budget,
        load(a.intent) if a.intent else None,
        a.timeout,
    )
