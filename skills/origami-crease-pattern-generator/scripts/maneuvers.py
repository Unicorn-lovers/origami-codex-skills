"""Explore flat layer operations and check faceted 3D finishes on one square."""

import argparse
import math
import subprocess
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from creative_design import load, save
from creative_exact import parse_exact
from dotfold import FLAT_REV, flat_source
from edge_layers import check_layers
from field_design import Graph, solve
from maneuver_flat import (
    DIAGONAL,
    HALF,
    QUARTER,
    accordion,
    layers,
    reverse,
    selective,
    sink,
    split_corner,
    squash,
    twist,
)
from packet_fold import (
    MAX_FACES,
    MAX_STEPS,
    Face,
    area,
    coords,
    crease_pattern,
    divide,
    point,
    require,
    snapshot,
    turn,
)
from practice_geometry import SHEET
from shapely import Polygon, union_all
from shapely.errors import GEOSException


def examples():
    square = [DIAGONAL, QUARTER, {"op": "squash"}]
    recipes = {
        "selective": [
            DIAGONAL,
            {"a": [0.25, 0], "b": [0, 0.5], "p": [0, 0], "faces": [1]},
        ],
        "inside": [DIAGONAL, {"op": "inside", "depth": 0.375}],
        "outside": [DIAGONAL, {"op": "outside", "depth": 0.375}],
        "squash": square,
        "sink": [*square, {"op": "sink", "depth": 0.125}],
        "twist": [{"op": "twist", "size": 0.25, "slope": 0.5}],
        "accordion": [{"op": "accordion", "count": 4, "width": 0.125}],
        "split": [DIAGONAL, {"op": "split", "narrow": 0.25, "wide": 0.5}],
        "bulge": [HALF, {"op": "bulge", "span": [0.125, 0.875], "degrees": 45}],
        "curve": [DIAGONAL, {"op": "curve", "degrees": 60}],
    }
    return {k: deepcopy(v) for k, v in recipes.items()}


def shape3d(faces, step):
    """An arch made of isometric strips, or opposed arches with flat, closed margins."""
    bulge = step["op"] == "bulge"
    if bulge:
        require(faces == turn(SHEET, HALF), "a bulge needs the two aligned half sheets")
    n = step.get("strips", 12)
    deg = step.get("degrees", 45)
    require(type(n) is int and 2 <= n <= 48 and n % 2 == 0, "use 2..48 even strips")
    require(
        type(deg) in (float, int) and 0 < deg < 90,
        "expected 0 to 90 degrees (exclusive)",
    )
    l, r = point(step.get("span", [0.125, 0.875] if bulge else [0, 1]))
    require(0 <= l < r <= 1, "invalid bend span")
    xs = [x for f in faces for x, _ in f.pose()]
    a, b = min(xs), max(xs)
    left, right = a + (b - a) * l, a + (b - a) * r
    cuts = [left + (right - left) * k / n for k in range(n + 1)]
    # Positive projected slopes in x. The z increments cancel in mirrored pairs.
    angles = [math.radians(deg) * (1 - 2 * i / (n - 1)) for i in range(n)]
    if left > a:
        cuts.insert(0, a)
        angles.insert(0, 0)
    if right < b:
        cuts.append(b)
        angles.append(0)
    x, z = float(a), 0.0
    patches = []
    extent = []
    shared = {}
    material = error = 0.0
    for lo, hi, theta in zip(cuts, cuts[1:], angles):
        ct, st = math.cos(theta), math.sin(theta)
        for i, f in enumerate(faces):
            _, p = divide(f, (1, 0), lo)
            if len(p) < 3:
                continue
            q, _ = divide(Face(p, f.matrix, f.front), (1, 0), hi)
            if len(q) < 3:
                continue
            view = Face(q, f.matrix, f.front).pose()
            sign = -1 if bulge and i == 0 else 1
            xyz = [
                [x + float(u - lo) * ct, float(v), sign * (z + float(u - lo) * st)]
                for u, v in view
            ]
            for src, dst in zip(q, xyz):
                error = max(error, math.dist(dst, shared.setdefault(src, dst)))
            for j, k in combinations(range(len(q)), 2):
                error = max(
                    error, abs(math.dist(xyz[j], xyz[k]) - math.dist(q[j], q[k]))
                )
            patches.append(
                {
                    "face": i,
                    "paper": coords(q),
                    "xyz": xyz,
                    "tilt_deg": math.degrees(theta) * sign,
                }
            )
            extent.extend(v[2] for v in xyz)
            material += area(q)
        x += float(hi - lo) * ct
        z += float(hi - lo) * st
    require(
        abs(z) < 1e-9 and error < 1e-9 and abs(material - 1) < 1e-9,
        "incompatible strip geometry",
    )
    height = max(extent) - min(extent)
    return {
        "status": "isometric_patches",
        "patches": patches,
        "max_error": error,
        "width": x - float(a),
        "depth": height,
        "opening": height if bulge else 0.0,
        "area": material,
        "collision": "unknown",
        "motion": "unknown",
    }


