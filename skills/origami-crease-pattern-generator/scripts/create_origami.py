"""Create independently auditable one-sheet studies from a title, a silhouette or a brief."""

import argparse
import json
import subprocess
from pathlib import Path

import branch_fold
import fold_path
import internal_base
import tree_form
from articulate import _arch, _joints, _pose, _source, articulate
from creative_cp_engine import construct
from creative_design import load, save
from creative_river_regions import reserve
from design_search import plan
from dotfold import verify_flat
from field_design import require
from finish_path import trace
from shapely.errors import GEOSException
from subject_form import FAMILIES, STYLES, brief
from workshop_form import check, classify

FAILURES = (ValueError, RuntimeError, subprocess.SubprocessError, GEOSException)


def aim(folder, profile, arch, goals):
    """Change only unlocked take-off angles. A height relation is a goal, never a measurement."""
    if not goals:
        return profile
    _, parts, anchors, _ = _source(folder)
    spine = _arch(anchors, parts, arch)
    names = sorted({k for pair in goals for k in pair})
    require(
        all(len(pair) == 2 for pair in goals) and set(names) <= parts.keys(),
        "invalid depth goal",
    )
    require(
        not any(isinstance(v, dict) for v in profile.values()),
        "choose depth or ground targets",
    )
    clearance = min(parts[k]["length"] for k in names) * 0.12

    def loss(bends):
        joints = list(_joints(parts, bends))
        z = {
            k: sum(_pose(q, joints, spine, arch)[2] for q in parts[k]["end"]) / 2
            for k in names
        }
        return sum(
            max(0, clearance + z[b] - z[a]) ** 2 for a, b in goals
        ) + 0.0002 * sum((v[0][1] - profile[k][0][1]) ** 2 for k, v in bends.items())

    current = profile.copy()
    cost = loss(current)
    for step in (18, 9, 4, 2):
        for k in names:
            bends = current.get(k)
            if not bends or bends[0][0] != 0:
                continue
            for delta in (-step, step):
                proposal = {**current, k: [[0, bends[0][1] + delta], *bends[1:]]}
                try:
                    score = loss(proposal)
                except ValueError:
                    continue
                if score < cost:
                    cost, current = score, proposal
    return current


def finish(folder, b, report, ribs=3):
    """Try the intended curvature, then the other support direction, retaining the limb pose."""
    axis, amount = b["arch"]
    profile = dict(b["profile"])
    # Turn the common stem first. Compensate at the child so its absolute
    # tangent remains the one requested by the artist.
    for name, stem in report.get("tree", {}).get("stems", {}).items():
        labels = stem["tips"]
        if not all(
            isinstance(profile.get(k), list) and profile[k][0][0] == 0 for k in labels
        ):
            continue
        first = [profile[k][0][1] for k in labels]
        turn = sum(first) / (2 * len(first))
        if abs(turn) < 1 or turn in first:
            continue
        profile[name] = [[0, turn]]
        for k, a in zip(labels, first):
            profile[k] = [[0, a - turn], *profile[k][1:]]
    attempts = []
    for direction in (axis, "y" if axis == "x" else "x", None):
        arch = (
            ([direction, amount, ribs] if ribs > 1 else [direction, amount])
            if direction
            else None
        )
        try:
            final = aim(folder, profile, arch, b.get("z_gt"))
            pose = articulate(folder, final, folder / "pose.fold", arch=arch)
            break
        except FAILURES as exc:
            attempts.append({"arch": arch, "reason": str(exc)})
    else:
        return {"status": "unresolved", "attempts": attempts}
    try:
        test = trace(folder)
        sweep = {
            "status": test["finish"],
            "turns": len(test["operations"]),
            "reason": test.get("reason"),
        }
    except FAILURES as exc:
        sweep = {"status": "unresolved", "reason": str(exc)}
    return {"status": "static", "attempts": attempts, "pose": pose, "sweep": sweep}


def orient(b):
    family, name, w, h, rows = b["subject"]
    sides = {r[0]: r[1] for r in rows}

    def count(axis):
        return sum(
            len({sides[k] for k in g}) == 1 and sides[g[0]] in axis
            for g in b["branches"]
        )

    if count("LR") <= count("TB"):
        return b
    rotated = [
        [
            k,
            {"T": "R", "R": "B", "B": "L", "L": "T"}[s],
            1 - t if s in "LR" else t,
            u,
            l,
        ]
        for k, s, t, u, l in rows
    ]
    return dict(
        b,
        subject=[family, name, h, w, rotated],
        arch=["y" if b["arch"][0] == "x" else "x", b["arch"][1]],
    )


def routing(b, out):
    packed = tree_form.pack(b)
    save(out / "allocation.json", packed)
    if packed["status"] == "metric_feasible":
        a = packed["layout"]
        args = packed["tree"], a["points"], a["audit"]["scale"]
        save(out / "regions.json", reserve(*args, resolution=12))
        c = construct(*args, out / "molecules", budget=4)
        return {
            "metric": packed["status"],
            "local_candidates": len(c["candidates"]),
            "realization": c["tree_realization"],
        }
    return {"metric": packed["status"]}


