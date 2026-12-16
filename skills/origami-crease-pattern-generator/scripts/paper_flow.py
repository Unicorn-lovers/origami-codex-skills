"""Trace material behind each tip and screen finite bend allowances.

The bend model follows the middle-surface construction in Geometry-Based
Thick Origami Simulation, Eq. 7 (https://spectrum.library.concordia.ca/id/eprint/992285/).
Here homogeneous no-slip and freely sliding packets bracket the *assumed*
bending stiffness. Neither is a measurement of a crease or proof of collision.
All lengths are 400-unit sheet coordinates except fields labelled mm.
"""

import argparse
import json
import math
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np
import shapely as sh
from articulate import _source
from creative_design import load
from field_design import SIZE, require
from layer_budget import _paper_point, inspect


def _stock(sheet, gauge, gap, radius):
    require(
        all(math.isfinite(x) for x in (sheet, gauge, gap, radius))
        and sheet > 0
        and gauge > 0
        and gap >= 0
        and radius >= 0,
        "invalid sheet, thickness, gap or radius",
    )
    return sheet / SIZE, gauge, gap, radius


def _bend(stock, count, angle, span):
    """Half the neutral arc must fit each side of a centered hinge."""
    scale, t, gap, radius = stock
    require(count >= 1 and span >= 0, "invalid packet or span")
    height = count * t + (count - 1) * gap
    sweep = math.radians(abs(angle))
    reserve = (radius + height / 2) * sweep / 2
    # Free sliding requires a travel difference between the outer and
    # inner neutral arcs. Perfect bonding adds the parallel-axis terms
    # for equally spaced plies, relative to one elastic ply (same width).
    return {
        "plies": count,
        "height_mm": height,
        "degrees": angle,
        "span_mm": span * scale,
        "reserve_mm": reserve,
        "margin_mm": span * scale - reserve,
        "slip_mm": sweep * (height - t),
        "stiffness_ratio": [count, count * (1 + (count**2 - 1) * (1 + gap / t) ** 2)],
    }


def _links(rows, dims):
    """Translate a root within its free interval; flag opposed common stations."""
    axes = defaultdict(list)
    for p in rows:
        axes[p["side"]].append(p)
    result = {}
    for side, group in axes.items():
        total = dims[int(side in ("left", "right"))]
        opposite = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}[
            side
        ]
        parts = sorted(group, key=lambda p: p["at"])
        spans = [(p["at"] - p["width"] / 2, p["at"] + p["width"] / 2) for p in parts]
        for i, p in enumerate(parts):
            a, b = spans[i]
            result[p["id"]] = {
                "root_slack": [
                    a - (spans[i - 1][1] if i else 0),
                    (spans[i + 1][0] if i + 1 < len(group) else total) - b,
                ],
                "neighbors": [
                    parts[j]["id"] if 0 <= j < len(group) else None
                    for j in (i - 1, i + 1)
                ],
                "shared": [
                    q["id"]
                    for q in axes.get(opposite, [])
                    if abs(q["at"] - p["at"]) < 1e-6
                ],
            }
    return result


def forecast(
    item, *, sheet_mm=250.0, thickness_mm=0.08, gap_mm=0.01, bend_radius_mm=0.12
):
    """Cheap strip budget before meshing. Estimate only, ignoring crossing banks.

    A full fan reserves twice its raw width along the allocation axis.
    For a longitudinal return estimate the number of plies by its compression
    ratio, checking the shortest pleat pitch against two half-turn reserves.
    A common station pays for its reserved run only once.
    """
    stock = _stock(sheet_mm, thickness_mm, gap_mm, bend_radius_mm)
    spec = item["spec"]
    rows = spec["parts"]
    spans = list(item["body"])
    for axis, _, width, final in item.get("rails", ()):
        spans[axis] += width - final
    parts = _links(rows, spans)
    stations = {}
    for row in rows:
        name = row["id"]
        axis = int(row["side"] in ("left", "right"))
        width = row["width"]
        stations[axis, row["at"]] = width
        pitch = [width / 2, row["length"]]
        offsets = item.get("insets", {}).get(name, [])
        if offsets:
            pitch.extend(
                b - a for a, b in zip([0, *offsets], [*offsets, width / 2]) if b > a
            )
        for i, center, raw, final in item.get("rails", ()):
            if axis == i and abs(center - row["at"]) <= width / 2:
                pitch.append((raw - final) / 2)
        count = max(1, math.ceil(width / (2 * offsets[0]) - 1e-8)) if offsets else 1
        parts[name].update(_bend(stock, count, 180, min(pitch) / 2))
    return {
        "parts": parts,
        "shared": [
            [name, k] for name, p in parts.items() for k in p["shared"] if name < k
        ],
        "hidden_ends": [k for k, v in item.get("tuck", {}).items() if v == 0],
        "reserved_run": [
            sum(2 * w for (i, _), w in stations.items() if i == axis) for axis in (0, 1)
        ],
        "risk_count": sum(p["margin_mm"] < 0 for p in parts.values()),
        "min_margin_mm": min(p["margin_mm"] for p in parts.values()),
    }


