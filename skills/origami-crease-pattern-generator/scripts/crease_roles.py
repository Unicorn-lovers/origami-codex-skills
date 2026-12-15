"""Probe which material regions move together when hinges or earlier turns change."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from packet_fold import require, simulate
from shapely import Point, Polygon, box, union_all
from shapely.affinity import affine_transform
from shapely.errors import GEOSException
from structure import find_runs, warnings
from structure_graph import Graph, cross, read, unit
from structure_outline import detect
from world_model import predict
from world_pose import pose

EPS = 1e-7


def _guard(parts, protect):
    if protect is None:
        return list(range(len(parts)))
    require(
        isinstance(protect, (list, tuple))
        and all(type(i) is int and 0 <= i < len(parts) for i in protect),
        "protect existing part indices",
    )
    return sorted(set(protect))


def _hypotheses(g, runs):
    """Find a second hypothesis for a blocked hinge: open a collinear frontier.

    A raw CP source must remain a unit, even where it crosses other creases.
    """
    known = set()
    for run in runs:
        ids = tuple(run["source_ids"])
        known.add(ids)
        yield ids, "run"
    edges = []
    for i, face in enumerate(g.faces):
        for p, q in face:
            j = g.left[q, p]
            if j is not None and i < j:
                edges.append((i, j, g.projection[p], g.projection[q], g.adj[p][q][1]))
    seen = set()
    for _, _, a, b, _ in edges:
        axis = unit(b - a)
        cut = {
            i
            for i, (_, _, p, q, _) in enumerate(edges)
            if max(abs(cross(v - a, axis)) for v in (p, q)) <= EPS
        }
        tag = tuple(sorted(cut))
        if tag in seen or len(tag) <= 1:
            continue
        seen.add(tag)
        graph = defaultdict(set)
        for k, (i, j, *_) in enumerate(edges):
            if k not in cut:
                graph[i].add(j)
                graph[j].add(i)
        pending = set(range(len(g.faces)))
        while pending:
            group = {min(pending)}
            stack = list(group)
            while stack:
                new = graph[stack.pop()] - group
                stack.extend(new)
                group.update(new)
            pending -= group
            if 0 in group:
                continue
            frontier = [
                ids for i, j, _, _, ids in edges if (i in group) != (j in group)
            ]
            sources = tuple(sorted({s for ids in frontier for s in ids}))
            if sources and sources not in known:
                known.add(sources)
                yield sources, "linked"


def _local_without(raw, sources):
    # Reconstruct the edited material graph: testing a 0-degree angle alone
    # misses invalid assignments and newly dangling edges after deletion.
    cp = "".join(
        f"{'_BMVF'.index(k)} {a.real} {a.imag} {b.real} {b.imag}\n"
        for i, k, a, b in raw
        if i not in sources and k != "U"
    )
    if any(k == "U" and i not in sources for i, k, *_ in raw):
        return "unassigned"
    try:
        g = Graph(cp.encode(), False)
        if g.projection is None or list(warnings(g)):
            return "warning"
    except ValueError:
        return "unresolved"
    return "screened"


def _roles(g, regions, probes, parts, reserve):
    """Return concrete witnesses for each plausible role, including failed probes."""
    index = defaultdict(list)
    for j, t in enumerate(probes):
        for i in t["sources"]:
            index[i].append(j)
    for i in sorted(index):
        near = {r["id"] for r in regions if i in r["source_ids"]}
        blocked = []
        dependencies = []
        distant = set()
        new_area = []
        for j in index[i]:
            trial = probes[j]
            ready = [s for s in trial["samples"] if s["status"] == "predicted"]
            if not ready and any(
                s.get("reason") == "incompatible_cycle" for s in trial["samples"]
            ):
                blocked.append(j)
            if any(s["part_shift"] for s in ready):
                dependencies.append(j)
            for sample in ready:
                distant.update(set(sample["moved_faces"]) - near)
                if sample.get("new_area", 0) > EPS * g.scale**2:
                    new_area.append(j)
        yield {
            "source": i,
            "faces": sorted(near),
            "incident_parts": [
                j for j, p in enumerate(parts) if near.intersection(p["faces"])
            ],
            "deep_boundary_faces": sorted(
                near.intersection(r["face"] for r in reserve)
            ),
            "probes": index[i],
            "blocked": blocked,
            "part_response": dependencies,
            "remote_faces": sorted(distant),
            "outline_release": new_area,
        }


def probe_pattern(path, protect=None):
    path = Path(path)
    world = predict(path)
    flat = world["flat"]
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == world["sha256"], "source changed")
    fold = path.suffix.lower() == ".fold"
    g = Graph(data, fold)
    raw = list(read(data, fold))
    runs = find_runs(g)[0]
    report = {
        "mode": "static",
        "sha256": world["sha256"],
        "source_index": world["source_index"],
        "warnings": world["warnings"],
        "status": flat["status"],
        "anchor_face": 0,
        "runs": runs,
        "flat_marks": g.ignored,
        "probes": [],
        "scope": "全折り筋を180度折った基準配置。剛体面の静的な閉路と原紙の対応を検査。層順、衝突、連続した開き方、荷重支持は未判定。",
    }
    if flat["status"] != "predicted":
        return dict(report, reason=flat["reason"])
    parts = flat["parts"]
    guard = _guard(parts, protect)
    regions = flat["regions"]
    report.update(
        parts=parts, protected=guard, reserve=flat["reserve_candidates"], scale=g.scale
    )
    where = {
        tuple(p): (face["id"], j)
        for face in regions
        for j, p in enumerate(face["polygon"])
    }
    angles = {
        i: (-180 if kind == "M" else 180) for i, kind, _, _ in raw if kind in "MVU"
    }
    unknown = {i for i, k, *_ in raw if k == "U"}
    original = union_all(
        [Polygon(f["projected"]) for f in regions], grid_size=g.scale * 1e-9
    )
    result = report["probes"]
    for sources, kind in _hypotheses(g, runs):
        near = [f["id"] for f in regions if set(sources).intersection(f["source_ids"])]
        trial = {
            "kind": kind,
            "sources": sources,
            "touching_faces": near,
            "incident_parts": [
                i for i, p in enumerate(parts) if set(p["faces"]).intersection(near)
            ],
            "samples": [],
            "preserved_at_deg": [],
        }
        result.append(trial)
        for opening in (30, 90, 180):
            sample = {"opening_deg": opening, "status": "unknown"}
            trial["samples"].append(sample)
            if opening < 180 and unknown.intersection(sources):
                sample.update(reason="unsigned_hinge")
                continue
            new = dict(angles)
            for key in sources:
                new[key] = math.copysign(180 - opening, angles[key])
            try:
                state = pose(g, new)
            except ValueError as exc:
                sample.update(reason=str(exc))
                continue
            sample["closure_residual"] = state["closure_residual"]
            if state["status"] != "predicted":
                sample.update(reason=state["reason"], witness=state["witness_sources"])
                continue
            faces = state["faces"]
            shifts = {}
            for idx, p in enumerate(parts):
                f, j = where[tuple(p["point"])]
                value = math.dist([*p["projected"], 0], faces[f]["xyz"][j])
                if value > EPS * g.scale:
                    shifts[str(idx)] = value
            moved = [
                r["id"]
                for r, f in zip(regions, faces)
                if any(
                    math.dist([*q, 0], xyz) > EPS * g.scale
                    for q, xyz in zip(r["projected"], f["xyz"])
                )
            ]
            sample.update(
                status="predicted",
                moved_faces=moved,
                remote_faces=sorted(set(moved) - set(near)),
                part_shift=shifts,
            )
            if not any(str(i) in shifts for i in guard):
                trial["preserved_at_deg"].append(opening)
            if opening == 180:
                polys = [Polygon([q[:2] for q in f["xyz"]]) for f in faces]
                variant = union_all(polys, grid_size=g.scale * 1e-9)
                uncovered = variant.difference(original).area
                lost = original.difference(variant).area
                screen = _local_without(raw, sources)
                sample.update(
                    new_area=uncovered,
                    lost_area=lost,
                    deletion_screen=screen,
                    material_beyond_outline=[
                        i
                        for i in moved
                        if polys[i].difference(original).area > EPS * g.scale**2
                    ],
                    omission_candidate=screen == "screened"
                    and not unknown
                    and not world["warnings"]
                    and opening in trial["preserved_at_deg"]
                    and uncovered + lost <= EPS * g.scale**2,
                )
    for idx, p in enumerate(parts):
        p["influences"] = [
            j
            for j, t in enumerate(result)
            if any(str(idx) in sample.get("part_shift", {}) for sample in t["samples"])
        ]
    report["source_roles"] = list(_roles(g, regions, result, parts, report["reserve"]))
    return report


def _locate(frame, point):
    for f in frame["faces"]:
        if Polygon(f["paper"]).distance(Point(point)) < 1e-9:
            a, b, d, e, x, y = f["matrix"]
            u, v = point
            return [a * u + b * v + x, d * u + e * v + y]
    raise ValueError("unresolved material point")


def _owners(cp, frames, steps):
    """Locate each final material hinge on the first step that made it."""
    records = []
    for source, mark, a, b in read(cp.encode(), False):
        if mark == "B":
            continue
        points = [((z.real + 200) / 400, (z.imag + 200) / 400) for z in (a, b)]
        owner = None
        for i, step in enumerate(steps):
            start = complex(*step["a"])
            direction = unit(complex(*step["b"]) - start)
            samples = [*points, tuple((u + v) / 2 for u, v in zip(*points))]
            projected = [complex(*_locate(frames[i], p)) for p in samples]
            if all(abs(cross(direction, q - start)) < 1e-9 for q in projected):
                owner = i + 1
                break
        records.append(
            {"line": source, "assignment": mark, "paper": points, "step": owner}
        )
    return records


def _markers(cp, frame):
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "sheet.cp"
        path.write_text(cp, encoding="utf8")
        tips = detect(path)["candidates"]
    # Corners are stable landmarks even when they fall inside the projection.
    spots = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for tip in tips:
        point = tuple((v + 200) / 400 for v in tip["point"])
        if all(math.dist(point, p) > EPS for p in spots):
            spots.append(point)
    return [{"point": p, "projected": _locate(frame, p)} for p in spots]


def _view(frame):
    footprint = []
    reverse = []
    levels = defaultdict(list)
    visible = []
    for c in frame["cells"]:
        region = Polygon(c["polygon"])
        footprint.append(region)
        levels[len(c["layers"])].append(region)
        if c["front"]:
            reverse.append(region)
        for i in {c["layers"][0], c["layers"][-1]}:
            a, b, d, e, x, y = frame["faces"][i]["matrix"]
            visible.append(
                affine_transform(region, [a, d, b, e, -a * x - d * y, -b * x - e * y])
            )
    return (
        union_all(footprint),
        union_all(reverse),
        {k: union_all(v) for k, v in levels.items()},
        box(0, 0, 1, 1).difference(union_all(visible, grid_size=1e-10)),
    )


def _shift(op, frame, fraction):
    # Positive is toward the chosen side. Translate the test point too.
    (x, y), (u, v), (a, b) = [op[k] for k in ("a", "b", "p")]
    nx, ny = y - v, u - x
    if (a - x) * nx + (b - y) * ny < 0:
        nx, ny = -nx, -ny
    axis = [nx * i + ny * j for f in frame["faces"] for i, j in f["polygon"]]
    distance = fraction * (max(axis) - min(axis)) / (nx * nx + ny * ny)
    return {
        **op,
        **{
            k: [op[k][0] + distance * nx, op[k][1] + distance * ny]
            for k in ("a", "b", "p")
        },
    }


def probe_steps(steps, *, protect=None, through=None):
    require(isinstance(steps, list) and steps, "expected a list of packet turns")
    if through is not None:
        require(
            type(through) is int and 1 <= through <= len(steps),
            "through must identify a step",
        )
        steps = steps[:through]
    base = simulate(steps)
    frames = base["frames"]
    last = frames[-1]
    parts = _markers(base["cp"], last)
    guard = _guard(parts, protect)
    footprint, reverse, levels, hidden = _view(last)
    report = {
        "mode": "sequence",
        "through": len(steps),
        "protected": guard,
        "parts": parts,
        "baseline_local": base["audit"]["interior_vertex_status"],
        "hidden_area": hidden.area,
        "max_layers": last["max_layers"],
        "steps": steps,
        "hinges": _owners(base["cp"], frames, steps),
        "probes": [],
        "scope": "一辺1の原紙。各手の後の平面配置と両外面から隠れた原紙を比較。厚み、衝突、取り出しやすさは未判定。",
    }

    def compare(edited, kind):
        rec = {"kind": kind, "status": "unknown"}
        try:
            alt = simulate(edited)
            local = alt["audit"]["interior_vertex_status"]
            if local != "pass":
                return dict(rec, reason="unresolved_local")
            end = alt["frames"][-1]
            cover, color, stacks, concealed = _view(end)
            moves = {
                str(i): math.dist(_locate(end, p["point"]), p["projected"])
                for i, p in enumerate(parts)
            }
            moves = {k: v for k, v in moves.items() if v > EPS}
            revealed = hidden.difference(concealed)
            shape_delta = cover.symmetric_difference(footprint).area
            color_delta = color.symmetric_difference(reverse).area
            layer_delta = footprint.union(cover).area - sum(
                levels[k].intersection(stacks[k]).area
                for k in levels.keys() & stacks.keys()
            )
            kept = not any(str(i) in moves for i in guard)
            match = (
                kept
                and max(
                    shape_delta,
                    color_delta,
                    layer_delta,
                    hidden.symmetric_difference(concealed).area,
                )
                <= EPS
            )
            return dict(
                rec,
                status="replayed",
                part_shift=moves,
                protected_kept=kept,
                outline_change=shape_delta,
                front_reverse_change=color_delta,
                layer_count_change=max(0.0, layer_delta),
                max_layers=end["max_layers"],
                exposed_material_area=revealed.area,
                exposed_sample=list(revealed.representative_point().coords[0])
                if revealed.area > EPS
                else None,
                measured_match=match and report["baseline_local"] == "pass",
            )
        except (ValueError, GEOSException) as exc:
            return dict(rec, reason=str(exc))

    for i, op in enumerate(steps):
        before, after = steps[:i], steps[i + 1 :]
        deletion = compare(before + after, "omit")
        trial = {
            "step": i + 1,
            "opened": compare(before, "undo_suffix"),
            "deletion": deletion,
            "reverse_stack": compare(
                [*before, {**op, "under": not op.get("under", False)}, *after], "swap"
            ),
            "omission_candidate": deletion.get("measured_match", False),
            "samples": [],
            "preserved_offsets": [],
        }
        for shift in (-2, -1, 1, 2):
            fraction = shift / 64
            moved = _shift(op, frames[i], fraction)
            sample = compare([*before, moved, *after], "shift")
            sample.update(offset=fraction, replacement=moved)
            trial["samples"].append(sample)
            if sample.get("protected_kept") and report["baseline_local"] == "pass":
                trial["preserved_offsets"].append(fraction)
        report["probes"].append(trial)
    for i, p in enumerate(parts):
        p["influential_steps"] = [
            t["step"]
            for t in report["probes"]
            if any(
                str(i) in record.get("part_shift", {})
                for record in [t["deletion"], *t["samples"]]
            )
        ]
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--through", type=int)
    p.add_argument("--protect", type=int, nargs="+")
    a = p.parse_args()
    try:
        require(not a.out.exists(), "use a new output file")
        if a.input.suffix.lower() == ".json":
            raw = a.input.read_bytes()
            doc = json.loads(raw)
            steps = doc.get("steps") if isinstance(doc, dict) else doc
            report = probe_steps(steps, protect=a.protect, through=a.through)
            report["sha256"] = hashlib.sha256(raw).hexdigest()
        else:
            require(a.through is None, "through needs a sequence")
            report = probe_pattern(a.input, protect=a.protect)
        text = json.dumps(report, allow_nan=False, ensure_ascii=False, indent=2)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        with a.out.open("x", encoding="utf8") as f:
            f.write(text + "\n")
    except (OSError, ValueError, TypeError, OverflowError, GEOSException) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
