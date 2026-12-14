"""Observe a posed sheet without subject labels, layer order or a fixed camera."""

from __future__ import annotations

from itertools import combinations
import math

import numpy as np
from shapely import Polygon, Point, union_all, get_coordinates
from shapely.affinity import scale

METRICS = {
    "elongation": "主軸に沿う細長さ",
    "relief": "最長方向に対する奥行き",
    "bend": "面の傾きのばらつき",
    "panel": "一続きの最大平面の紙面積率",
    "overlap": "主投影で重複する面積の割合",
    "contact": "同じ平面で重複する紙面積率",
    "concavity": "主投影の凸包に占める余白",
    "aperture": "主投影の凸包に占める囲まれた抜け",
    "prongs": "主投影での先端の鋭さ",
    "asymmetry": "主投影の長軸まわりの左右差",
    "return_close": "紙上で離れた頂点どうしの接近",
    "crossing": "面の内部どうしの交差の疑い",
}
# Lengths in units of sqrt(total material area).
EPS = 1e-7
GRID = 1e-9


def _read(state):
    try:
        paper, pose = ([np.asarray(f, float) for f in state[k]] for k in ("paper", "pose"))
    except (TypeError, ValueError, KeyError) as exc:
        raise ValueError("paper と pose に面の配列が必要です") from exc
    if not paper or len(paper) != len(pose):
        raise ValueError("paper と pose の面数が一致していません")
    for i, (p, q) in enumerate(zip(paper, pose)):
        if (
            p.ndim != 2
            or p.shape[1] != 2
            or len(p) < 3
            or q.shape != (len(p), 3)
            or not np.isfinite(p).all()
            or not np.isfinite(q).all()
            or np.array_equal(p[0], p[-1])
        ):
            raise ValueError(f"面{i}の頂点の対応を確認してください")
    shapes = [Polygon(p) for p in paper]
    if any(not s.is_valid or not s.area or s.area < s.convex_hull.area * (1 - 1e-8) for s in shapes):
        raise ValueError("各紙面は面積のある単純な凸多角形にしてください")
    areas = np.array([s.area for s in shapes])
    unit = math.sqrt(areas.sum())
    origin = pose[0][0]
    pts = [(p - paper[0][0]) / unit for p in paper]
    xyz = [(q - origin) / unit for q in pose]
    frames = []
    for i, (p, q) in enumerate(zip(pts, xyz)):
        # Least squares also works when the first three vertices are collinear.
        uv = np.linalg.lstsq(p - p[0], q - q[0], rcond=None)[0]
        if (
            not np.allclose(uv @ uv.T, np.eye(2), atol=1e-5, rtol=0)
            or np.max(np.abs((p - p[0]) @ uv - (q - q[0]))) > 1e-5
        ):
            raise ValueError(f"面{i}で紙面と姿勢が剛体対応しません")
        u, _, v = np.linalg.svd(uv, full_matrices=False)
        uv = u @ v
        frames.append(np.vstack([uv, np.cross(*uv)]))
    return paper, pts, xyz, areas / areas.sum(), np.array(frames), unit, origin


def _principal_frame(pts, xyz, reference):
    """Exact triangle area moments avoid dependence on vertex sampling density."""
    tri, weight = [], []
    for p, q in zip(pts, xyz):
        u, v = p[1:-1] - p[0], p[2:] - p[0]
        weight.extend(abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]))
        tri.extend(np.stack((np.broadcast_to(q[0], q[1:-1].shape), q[1:-1], q[2:]), 1))
    t = np.array(tri)
    w = np.array(weight) / sum(weight)
    center = w @ t.mean(axis=1)
    a = t - center
    s = a.sum(axis=1)
    cov = (np.einsum("i,ijk,ijl->kl", w, a, a) + (s.T * w) @ s) / 12
    values, vectors = np.linalg.eigh(cov)
    values, vectors = values[::-1].clip(0), vectors[:, ::-1]
    # Anchor signs and repeated eigenspaces to the sheet, never global XYZ.
    axes = []
    for value, vec in zip(values, vectors.T):
        tied = vectors[:, abs(values - value) <= 1e-9 * values[0]]
        candidates = reference @ tied @ tied.T
        for axis in axes:
            candidates -= np.outer(candidates @ axis, axis)
        norms = np.linalg.norm(candidates, axis=1)
        j = int(np.argmax(norms.round(9)))
        axes.append(candidates[j] / norms[j] if norms[j] > EPS else vec)
    axes[2] = np.cross(axes[0], axes[1])
    return center, np.array(axes), np.sqrt(values / values[0])


