#!/usr/bin/env python3
"""Find hidden material and preview opening a packet around an existing hinge.
Use saved Oriedita cells only. No changes to the model or inference of access.
"""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

from shapely import LineString, Point, Polygon, box, union_all
from shapely.affinity import affine_transform, rotate
from shapely.errors import GEOSException

from base_preview import edges, layer_polygons, visible_view
from compare_faces import read_json, sha256

TOL = 1e-5  # FOLD coordinates in the existing 0..1000 convention
AREA_TOL = 0.01


def load(folder):
    folder = Path(folder)
    root = folder / "validation"
    report = read_json(root / "report.json")
    fold = root / "candidate.fold"
    model = root / "folded-model.json"
    hashes = {"fold": sha256(fold), "foldedModel": sha256(model)}
    if (report.get("success") is not True or
            sha256(folder / "candidate.cp") != report.get("input_sha256") or
            hashes != report.get("evidence_sha256")):
        raise ValueError("CP, FOLD and folded model must match the saved successful run")
    return read_json(fold), read_json(model), dict(cp=report["input_sha256"], **hashes)


def polygon(points):
    p = Polygon(points)
    if not p.is_valid or p.area <= 0 or not math.isfinite(p.area):
        raise ValueError("expected a simple positive area polygon")
    return p


def register(fold, model, back):
    verts = fold["vertices_coords"]
    faces = fold["faces_vertices"]
    material = [polygon([verts[i] for i in face]) for face in faces]
    whole = union_all(material)
    if (whole.symmetric_difference(box(0, 0, 1000, 1000)).area > AREA_TOL or
            abs(sum(p.area for p in material) - 1e6) > AREA_TOL):
        raise ValueError("use a single square 0..1000 FOLD with a full face partition")
    # Oriedita face IDs do not have to equal indices in faces_vertices.
    ids = {}
    for f in model["faces"]:
        p = Point(f["flatCentroid"]["x"], f["flatCentroid"]["y"])
        matches = [i for i, shape in enumerate(material) if shape.contains(p)]
        if len(matches) != 1 or matches[0] in ids:
            raise ValueError("ambiguous face correspondence")
        ids[matches[0]] = f["faceId"]
    if len(set(ids.values())) != len(faces):
        raise ValueError("missing or duplicate face id")
    cells = []
    for cell, ring in layer_polygons(model):
        stack = cell["stackTopToBottom"]
        if (not stack or len(set(stack)) != len(stack) or not set(stack) <= set(ids.values())
                or stack[0] != cell["topFace"]):
            raise ValueError("inconsistent layer stack")
        cells.append((stack[::-1] if back else stack, polygon([(z.real, z.imag) for z in ring])))
    keys = {str(i): [x / 1000, y / 1000] for i, (x, y) in enumerate(verts)}
    _, coords, view = visible_view(fold, model, keys)
    if view != "Oriedita layer cells":
        raise ValueError("ambiguous registration, do not infer hidden faces")
    xy = [coords[str(i)] for i in range(len(verts))]
    folded = {ids[i]: polygon([xy[j] for j in face]) for i, face in enumerate(faces)}
    occupied = union_all([p for _, p in cells])
    if abs(sum(p.area for _, p in cells) - occupied.area) > AREA_TOL:
        raise ValueError("overlapping layer cells")
    inventory = []
    for i, fid in sorted(ids.items()):
        region = union_all([p for stack, p in cells if fid in stack])
        if (region.symmetric_difference(folded[fid]).area > AREA_TOL or
                abs(material[i].area - region.area) > AREA_TOL):
            raise ValueError("face coverage inconsistent with material coordinates")
        visible = sum(p.area for stack, p in cells if stack[0] == fid)
        covers = {k for stack, _ in cells if fid in stack for k in stack[:stack.index(fid)]}
        inventory.append(dict(face=fid, fold_face=i, vertices=faces[i],
                              paper_fraction=round(material[i].area / 1e6, 9),
                              hidden_fraction=round(1 - visible / region.area, 8),
                              covering_faces=sorted(covers)))
    return ids, xy, material, folded, cells, occupied, inventory


