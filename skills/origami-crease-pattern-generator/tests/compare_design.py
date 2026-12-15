"""Paired comparisons with fixed trial and elapsed-time cutoffs, cold planner caches."""

import argparse
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from creative_design import load, save
from design_search import plan
from flap_design import place, widths
from pleated_limb import candidates, match
from workshop import split


def recap(data, timed):
    k = "timed_best" if timed else "best"
    rows = []
    for c in data:
        i = c[k]
        trials = (
            [x for x in c["trials"] if x["finished_s"] <= c["seconds"]]
            if timed
            else c["trials"][: c["budget"]]
        )
        best = c["trials"][i] if i is not None else None
        first = next((x for x in trials if x["status"] == "verified"), None)
        rows.append(
            {
                "name": c["subject"][1],
                "best": i,
                "attempted": len(trials),
                "verified": sum(x["status"] == "verified" for x in trials),
                "last_completion_s": trials[-1]["finished_s"] if trials else None,
                "designs": len(
                    {x["cp_sha256"] for x in trials if x["status"] == "verified"}
                ),
                "repair_gain": None
                if not best or not best.get("repair")
                else best["parts"] - first["parts"],
                "selected": None
                if not best
                else {
                    k: best[k]
                    for k in (
                        "parts",
                        "iou",
                        "max_layers",
                        "faces",
                        "creases",
                        "utilization",
                    )
                },
                "thin": [int(x["within"]) for x in best["part_details"] if x["slender"]]
                if best
                else [],
            }
        )
    return rows


def summarize(cases):
    summary = {}
    for key in ("equal_trials", "equal_time"):
        arms = {name: recap(rows, key == "equal_time") for name, rows in cases.items()}
        paired = [
            i
            for i in range(len(cases["previous"]))
            if all(a[i]["best"] is not None for a in arms.values())
        ]
        result = {"paired_ids": paired}
        for m, rows in arms.items():
            thin = [v for i in paired for v in rows[i]["thin"]]
            result[m] = {
                "rows": rows,
                "subjects_solved": sum(r["best"] is not None for r in rows),
                "attempts": sum(r["attempted"] for r in rows),
                "verified": sum(r["verified"] for r in rows),
                "thin_hits": sum(thin),
                "thin_n": len(thin),
                "paired": {
                    k: mean(rows[i]["selected"][k] for i in paired) if paired else None
                    for k in (
                        "parts",
                        "iou",
                        "max_layers",
                        "utilization",
                        "faces",
                        "creases",
                    )
                },
            }
        summary[key] = result
    return summary


def run(subjects, root, source, seconds, budget):
    root.mkdir(parents=True)
    cases = {"previous": [], "adaptive": []}
    for i, s in enumerate(subjects):
        for name in list(cases)[:: 1 if i % 2 == 0 else -1]:
            for cached in (place, widths, match, candidates):
                cached.cache_clear()
            c = plan(
                s,
                root / name / f"case-{i}",
                source,
                method=name,
                seconds=seconds,
                budget=budget,
            )
            print(i, name, c["best"], c["timed_best"], len(c["trials"]), flush=True)
            cases[name].append(c)
    save(root / "comparison.json", summarize(cases))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--flat-folder-dir", type=Path, required=True)
    p.add_argument("--seconds", type=float, default=8)
    p.add_argument("--budget", type=int, default=3)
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
    run(subjects, a.out, a.flat_folder_dir, a.seconds, a.budget)