def _interval(face, signed, line):
    """Coordinates where a convex face crosses the other face's plane."""
    other = np.roll(signed, -1)
    mask = (signed > 0) != (other > 0)
    x = face @ line
    cuts = x[mask] + (np.roll(x, -1) - x)[mask] * signed[mask] / (signed - other)[mask]
    return cuts.min(), cuts.max()


def _hinges(joints, xyz, normals, areas, cues):
    if not joints:
        return
    length, i, j, ends = max(joints, key=lambda h: h[0])
    angle = math.degrees(math.acos(float(np.clip(normals[i] @ normals[j], -1, 1))))
    cues.append(
        dict(
            kind="hinge",
            faces=[i, j],
            points=ends,
            angle_deg=round(angle, 3),
            text=f"面{i}と面{j}の境で紙が平らな状態から{angle:.1f}度曲がる。",
        )
    )
    neighbors = [[] for _ in xyz]
    for _, i, j, ends in joints:
        neighbors[i].append((j, ends))
        neighbors[j].append((i, ends))
    for i in np.argsort(-areas, kind="stable").tolist():
        for (j, e), (k, f) in combinations(neighbors[i], 2):
            # Ignore a single hinge split at a T junction.
            a, b = np.array(e)
            dx, dy = (b - a) / np.linalg.norm(b - a)
            if max(abs((np.array(f) - a) @ [-dy, dx])) < EPS * math.dist(*e):
                continue
            sides = [(xyz[t].mean(axis=0) - xyz[i][0]) @ normals[i] for t in (j, k)]
            if min(map(abs, sides)) < EPS:
                continue
            side = "同じ側に" if sides[0] * sides[1] > 0 else "互いに逆側に"
            cues.append(
                dict(
                    kind="bridge",
                    faces=[j, i, k],
                    points=e + f,
                    text=f"面{i}が二つの折り目をつなぎ、面{j}と面{k}が{side}立つ。",
                )
            )
            return


def _structure(pts, xyz, frames, areas, cues, origin, unit):
    normals = frames[:, 2]
    scatter = (normals.T * areas) @ normals
    bend = 1.5 * (1 - np.linalg.eigvalsh(scatter)[-1])
    shapes = [Polygon(p) for p in pts]
    roots = list(range(len(pts)))
    planes = list(range(len(pts)))
    crossings, joints = [], []
    for i, j in combinations(range(len(pts)), 2):
        a, b = xyz[i], xyz[j]
        d = (a - b[0]) @ normals[j]
        e = (b - a[0]) @ normals[i]
        if max(abs(d).max(), abs(e).max()) < EPS:
            planes[j] = planes[i]
            # Equal material-to-world maps plus a shared paper edge define a panel.
            if (
                np.max(abs(frames[i] - frames[j])) < EPS
                and np.linalg.norm((pts[j][0] - pts[i][0]) @ frames[i, :2] + a[0] - b[0]) < EPS
                and shapes[i].intersection(shapes[j], grid_size=GRID).length > EPS
            ):
                old = roots[j]
                roots = [roots[i] if root == old else root for root in roots]
        elif d.min() < -EPS and EPS < d.max() and e.min() < -EPS and EPS < e.max():
            line = np.cross(normals[i], normals[j])
            line /= np.linalg.norm(line)
            u, v = _interval(a, d, line)
            w, x = _interval(b, e, line)
            if min(v, x) - max(u, w) > EPS:
                crossings.append([i, j])
        elif shapes[i].distance(shapes[j]) < EPS:
            shared = shapes[i].boundary.intersection(shapes[j].boundary, grid_size=GRID)
            if shared.length > EPS:
                ends = np.array(
                    max(combinations(get_coordinates(shared), 2), key=lambda ab: math.dist(*ab))
                )
                images = [(ends - pts[t][0]) @ frames[t, :2] + xyz[t][0] for t in (i, j)]
                if np.max(abs(images[0] - images[1])) < EPS:
                    joints.append((shared.length, i, j, (origin + unit * ends).tolist()))
    if crossings:
        i, j = crossings[0]
        cues.append(
            dict(
                kind="crossing",
                faces=[i, j],
                pairs=crossings,
                text=f"面{i}と面{j}など計{len(crossings)}組で面の内部が横切る疑い。直前の姿勢まで戻して確認する。",
            )
        )

    def group(labels, root):
        return [i for i, r in enumerate(labels) if r == root]

    panel = max((group(roots, r) for r in sorted(set(roots))), key=lambda g: areas[g].sum())
    fraction = float(areas[panel].sum())
    cues.append(
        dict(
            kind="panel",
            faces=panel,
            text=f"面{panel[0]}を含む一続きの平面が紙の{fraction:.0%}を占める。",
        )
    )
    _hinges(joints, xyz, normals, areas, cues)
    contact = 0
    for r in sorted(set(planes)):
        ids = group(planes, r)
        if len(ids) < 2:
            continue
        polygons = [Polygon(xyz[i] @ frames[r, :2].T) for i in ids]
        excess = sum(p.area for p in polygons) - union_all(polygons, grid_size=GRID).area
        if excess > EPS:
            contact += excess
            pair = max(
                combinations(range(len(ids)), 2),
                key=lambda ij: polygons[ij[0]].intersection(polygons[ij[1]]).area,
            )
            i, j = [ids[k] for k in pair]
            cues.append(
                dict(
                    kind="contact",
                    faces=[i, j],
                    text=f"面{i}と面{j}が同一平面で重なる。この平面で重複する分は紙の{excess:.1%}。上下順は未確認。",
                )
            )
    return dict(bend=bend, panel=fraction, contact=contact, crossing=float(bool(crossings)))