def metrics(frame, pose):
    pieces = [Polygon(c["polygon"]) for c in frame["cells"]]
    shape = union_all(pieces, grid_size=1e-11)
    require(shape.geom_type == "Polygon", "ambiguous outline")
    rev = sum(p.area * c["front"] for p, c in zip(pieces, frame["cells"]))
    x, y, u, v = shape.bounds
    return {
        "width": u - x,
        "height": v - y,
        "area": shape.area,
        "max_layers": frame["max_layers"],
        "reverse": rev / shape.area,
        "concavity": 1 - shape.area / shape.convex_hull.area,
        "depth": pose["depth"] if pose else 0.0,
        "opening": pose["opening"] if pose else 0.0,
        "view_width": pose["width"] if pose else u - x,
    }


def _advance(faces, step):
    require(isinstance(step, dict), "expected a maneuver")
    if "op" not in step:
        return (selective(faces, step) if "faces" in step else turn(faces, step)), None
    op = step["op"]
    options = {
        "inside": {"depth", "tilt"},
        "outside": {"depth", "tilt"},
        "squash": {"invert"},
        "sink": {"depth"},
        "twist": {"size", "slope"},
        "split": {"narrow", "wide"},
        "accordion": {"count", "width"},
        "bulge": {"degrees", "strips", "span"},
        "curve": {"degrees", "strips", "span"},
    }
    require(
        isinstance(op, str) and op in options and set(step) - {"op"} <= options[op],
        "unknown maneuver or parameter",
    )
    if op in ("curve", "bulge"):
        return faces, shape3d(faces, step)
    if op in ("inside", "outside"):
        return reverse(
            faces,
            step.get("depth", 0.375),
            op == "inside",
            step.get("tilt", 0 if op == "inside" else -2),
        ), None
    if op == "squash":
        return squash(faces, step), None
    if op == "sink":
        return sink(faces, step.get("depth", 0.125)), None
    if op == "twist":
        return twist(faces, step.get("size", 0.25), step.get("slope", 0.5)), None
    if op == "split":
        return split_corner(
            faces, step.get("narrow", 0.25), step.get("wide", 0.5)
        ), None
    return accordion(faces, step.get("count", 4), step.get("width", 0.125)), None


def _correspondence(before, after):
    # Face indices are local. Trace via the material cells even if old creases disappear.
    transfers = []
    for i, src in enumerate(before["faces"]):
        shape = Polygon(src["paper"])
        for j, dst in enumerate(after["faces"]):
            size = shape.intersection(Polygon(dst["paper"])).area
            if size < 1e-12:
                continue
            transfers.append(
                {
                    "from": i,
                    "to": j,
                    "area": size,
                    "moved_in_plane": math.dist(src["matrix"], dst["matrix"]) > 1e-9,
                    "turned_over": src["front"] != dst["front"],
                }
            )
    require(
        abs(sum(t["area"] for t in transfers) - 1) < 1e-8, "material map unresolved"
    )
    return transfers


def simulate(steps):
    require(
        isinstance(steps, list) and 1 <= len(steps) <= MAX_STEPS,
        "expected 1..24 operations",
    )
    faces = SHEET
    pose = None
    frames = [snapshot(faces)]
    operations = []
    before = metrics(frames[0], None)
    for index, step in enumerate(steps, 1):
        try:
            require(pose is None, "spatial finish must be last")
            faces, pose = _advance(faces, step)
            require(len(faces) <= MAX_FACES, "face budget exceeded")
            layers(faces)
            cp, audit = crease_pattern(faces, True)
            require(audit["interior_vertex_status"] == "pass", "local CP unresolved")
            frames.append(snapshot(faces))
            after = metrics(frames[-1], pose)
            operations.append(
                {
                    "step": step,
                    "cp": cp,
                    "material": _correspondence(*frames[-2:]),
                    "delta": {k: after[k] - before[k] for k in before},
                }
            )
            before = after
        except (GEOSException, ValueError) as e:
            raise ValueError(f"step {index}: {e}") from e
    return {
        "steps": steps,
        "operations": operations,
        "frames": frames,
        "cp": cp,
        "audit": audit,
        "metrics": before,
        "pose": pose,
        "motion": "unknown",
        "physical": "unknown",
    }


