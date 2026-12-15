"""Re-read each candidate's files and render an offline comparison, including unresolved trials."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import precedent
from aesthetic import compare
from creative_design import load, save
from dotfold import FLAT_REV, flat_source
from edge_layers import check_layers
from edge_search import counts, run, schedule
from field_design import require
from field_parts import _matches, verify
from structure_outline import evaluate

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
DEMO = ("stag", "turtle", "spider", "newt")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(folder):
    spec = load(folder / "brief.json")
    summary = load(folder / "summary.json")
    for src, key in (("brief", "input_sha256"), ("schedule", "schedule_sha256")):
        require(sha(folder / (src + ".json")) == summary[key], "changed " + src)
    require(
        summary["flat_folder"] == FLAT_REV and spec["subject"] == summary["subject"],
        "source or subject mismatch",
    )
    slots = schedule(spec, summary["per_method"])
    require(slots == load(folder / "schedule.json"), "schedule mismatch")
    records = summary["trials"]
    require(
        [s["id"] for s in slots] == [r["id"] for r in records],
        "missing or reordered trials",
    )
    require(counts(records) == summary["methods"], "changed method counts")
    require(summary["solver_timeout_seconds"] == 10, "changed solver limit")
    verified = []
    for slot, row in zip(slots, records):
        name = slot["id"]
        dest = folder / name
        require(slot["method"] == row["method"], "wrong method")
        item = dict(row)
        if "rejected" in slot:
            require(
                row["status"] == "rejected" and row["reason"] == slot["rejected"],
                "rejection mismatch",
            )
        elif not (dest / "report.json").exists():
            require(
                row["status"] == "unresolved"
                and row.get("reason")
                and "sha256" not in row,
                "missing report",
            )
        else:
            r = load(dest / "report.json")
            require(
                r["design"] == slot["design"] and r["flat_folder"] == FLAT_REV,
                "different allocation or solver",
            )
            require(
                sha(dest / "candidate.cp") == row["sha256"] == r["cp_sha256"],
                "different CP",
            )
            test = verify(spec, dest / "report.json")
            require(
                _matches(test, load(dest / "checks.json"))
                and test["projection_with_width"] == row["status"],
                "part verification changed",
            )
            if row["status"] == "pass":
                require(
                    test["geometry_check"]["status"] == "pass",
                    "missing CP-to-state check",
                )
            layers = check_layers(load(dest / "state.json"))
            require(
                layers["max_layers"] == row["max_layers"]
                and layers["faces"] == row["faces"]
                and abs(layers["layer_weighted_area"] - 160000) < 1e-6,
                "layer measurement mismatch",
            )
            item["layers"] = layers
            recognition = evaluate(dest / "candidate.cp", r["parts"])
            expected = json.loads(json.dumps(recognition, allow_nan=False))
            require(
                _matches(expected, load(dest / "structure.json"))
                and expected["scores"] == row["recognition"],
                "different detections",
            )
            require(
                row["gap"] == min(r["gaps"], default=None)
                and row["projection"] == test["projection"]
                and all(item[k] == v for k, v in r["summary"].items()),
                "different measurements",
            )
            item.update(
                cp=(dest / "candidate.cp").read_text(),
                outline=r["outline"],
                parts_data=r["parts"],
                sign=test["part_checks"].get("horizontal_sign") or 1,
                body=r["body"],
                errors=test["part_checks"]["issues"],
            )
        verified.append(item)
    return {
        "subject": spec["subject"],
        "edge_order": spec["edge_order"],
        "trials": verified,
        "budget": summary["per_method"],
        "timeout": summary["solver_timeout_seconds"],
    }


def visual_pair(subject, a, b):
    """Compare the first untrimmed and trimmed forms keeping every projected tip fixed."""
    pair = {"subject": subject, "outline": {}}
    anchors = []
    for key, x in zip(("a", "b"), (a, b)):
        ring = x["outline"]
        mid = [(min(z) + max(z)) / 2 for z in zip(*ring)]

        def pt(p, mid=mid, x=x):
            return [(p[0] - mid[0]) * x["sign"], mid[1] - p[1]]

        contour = [pt(p) for p in ring]
        axes = {}
        for name, v in x["parts_data"].items():
            part = v["folded"]
            axes[name] = [pt(part["foot"]), pt(part["tip"])]
        anchors.append(axes)
        pair[key] = {"front": axes}
        pair["outline"][key] = {"front": contour}
    require(
        anchors[0].keys() == anchors[1].keys()
        and all(
            math.dist(anchors[0][k][1], anchors[1][k][1]) < 1e-6 for k in anchors[0]
        ),
        "control tips changed",
    )
    require(not compare(pair)["same_drawing"]["front"], "identical outlines")
    return pair


def assemble(folders, out):
    data = [checked(path) for path in folders]
    require(
        data and len({d["subject"] for d in data}) == len(data),
        "supply distinct subjects",
    )
    out.mkdir(parents=True, exist_ok=False)
    save(
        out / "layers.json",
        [
            {
                "subject": d["subject"],
                "trials": {r["id"]: r["layers"] for r in d["trials"] if "layers" in r},
            }
            for d in data
        ],
    )
    records = precedent.load()
    transfer = {k: precedent.check(records, k) for k in precedent.SPLITS}
    save(out / "transfer.json", transfer)
    for i, case in enumerate(data, 1):
        by = {t["id"]: t for t in case["trials"] if t["status"] == "pass"}
        if "centres-01" in by and "centres-02" in by:
            pair = visual_pair(case["subject"], by["centres-01"], by["centres-02"])
            save(out / "pairs" / f"{i:02}.json", pair)
    payload = {
        "cases": data,
        "records": records,
        "transfer": transfer,
        "recorder": (ASSETS / "precedents" / "observe.html").read_text(
            encoding="utf-8"
        ),
    }
    page = (ASSETS / "field" / "review-template.html").read_text(encoding="utf-8")
    require(page.count("/*PAYLOAD*/null") == 1, "missing data slot in template")
    raw = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    (out / "index.html").write_text(
        page.replace("/*PAYLOAD*/null", raw.replace("<", r"\u003c")), encoding="utf-8"
    )


def fingerprint(root):
    files = sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and p.name != ".DS_Store" and p != root / "manifest.json"
    )
    return {p.relative_to(root).as_posix(): sha(p) for p in files}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="task", required=True)
    launch = sub.add_parser("run")
    launch.add_argument("out", type=Path)
    launch.add_argument("--budget", type=int, choices=range(1, 7), default=4)
    launch.add_argument("--brief", type=Path, action="append")
    launch.add_argument("--flat-folder-dir", type=Path, required=True)
    v = sub.add_parser("review")
    v.add_argument("out", type=Path)
    v.add_argument("folders", nargs="+", type=Path)
    v = sub.add_parser("verify")
    v.add_argument("out", type=Path)
    v.add_argument("--sha256", help="expected SHA-256 of manifest.json")
    args = p.parse_args()
    try:
        if args.task == "verify":
            if args.sha256:
                require(
                    sha(args.out / "manifest.json") == args.sha256,
                    "manifest digest mismatch",
                )
            index = load(args.out / "manifest.json")
            n = index["subjects"]
            require(
                type(n) is int
                and n > 0
                and n == len(list(args.out.glob("case-*/summary.json"))),
                "wrong subject count",
            )
            require(
                fingerprint(args.out) == index["files"],
                "files added, removed or changed",
            )
            for i in range(index["subjects"]):
                checked(args.out / f"case-{i + 1:02}")
            print("OK", sha(args.out / "manifest.json"))
        elif args.task == "review":
            assemble(args.folders, args.out)
        else:
            src = flat_source(args.out.parent, args.flat_folder_dir)
            specs = [
                load(f)
                for f in args.brief
                or [ASSETS / "examples" / f"field-{key}.json" for key in DEMO]
            ]
            for spec in specs:
                schedule(spec, args.budget)
            require(
                len({s["subject"] for s in specs}) == len(specs),
                "supply distinct subjects",
            )
            args.out.mkdir(parents=True, exist_ok=False)
            folders = []
            for i, spec in enumerate(specs, 1):
                folder = args.out / f"case-{i:02}"
                folders.append(folder)
                print(
                    spec["subject"],
                    run(spec, folder, src, args.budget)["methods"],
                    flush=True,
                )
            assemble(folders, args.out / "review")
            save(
                args.out / "manifest.json",
                {"subjects": len(folders), "files": fingerprint(args.out)},
            )
            print(sha(args.out / "manifest.json"))
    except (ValueError, KeyError, IndexError, RuntimeError, TypeError, OSError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