def hinges(fold, ids):
    """Cut the face adjacency graph at one edge. A cycle means no simple hinge here."""
    incidence = defaultdict(list)
    for i, face in enumerate(fold["faces_vertices"]):
        for a, b in edges(face):
            incidence[tuple(sorted((a, b)))].append(ids[i])
    graph = defaultdict(list)
    creases = {}
    if len(fold["edges_vertices"]) != len(fold["edges_assignment"]):
        raise ValueError("incomplete edge assignments")
    for i, (edge, assignment) in enumerate(zip(fold["edges_vertices"], fold["edges_assignment"])):
        pair = incidence.pop(tuple(sorted(edge)), [])
        if assignment == "B" and len(pair) == 1:
            continue
        if len(pair) != 2 or assignment not in ("M", "V", "F"):
            raise ValueError("inconsistent edge incidence or assignment")
        u, v = pair
        graph[u].append((i, v))
        graph[v].append((i, u))
        if assignment != "F":
            creases[i] = pair
    if incidence:
        raise ValueError("missing FOLD edges")
    for i, (u, v) in creases.items():
        seen = set()
        todo = [u]
        while todo:
            node = todo.pop()
            if node not in seen:
                seen.add(node)
                todo.extend(other for j, other in graph[node] if j != i)
        if v not in seen:
            yield i, seen
            yield i, set(ids.values()) - seen


def reflection(a, b):
    x, y = a
    v = complex(*b) - complex(*a)
    if abs(v) < TOL:
        raise ValueError("degenerate axis")
    # Reflection z -> a + (v / conjugate(v)) * conjugate(z - a)
    k = v / v.conjugate()
    c, s = k.real, k.imag
    return [c, s, s, -c, x - c*x - s*y, y - s*x + c*y]