def omissions(original):
    """Remove each operation in isolation. Never silently rebind a selected face."""

    def regions(frame, side):
        return union_all(
            [
                Polygon(c["polygon"])
                for c in frame["cells"]
                if side is None or c["front"] == side
            ],
            grid_size=1e-11,
        )

    steps = original["steps"]
    frame = original["frames"][-1]
    checks = []
    for i in range(len(steps)):
        item = {"removed": i + 1}
        checks.append(item)
        try:
            shorter = steps[:i] + steps[i + 1 :]
            if shorter:
                result = simulate(shorter)
                for j in range(i + 1, len(steps)):
                    for f in steps[j].get("faces", []):
                        require(
                            original["frames"][j]["faces"][f]["paper"]
                            == result["frames"][j - 1]["faces"][f]["paper"],
                            "selected material changed",
                        )
                last = result["frames"][-1]
                values = result["metrics"]
            else:
                last = original["frames"][0]
                values = metrics(last, None)
            item.update(
                status="replayed",
                outline_change=regions(frame, None)
                .symmetric_difference(regions(last, None))
                .area,
                reverse_change=regions(frame, 1)
                .symmetric_difference(regions(last, 1))
                .area,
                delta={k: values[k] - v for k, v in original["metrics"].items()},
            )
        except (ValueError, GEOSException, IndexError) as exc:
            item.update(status="unresolved", reason=str(exc))
    return checks


def select(targets, candidates=None, *, extend=True, rounds=0):
    """Keep non-dominated alternatives on the requested axes. Log failed combinations."""
    choices = dict(examples() if candidates is None else candidates)
    valid = set(metrics(snapshot(SHEET), None))
    require(
        isinstance(targets, dict)
        and bool(targets)
        and set(targets) <= valid
        and all(type(t) in (float, int) and 0 <= t <= 128 for t in targets.values()),
        "invalid target metrics",
    )
    if extend:
        for name, steps in list(choices.items()):
            if (
                not isinstance(steps, list)
                or not steps
                or not isinstance(steps[-1], dict)
            ):
                continue
            kind = steps[-1].get("op")
            variants = {
                "inside": ("depth", [0.125, 0.25]),
                "outside": ("depth", [0.1875]),
                "squash": ("invert", [True]),
                "sink": ("depth", [0.0625, 0.25]),
                "twist": ("size", [0.125, 0.375]),
                "accordion": ("count", [2, 6]),
                "split": ("narrow", [0.125, 0.375]),
                "bulge": ("degrees", [25, 65]),
                "curve": ("degrees", [30, 75]),
            }
            if isinstance(kind, str) and kind in variants:
                key, values = variants[kind]
                for v in values:
                    if steps[-1].get(key) == v:
                        continue
                    label = f"{name}-{key}-{v}"
                    require(label not in choices, "duplicate candidate")
                    choices[label] = [*steps[:-1], {**steps[-1], key: v}]
            for finish in (
                {"op": "accordion", "count": 2, "width": 0.125},
                {"op": "curve", "degrees": 35},
            ):
                label = f"{name}+{finish['op']}"
                require(label not in choices, "duplicate candidate")
                choices[label] = [*steps, finish]
    require(
        type(rounds) is int and 0 <= rounds <= 8, "use zero to eight practice rounds"
    )
    tests = []
    successes = []

    def evaluate(name, steps):
        row = {"name": name, "steps": steps}
        tests.append(row)
        try:
            m = simulate(steps)["metrics"]
            err = [abs(m[k] - v) for k, v in targets.items()]
            row.update(status="local_pass", metrics=m, errors=dict(zip(targets, err)))
            successes.append((name, err))
        except ValueError as e:
            row.update(status="unresolved", reason=str(e))

    for name, steps in choices.items():
        evaluate(name, steps)

    def dominates(a, b):
        return all(x <= y + 1e-9 for x, y in zip(a, b)) and any(
            x < y - 1e-9 for x, y in zip(a, b)
        )

    # Probe one parameter at a time on the closest non-dominated structure.
    # Slopes are local: only use them to adjust the same step of the same construction.
    history = []
    for cycle in range(rounds):
        good = [r for r in tests if r["status"] == "local_pass"]
        if not good:
            break

        def mismatch(r):
            return sorted(
                (
                    v / (max(1, targets[k]) if k == "max_layers" else 1)
                    for k, v in r["errors"].items()
                ),
                reverse=True,
            )

        parent = min(good, key=mismatch)
        before = len(tests)
        focus = max(
            parent["errors"], key=lambda k: parent["errors"][k] / max(1, targets[k])
        )
        if mismatch(parent)[0] < 1e-8:
            break
        for j, step in enumerate(parent["steps"]):
            for field in ("depth", "narrow", "wide", "width", "size", "degrees"):
                if field not in step:
                    continue
                unit = (10 if field == "degrees" else 0.0625) / (2**cycle)
                for increment in (-unit, unit):
                    new = deepcopy(parent["steps"])
                    new[j][field] += increment
                    if any(r["steps"] == new for r in tests):
                        continue
                    evaluate(f"adjust-{cycle}-{len(tests)}", new)
                    row = tests[-1]
                    row.update(
                        parent=parent["name"], field=field, index=j, increment=increment
                    )
                    if "metrics" in row:
                        row["change"] = {
                            k: row["metrics"][k] - parent["metrics"][k] for k in targets
                        }
        if len(tests) == before:
            break
        history.append(
            {
                "parent": parent["name"],
                "focus": focus,
                "error": parent["errors"][focus],
                "tests": [r["name"] for r in tests[before:]],
            }
        )
    keep = [
        k
        for k, e in successes
        if not any(dominates(other, e) for _, other in successes)
    ]
    return {"targets": targets, "pareto": keep, "trials": tests, "practice": history}


