"""Construct flat endpoints on an uncut square. Face lists run from bottom to top."""

from collections import defaultdict
from fractions import Fraction as F
from itertools import combinations

from packet_fold import (
    Face,
    area,
    divide,
    point,
    reflect,
    require,
    ring,
    transform,
    turn,
)
from practice_geometry import SHEET
from shapely import LineString, Polygon

DIAGONAL = {"a": [1, 0], "b": [0, 1], "p": [1, 1]}
QUARTER = {"a": [0, 0], "b": [1, 1], "p": [0, 1]}
HALF = {"a": [0.5, 0], "b": [0.5, 1], "p": [1, 0]}


def fraction(value, lo=0, hi=1):
    require(
        type(value) in (float, int) and lo < value < hi,
        "parameter outside open interval",
    )
    return F(str(value))


def layers(faces):
    """Check connectivity and forbid paper passing through or interleaving a hinge."""
    segments = defaultdict(list)
    images = {}
    cover = [Polygon(f.pose()) for f in faces]
    for i, face in enumerate(faces):
        for p, q in ring(face.paper):
            image = transform(face.matrix, p)
            require(
                images.setdefault(p, image) == image,
                "opening would tear a shared vertex",
            )
            segments[tuple(sorted((p, q)))].append(i)
    hinges = []
    for (p, q), ids in segments.items():
        if len(ids) == 1:
            require(
                any(a == b and a in (0, 1) for a, b in zip(p, q)),
                "interrupted material edge",
            )
            continue
        require(len(ids) == 2, "non-manifold paper")
        i, j = ids
        hinge = LineString([images[p], images[q]])
        for k in range(i + 1, j):
            require(
                not hinge.relate_pattern(cover[k], "1********"),
                "sheet passing through a hinge",
            )
        hinges.append((i, j, hinge))
    for (a, b, u), (c, d, v) in combinations(hinges, 2):
        if (a < c < b < d or c < a < d < b) and u.intersection(v).length > 1e-9:
            # A pair of folds can point in opposite directions.
            require(
                cover[a].intersection(cover[c]).area < 1e-9, "interleaved hinge pair"
            )


def selective(faces, step):
    """A face may be part of the moving packet only if the moving patch is accessible."""
    chosen = step["faces"]
    require(
        isinstance(chosen, list)
        and chosen
        and all(type(k) is int and 0 <= k < len(faces) for k in chosen)
        and len(chosen) == len(set(chosen)),
        "expected distinct face ids",
    )
    op = {k: v for k, v in step.items() if k != "faces"}
    # Validate inputs with exactly the same line/side convention as packet_fold.
    turn([faces[k] for k in chosen], op)
    (x, y), (u, v), (px, py) = [point(op[k]) for k in ("a", "b", "p")]
    nx, ny = y - v, u - x
    if nx * (px - x) + ny * (py - y) < 0:
        nx, ny = -nx, -ny
    h = nx * x + ny * y
    under = op.get("under", False)
    fixed = []
    moving = []
    for i, f in enumerate(faces):
        if i not in chosen:
            fixed.append(f)
            continue
        low, high = divide(f, (nx, ny), h)
        require(len(high) >= 3, "selected face does not move")
        if len(low) >= 3:
            fixed.append(Face(low, f.matrix, f.front))
        region = Polygon(Face(high, f.matrix, f.front).pose())
        for k, other in enumerate(faces):
            if k not in chosen and (k < i if under else k > i):
                require(
                    region.intersection(Polygon(other.pose())).area < 1e-10,
                    "selected sheet is covered",
                )
        moving.append(Face(high, reflect(f.matrix, (nx, ny), h), 1 - f.front))
    moving.reverse()
    return moving + fixed if under else fixed + moving


def reverse(faces, depth, inside, tilt):
    require(faces == turn(SHEET, DIAGONAL), "reverse requires the diagonal pocket")
    d = fraction(depth, 0, 0.5)
    # The same transverse crease through both layers. Reverse the old hinge at the tip.
    k = fraction(tilt, -3, 1)
    require(k <= 0, "axis outside reverse domain")
    parts = turn(
        faces, {"a": [float(1 - d), 0], "b": [float(1 - d - k), 1], "p": [1, 0]}
    )
    bottom, top, upper_tip, lower_tip = parts
    if inside:
        return [bottom, lower_tip, upper_tip, top]
    return [lower_tip, bottom, top, upper_tip]