def _sources(f, parts, budget):
    """Intersect each *flat* chart with root windows, invert the actual pieces."""
    faces = [sh.Polygon([f["Vf"][v] for v in ring]) for ring in f["FV"]]
    tree = sh.STRtree(faces)
    groups = {}
    for name, row in parts.items():
        xs, ys = zip(*row["roots"], *row["end"])
        mask = sh.box(min(xs), min(ys), max(xs), max(ys))
        shapes = []
        for j in tree.query(mask):
            for poly in sh.get_parts(faces[j].intersection(mask)):
                if poly.area <= 1e-8:
                    continue
                ring = [_paper_point(f, j, p) for p in poly.exterior.coords]
                shapes.append(sh.Polygon(ring))
        region = sh.union_all(shapes, grid_size=1e-7)
        require(
            abs(region.area - budget["parts"][name]["paper"]) < 1e-3,
            "part source does not match stack area",
        )
        groups[name] = region
    sheet = sh.box(-SIZE / 2, -SIZE / 2, SIZE / 2, SIZE / 2)
    body = sheet.difference(sh.union_all(list(groups.values()), grid_size=1e-7))
    require(
        abs(body.area - budget["body"]["paper"]) < 1e-3,
        "unassigned or overlapping material",
    )
    return groups, body


def _seam_layers(op, edges, xy):
    """Count material seams simultaneously present along a hinge, not vertices."""
    moving = set(op["moving_faces"])
    tangent = (
        np.array(op["normal"])[::-1] * [-1, 1]
        if "normal" in op
        else np.eye(2)[1 - op["axis_index"]]
    )
    t = xy @ tangent
    changes = defaultdict(int)
    for (a, b), adj in edges.items():
        if not (adj & moving and adj - moving):
            continue
        lo, hi = sorted((round(float(t[a]), 6), round(float(t[b]), 6)))
        changes[lo] += 1
        changes[hi] -= 1
    count = peak = 0
    for k in sorted(changes):
        count += changes[k]
        peak = max(peak, count)
    require(peak > 0, "empty material seam")
    return peak


