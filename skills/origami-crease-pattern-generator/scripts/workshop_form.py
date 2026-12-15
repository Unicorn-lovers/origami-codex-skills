"""Generate and measure parametric, asymmetric, single-sheet flap studies."""

import subprocess
from collections import defaultdict
from itertools import product
from math import isfinite
from pathlib import Path
from statistics import mean

from compose_parts import compose, layout
from creative_design import load, save
from packet_fold import require
from practice_search import digest
from shapely import Polygon, box, union_all

SIDES = dict(zip("LRTB", ("left", "right", "top", "bottom")))
ACTIONS = ("align", "width_scale", "depth_limit", "trim_body", "quarter")
FEATURES = (
    "body_error",
    "reach_error",
    "width_error",
    "root_error",
    "pleats",
    "shortened",
    "load",
    "alignment",
    "depth",
    "trimming",
    "thin",
    "density",
    "collision_pressure",
    "quarter",
    "potential_hits",
    "radial_error",
)
VARIANTS = tuple(
    product(
        (0, 0.12, 0.26), (0.75, 1, 1.25), (0.5, 0.8, 1.25), (False, True), (False, True)
    )
)


def check(subject):
    require(
        isinstance(subject, list) and len(subject) == 5,
        "expected family, subject, body width/height and parts",
    )
    family, name, w, h, parts = subject
    scalar = lambda x: type(x) in (int, float) and isfinite(x) and 0 < x <= 400
    label = lambda x: isinstance(x, str) and x.strip()
    require(
        label(family) and label(name) and scalar(w) and scalar(h),
        "invalid body or name",
    )
    require(isinstance(parts, list) and 1 <= len(parts) <= 40, "expected 1–40 parts")
    names = set()
    for label_, side, t, width, length in parts:
        require(label(label_) and label_ not in names and side in SIDES, "invalid part")
        names.add(label_)
        require(
            scalar(t) and t < 1 and scalar(width) and scalar(length),
            "invalid dimension",
        )


def target(subject):
    _, _, w, h, parts = subject
    faces = [box(0, 0, w, h)]
    for _, side, t, width, length in parts:

        def xy(s, r, t=t, side=side):
            return {
                "T": (w * t + s, -r),
                "B": (w * t + s, h + r),
                "L": (-r, h * t + s),
                "R": (w + r, h * t + s),
            }[side]

        faces.append(Polygon([xy(-width / 2, 0), xy(width / 2, 0), xy(0, length)]))
    return union_all(faces)


def recipe(subject, action):
    """Place opposed roots together when near enough, then invert paper consumption."""
    align, scale, cap, trim, quarter = action
    _, _, w, h, rows = subject
    groups = []
    for axis in ("TB", "LR"):
        slots = []
        for name, s, t, width, length in sorted(rows, key=lambda p: (p[2], p[1], p[0])):
            if s not in axis:
                continue
            if (
                slots
                and len(slots[-1]) == 1
                and s != slots[-1][0][1]
                and t - slots[-1][0][2] <= align
            ):
                slots[-1].append((name, s, t, width, length))
            else:
                slots.append([(name, s, t, width, length)])
        groups.append(
            [
                (
                    slot,
                    min(
                        (16, 24, 32, 48, 64),
                        key=lambda u: abs(u - scale * mean(p[3] for p in slot)),
                    ),
                )
                for slot in slots
            ]
        )
    by_side = defaultdict(list)
    for slots in groups:
        for slot, u in slots:
            for p in slot:
                by_side[p[1]].append((p, u))
    depths = dict.fromkeys(SIDES, 0)
    for s, members in by_side.items():
        # Multiples of three keep the outer rays terminating for 24/48-unit roots.
        grid = 3 if any(u % 3 == 0 for _, u in members) else 2
        limit = min(max(p[4] for p, u in members), cap * min(u for p, u in members))
        depths[s] = max(grid, grid * round(limit / grid))
    spec = {"parts": [], "body": []}
    for slots, edges, desired in zip(groups, ("LR", "TB"), (w, h)):
        room = 400 - sum(depths[e] for e in edges) - 2 * sum(u for _, u in slots)
        require(room > 0, "insufficient span")
        body = min(round(desired), room) if trim or not slots else room
        spec["body"].append(body)
        for slot, u in slots:
            at = round(body * mean(p[2] for p in slot))
            for name, side, _, _, length in slot:
                depth = depths[side]
                reach = min(depth, max(round(length), depth * 0.625))
                if quarter:
                    reach = min((depth * 0.75, depth), key=lambda v: abs(v - reach))
                spec["parts"].append(
                    {
                        "id": name,
                        "side": SIDES[side],
                        "width": u,
                        "at": at,
                        "length": reach,
                    }
                )
    return spec


