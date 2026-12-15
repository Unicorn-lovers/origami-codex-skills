"""Plan visible front/reverse colour by fold direction and trace colours to one sheet."""

from __future__ import annotations

import argparse
import json
import math
import re
from itertools import product
from pathlib import Path

from creative_design import load, save
from packet_fold import simulate
from shapely import Polygon
from two_color_faces import color_faces

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "colors"
EXAMPLES = ("boat", "mountain", "penguin", "pencil")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def masks(targets):
    require(isinstance(targets, list) and targets, "specify target regions")
    areas = []
    for region in targets:
        side = region["side"]
        require(type(side) is int and side in (0, 1), "side must be 0 or 1")
        pts = region["polygon"]
        require(
            all(
                len(p) == 2
                and all(
                    type(x) in (int, float) and math.isfinite(x) and abs(x) <= 10
                    for x in p
                )
                for p in pts
            ),
            "invalid region",
        )
        poly = Polygon(pts)
        require(poly.is_valid and poly.area > 1e-10, "invalid or empty target")
        require(
            all(poly.intersection(q).area < 1e-10 for _, q in areas),
            "overlapping target regions",
        )
        areas.append((side, poly))
    return areas


def assess(frame, areas):
    cells = [(c["front"], Polygon(c["polygon"])) for c in frame["cells"]]
    sizes = []
    for side, poly in areas:
        matched = sum(poly.intersection(q).area for k, q in cells if k == side)
        covered = sum(poly.intersection(q).area for k, q in cells)
        sizes.append(
            {
                "side": side,
                "target": poly.area,
                "match": matched,
                "opposite": max(0, covered - matched),
                "absent": max(0, poly.area - covered),
            }
        )
    score = sum(x["match"] for x in sizes) / sum(x["target"] for x in sizes)
    return {"fraction": min(score, 1.0), "regions": sizes}


def search(spec):
    # Hold every line, moving side, and step index fixed. Change packet order only.
    steps = spec["steps"]
    areas = masks(spec["targets"])
    free = spec.get("free", list(range(1, len(steps) + 1)))
    require(
        isinstance(free, list)
        and all(type(i) is int and 1 <= i <= len(steps) for i in free)
        and len(set(free)) == len(free) <= 8,
        "specify at most 8 distinct 1-based free steps",
    )
    trials = []
    for bits in product([False, True], repeat=len(free)):
        changed = dict(zip(free, bits))
        seq = [
            dict(s, under=changed.get(i, s.get("under", False)))
            for i, s in enumerate(steps, 1)
        ]
        row = {"under": [s["under"] for s in seq]}
        try:
            result = simulate(seq)
            row.update(assess(result["frames"][-1], areas))
            row["local"] = result["audit"]["interior_vertex_status"]
        except ValueError as exc:
            row.update(reason=str(exc), local="unresolved")
        trials.append(row)
    valid = [x for x in trials if x["local"] == "pass"]
    if not valid:
        return {"trials": trials, "best": None, "ties": 0}
    best = max(x["fraction"] for x in valid)
    tied = [x for x in valid if best - x["fraction"] <= 1e-9]
    choice = min(
        tied,
        key=lambda r: sum(
            t != s.get("under", False) for s, t in zip(steps, r["under"])
        ),
    )
    return {"trials": trials, "best": choice, "ties": len(tied)}


def reverse_map(m, points):
    a, b, c, d, u, v = m
    return [[a * (x - u) + c * (y - v), b * (x - u) + d * (y - v)] for x, y in points]


def frame_data(frame):
    cells = []
    for cell in frame["cells"]:
        pts, stack = cell["polygon"], cell["layers"]
        item = {"polygon": pts, "layers": len(stack), "area": Polygon(pts).area}
        for view, k in (("front", stack[-1]), ("back", stack[0])):
            item[view] = cell[view]
            item[view + "_source"] = reverse_map(frame["faces"][k]["matrix"], pts)
        cells.append(item)
    return {"cells": cells, "max_layers": frame["max_layers"]}