def create(
    name,
    out,
    source,
    *,
    family=None,
    style="natural",
    image=None,
    design=None,
    budget=3,
    timeout=12,
    interior=False,
    priority="auto",
):
    out = Path(out)
    source = verify_flat(Path(source))
    require(
        priority in ("auto", "shape", "fork", "motion", "interior"), "invalid priority"
    )
    require(design is None or (not image and not family), "use a brief or infer one")
    b = brief(name, family, style, image) if design is None else design
    s = b["subject"]
    check(s)
    require(
        s[1] == name and b["family"] in FAMILIES and b["intent"]["style"] in STYLES,
        "brief mismatch",
    )
    require(set(b["profile"]) <= {r[0] for r in s[4]}, "unknown pose label")
    labels = {r[0] for r in s[4]}
    require(
        all(len(g) >= 2 and set(g) <= labels for g in b["branches"]),
        "unknown branch label",
    )
    require(
        all(len(g) == 2 and set(g) <= labels for g in b.get("z_gt", [])),
        "unknown depth label",
    )
    style = b["intent"]["style"]
    out.mkdir(parents=True)
    save(out / "brief.json", b)
    studies = []
    result = {
        "name": name,
        "priority": priority,
        "studies": studies,
        "physical": "unknown",
        "aesthetic": "unknown",
    }

    def record(method, path, report=None, **details):
        item = {"method": method, "path": path.relative_to(out).as_posix(), **details}
        if report:
            item.update(
                flat="verified",
                motion=report.get("motion", "unknown"),
                cp_sha256=report["cp_sha256"],
                max_layers=report["layers"]["max_layers"]
                if "layers" in report
                else report["max_layers"],
            )
        else:
            item.update(flat="unresolved", motion="unknown")
        studies.append(item)
        save(out / "creation.json", result)

    try:
        result["packing"] = routing(b, out)
    except (ImportError, *FAILURES) as e:
        result["packing"] = {"metric": "unresolved", "reason": str(e)}

    ribs = {"natural": 3, "cute": 4, "dynamic": 2, "geometric": 1}[style]
    leaf = out / "shape"
    case = plan(s, leaf, source, budget=budget, timeout=timeout)
    template = None
    if case["best"] is not None:
        i = case["best"]
        row = case["trials"][i]
        path = leaf / f"trial-{i}"
        r = load(path / "report.json")
        record(
            "shape",
            path,
            r,
            fit=row["parts"],
            iou=row["iou"],
            finish=finish(path, b, r, ribs),
        )
        template = dict(row["spec"], profile=b["profile"])
        if row.get("returns"):
            template["returns"] = row["returns"]
        if row.get("pleat"):
            template["narrow"] = {row["pleat"]["part"]: row["pleat"]["width"]}
    else:
        record("shape", leaf, reason="no layer witness")
    # Orient the branching edge before allocating a trunk. Clockwise
    # rotation swaps the axes without reflecting the anatomical labels.
    fork_b = orient(b)
    for make, compact in (
        (tree_form.separated, False),
        (tree_form.separated, True),
        (tree_form.candidate, False),
        (tree_form.candidate, True),
    ):
        prefix = "separate" if make == tree_form.separated else "fork"
        path = out / (prefix + "-compact" if compact else prefix)
        spec = make(fork_b, compact)
        if spec is None:
            continue
        save(out / (path.name + ".json"), spec)
        try:
            r = branch_fold.build(spec, path, source, timeout=timeout)
            groups = [
                p["tips"] for p in r["tree"]["stems"].values() if len(p["tips"]) >= 2
            ]
            matched = [
                g
                for g in b["branches"]
                if any(set(g) == set(actual) for actual in groups)
            ]
            record(
                "fork",
                path,
                r,
                clockwise_degrees=90 if fork_b is not b else 0,
                groups=groups,
                matched=matched,
                finish=finish(path, fork_b, r, ribs),
            )
            if template is None or matched:
                template = dict(spec, profile=b["profile"])
            break
        except FAILURES as exc:
            stage, reason = classify(exc, path)
            record("fork", path, stage=stage, reason=reason)
    if template and (interior or priority == "interior"):
        # The square under a corner-to-centre fold has half the area.
        # Preserve ratios and source identities, do not reuse the old score.
        path = out / "interior"
        try:
            r = internal_base.build(template, path, source, timeout=timeout)
            record("interior", path, r, finish={"status": "static", "pose": r["pose"]})
        except FAILURES as exc:
            stage, reason = classify(exc, path)
            record("interior", path, stage=stage, reason=reason)
    path = out / "motion"
    m = fold_path.build(fold_path.recipes(b["family"], style), path, source, timeout)
    record(
        "motion",
        path,
        m if m["status"] == "verified" else None,
        scope="family sketch only",
        attempts=m["attempts"],
    )
    valid = [a for a in studies if a["flat"] == "verified"]

    def rank(a):
        k = a["method"]
        return (
            k == priority
            if priority != "auto"
            else k == "fork"
            and bool(a["matched"])
            and len(a["matched"]) == len(b["branches"]),
            k == "shape",
            k == "fork",
            k == "interior",
        )

    selected = max(valid, key=rank, default=None)
    result["selected"] = selected and selected["path"]
    result["selected_scope"] = selected and selected.get("scope", "subject study")
    if b["intent"].get("inference", "").startswith("分類不明") and not b["intent"].get(
        "image"
    ):
        result["selected_scope"] = "unclassified title, speculative family only"
    save(out / "creation.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("out", type=Path)
    parser.add_argument("--flat-folder-dir", dest="source", type=Path, required=True)
    parser.add_argument("--family", choices=FAMILIES)
    parser.add_argument("--style", choices=STYLES, default="natural")
    parser.add_argument("--image", type=Path)
    parser.add_argument("--brief", dest="design", type=load)
    parser.add_argument(
        "--priority",
        choices=("auto", "shape", "motion", "fork", "interior"),
        default="auto",
    )
    parser.add_argument("--interior", action="store_true")
    parser.add_argument("--budget", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=12)
    args = parser.parse_args()
    try:
        r = create(**vars(args))
        print(
            json.dumps(
                {k: r[k] for k in ("name", "selected", "selected_scope")},
                ensure_ascii=False,
            )
        )
    except (ValueError, OSError, TypeError, KeyError, IndexError) as exc:
        parser.error(str(exc))
