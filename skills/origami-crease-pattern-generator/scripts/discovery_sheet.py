"""Numerical rigid motions of a square sheet. No thickness, layer order or collision proof."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
import math

from shapely import Point, Polygon, union_all
from shapely.errors import GEOSException


def _number(v):
    if type(v) not in (float, int) or not -1e100 < v < 1e100:
        raise ValueError("expected a finite number of moderate magnitude")
    return float(v)


def _point(v, dim):
    if not isinstance(v, (tuple, list)) or len(v) != dim:
        raise ValueError(f"expected {dim} coordinates")
    return tuple(map(_number, v))


def _rings(faces, dim):
    if not isinstance(faces, list) or not faces:
        raise ValueError("expected a nonempty face list")
    out = []
    for ring in faces:
        if not isinstance(ring, list) or len(ring) < 3:
            raise ValueError("expected an open ring of at least three points")
        out.append(tuple(_point(p, dim) for p in ring))
    return tuple(out)


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _add(a, t, v):
    return tuple(x + t * y for x, y in zip(a, v))


def _lerp(a, b, t):
    return _add(a, t, _sub(b, a))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    x, y, z = a
    u, v, w = b
    return y * w - z * v, z * u - x * w, x * v - y * u


def _unit(a):
    length = math.hypot(*a)
    if not length:
        raise ValueError("degenerate frame")
    return tuple(x / length for x in a)


def _loop(ring):
    return zip(ring, ring[1:] + ring[:1])


def _components(n, edges):
    graph = defaultdict(set)
    for i, j in edges:
        graph[i].add(j)
        graph[j].add(i)
    unseen = set(range(n))
    while unseen:
        todo = [min(unseen)]
        group = set()
        while todo:
            i = todo.pop()
            if i not in group:
                group.add(i)
                todo.extend(graph[i] - group)
        unseen -= group
        yield tuple(sorted(group))


@lru_cache(maxsize=512)
def _material(paper):
    """Node the polygon boundaries also at T junctions. Indices belong to paper."""
    points = [p for ring in paper for p in ring]
    scale = max(max(x) - min(x) for x in zip(*points))
    if scale < 1e-50:
        raise ValueError("degenerate sheet")
    tol, area = 1e-8 * scale, scale * scale
    shapes = [Polygon(ring) for ring in paper]
    for poly in shapes:
        if (
            not poly.is_valid
            or poly.area <= 1e-12 * area
            or poly.convex_hull.area - poly.area > 1e-9 * poly.area
        ):
            raise ValueError("use simple, convex, positive area faces")

    # Independently test overlap, coverage and the outline. The square can be rotated.
    whole = union_all(shapes)
    # For a square the longest hull edge is parallel to one side. Working in
    # that basis avoids indeterminate calipers on nearly collinear vertices.
    hull = list(whole.convex_hull.exterior.coords)
    a, b = max(zip(hull, hull[1:]), key=lambda ab: math.dist(*ab))
    u = _unit(_sub(b, a))
    v = (-u[1], u[0])
    x, y = zip(*[(_dot(_sub(p, a), u), _dot(_sub(p, a), v)) for p in hull])
    width, height = max(x) - min(x), max(y) - min(y)
    origin = _add(_add(a, min(x), u), min(y), v)
    corner = _add(origin, width, u)
    box = Polygon([origin, corner, _add(corner, height, v), _add(origin, height, v)])
    if (
        abs(width - height) > tol
        or box.area - whole.area > 1e-8 * area
        or sum(p.area for p in shapes) - whole.area > 1e-8 * area
    ):
        raise ValueError("faces must tile one square without overlap or holes")

    nodes = []
    for p in dict.fromkeys(points):
        if all(math.dist(p, q) > tol for q in nodes):
            nodes.append(p)
    spans = defaultdict(list)
    for i, ring in enumerate(paper):
        for a, b in _loop(ring):
            length = math.dist(a, b)
            if length <= tol:
                raise ValueError("zero or unresolved edge")
            dx, dy = _unit(_sub(b, a))
            cuts = []
            for p in nodes:
                x, y = p[0] - a[0], p[1] - a[1]
                d = x * dx + y * dy
                if -tol <= d <= length + tol and abs(x * dy - y * dx) <= tol:
                    cuts.append((d, p))
            cuts.sort()
            if len(cuts) < 2:
                raise ValueError("unresolved edge ends")
            for (_, u), (_, v) in zip(cuts, cuts[1:]):
                spans[tuple(sorted((u, v)))].append(i)
    joints = []
    for (a, b), pair in spans.items():
        if len(pair) == 2 and pair[0] != pair[1]:
            joints.append((*pair, a, b))
        elif len(pair) != 1 or box.boundary.distance(Point(_lerp(a, b, 0.5))) > tol:
            raise ValueError("unpaired or nonmanifold material edge")
    if len(list(_components(len(paper), ((i, j) for i, j, *_ in joints)))) != 1:
        raise ValueError("disconnected material")
    return tol, shapes, joints


def _frame(p, q, tol):
    """Fit an isometric basis from a long baseline and a far off-axis vertex."""
    k = max(range(len(p)), key=lambda j: math.dist(p[0], p[j]))
    x, y = _unit(_sub(p[k], p[0]))
    u = _unit(_sub(q[k], q[0]))
    distances = [x * (b - p[0][1]) - y * (a - p[0][0]) for a, b in p]
    j = max(range(len(p)), key=lambda i: abs(distances[i]))
    if abs(distances[j]) <= tol:
        raise ValueError("unresolved face width")
    delta = _sub(q[j], q[0])
    v = _unit(_add(delta, -_dot(delta, u), u))
    if distances[j] < 0:
        v = tuple(-d for d in v)

    def project(mark):
        a, b = _sub(mark, p[0])
        return _add(_add(q[0], a * x + b * y, u), b * x - a * y, v)

    if any(math.dist(project(a), b) > tol for a, b in zip(p, q)):
        raise ValueError("posed face is not a rigid copy of its material polygon")
    return project, _cross(u, v)


@dataclass(frozen=True)
class _Sheet:
    paper: tuple
    pose: tuple
    tol: float
    shapes: list
    joints: list
    project: tuple
    normals: tuple


@lru_cache(maxsize=256)
def _geometry(paper, pose):
    if len(paper) != len(pose) or any(len(p) != len(q) for p, q in zip(paper, pose)):
        raise ValueError("material and posed rings must correspond vertex by vertex")
    try:
        tol, shapes, joints = _material(paper)
    except GEOSException as exc:
        raise ValueError("invalid paper geometry") from exc
    project, normals = zip(*(_frame(p, q, tol) for p, q in zip(paper, pose)))
    # Both endpoint images must agree, including short edges on longer ones.
    for i, j, a, b in joints:
        if any(math.dist(project[i](p), project[j](p)) > tol for p in (a, b)):
            raise ValueError("discontinuous pose along a material edge")
    return _Sheet(paper, pose, tol, shapes, joints, project, normals)


def _read(state):
    if not isinstance(state, dict):
        raise ValueError("expected paper and pose")
    return _geometry(_rings(state.get("paper"), 2), _rings(state.get("pose"), 3))


def validate(state):
    """Raise ValueError if the sheet fails numerical material or pose checks."""
    _read(state)


def _lists(rings):
    return [[list(p) for p in ring] for ring in rings]


def _state(paper, pose):
    result = dict(paper=_lists(paper), pose=_lists(pose))
    validate(result)
    return result


def square(size=100):
    size = _number(size)
    if size <= 0:
        raise ValueError("positive size required")
    p = [(0, 0), (size, 0), (size, size), (0, size)]
    return _state([p], [[(*a, 0) for a in p]])


def position(state, point):
    """Map one point of the original square to the current pose, including seams."""
    s, mark = _read(state), _point(point, 2)
    point = Point(mark)
    images = [f(mark) for shape, f in zip(s.shapes, s.project) if shape.distance(point) <= s.tol]
    if not images or any(math.dist(p, images[0]) > 3 * s.tol for p in images):
        raise ValueError("outside paper or ambiguous material point")
    return list(images[0])


def _indexed(fold, xy=None):
    if not isinstance(fold, dict) or not isinstance(fold.get("vertices_coords"), list):
        raise ValueError("expected a 2D FOLD with face rings")
    faces = fold.get("faces_vertices")
    pts = [_point(p, 2) for p in fold["vertices_coords"]]
    if (
        not isinstance(faces, list)
        or not faces
        or any(
            not isinstance(face, list) or any(type(i) is not int or not 0 <= i < len(pts) for i in face)
            for face in faces
        )
    ):
        raise ValueError("invalid FOLD face indices")
    assignments, classes = fold.get("edges_assignment", []), fold.get("frame_classes", [])
    if (
        not isinstance(assignments, list)
        or not isinstance(classes, list)
        or "C" in assignments
        or "foldedForm" in classes
    ):
        raise ValueError("expected uncut material coordinates")
    spatial = pts if xy is None else xy
    return _state(
        [[pts[i] for i in face] for face in faces], [[(*spatial[i], 0) for i in face] for face in faces]
    )


def from_fold(fold):
    """Read a face partition in 2D material coordinates. Start unfolded."""
    return _indexed(fold)


def from_oriedita(folder):
    """Import the registered pose from a validated Oriedita example directory."""
    from intuition_reserve import load, register

    fold, model, _ = load(folder)
    _, xy, *_ = register(fold, model, False)
    return _indexed(fold, xy)


def _on_axis(axis, p, tol):
    a, b = axis
    return math.hypot(*_cross(_sub(p, a), _unit(_sub(b, a)))) <= tol


def _hinges(s):
    """Cut ALL collinear joints at once, preserving each remaining component."""
    lines = [(s.project[i](a), s.project[i](b)) for i, j, a, b in s.joints]
    seen = set()
    for axis in lines:
        remove = tuple(
            k for k, line in enumerate(lines) if all(_on_axis(axis, p, s.tol / 2) for p in line)
        )
        if remove in seen:
            continue
        seen.add(remove)
        remaining = ((i, j) for k, (i, j, *_rest) in enumerate(s.joints) if k not in remove)
        for moving in _components(len(s.paper), remaining):
            boundary = [(a, b) for i, j, a, b in s.joints if (i in moving) != (j in moving)]
            if boundary:
                yield (
                    dict(
                        kind="hinge",
                        axis=_lists([axis])[0],
                        moving=list(moving),
                        material_axes=_lists(boundary),
                    ),
                    s,
                )


def _proposals(s, flat):
    if flat:
        pts = [p for ring in s.pose for p in ring]
        x, y, z = zip(*pts)
        x0, x1, y0, y1 = min(x), max(x), min(y), max(y)

        def at(u, v):
            return x0 + u * (x1 - x0), y0 + v * (y1 - y0), z[0]

        # Diagonals, midlines, oblique lines and thirds of the current footprint.
        for a, b, c, d in [
            (0, 0, 1, 1),
            (0, 1, 1, 0),
            (0.5, 0, 0.5, 1),
            (0, 0.5, 1, 0.5),
            (0, 0, 1, 0.5),
            (1, 1, 0, 0.5),
            (0, 1, 0.5, 0),
            (1, 0, 0.5, 1),
            (1 / 3, 0, 1 / 3, 1),
            (0, 2 / 3, 1, 2 / 3),
        ]:
            yield None, at(a, b), at(c, d)
        # Also exploit actual tips, including those off the bounding-box corners.
        for i in (0, 1):
            a, b = min(pts, key=lambda p: p[i]), max(pts, key=lambda p: p[i])
            center = _lerp(a, b, 0.5)
            yield None, center, _add(center, 1, _cross((0, 0, 1), _sub(b, a)))
    else:
        for i, ring in enumerate(s.pose):
            # A new fold across a free corner, even while other faces are up.
            for j, p in enumerate(ring):
                yield i, _lerp(p, ring[j - 1], 0.5), _lerp(p, ring[(j + 1) % len(ring)], 0.5)


def _bisect(paper, pose, offsets):
    """Clip a convex face. Use the SAME edge fraction in both coordinate systems."""
    pieces = {-1: [], 1: []}
    cut = []
    for (p, q, d), (r, t, e) in _loop(list(zip(paper, pose, offsets))):
        if d == 0:
            cut.append(p)
        for sign in pieces:
            if sign * d >= 0:
                pieces[sign].append((p, q))
        if d * e < 0:
            f = d / (d - e)
            hit = _lerp(p, r, f), _lerp(q, t, f)
            cut.append(hit[0])
            for part in pieces.values():
                part.append(hit)
    if len(cut) != 2:
        raise ValueError("ambiguous intersection")
    return tuple(zip(*pieces[-1])), tuple(zip(*pieces[1])), cut


def _new_line(s, face, a, b):
    normal = (0, 0, 1) if face is None else s.normals[face]
    left = _unit(_cross(normal, _sub(b, a)))
    if face is not None:
        # If a proposed corner has attachments on both sides, neither side is free.
        attached = [
            _dot(_sub(s.project[face](p), a), left)
            for i, j, u, v in s.joints
            if face in (i, j)
            for p in (u, v)
        ]
        if attached and min(attached) < -s.tol and max(attached) > s.tol:
            return
    paper, pose = list(s.paper), list(s.pose)
    groups = {-1: [], 1: []}
    split, cuts = [], []
    for i, (p, q) in enumerate(zip(s.paper, s.pose)):
        if face is not None and i != face:
            continue
        ds = [_dot(_sub(v, a), left) for v in q]
        ds = [0 if abs(d) < s.tol / 4 else d for d in ds]
        if min(ds) < 0 < max(ds):
            negative, positive, cut = _bisect(p, q, ds)
            groups[-1].append(i)
            groups[1].append(len(paper))
            split.append(i)
            cuts.append(cut)
            paper[i], pose[i] = negative
            paper.append(positive[0])
            pose.append(positive[1])
        else:
            groups[1 if max(ds) > 0 else -1].append(i)
    if not split:
        return
    staged = _geometry(tuple(paper), tuple(pose))
    for side, moving in groups.items():
        # Every moving/fixed contact must remain pointwise fixed by this rotation.
        if any(
            not _on_axis((a, b), staged.project[i](p), s.tol / 3)
            for i, j, u, v in staged.joints
            if (i in moving) != (j in moving)
            for p in (u, v)
        ):
            continue
        yield (
            dict(
                kind="crease",
                axis=[list(a), list(b)],
                side=side,
                moving=moving,
                scope="stack" if face is None else "face",
                split=split,
                material_axes=_lists(cuts),
            ),
            staged,
        )


@lru_cache(maxsize=32)
def _plans(paper, pose):
    s = _geometry(paper, pose)
    plans = list(_hinges(s))
    z = [p[2] for ring in pose for p in ring]
    seen = []
    for face, a, b in _proposals(s, max(z) - min(z) < s.tol / 4):
        if math.dist(a, b) <= s.tol or any(
            face == old and _on_axis(axis, a, s.tol) and _on_axis(axis, b, s.tol) for old, axis in seen
        ):
            continue
        seen.append((face, (a, b)))
        try:
            plans.extend(_new_line(s, face, a, b))
        except ValueError:
            # E.g. tangency, a nearly zero sliver, or loss of registration.
            continue
    return plans


def _turns(plan, s):
    standard = (60, -60, 120, -120, 180, -180)
    yield from standard
    if plan["kind"] != "hinge":
        return
    # A sampled intermediate pose need not be a multiple of 60 degrees.
    # Also offer aligning the two planes at one stationary/moving contact.
    moving = plan["moving"]
    a, b = plan["axis"]
    axis = _unit(_sub(b, a))
    for i, j, *_ in s.joints:
        if (i in moving) != (j in moving):
            if j in moving:
                i, j = j, i
            u, v = s.normals[i], s.normals[j]
            d = math.degrees(math.atan2(_dot(axis, _cross(u, v)), _dot(u, v)))
            for angle in (d, d - 180 if d >= 0 else d + 180):
                if min(abs(angle - k) for k in (*standard, 0)) > 1e-7:
                    yield round(angle, 9)
            return


def actions(state):
    """Return deterministic relative turns. A flat end can have two different paths."""
    s = _read(state)
    return [
        dict(deepcopy(plan), degrees=d) for plan, _ in _plans(s.paper, s.pose) for d in _turns(plan, s)
    ]


def _matches(plan, request, tol):
    """Platform libm differences can perturb a recomputed axis by a few ulps."""
    if plan.keys() != request.keys():
        return False

    def near(x, y):
        if isinstance(x, list):
            return isinstance(y, list) and len(x) == len(y) and all(near(a, b) for a, b in zip(x, y))
        return type(y) in (int, float) and abs(x - y) < tol

    return all(
        near(v, request[k]) if k in ("axis", "material_axes") else v == request[k]
        for k, v in plan.items()
    )


def apply(state, action):
    """Replay a proposed motion, allowing a different relative angle for sampling."""
    s = _read(state)
    if not isinstance(action, dict):
        raise ValueError("expected an action")
    motion = action.copy()
    angle = _number(motion.pop("degrees", None))
    if abs(angle) > 180:
        raise ValueError("relative angle outside [-180, 180]")
    for plan, staged in _plans(s.paper, s.pose):
        if motion == plan or _matches(plan, motion, s.tol * 0.01):
            break
    else:
        raise ValueError("unknown axis or packet for this sheet")
    a, b = plan["axis"]
    u = _unit(_sub(b, a))
    t = math.radians(angle)
    c, h = math.cos(t), 0 if abs(angle) == 180 else math.sin(t)

    def rotate(p):
        v = _sub(p, a)
        return _add(_add(_add(a, c, v), h, _cross(u, v)), (1 - c) * _dot(u, v), u)

    pose = list(staged.pose)
    for i in plan["moving"]:
        pose[i] = tuple(rotate(p) for p in pose[i])
    return _state(staged.paper, pose)


def closing_limit(state, action):
    """First full closure on a moving seam, in absolute degrees along this turn (<=180)."""
    if action["kind"] != "hinge":
        return 180.0
    s = _read(state)
    limit = 180.0
    a, b = action["axis"]
    axis = _unit(_sub(b, a))
    direction = 1 if action["degrees"] > 0 else -1
    for i, j, *_ in s.joints:
        moving = action["moving"]
        if (i in moving) == (j in moving):
            continue
        if j in moving:
            i, j = j, i
        u, v = s.normals[i], s.normals[j]
        # Adjacent material normals become opposite at a complete back-fold.
        flat = math.degrees(math.atan2(_dot(axis, _cross(u, v)), _dot(u, v)))
        close = ((flat + 180) * direction) % 360
        if close > 1e-6:  # Starting fully closed is allowed. Layer order remains unknown.
            limit = min(limit, close)
    return limit