def analyze(folder, back=False, protect=(), limit=5, svg=None, gap=None, min_gap=None):
    if gap is not None:
        if len(gap) != 2 or gap[0] == gap[1]:
            raise ValueError("gap requires two distinct feature names")
        protect = list(dict.fromkeys([*protect, *gap]))
    if min_gap is not None and (not gap or not math.isfinite(min_gap) or min_gap < 0):
        raise ValueError("min_gap requires a gap and a finite nonnegative threshold")
    fold, model, hashes = load(folder)
    ids, xy, material, folded, cells, outline, inventory = register(fold, model, back)
    points, projected = {}, {}
    if protect:
        path = Path(folder) / "features.json"
        features = read_json(path)
        hashes["features"] = sha256(path)
        for name in protect:
            if name not in features:
                raise ValueError(f"unknown feature {name}")
            x, y = features[name]
            if not all(type(q) in (int, float) and 0 <= q <= 1 for q in (x, y)):
                raise ValueError("expected normalized feature coordinates")
            points[name] = Point(x * 1000, y * 1000)
        _, view_points, view = visible_view(fold, model, {k: features[k] for k in points})
        if view != "Oriedita layer cells":
            raise ValueError("ambiguous landmark projection")
        projected = {k: Point(xy) for k, xy in view_points.items()}
    if gap:
        chord = LineString([projected[k] for k in gap])
        if chord.length <= TOL:
            raise ValueError("coincident endpoints do not define an observable gap")
    trials, rejected, shapes = [], [], {}
    for edge, packet in hinges(fold, ids):
        a, b = fold["edges_vertices"][edge]
        name = f"e{edge}-f{min(packet)}"
        flat_axis = [fold["vertices_coords"][i] for i in (a, b)]
        moved = [i for i, fid in ids.items() if fid in packet]
        paper = union_all([material[i] for i in moved])
        mirror = reflection(xy[a], xy[b])
        # Membership belongs to the flat sheet, motion to the folded frame.
        blocked = [key for key, p in points.items()
                   if paper.distance(p) < TOL and
                   projected[key].distance(affine_transform(projected[key], mirror)) > TOL]
        if blocked:
            rejected.append(dict(id=name, moves_protected=blocked))
            continue
        old = union_all([folded[fid] for fid in sorted(packet)])
        rest = union_all([poly for fid, poly in folded.items() if fid not in packet])
        new = affine_transform(old, mirror)
        contact = [key for key, p in projected.items() if new.distance(p) <= TOL]
        space = None
        if gap:
            # Total unoccupied length need not be one continuous interval.
            remaining = chord.difference(rest.union(new))
            segments = getattr(remaining, "geoms", [remaining])
            longest = max((g.length for g in segments), default=0)
            space = dict(features=list(gap), before=chord.difference(outline).length,
                         after=remaining.length, longest_after=longest,
                         runs_after=sum(g.length > TOL for g in segments))
            if min_gap is not None and longest + TOL < min_gap:
                rejected.append(dict(id=name, gap_below=min_gap, gap=space))
                continue
        gain = new.difference(outline)
        loss = outline.difference(rest.union(new))
        occluders, hidden, interleaved = set(), 0, False
        for stack, shape in cells:
            indices = [j for j, fid in enumerate(stack) if fid in packet]
            if not indices:
                continue
            if indices[0] > 0:
                hidden += shape.area
                occluders.update(stack[:indices[0]])
            if indices[-1] - indices[0] + 1 != len(indices):
                interleaved = True
        hidden_ratio = round(hidden / old.area, 8)
        if gain.area > AREA_TOL:
            purpose = "輪郭に突起を出す。幅が要るなら根元の長さと突出方向を先に確認"
        elif loss.area > AREA_TOL:
            purpose = "輪郭の切れ込みや負の空間に使う。消える輪郭が必須部位にかからないか確認"
        else:
            purpose = "輪郭を保つ色替えや内側の支えを検討。表に来る面と固定方法は未決定"
        access = ("層が入り組む。単独で引かず、閉じる前の工程へ戻って分離を検討" if interleaved
                  else "覆う面が閉じる前に分岐して確認" if occluders
                  else "軸の両端を基準に、隣の面が連動しない範囲を確認")
        trials.append(dict(id=name, fold_edge=edge, assignment=fold["edges_assignment"][edge],
                           axis_material=flat_axis, axis_projected=[xy[a], xy[b]],
                           packet=sorted(packet), paper_fraction=round(paper.area / 1e6, 9),
                           covered_footprint=hidden_ratio, occluders=sorted(occluders),
                           projected_contacts=contact, gap=space,
                           interleaved=interleaved, gain=round(gain.area / 1e6, 9),
                           loss=round(loss.area / 1e6, 9),
                           overlaps_fixed=round(new.intersection(rest).area / 1e6, 9),
                           explore=purpose, access_probe=access))
        shapes[name] = (paper, old, gain, loss, rest.union(new), flat_axis, [xy[a], xy[b]])
    # Favor covered material per unit of sheet moved. This is an exploration order.
    trials.sort(key=lambda r: (r["interleaved"], -r["covered_footprint"],
                               r["loss"], r["paper_fraction"], -r["gain"], r["id"]))
    if svg:
        if not trials:
            raise ValueError("no simple unprotected hinge for the requested diagram")
        first = trials[0]["id"]
        draw(svg, fold, first, outline, shapes[first], back, chord if gap else None)
    return dict(status="projection_hypotheses_only", sha256=hashes,
                view="back" if back else "front", protected_points=list(protect),
                inventory=inventory, excluded=rejected, count=len(trials), trials=trials[:limit],
                scope="FOLD indices start at 0, face IDs follow Oriedita. Areas normalized by sheet area "
                      "except hidden_fraction (face area) and covered_footprint (packet silhouette). "
                      "One bridge edge opened flat. Access, order after opening, occlusion of protected "
                      "points, collision, pose and physical recovery unknown.")