def _turns(folder, stock, f, parts, report, digest, order):
    from finish_path import _paper

    pose = load(folder / "pose.fold")
    require(
        order["finish"] == load(folder / "pose.steps.json")["operations"],
        "finish does not match pose steps",
    )
    require(
        order["cp_sha256"] == digest == pose["articulate:pose"]["cp_sha256"]
        and order["pose_sha256"]
        == sha256((folder / "pose.fold").read_bytes()).hexdigest(),
        "different CP or pose",
    )
    xy = _paper(pose, f)[:, :2]
    edges = defaultdict(set)
    for i, face in enumerate(pose["faces_vertices"]):
        for a, b in zip(face, face[1:] + face[:1], strict=True):
            edges[min(a, b), max(a, b)].add(i)
    turns = []
    shoulders = {r["id"]: r for r in pose["articulate:pose"].get("branches", [])}
    for op in order["finish"]:
        name = op["part"]
        if name in shoulders:
            length = shoulders[name]["depth"]
        else:
            axis = op["axis_index"]
            ends = (
                [0, report["body"][axis]]
                if name is None
                else [parts[name][k][0][axis] for k in ("roots", "end")]
            )
            length = min(
                abs(point - op["at"])
                for point in ends
                + [p["at"] for p in order["finish"] if p["part"] == name]
                if abs(point - op["at"]) > 1e-7
            )
            # Two adjacent bends can both consume the intervening run.
            length /= 2
        count = _seam_layers(op, edges, xy)
        turns.append(
            {
                "part": name,
                "kind": "finish",
                **_bend(stock, count, op["degrees_in_axis_z"], length),
            }
        )
    for op in order.get("packet_turns", []):
        access = op.get("access", {})
        if not access.get("contacts"):
            continue
        # A disk clear of the packet's perimeter was already located by
        # the path solver. Use the count there, not a remote sheet peak.
        run = access["radius"]
        if op["kind"] in ("accordion", "concertina"):
            hinges = op["hinges"]
            # These parallel turns leave the tangential coordinates
            # unchanged. Count actual seams at each hinge separately.
            masks = op.get("hinge_faces", [op["moving_faces"], op["translated_faces"]])
            for j, (at, mask) in enumerate(zip(hinges, masks, strict=True)):
                space = min(abs(at - u) for u in hinges if at != u)
                seam = {"moving_faces": mask, "axis_index": op["i"]}
                count = _seam_layers(seam, edges, xy)
                turns.append(
                    {
                        "part": op.get("name"),
                        "kind": op["kind"],
                        "hinge": j,
                        **_bend(stock, count, 180, min(run, space / 2)),
                    }
                )
            for part, mask in zip(
                op.get("parked", ()), op.get("parked_faces", ()), strict=True
            ):
                count = _seam_layers(
                    {"moving_faces": mask, "axis_index": part["i"]}, edges, xy
                )
                # The clipped tab has two passes. Assess clearance per
                # pass without interpreting repeated motion as extra layers.
                span = min(abs(hinge - part["d"]) for hinge in hinges)
                turns.append(
                    {
                        "part": part["name"],
                        "kind": "parked",
                        "hinge_to_hinge": True,
                        **_bend(stock, count, 180, span / 2),
                    }
                )
            continue
        turns.append(
            {
                "part": op.get("name"),
                "kind": op["kind"],
                **_bend(stock, len(access["contacts"]), 180, run),
            }
        )
    return turns


def _stations(order, material, parts):
    """Actual fan runs on the square. Shared runs are charged once."""
    half = SIZE / 2
    stations = []
    shapes = []
    for step in order["fan_passes"]:
        for lo, hi in step.get("stations", []):
            axis = step["axis"]
            i = "xy".index(axis)
            center = (lo + hi) / 2
            members = [
                k
                for k, p in material.items()
                if abs(p["tip"][i] - center) < 1e-6
                and abs(abs(p["tip"][1 - i]) - half) < 1e-6
            ]
            clients = [k for k in members if k in parts]
            returns = [k for k in members if k not in parts]
            stations.append(
                {
                    "axis": axis,
                    "interval": [lo, hi],
                    "members": clients,
                    "returns": returns,
                    "crossings": [],
                }
            )
            shapes.append(
                sh.box(lo, -half, hi, half) if i == 0 else sh.box(-half, lo, half, hi)
            )
    for i, (p, shape) in enumerate(zip(stations, shapes, strict=True)):
        for name in p["members"]:
            parts[name]["station"] = i
            parts[name]["shared"] = [n for n in p["members"] if n != name]
        for j, q in enumerate(stations[:i]):
            if q["axis"] != p["axis"]:
                area = shape.intersection(shapes[j]).area
                p["crossings"].append({"station": j, "area": area})
                q["crossings"].append({"station": i, "area": area})
    return stations


def _zone(stats, region):
    from shapely.geometry import mapping

    return {
        **stats,
        "source": mapping(region),
        "hidden": max(0.0, stats["paper"] - stats["area"]),
    }


def _map(parts, stations):
    lines = ["部位  原紙%  最大層  根元の空き(前/後)  同じ帯を使う部位"]
    for name, row in parts.items():
        a, b = row["root_slack"]
        others = "・".join(row["shared"]) or "―"
        lines.append(
            f"{name}  {100 * row['paper'] / SIZE**2:.2f}  {row['peak']}  {a:.2f}/{b:.2f}  {others}"
        )
    lines.append("原紙上の帯  供給先  返す端の数  交差する帯の番号")
    for i, s in enumerate(stations):
        a, b = s["interval"]
        ids = "・".join(s["members"]) or "―"
        crosses = " ".join(str(v["station"]) for v in s["crossings"]) or "―"
        lines.append(
            f"{i} {s['axis']}[{a:.2f},{b:.2f}]  {ids}  {len(s['returns'])}  {crosses}"
        )
    return "\n".join(lines)


