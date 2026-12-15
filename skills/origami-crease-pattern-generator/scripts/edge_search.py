"""Allocate paired edge fans from an ordered brief, without a crease pattern or recipe."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path

from creative_design import load, number, save, validate
from dotfold import FLAT_REV, flat_source
from field_design import SIZE, build, geometry, require

SIDES = ("left", "right", "top", "bottom")
# Same slope and corner choices for both placement rules, fixed before solving.
TRIALS = ((0, False), (0, True), (0.5, False), (0.5, True), (-0.5, False), (-0.5, True))


def constraints(spec):
    require(
        isinstance(spec, dict)
        and isinstance(spec.get("subject"), str)
        and spec["subject"].strip(),
        "provide a subject",
    )
    paper = spec["paper"]
    require(
        type(paper["sheets"]) is int
        and paper["cuts"] is False
        and paper["glue"] is False,
        "use an uncut unglued square",
    )
    graph, leaves, _, nodes = validate(spec)
    order = spec["edge_order"]
    require(
        set(order) == set(SIDES) and all(isinstance(order[s], list) for s in SIDES),
        "four ordered sides required",
    )
    names = [n for s in SIDES for n in order[s]]
    require(
        sorted(names) == sorted(leaves)
        and all(nodes[n]["priority"] == "essential" for n in names),
        "use each essential leaf exactly once",
    )
    require(
        1 < len(order["left"]) == len(order["right"]),
        "need at least two matched lateral pairs",
    )
    require(
        len(spec["body"]) == 2 and len(spec["surfaces"]) == 1,
        "two trunk lengths and one surface required",
    )
    for n in spec["body"]:
        number(n, "body length")
    for key in ("min_valley", "body_relative", "length_relative"):
        require(number(spec["gates"][key], key, False) >= 0, key)
    depths = []
    for s in SIDES:
        ds = {graph[n][0][1] for n in order[s]}
        require(len(ds) <= 1, "one depth per side required")
        d = next(iter(ds), 0)
        require(
            all(abs(nodes[n]["width"] - 2 * d) < 1e-7 for n in order[s]),
            "this construction requires width = 2 × depth",
        )
        depths.append(d)
    require(depths[0] == depths[1], "lateral pairs must share depth")
    return order, depths


def allocation(spec, method, tilt=0, trim=False):
    order, (l, r, t, b) = constraints(spec)
    require(method in ("centres", "clearance"), "unknown spacing")
    clear = []

    def line(first, second, a, b, available, length, rotate):
        # One reversing interval per shared bilateral pair or unpaired end.
        def parts(side, d):
            row = order[side]
            margins = (length - 2 * d * len(row)) / (len(row) + 1)
            for i, name in enumerate(row):
                centre = (
                    (i + 0.5) * length / len(row)
                    if method == "centres"
                    else d * (2 * i + 1) + (i + 1) * margins
                )
                mid = round(centre * 2) / 2
                theta = (
                    1 + (tilt if i == 0 else -tilt if i == len(row) - 1 else 0)
                    if rotate
                    else 1
                )
                clear.append(min(mid - d, length - mid - d))
                yield mid, [name, theta]

        low = list(parts(first, a))
        high = list(parts(second, b))
        if rotate:
            slots = [[p, x, y] for (p, x), (q, y) in zip(low, high)]
            used = 4 * a * len(slots)
        else:
            slots = [[p, x, None] for p, x in low] + [[q, None, y] for q, y in high]
            slots.sort(key=lambda row: row[0])
            used = 4 * (a * len(low) + b * len(high))
        spare = available - used - length
        require(spare >= 0, "reversing intervals consume more paper than available")
        if spare:
            slots.insert(len(slots) // 2, [length / 2, None, None])
        return slots

    w, h = spec["body"]
    x = line("top", "bottom", t, b, SIZE - l - r, w, False)
    y = line("left", "right", l, r, SIZE - t - b, h, True)
    corner = max(0, math.floor(min(clear) * 0.5)) if trim else 0
    require(not trim or corner > 0, "no free corner")
    return {
        "x": x,
        "y": y,
        "margins": [l, r, t, b],
        "body_width": w,
        "body_height": h,
        "corners": [corner, corner],
    }


def schedule(spec, budget):
    require(type(budget) is int and 1 <= budget <= len(TRIALS), "budget must be 1 to 6")
    constraints(spec)
    attempts = []
    for i, (tilt, trim) in enumerate(TRIALS[:budget]):
        for method in ("centres", "clearance"):
            rec = {
                "id": f"{method}-{i + 1:02}",
                "method": method,
                "tilt": tilt,
                "trim": trim,
            }
            try:
                d = allocation(spec, method, tilt, trim)
                rec["design"] = d
                geometry(d)
            except ValueError as exc:
                rec["rejected"] = str(exc)
            attempts.append(rec)
    return attempts


def counts(trials):
    methods = {}
    for method in ("centres", "clearance"):
        rows = [x for x in trials if x["method"] == method]
        methods[method] = {
            "attempts": len(rows),
            "distinct_cp": len({x["sha256"] for x in rows if "sha256" in x}),
            "statuses": {
                k: sum(x["status"] == k for x in rows)
                for k in sorted({x["status"] for x in rows})
            },
        }
    return methods


def run(spec, out, source, budget=4):
    from field_parts import verify
    from structure_outline import evaluate

    attempts = schedule(spec, budget)
    out.mkdir(parents=True, exist_ok=False)
    save(out / "brief.json", spec)
    save(out / "schedule.json", attempts)
    result = {
        "subject": spec["subject"],
        "flat_folder": FLAT_REV,
        "per_method": budget,
        "solver_timeout_seconds": 10,
        "input_sha256": hashlib.sha256((out / "brief.json").read_bytes()).hexdigest(),
        "schedule_sha256": hashlib.sha256(
            (out / "schedule.json").read_bytes()
        ).hexdigest(),
        "trials": [],
    }
    for a in attempts:
        folder = out / a["id"]
        rec = {"id": a["id"], "method": a["method"], "status": "unresolved"}
        if "rejected" in a:
            rec.update(status="rejected", reason=a["rejected"])
        else:
            try:
                result0 = build(a["design"], folder, source, timeout=10)
                rec.update(sha256=result0["cp_sha256"], **result0["summary"])
                checked = verify(spec, folder / "report.json")
                save(folder / "checks.json", checked)
                recognition = evaluate(folder / "candidate.cp", result0["parts"])
                save(folder / "structure.json", recognition)
                rec.update(
                    status=checked["projection_with_width"],
                    projection=checked["projection"],
                    gap=min(result0["gaps"], default=None),
                    recognition=recognition["scores"],
                )
            except subprocess.TimeoutExpired:
                rec["reason"] = "solver_timeout"
            except subprocess.CalledProcessError:
                rec["reason"] = "solver_error"
            except ValueError as exc:
                rec["reason"] = str(exc)
        result["trials"].append(rec)
    result["methods"] = counts(result["trials"])
    save(out / "summary.json", result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("brief", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--budget", type=int, choices=range(1, 7), default=4)
    p.add_argument("--flat-folder-dir", type=Path, required=True)
    args = p.parse_args()
    try:
        report = run(
            load(args.brief),
            args.out,
            flat_source(args.out.parent, args.flat_folder_dir),
            args.budget,
        )
        print(json.dumps(report["methods"], ensure_ascii=False))
    except (
        ValueError,
        OSError,
        TypeError,
        KeyError,
        OverflowError,
        RuntimeError,
    ) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