def draw(path, fold, name, outline, shapes, back, chord=None):
    paper, old, gain, loss, after, axis, projected = shapes
    primitives = []
    note = "紫の線を軸に、黄の束を平面上で反転。緑は増える部分、赤は失う部分を示します。"
    if chord is not None:
        # Keep the screen transform common to the before and after states.
        (u, v), (x, y) = chord.coords
        theta = (math.pi / 2 - math.atan2(y-v, x-u)) % math.pi - math.pi / 2

        def align(g):
            return rotate(g, theta, origin=(0, 0), use_radians=True)

        note = (f"点線上の空白は {chord.difference(outline).length:.2f} から "
                f"{chord.difference(after).length:.2f} へ（原紙の一辺は 1000）。"
                "緑は増える部分、赤は失う部分です。")
        outline, old, gain, loss, after, chord = map(align, (outline, old, gain, loss, after, chord))
        projected = list(align(LineString(projected)).coords)
    bounds = outline.union(after).bounds
    spread = max(1000, bounds[2]-bounds[0], bounds[3]-bounds[1])
    scale = 315 / spread
    for n, (heading, base, active, extra, line) in enumerate([
            ("01   展開図で動かす束", box(0, 0, 1000, 1000), paper, None, axis),
            ("02   現在の投影と束の位置", outline, old, None, projected),
            ("03   開いた仮定での輪郭差", after, gain, loss, projected)]):
        x = 200 + n*390
        primitives += [f'<text x="{x-163}" y="104" font-size="18" font-weight="600">{heading}</text>']
        l, t, r, b = bounds if n else (0, 0, 1000, 1000)
        def place(p):
            return (x + (-1 if back and n else 1)*scale*(p[0]-(l+r)/2),
                    294 + scale*(p[1]-(t+b)/2))
        def trace(points):
            return "M" + " L".join("%.3f,%.3f" % place(p) for p in points)
        def paint(shape, color):
            if shape is None or shape.is_empty or shape.area <= AREA_TOL:
                return
            if isinstance(shape, Polygon):
                d = " ".join(trace(ring.coords)+" Z" for ring in [shape.exterior, *shape.interiors])
                primitives.append(f'<path d="{d}" fill="{color}" fill-rule="evenodd" stroke="#233d49" stroke-width=".75"/>')
            elif hasattr(shape, "geoms"):
                for child in shape.geoms:
                    paint(child, color)
        paint(base, "#e0e8e8")
        paint(active, "#16ac96" if n==2 else "#efb34f")
        paint(extra, "#e67c70")
        if n == 0:
            for edge in fold["edges_vertices"]:
                d = trace([fold["vertices_coords"][i] for i in edge])
                primitives.append(f'<path d="{d}" fill="none" stroke="#334957" stroke-width=".95"/>')
        primitives.append(f'<path d="{trace(line)}" stroke="#4738bd" stroke-width="3.4"/>')
        if n > 0 and chord is not None:
            primitives.append(f'<path d="{trace(chord.coords)}" stroke="#173e52" stroke-width="1.8" stroke-dasharray="4 3"/>')
            for pt in chord.coords:
                px, py = place(pt)
                primitives.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="3" fill="#173e52"/>')
    label = "裏側" if back else "表側"
    with Path(path).open("x", encoding="utf-8") as out:
        out.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1170 548" width="1170" height="548">'
                  '<rect width="100%" height="100%" fill="#fafaf7"/><g font-family="sans-serif" fill="#163344">'
                  f'<text x="36" y="49" font-size="23" font-weight="700">隠れた紙を開いたら　／　{label}　 {name}</text>'
                  + "".join(primitives) +
                  f'<text x="36" y="493" font-size="16">{note}</text>'
                  '<text x="36" y="524" font-size="15">紫の線を軸に黄の束を開く想定です。中央の黄は隠れた層も含みます。開く経路、層順、実紙での可否は未確認です。</text></g></svg>\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("candidate", type=Path)
    p.add_argument("--back", action="store_true")
    p.add_argument("--protect", nargs="+", default=[])
    p.add_argument("--gap", nargs=2, metavar=("A", "B"), help="protect A and B, measure background between them")
    p.add_argument("--min-gap", type=float, help="minimum uninterrupted background interval, in FOLD units")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--svg", type=Path)
    a = p.parse_args()
    if not 1 <= a.limit <= 50:
        p.error("limit must be 1..50")
    try:
        result = analyze(a.candidate, a.back, a.protect, a.limit, a.svg, a.gap, a.min_gap)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, IndexError, TypeError, OSError, GEOSException, ZeroDivisionError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