def analyze(
    folder,
    subject,
    thin=None,
    allow=None,
    *,
    sheet_mm=250.0,
    thickness_mm=0.08,
    gap_mm=0.01,
    bend_radius_mm=0.12,
):
    """Audit a folded design, using hypothetical stock unless explicitly supplied.

    Source polygons partition the square. Hidden material means area in
    excess of one projected layer, not necessarily free paper. Overlapping
    fan runs identify coupling, never additional area to add to the budget.
    Slack is a local translation limit before adjacent footprints or the
    bounding box, not a guarantee that a translated CP can fold.
    """
    folder = Path(folder)
    stock = _stock(sheet_mm, thickness_mm, gap_mm, bend_radius_mm)
    f, projected, _, digest = _source(folder)
    report = load(folder / "report.json")
    order = load(folder / "order.json")
    budget = inspect(folder, subject, thin, allow)
    sources, body = _sources(f, projected, budget)
    turns = _turns(folder, stock, f, projected, report, digest, order)
    rows = [
        {"id": k, "side": p["side"], "at": p["at"], "width": p["width"]}
        for k, p in projected.items()
    ]
    links = _links(rows, report["body"])
    material = report["material"]["parts"]
    parts = {}
    for name, stats in budget["parts"].items():
        parts[name] = {
            **_zone(stats, sources[name]),
            **links[name],
            "tip": material[name]["tip"],
            "roots": material[name]["roots"],
            "margin_mm": min(
                (t["margin_mm"] for t in turns if t["part"] == name), default=None
            ),
        }
    stations = _stations(order, material, parts)
    physical = {
        "assumptions": {
            "sheet_mm": sheet_mm,
            "thickness_mm": thickness_mm,
            "gap_mm": gap_mm,
            "bend_radius_mm": bend_radius_mm,
            "model": "uncompressed circular bend",
        },
        "peak_mm": budget["peak"] * thickness_mm + (budget["peak"] - 1) * gap_mm,
        "min_margin_mm": min((t["margin_mm"] for t in turns), default=None),
        "risk_count": sum(t["margin_mm"] < 0 for t in turns),
        "turns": turns,
        "scope": "Local hinge seams and accessible packet grips only. Fan closure, friction, compression, slip limits and full swept volume untested.",
        "physical": "unknown",
    }
    return {
        "cp_sha256": digest,
        "parts": parts,
        "body": _zone(budget["body"], body),
        "paper": budget["paper"],
        "hidden": budget["paper"] - budget["area"],
        "branch_routes": [
            {
                "id": q["id"],
                "tips": q["tips"],
                "depth": q["depth"],
                "depth_limit": q["clearance"],
                "parent": q["parent"],
                "hinge": q["hinge"],
            }
            for q in load(folder / "pose.steps.json").get("branches", [])
        ],
        "peak": budget["peak"],
        "thickness": physical,
        "stations": stations,
        "map": _map(parts, stations),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--brief", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--sheet-mm", type=float, default=250)
    parser.add_argument("--thickness-mm", type=float, default=0.08)
    parser.add_argument("--gap-mm", type=float, default=0.01)
    parser.add_argument("--bend-radius-mm", type=float, default=0.12)
    args = parser.parse_args()
    b = load(args.brief or args.trial.parent / "brief.json")
    result = analyze(
        args.trial,
        b["subject"],
        b.get("thin"),
        b.get("allow"),
        sheet_mm=args.sheet_mm,
        thickness_mm=args.thickness_mm,
        gap_mm=args.gap_mm,
        bend_radius_mm=args.bend_radius_mm,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    else:
        print(result["map"])
        g = result["thickness"]
        print(
            f"仮定した紙での最大厚み {g['peak_mm']:.3f} mm、曲げ代不足の候補 {g['risk_count']} 箇所。実紙は未確認。"
        )
