"""Fold a square's corners to its centre, then build flaps on the four new ridges.

python3 scripts/internal_base.py spec.json out --flat-folder-dir PATH
Accepts a compose_parts spec (optional "returns": {"id":[6,18]} for
pleated_limb or "narrow": {"id":width} for one strip) or branch_fold spec.
Optional "profile", "arch" use articulate conventions.
Design distances are on a 400-unit *folded* diamond. Reported distances and
the pose use a 400-unit *original* square. Each design unit is 1/sqrt(2).
No approach path or finite paper thickness is certified by this static lift.
"""

import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path

import branch_fold
from articulate import _arch, _joints, _mesh, _pose, _support
from compose_parts import compose
from creative_design import load, save
from dotfold import FLAT_REV, verify_flat
from edge_layers import check_square
from field_design import EPS, HALF, SIZE, Graph, clean, fixed_state, require, solve
from field_measure import outline
from narrow_flap import _frame, measure, narrow
from shapely import LineString, Polygon, get_parts

SCALE = math.sqrt(0.5)


def _centre(p):
    u, v = p
    return clean(((u + v) / 2, (v - u) / 2))


def _diamond(p):
    x, y = p

    def t(q):
        return q if abs(q) <= HALF else math.copysign(SIZE, q) - q

    return clean((t(x - y), t(x + y)))


def _base():
    g = Graph()
    for i in (-HALF, HALF):
        g.add((-HALF, i), (HALF, i), "B")
        g.add((i, -HALF), (i, HALF), "B")
        for j in (-HALF, HALF):
            g.add((i, 0), (0, j), "V")
    return g.fold()


def _lift(base, model):
    """Transfer the design to each panel, reversing mountains on turned tabs."""
    g = Graph()
    sheet = [clean(p) for p in base["V"]]
    image = [_diamond(p) for p in sheet]
    for (a, b), m in zip(base["EV"], base["EA"], strict=True):
        g.add(sheet[a], sheet[b], m)
    strokes = [
        (LineString([model["V"][i] for i in e]), m)
        for e, m in zip(model["EV"], model["EA"], strict=True)
        if m != "B"
    ]
    for face in base["FV"]:
        patch = Polygon([image[i] for i in face])
        inverse = branch_fold._inverse(sheet, image, patch, face)
        turned = (
            patch.exterior.is_ccw != Polygon([sheet[i] for i in face]).exterior.is_ccw
        )
        for line, m in strokes:
            for cut in get_parts(line.intersection(patch).difference(patch.boundary)):
                if cut.length > EPS:
                    g.add(
                        inverse(cut.coords[0]),
                        inverse(cut.coords[-1]),
                        {"V": "M", "M": "V"}[m] if turned else m,
                    )
    return g.fold()


def _register(f, model):
    """Find the similarity by measured paper correspondences, including parity."""
    loc = {tuple(clean(p)): complex(*q) for p, q in zip(f["V"], f["Vf"], strict=True)}
    require(
        all(tuple(_centre(p)) in loc for p in model["V"]),
        "lost crease junction in central diamond",
    )
    observed = [loc[tuple(_centre(p))] for p in model["V"]]
    wanted = [complex(*q) for q in model["Vf"]]
    k = max(range(len(wanted)), key=lambda i: abs(wanted[i] - wanted[0]))
    for flip in (False, True):

        def relative(z, flip=flip):
            t = z - observed[0]
            return t.conjugate() if flip else t

        scale = (wanted[k] - wanted[0]) / relative(observed[k])
        if abs(abs(scale) * SCALE - 1) > EPS:
            continue
        if all(
            abs(relative(v) * scale + wanted[0] - w) < EPS
            for v, w in zip(observed, wanted)
        ):
            pts = [relative(complex(*q)) * scale + wanted[0] for q in f["Vf"]]
            mapped = dict(f, Vf=[clean((v.real, v.imag)) for v in pts])
            delta = outline(mapped).symmetric_difference(outline(model)).area
            require(delta < EPS, "interior collapse changed outline")
            return mapped, delta * SCALE**2
    raise ValueError("interior collapse changed material mapping")


def _scaled(p):
    return [x * SCALE for x in p]