def verify(report, folder, source):
    """Request an independent layer witness. Compare the actual ordered pairs as well."""
    g = Graph()
    for m, x, y, u, v in parse_exact(folder / "candidate.cp"):
        g.add((float(x), float(y)), (float(u), float(v)), " BMV"[m])
    state = solve(source, folder, "state", g.fold(), timeout=30)
    audit = check_layers(state)
    frame = report["frames"][-1]
    require(
        audit["max_layers"] == frame["max_layers"]
        and abs(audit["coverage_area"] / 160000 - frame["area"]) < 1e-8,
        "incompatible area or stack depth",
    )
    f = state["fold"]
    originals = [Polygon(p["paper"]) for p in frame["faces"]]
    match = []
    flips = set()
    for i, indices in enumerate(f["FV"]):
        p = Polygon([[(v + 200) / 400 for v in f["V"][j]] for j in indices])
        hits = [
            j for j, q in enumerate(originals) if p.symmetric_difference(q).area < 1e-10
        ]
        require(len(hits) == 1, "uncertain mapping between material faces")
        match.append(hits[0])
        flips.add(f["Ff"][i] != frame["faces"][hits[0]]["front"])
    require(
        len(flips) == 1 and sorted(match) == list(range(len(originals))),
        "material map incomplete",
    )
    flipped = flips.pop()
    errors = sum((match[i] > match[j]) != flipped for i, j, _ in state["orders"])
    return {
        "source": FLAT_REV,
        "static": audit,
        "different_pairs": errors,
        "same_order": errors == 0,
        "scope": "flat stage only",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--flat-folder-dir", type=Path)
    p.add_argument("--steps", type=Path)
    p.add_argument("--targets", type=Path)
    p.add_argument("--rounds", type=int, default=0)
    args = p.parse_args()
    try:
        require(not args.out.exists(), "use a new directory")
        choices = examples() if not args.steps else {"input": load(args.steps)}
        source = (
            flat_source(args.out.parent, args.flat_folder_dir)
            if args.flat_folder_dir
            else None
        )
        args.out.mkdir(parents=True)
        choice = None
        if args.targets or not args.steps or args.rounds:
            choice = select(
                load(args.targets)
                if args.targets
                else {"depth": 0.2, "max_layers": 4, "concavity": 0.02},
                choices,
                extend=not args.steps,
                rounds=args.rounds,
            )

            for r in choice["trials"]:
                if r["name"] in choice["pareto"]:
                    choices[r["name"]] = r["steps"]
        checked = {}
        if choice and source:
            for row in choice["trials"]:
                if row["name"] in choices or row["status"] != "local_pass":
                    continue
                with TemporaryDirectory() as stage:
                    root = Path(stage)
                    result = simulate(row["steps"])
                    (root / "candidate.cp").write_text(result["cp"], encoding="utf-8")
                    try:
                        checked[row["name"]] = verify(result, root, source)
                    except (subprocess.SubprocessError, ValueError) as exc:
                        checked[row["name"]] = {
                            "status": "unresolved",
                            "reason": type(exc).__name__
                            if isinstance(exc, subprocess.SubprocessError)
                            else str(exc),
                        }
        for name, steps in choices.items():
            folder = args.out / name
            folder.mkdir()
            try:
                result = simulate(steps)
                result["omissions"] = omissions(result)
                (folder / "candidate.cp").write_text(result["cp"], encoding="utf-8")
                result["external"] = verify(result, folder, source) if source else None
                checked[name] = result["external"]
                save(folder / "report.json", result)
            except (ValueError, subprocess.SubprocessError) as e:
                save(
                    folder / "unresolved.json",
                    {
                        "steps": steps,
                        "reason": type(e).__name__
                        if isinstance(e, subprocess.SubprocessError)
                        else str(e),
                    },
                )
                if args.steps:
                    raise
                checked[name] = {"status": "unresolved", "reason": type(e).__name__}
        if choice:
            for row in choice["trials"]:
                row["external"] = checked.get(row["name"])
            save(args.out / "selection.json", choice)
    except (OSError, TypeError, KeyError, ValueError, subprocess.SubprocessError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