def features(subject, spec, meta, action):
    _, _, w, h, rows = subject
    x, y = meta["body"]
    items = {p["id"]: p for p in spec["parts"]}
    loss = []
    pressure = []
    for name, side, t, width, length in rows:
        p = items[name]
        along = y if side in "LR" else x
        at = p["at"] / along
        loss.append(
            [abs(p["length"] / length - 1), abs(p["width"] / width - 1), abs(at - t)]
        )
        pressure.append(
            2
            * meta["depths"][SIDES[side]] ** 2
            / (p["width"] * min(at, 1 - at) * along)
        )
    body = (abs(x / w - 1) + abs(y / h - 1)) / 2
    dl, dw, dr = map(mean, zip(*loss))
    n = len(rows)
    folds = len(
        {(p["side"] in ("left", "right"), p["at"], p["width"]) for p in items.values()}
    )
    f = [
        body,
        dl,
        dw,
        dr,
        folds / n,
        len(meta["foldbacks"]) / n,
        1 - x * y / 160000,
        action[0],
        action[2],
        int(action[3]),
        mean(l / u for _, _, _, u, l in rows),
        n / 10,
        max(pressure),
        int(action[4]),
        mean(a <= 0.25 and b <= 0.25 and c <= 0.08 for a, b, c in loss),
        max(l[0] for l in loss),
    ]
    return [round(v, 9) for v in f], round((body + dl + dw + dr) / 4, 9)


def classify(exc, folder=None):
    if isinstance(exc, subprocess.TimeoutExpired):
        return "search", "timeout"
    if isinstance(exc, subprocess.CalledProcessError):
        return "layers", "no solver witness"
    message = str(exc)
    if "precision" in message:
        return "precision", message
    if "local gate" in message:
        return "mathematics", "local audit unresolved"
    if any(t in message for t in ("foldback", "hinge", "material identity")):
        return "order", message
    if folder is not None:
        return "geometry", message
    return "allocation", message


def proposals(subject):
    check(subject)
    choices = []
    excluded = []
    seen = set()
    for action in VARIANTS:
        try:
            spec = recipe(subject, action)
            key = digest(spec)
            if key in seen:
                excluded.append({"action": action, "status": "duplicate", "key": key})
                continue
            seen.add(key)
            _, meta = layout(spec)
            f, prior = features(subject, spec, meta, action)
            choices.append(
                {
                    "action": action,
                    "spec": spec,
                    "key": key,
                    "features": f,
                    "prior": prior,
                }
            )
        except ValueError as exc:
            stage, why = classify(exc)
            excluded.append(
                {"action": action, "status": "rejected", "stage": stage, "reason": why}
            )
    return sorted(choices, key=lambda r: r["prior"]), excluded


def score(subject, report, state):
    """Read independently checked endpoints and the solver's contour, not the specification."""
    if report.get("frame") == "Body top left, positive right and down":
        return measured_score(subject, report, state, lambda q: q)
    meta = report["material"]
    f = state["fold"]
    images = {tuple(p): q for p, q in zip(f["V"], f["Vf"])}
    a, b, c, _ = [images[tuple(p)] for p in meta["anchors"]]
    sx = 1 if b[0] > a[0] else -1
    sy = 1 if c[1] > a[1] else -1

    def local(pt):
        return ((pt[0] - a[0]) * sx, (pt[1] - a[1]) * sy)

    return measured_score(subject, report, state, local)


def measured_score(subject, report, state, local):
    """Use a body-relative view of the observed outline and material roots."""
    _, _, w, h, rows = subject
    x, y = report["material"]["body"]
    f = state["fold"]
    actual = Polygon(
        [(u + (w - x) / 2, v + (h - y) / 2) for u, v in map(local, report["outline"])]
    )
    ideal = target(subject)
    iou = actual.intersection(ideal).area / actual.union(ideal).area
    losses = []
    detail = []
    for name, side, t, width, length in rows:
        p = report["projected"][name]
        require(p["side"] == SIDES[side], "wrong side")
        k = int(side in ("L", "R"))
        center = mean(local(r)[k] for r in p["roots"]) / (y if k else x)
        errors = {
            "length": abs(p["length"] / length - 1),
            "width": abs(p["width"] / width - 1),
            "position": abs(center - t),
        }
        ok = (
            errors["length"] <= 0.25
            and errors["width"] <= 0.25
            and errors["position"] <= 0.08
        )
        detail.append(
            {
                "name": name,
                "side": side,
                "errors": errors,
                "within": ok,
                "slender": length > width,
            }
        )
        losses.append(ok)
    metrics = report["layers"]
    return {
        "iou": iou,
        "parts": mean(losses),
        "part_details": detail,
        "utilization": metrics["coverage_area"] / 160000,
        "max_layers": metrics["max_layers"],
        "faces": metrics["faces"],
        "creases": sum(v in ("M", "V") for v in f["EA"]),
        "cp_sha256": report["cp_sha256"],
    }