def _trace(mapped, parts, material):
    """Separate the original ridge apex from the actually exposed end."""
    images = {}
    lookup = {}
    for p, q in zip(mapped["V"], mapped["Vf"], strict=True):
        images[tuple(clean(p))] = q
        lookup.setdefault(tuple(q), []).append(clean(p))
    projected = {}
    source = {}
    for name, part in parts.items():
        root, end = part["roots"], part["end"]
        p = {k: part[k] for k in ("side", "parent") if k in part}
        p.update(
            roots=list(map(_scaled, root)),
            end=list(map(_scaled, end)),
            width=math.dist(*root) * SCALE,
            length=part["length"] * SCALE,
        )
        p["end_width"] = math.dist(*end) * SCALE
        src = {
            key: [lookup.get(tuple(clean(q)), []) for q in values]
            for key, values in [("root_preimages", root), ("end_preimages", end)]
        }
        require(
            all(src["root_preimages"]) and all(src["end_preimages"]),
            f"missing support for {name}",
        )
        if name in material:
            entry = material[name]
            tip = _centre(entry["tip"])
            roots = list(map(_centre, entry["roots"]))
            require(
                max(map(abs, tip)) < HALF - EPS
                and images[tuple(tip)] == clean(part["material_tip"]),
                "tip not inside original sheet",
            )
            require(
                sorted(images[tuple(r)] for r in roots) == sorted(map(clean, root)),
                "root mismatch",
            )
            src.update(
                tip=tip, roots=roots, boundary_distance=HALF - max(map(abs, tip))
            )
            p["material_tip"] = _scaled(images[tuple(tip)])
        source[name] = src
        projected[name] = p
    return projected, source


def _finish(mapped, parts, anchors, profile, arch, digest, path):
    require(
        isinstance(profile, dict) and profile.keys() <= parts.keys(), "unknown part"
    )
    spine = _arch(anchors, parts, arch)
    resolved = {
        k: _support(parts[k], v, spine, arch) if isinstance(v, dict) else v
        for k, v in profile.items()
    }
    joints = list(_joints(parts, resolved))

    def pose(point):
        return _scaled(_pose(point, joints, spine, arch))

    model, worst = _mesh(mapped, [r[-1] for r in joints + spine], pose)
    height = [p[2] for p in model["vertices_coords"]]
    ends = {k: list(map(pose, p["end"])) for k, p in parts.items()}
    for name, target in profile.items():
        if isinstance(target, dict):
            plane = SCALE * target["ground"]
            require(
                abs(min(p[2] for p in ends[name]) - plane) < EPS
                and abs(min(height) - plane) < EPS,
                "inconsistent support",
            )
    summary = {
        "cp_sha256": digest,
        "profile": profile,
        "arch": arch,
        "resolved": resolved,
        "end_edges": ends,
        "z_range": [min(height), max(height)],
        "max_distance_error": worst,
        "panels": len(model["faces_vertices"]),
        "design_unit": SCALE,
        "scope": "Static panel isometry and seams only. Motion, contact and thickness unknown.",
    }
    model["articulate:pose"] = summary
    save(path, model)
    return summary


def build(spec, folder, source, *, timeout=20):
    source = verify_flat(source)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    save(folder / "spec.json", spec)
    design = dict(spec)
    profile = design.pop("profile", {})
    arch = design.pop("arch", None)
    pleat = design.pop("narrow", {})
    rails = design.pop("returns", {})
    require(
        isinstance(rails, dict) and not (rails and pleat), "choose returns or narrow"
    )
    require(isinstance(pleat, dict) and len(pleat) <= 1, "use one parallel return")
    atom = folder / "template"
    if "forks" in design:
        require(
            not pleat and not rails, "narrowing across forked shoulders is unresolved"
        )
        report = branch_fold.build(design, atom, source, timeout=timeout)
        model, parts, anchors = branch_fold.articulation(
            design, load(atom / "state.json")["fold"]
        )
    else:
        if rails:
            import pleated_limb

            report = pleated_limb.build(design, rails, atom, source, timeout=timeout)
        else:
            report = compose(design, atom, source, timeout=timeout, fine=True)
        if pleat:
            name, width = next(iter(pleat.items()))
            report = narrow(
                atom, name, width, folder / "strip", source, timeout=timeout
            )
            atom = folder / "strip"
        meta = report["material"]
        f = load(atom / "state.json")["fold"]
        image, vertices, region = _frame(f, meta, meta["body"])
        anchors = [vertices[tuple(a)] for a in meta["anchors"]]
        parts = measure(region, meta["body"], design["parts"], meta["parts"], vertices)
        model = dict(f, Vf=image)
    base = solve(source, folder, "diamond", _base(), timeout=timeout, fine=True)
    check_square(base)
    graph = _lift(base["fold"], model)
    cp, state = fixed_state(graph, folder, source, timeout=timeout, fine=True)
    layers = check_square(state)
    # Every positive-area point in the folded diamond has two sources.
    # Lengths shrink by sqrt(2), hence the projected coverage must halve.
    require(
        layers["max_layers"] == 2 * report["layers"]["max_layers"]
        and abs(2 * layers["coverage_area"] - report["layers"]["coverage_area"]) < EPS,
        "inconsistent coverage of the central diamond",
    )
    mapped, delta = _register(state["fold"], model)
    projected, origins = _trace(mapped, parts, report["material"]["parts"])
    digest = hashlib.sha256(cp.read_bytes()).hexdigest()
    result = {
        "design": spec,
        "flat_folder": FLAT_REV,
        "cp_sha256": digest,
        "material": {"parts": origins, "body": _scaled(anchors[-1])},
        "frame": "Body top left, positive right and down",
        "projected": projected,
        "outline": list(map(_scaled, outline(mapped).exterior.coords)),
        "silhouette_error_area": delta,
        "layers": layers,
        "design_unit": SCALE,
        "template_layers": report["layers"],
        "motion": "unknown",
        "physical": "unknown",
    }
    save(folder / "report.json", result)
    if profile or arch:
        result["pose"] = _finish(
            mapped, parts, anchors, profile, arch, digest, folder / "pose.fold"
        )
        save(folder / "report.json", result)
    return result