def placed(polygons):
    """Reflect a material face over each shared line. Anchor the first face."""
    paper = [p if area(p) > 0 else p[::-1] for p in polygons]
    assigned = {0: Face(paper[0], SHEET[0].matrix, 0)}
    todo = [0]
    while todo:
        i = todo.pop()
        f = assigned[i]
        for a, b in ring(f.paper):
            for j, p in enumerate(paper):
                if j in assigned or (b, a) not in ring(p):
                    continue
                (x, y), (u, v) = transform(f.matrix, a), transform(f.matrix, b)
                n = y - v, u - x
                m = reflect(f.matrix, n, n[0] * x + n[1] * y)
                assigned[j] = Face(p, m, 1 - f.front)
                todo.append(j)
    require(len(assigned) == len(paper), "disconnected facets")
    return [assigned[i] for i in range(len(paper))]


def squash(faces, op):
    require(
        faces == turn(turn(SHEET, DIAGONAL), QUARTER),
        "squash requires the folded quarter triangle",
    )
    # Open both pockets. Reuse x=y and replace the other diagonal with four half axes.
    h = F(1, 2)
    c = (h, h)
    nw, n, e, se, s, w = (0, 0), (h, 0), (1, h), (1, 1), (h, 1), (0, h)
    panels = [
        [n, (1, 0), e, c],
        [nw, n, c],
        [e, se, c],
        [nw, c, w],
        [se, s, c],
        [w, c, s, (0, 1)],
    ]
    flat = placed(panels)
    require(type(op.get("invert", False)) is bool, "invalid orientation")
    return list(reversed(flat)) if op.get("invert") else flat


def sink(faces, depth):
    standard = squash(turn(turn(SHEET, DIAGONAL), QUARTER), {})
    require(faces in (standard, standard[::-1]), "sink requires a squashed square")
    d = fraction(depth, 0, 0.5)
    # Invert six radial creases inside the diamond |x-.5|+|y-.5|<d.
    fixed = []
    tips = []
    normal = (F(-1), F(1))
    for f in standard:
        lo, hi = divide(f, normal, -d)
        fixed.append(Face(lo, f.matrix, f.front))
        tips.append(Face(hi, reflect(f.matrix, normal, -d), 1 - f.front))
    order = [fixed[0], *tips[:3], *fixed[1:5], *tips[3:], fixed[5]]
    return order if faces == standard else order[::-1]


def twist(faces, size, slope):
    require(faces == SHEET, "square twist starts on an opened square")
    s = fraction(size, 0, 0.5)
    r = fraction(slope)
    h = F(1, 2)

    def rotate(x, y, k):
        for _ in range(k):
            x, y = -y, x
        return ((1 + x) * h, (1 + y) * h)

    a, b = r * (1 - s) - s, r * (1 - s) + s
    c = [rotate(s, -s, i) for i in range(4)]
    sides = []
    corners = []
    for i in range(4):
        sides.append([c[i], rotate(1, a, i), rotate(1, b, i), c[(i + 1) % 4]])
        corners.append([c[i], rotate(b, -1, i), rotate(1, -1, i), rotate(1, a, i)])
    return placed(
        [
            corners[3],
            sides[3],
            corners[0],
            sides[0],
            c,
            sides[2],
            corners[2],
            sides[1],
            corners[1],
        ]
    )


def accordion(faces, count, width):
    require(type(count) is int and 2 <= count <= 8, "expected 2 to 8 parallel folds")
    span = fraction(width)
    left = min(x for f in faces for x, _ in f.pose())
    right = max(x for f in faces for x, _ in f.pose())
    require(count * span < right - left, "not enough width")
    for i in range(count):
        x = float(right - (i + 1) * span)
        faces = turn(
            faces, {"a": [x, 0], "b": [x, 1], "p": [x + 1, 0], "under": bool(i % 2)}
        )
    return faces


def split_corner(faces, narrow, wide):
    require(
        faces == turn(SHEET, DIAGONAL), "split requires two superposed free corners"
    )
    d, e = fraction(narrow), fraction(wide)
    require(d < e, "equal cuts leave a single straight edge")
    # Cut neither edge. Tuck the top and bottom corners about crossed axes.
    for i, (x, y) in enumerate(((d, e), (e, d))):
        faces = selective(
            faces,
            {
                "a": [float(x), 0],
                "b": [0, float(y)],
                "p": [0, 0],
                "under": bool(i),
                "faces": [1 - i],
            },
        )
    return faces