def attempt(subject, item, out, source, timeout, *, fine=False):
    path = Path(out)
    result = {**item}
    try:
        report = compose(item["spec"], path, source, timeout=timeout, fine=fine)
        result.update(
            status="verified", **score(subject, report, load(path / "state.json"))
        )
    except (subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        stage, reason = classify(exc, path)
        result.update(status="unresolved", stage=stage, reason=reason)
    save(path / "trial.json", result)
    return result


def variations(subject, row, weak):
    """Vary only the weak component, its linked roots and consumed material.

    Align the old and new bodies at the same fractional landmarks. In contrast
    to a global depth cap this can extend a single group without inflating others.
    """
    from copy import deepcopy

    spec = row["spec"]
    reference = {r[0]: r for r in subject[4]}
    sides = set()
    for p in row["part_details"]:
        category = "thin_" if p["slender"] else "broad_"
        if any(
            weak.get(category + k, 0) > 0.10 and p["errors"][k] > tol
            for k, tol in (("length", 0.25), ("width", 0.25), ("position", 0.08))
        ):
            sides.add(SIDES[p["side"]])
    for side in sorted(sides):
        group = [p for p in spec["parts"] if p["side"] == side]
        wanted = max(reference[p["id"]][4] for p in group)
        for scale in (0.75, 0.875, 1, 1.125):
            for width_mode in ("same", "fit"):
                for trim in (False, True):
                    for rounding in (2, 3, 4):
                        s = deepcopy(spec)
                        depth = max(
                            rounding, round(wanted * scale / rounding) * rounding
                        )
                        axis = int(side in ("left", "right"))
                        normal = 1 - axis
                        orig = max(p["length"] for p in group)
                        s["body"][normal] += orig - depth
                        widths = {}
                        for p in group:
                            old = p["width"]
                            widths[p["at"], old] = (
                                old
                                if width_mode == "same"
                                else min(
                                    (12, 16, 20, 24, 28, 32, 36, 40, 48, 56, 64),
                                    key=lambda u: abs(reference[p["id"]][3] - u),
                                )
                            )
                        s["body"][axis] -= 2 * sum(
                            v - w for (_, w), v in widths.items()
                        )
                        for p in s["parts"]:
                            j = int(p["side"] in ("left", "right"))
                            if j == axis:
                                p["width"] = widths.get(
                                    (p["at"], p["width"]), p["width"]
                                )
                            if p["side"] == side:
                                p["length"] = (
                                    min(
                                        (depth, depth * 0.75),
                                        key=lambda u: abs(u - reference[p["id"]][4]),
                                    )
                                    if trim
                                    else depth
                                )
                            p["at"] = round(p["at"] * s["body"][j] / spec["body"][j])
                        yield (
                            s,
                            {
                                "side": side,
                                "depth": depth,
                                "width": width_mode,
                                "trim": trim,
                            },
                        )


def signals(spec):
    """Screen the untrimmed structure, without using a layer witness."""
    import json

    from structure_graph import Graph

    graph, meta = layout(spec)
    projection = Graph(json.dumps(graph).encode(), True)
    stretch = max(meta["depths"][p["side"]] / p["width"] for p in spec["parts"])
    signals = {
        "depth_ratio": round(stretch, 8),
        "closure": float(projection.error > 1e-7),
    }
    if projection.error <= 1e-7:
        expected = meta["body"][0] * meta["body"][1] + sum(
            p["width"] * meta["depths"][p["side"]] / 2 for p in spec["parts"]
        )
        silhouette = union_all(
            [
                Polygon([projection.point(projection.projection[a]) for a, b in face])
                for face in projection.faces
            ],
            grid_size=1e-7,
        )
        signals["spill"] = float(abs(silhouette.area - expected) > 1e-5)
    return signals