def packet(spec, opt=None):
    steps = spec["steps"]
    title = spec["title"]
    palette = spec["palette"]
    require(
        isinstance(title, str)
        and title.strip()
        and isinstance(palette, list)
        and len(palette) == 2
        and all(re.fullmatch(r"#[0-9a-fA-F]{6}", x) for x in palette),
        "title and two hex colours required",
    )
    notes = list(spec.get("instructions", [""] * len(steps)))
    require(
        len(notes) == len(steps) and all(isinstance(x, str) for x in notes),
        "one caption per step",
    )
    if opt is not None:
        require(opt["best"] is not None, "no locally verified direction set")
        best = opt["best"]["under"]
        if any(s.get("under", False) != b for s, b in zip(steps, best)):
            # Discard captions referring to a different fold or a different visible colour.
            notes = [""] * len(steps)
            steps = [dict(s, under=b) for s, b in zip(steps, best)]
    result = simulate(steps)
    require(
        result["audit"]["interior_vertex_status"] == "pass",
        "decimal crease pattern unresolved",
    )
    return {
        "title": title,
        "palette": palette,
        "steps": steps,
        "notes": notes,
        "frames": [frame_data(f) for f in result["frames"]],
        "cp": result["cp"],
    }


def state_data(path, title):
    state = load(path)
    item = color_faces(state)
    bounds = list(zip(*state["fold"]["V"]))
    scale = max(max(v) - min(v) for v in bounds)

    def normalize(p):
        return [[(q[i] - min(bounds[i])) / scale for i in range(2)] for q in p]

    cells = item["cells"]
    for c in cells:
        c["area"] /= scale**2
        for key in ("front_source", "back_source", "polygon"):
            c[key] = normalize(c[key])
    return {
        "title": title,
        "palette": ["#ffefcd", "#245e64"],
        "steps": [],
        "frames": [{"cells": cells, "max_layers": item["summary"]["max_layers"]}],
        "cp": None,
        "notes": [],
    }


def variations(model):
    # A single altered fold can change several zones on the same outline.
    seq = model["steps"]
    other = []
    for i in range(len(seq)):
        alt = seq.copy()
        alt[i] = dict(seq[i], under=not seq[i].get("under", False))
        try:
            result = simulate(alt)
            require(result["audit"]["interior_vertex_status"] == "pass", "local")
            other.append(
                {"frame": frame_data(result["frames"][-1]), "cp": result["cp"]}
            )
        except ValueError:
            other.append(None)
    return other


def render(models):
    models = [dict(item, alternatives=variations(item)) for item in models]
    page = (ASSETS / "viewer.html").read_text(encoding="utf-8")
    require(page.count("/*INPUT*/null") == 1, "missing data marker")
    return page.replace(
        "/*INPUT*/null",
        json.dumps(
            models, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).replace("<", r"\u003c"),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--spec", type=Path, action="append")
    p.add_argument("--state", type=Path, action="append")
    p.add_argument("--search", action="store_true")
    args = p.parse_args()
    try:
        files = args.spec or (
            [] if args.state else [ASSETS / (n + ".json") for n in EXAMPLES]
        )
        require(files or not args.search, "search requires folding steps")
        models = []
        outputs = []
        for i, path in enumerate(files, 1):
            spec = load(path)
            opt = search(spec) if args.search else None
            if opt is not None:
                outputs.append((f"search-{i:02}.json", opt))
            if opt and opt["best"] is None:
                continue
            models.append(packet(spec, opt))
            selected = models[-1]
            outputs.append((f"pattern-{i:02}.cp", selected["cp"]))
            outputs.append(
                (
                    f"folds-{i:02}.json",
                    dict(spec, steps=selected["steps"], instructions=selected["notes"]),
                )
            )
        for i, path in enumerate(args.state or [], 1):
            models.append(state_data(path, f"平坦状態 {i}"))
        args.out.mkdir(parents=True, exist_ok=False)
        for name, data in outputs:
            if name.endswith(".cp"):
                (args.out / name).write_text(data, encoding="utf-8")
            else:
                save(args.out / name, data)
        require(models, "no locally verified candidate; see search records")
        (args.out / "index.html").write_text(render(models), encoding="utf-8")
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
