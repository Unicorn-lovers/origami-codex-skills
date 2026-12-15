"""Repeat the four design conditions on the same input lists and solver budget."""

import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean
from time import monotonic

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from creative_design import load, save
from flap_design import design
from workshop import outcome, split, trial
from workshop_form import attempt, proposals

DATA = SKILL / "assets/practice"
CONDITIONS = ("original", "precision", "allocation", "repair")


def run(item):
    section, i, subject, dest, source = item
    for j in range(4):
        mode = CONDITIONS[(i + j) % 4]
        path = dest / section / mode / f"case-{i}"
        start = monotonic()
        if mode == "original":
            case = trial({"subject": subject}, path, source, None, 3, 12)
        elif mode == "precision":
            candidates = proposals(subject)[0][:3]
            path.mkdir(parents=True)
            rows = [
                attempt(subject, c, path / f"trial-{k}", source, 12, fine=True)
                for k, c in enumerate(candidates)
            ]
            best = max(
                (k for k, r in enumerate(rows) if r["status"] == "verified"),
                key=lambda k: outcome(rows[k]),
                default=None,
            )
            case = {
                "subject": subject,
                "trials": rows,
                "best": best,
                "status": "unresolved" if best is None else "verified",
            }
            save(path / "case.json", case)
        else:
            case = design(
                subject, path, source, budget=3, timeout=12, repair=mode == "repair"
            )
        stats = {
            "seconds": round(monotonic() - start, 3),
            "calls": len(list(path.glob("trial-*/*.fold"))),
        }
        save(path / "compute.json", stats)
        print(section, i, mode, case["status"], stats, flush=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--flat-folder-dir", type=Path, required=True)
    args = parser.parse_args()
    blind = DATA / "transfer.json"
    print("transfer SHA256", hashlib.sha256(blind.read_bytes()).hexdigest())
    public = load(DATA / "subjects.json")
    split(
        {
            "development": public["development"] + public["evaluation"],
            "evaluation": load(blind),
        }
    )
    cases = [("unseen", load(blind)), ("regression", public["evaluation"])]
    args.out.mkdir(parents=True)
    with ProcessPoolExecutor(max_workers=3) as pool:
        list(
            pool.map(
                run,
                [
                    (section, i, s, args.out, args.flat_folder_dir)
                    for section, rows in cases
                    for i, s in enumerate(rows)
                ],
            )
        )

    result = {}
    for section, subjects in cases:
        by_arm = {}
        for mode in CONDITIONS:
            rows = [
                load(args.out / section / mode / f"case-{i}" / "case.json")
                for i in range(len(subjects))
            ]
            by_arm[mode] = {
                i: r["trials"][r["best"]]
                for i, r in enumerate(rows)
                if r["best"] is not None
            }
        paired = sorted(set.intersection(*(set(r) for r in by_arm.values())))
        result[section] = {"paired_ids": paired}
        for mode, rows in by_arm.items():
            result[section][mode] = {
                "solved": len(rows),
                "paired": {
                    k: mean(rows[i][k] for i in paired) if paired else None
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
    save(args.out / "comparison.json", result)
    print(result)