def _return(paper, pts, xyz, cues):
    p, q = np.vstack(pts), np.vstack(xyz)
    dist = np.linalg.norm(p[:, None] - p, axis=2)
    change = dist - np.linalg.norm(q[:, None] - q, axis=2)
    i, j = np.unravel_index(np.argmax(change.round(9)), dist.shape)
    value = change[i, j] / dist.max()
    if value > 0.05:
        faces = np.repeat(np.arange(len(paper)), list(map(len, paper)))
        a, b = int(faces[i]), int(faces[j])
        points = np.vstack(paper)[[i, j]].tolist()
        cues.append(
            dict(
                kind="return_close",
                faces=[a, b],
                points=points,
                text=f"面{a}と面{b}の頂点間隔が紙上の{1 - change[i, j] / dist[i, j]:.0%}まで縮む。",
            )
        )
    return value


def _polys(shape):
    if shape.geom_type == "Polygon":
        return [] if shape.is_empty else [shape]
    return [p for part in getattr(shape, "geoms", ()) for p in _polys(part)]


def _tip(poly):
    """Convexity at a finite fraction of the perimeter suppresses tiny burrs."""
    ring = poly.exterior
    v = np.asarray(ring.coords)[:-1]
    step = np.linalg.norm(np.roll(v, -1, axis=0) - v, axis=1)
    arc = np.r_[0.0, np.cumsum(step)]
    closed = np.vstack((v, v[0]))

    def offset(sign):
        s = (arc[:-1] + sign * 0.12 * arc[-1]) % arc[-1]
        return np.column_stack([np.interp(s, arc, xy) for xy in closed.T]) - v

    left, right = offset(-1), offset(1)
    cross = right[:, 0] * left[:, 1] - right[:, 1] * left[:, 0]
    dots = np.sum(left * right, axis=1)
    cos = dots / np.maximum(np.hypot(dots, cross), 1e-15)
    scores = np.where(cross * (1 if ring.is_ccw else -1) > 0, cos.clip(0), 0)
    k = int(np.argmax(scores.round(8)))
    return float(scores[k]), v[k]


def _view(xyz, axes):
    projected = [f @ axes[:2].T for f in xyz]
    parts = {i: Polygon(f).convex_hull for i, f in enumerate(projected)}
    parts = {i: p for i, p in parts.items() if p.area > GRID}
    shape = union_all(list(parts.values()), grid_size=GRID)
    hull = shape.convex_hull
    polygons = _polys(shape)
    holes = [Polygon(h) for p in polygons for h in p.interiors]
    score, tip = max((_tip(p) for p in polygons if p.area > shape.area * 0.001), key=lambda item: item[0])
    summary = dict(
        axes=axes.round(10).tolist(),
        overlap=1 - shape.area / sum(p.area for p in parts.values()),
        concavity=1 - shape.area / hull.area,
        aperture=sum(h.area for h in holes) / hull.area,
        prongs=score,
    )
    # Measure open recesses separately from holes.
    solid = union_all([Polygon(p.exterior) for p in polygons], grid_size=GRID)
    gaps = _polys(hull.difference(solid, grid_size=GRID))
    features = {}
    for key, regions in (("gap", gaps), ("aperture", holes)):
        if regions:
            best = max(regions, key=lambda p: p.area)
            if best.area / hull.area >= 0.005:
                ids = [i for i, p in parts.items() if p.distance(best) < EPS]
                features[key] = (ids, best.representative_point(), best.area / hull.area)
    if score > 0.15:
        ids = [i for i, p in parts.items() if p.distance(Point(tip)) < EPS]
        features["prongs"] = (ids, Point(tip), score)
    return summary, shape, features