def recipes(family, style="natural"):
    """Example intent-to-layout seeds. They are design choices, not anatomy estimates."""
    require(family in ("insect", "bird", "plant", "fantasy"), "unknown interior study")
    moving = style in ("dynamic", "powerful", "躍動的", "力強い")
    compact = style in (
        "cute",
        "abstract",
        "geometric",
        "かわいらしい",
        "抽象的",
        "幾何学的",
    )
    profile = {}

    def part(name, side, t, w, l, bends):
        profile[name] = [[0, bends[0]], [0.56, bends[1]]]
        return {"id": name, "side": side, "at": t, "width": w, "length": l}

    def bilateral(rows):
        return [
            part(label + name, side, t, w, d, (a + hand * asym, b))
            for label, side, hand in [("左", "left", -1), ("右", "right", 1)]
            for name, t, w, d, a, b in rows
        ]

    asym = 12 if moving else 0 if compact else 3
    if family == "insect":
        terms = [
            part("左触角", "top", 34, 36, 27, (27, -34)),
            part("右触角", "top", 118, 36, 27, (38, -26)),
            part("腹端", "bottom", 76, 30, 18, (-14, 32)),
        ]
        legs = bilateral(
            [
                ("前脚", 37, 32, 22, (30 if moving else 8), -55),
                ("中脚", 77, 32, 22, 15, -73),
                ("後脚", 123, 32, 22, 7, -44),
            ]
        )
        d = {"parts": terms + legs}
    elif family == "bird":
        wings = bilateral([("翼", 86, 80, 60, 58 if moving else 34, -40)])
        d = {
            "parts": [
                part("頭", "top", 90, 48, 36, (42, -60)),
                part("尾", "bottom", 90, 48, 36, (-8, 24)),
                *wings,
            ]
        }
        if not compact:
            d["narrow"] = {"頭": 18}
    else:

        def fork(name, length, offset):
            profile[name] = [[0, 26 if name != "尾" else -12]]
            tips = []
            for sign, label in [(-1, "左"), (0, "中"), (1, "右")]:
                profile[name + label] = [
                    [0, (12 if not sign else -20 + sign * asym)],
                    [0.61, -17 if not sign else 26],
                ]
                tips.append(
                    {
                        "id": name + label,
                        "offset": sign * offset,
                        "width": 12,
                        "length": 9,
                    }
                )
            return {"id": name, "length": length, "inset": [12, 12], "tips": tips}

        if family == "plant":
            slots = [{"at": 58, "width": 82, "top": fork("萼", 24, 20)}]
            d = {
                "forks": slots,
                "height": 156,
                "corners": [12, 44],
                "sides": bilateral([("葉", 72, 48, 24, 27, -47)]),
            }
        else:
            slots = [
                {
                    "at": 62,
                    "width": 80,
                    "top": fork("冠", 18, 18),
                    "bottom": fork("尾", 24, 18),
                }
            ]
            d = {
                "forks": slots,
                "height": 162,
                "corners": [10, 16],
                "sides": bilateral(
                    [("翼", 52, 40, 22, 45, -51), ("後肢", 102, 40, 22, 5, -47)]
                ),
            }
    return dict(
        d,
        profile=profile,
        arch=[
            "y" if family != "insect" else "x",
            -22 if moving else -10 if compact else -15,
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--flat-folder-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = build(load(args.spec), args.output, args.flat_folder_dir)
        print(json.dumps(report["layers"]))
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        parser.error(str(exc))