def _views(xyz, frame, normals, areas, cues):
    x, y, z = frame
    c, s = math.cos(math.pi / 4), math.sin(math.pi / 4)
    bases = {
        "front": frame,
        "tilt_x": np.array([x, c * y + s * z, c * z - s * y]),
        "tilt_y": np.array([c * x - s * z, y, c * z + s * x]),
    }
    names = {"front": "主投影", "tilt_x": "長軸まわり45度", "tilt_y": "短軸まわり45度"}
    views, features, shapes = {}, {}, {}
    for key, axes in bases.items():
        # A band bent into a tube can present only edges along its principal axis.
        edge_on = areas @ abs(normals @ axes[2]) < 1e-6
        if edge_on:
            a, b, n = axes
            choices = []
            for sign in (1, -1):
                z = n + 0.1 * (a + sign * b)
                z /= np.linalg.norm(z)
                x = a - (a @ z) * z
                x /= np.linalg.norm(x)
                choices.append(np.array([x, np.cross(z, x), z]))
            axes = max(choices, key=lambda m: round(areas @ abs(normals @ m[2]), 9))
            names[key] += "（真横を避け約8度補正）"
        views[key], shapes[key], features[key] = _view(xyz, axes)
        views[key]["adjusted"] = bool(edge_on)
    for kind in ("gap", "aperture", "prongs"):
        found = [k for k in bases if kind in features[k]]
        if not found:
            continue
        v = found[0]
        ids, point, size = features[v][kind]
        x0, y0, x1, y1 = shapes[v].bounds
        u, w = (point.x - x0) / (x1 - x0), (point.y - y0) / (y1 - y0)
        desc = {
            "gap": f"外に開くくぼみ（凸包の{size:.1%}）",
            "aperture": f"輪郭が囲む抜け（凸包の{size:.1%}）",
            "prongs": f"鋭い先端（輪郭上の見込み角{math.degrees(math.acos(min(size, 1))):.0f}度）",
        }[kind]
        cues.append(
            dict(
                kind=kind,
                faces=ids,
                view=v,
                views=found,
                uv=[round(u, 5), round(w, 5)],
                text=f"{names[v]}の左から{u:.0%}、下から{w:.0%}に{desc}。同種の特徴は3方向中{len(found)}方向。",
            )
        )
    shape = shapes["front"]
    reflected = scale(shape, xfact=1, yfact=-1, origin=(0, 0))
    diff = 1 - shape.intersection(reflected, grid_size=GRID).area / shape.area
    return views, {k: views["front"][k] for k in ("overlap", "concavity", "aperture", "prongs")} | {
        "asymmetry": diff
    }


def _ratio(v):
    return round(float(np.clip(v, 0, 1)), 7)


def observe(state):
    """Return JSON-compatible observations. Face IDs index the input arrays."""
    paper, pts, xyz, areas, frames, unit, origin = _read(state)
    center, frame, spread = _principal_frame(pts, xyz, frames[int(np.argmax(areas))])
    cues = []
    metrics = _structure(pts, xyz, frames, areas, cues, paper[0][0], unit)
    metrics.update(
        elongation=1 - spread[1], relief=spread[2], return_close=_return(paper, pts, xyz, cues)
    )
    views, projection = _views([f - center for f in xyz], frame, frames[:, 2], areas, cues)
    metrics.update(projection)
    for summary in views.values():
        for key in summary.keys() & METRICS.keys():
            summary[key] = _ratio(summary[key])
    return dict(
        metrics={k: _ratio(metrics[k]) for k in METRICS},
        cues=cues,
        views=views,
        center=(origin + unit * center).tolist(),
        unknown=["layer_order", "occlusion", "shadows", "motion_clearance", "paper_thickness"],
    )
