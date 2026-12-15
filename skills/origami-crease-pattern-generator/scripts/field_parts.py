"""Additional checks for head-up, axis-aligned v13 edge fans."""

import argparse
import hashlib
import json
import math
from itertools import combinations, pairwise
from pathlib import Path

from creative_design import validate
from creative_exact import audit_exact, parse_exact
from creative_geometry import read_cp
from field_design import EPS, HALF, check_isometry, geometry, rows, signature
from field_measure import body_metrics, convex, measure
from shapely import Polygon
from shapely.geometry.polygon import orient
from structure import analyze

SIDES = ("left", "right", "top", "bottom")
EXAMPLES = Path(__file__).resolve().parents[1] / "assets" / "examples"


def _example_order(essential):
    # Older saved briefs lacked edge_order. Only use a unique exact role-set
    # match from the packaged examples; never infer order from the candidate.
    orders = []
    for path in sorted(EXAMPLES.glob("field-*.json")):
        order = _load(path).get("edge_order")
        if order and {k for row in order.values() for k in row} == essential:
            orders.append(order)
    if len(orders) == 1:
        return orders[0]
    return None


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def _load(obj):
    if isinstance(obj, (str, Path)):
        return json.loads(
            Path(obj).read_text(encoding="utf-8"), object_pairs_hook=_unique
        )
    return obj


def _number(n):
    return type(n) in (int, float) and math.isfinite(n)


def _point(p):
    return isinstance(p, (list, tuple)) and len(p) == 2 and all(map(_number, p))


def _triangle(data):
    if isinstance(data, dict):
        roots = data.get("roots")
        if isinstance(roots, (list, tuple)) and len(roots) == 2:
            points = (data.get("tip"), *roots)
            if all(map(_point, points)):
                return points
    return None


def _status(issues):
    return next((s for s in ("fail", "ambiguous", "incomplete") if issues[s]), "pass")


def assess_parts(brief, report, *, layout=None):
    """Accept paths or dicts. Order side pairs front-to-back, end rows left-to-right.

    The input report uses y increasing towards the rear. Allow a single horizontal
    reflection of the projected state. Width is an independent, absolute check.
    """
    spec, r = _load(brief), _load(report)
    if not isinstance(spec, dict) or not isinstance(r, dict):
        raise TypeError("brief and report must be objects")
    nodes = _unique((n["id"], n) for n in spec["nodes"])
    essential = {
        k
        for k, n in nodes.items()
        if n.get("priority") == "essential" and n.get("kind", "flap") == "flap"
    }
    if not essential:
        raise ValueError("no essential roles")
    if layout is None:
        layout = spec.get("edge_order")
    if layout is None:
        layout = _example_order(essential)
    if not isinstance(layout, dict) or set(layout) != set(SIDES):
        raise ValueError("supply a four-side layout for this brief")
    if not all(isinstance(layout[s], list) for s in SIDES):
        raise ValueError("each side requires an ordered array of roles")
    side = _unique((k, s) for s in SIDES for k in layout[s])
    if (
        set(side) != essential
        or not layout["left"]
        or len(layout["left"]) != len(layout["right"])
    ):
        raise ValueError("layout must cover all roles and specify matched side pairs")
    parts = r.get("parts") or {}
    if not isinstance(parts, dict):
        raise TypeError("parts must be a mapping")
    issues = {"fail": [], "ambiguous": [], "incomplete": []}
    missing = sorted(essential - parts.keys())
    issues["incomplete"].extend("missing/" + k for k in missing)
    unexpected = sorted(parts.keys() - essential)
    issues["fail"].extend("unexpected/" + k for k in unexpected)

    poly = None
    ring = r.get("outline") or []
    if (
        not isinstance(ring, (list, tuple))
        or len(ring) < 4
        or not all(map(_point, ring))
        or math.dist(ring[0], ring[-1]) >= EPS
    ):
        issues["incomplete"].append("outline")
    else:
        polygon = Polygon(ring)
        if not polygon.is_valid or polygon.area <= EPS:
            issues["fail"].append("outline/invalid")
        else:
            poly = orient(polygon, sign=1)

    widths, material, folded, sources = {}, {}, {}, {}
    for k in sorted(essential & parts.keys()):
        p = parts[k] if isinstance(parts[k], dict) else {}
        ids = p.get("sources")
        if (
            not isinstance(ids, list)
            or not ids
            or not all(type(i) is int and i > 0 for i in ids)
        ):
            issues["incomplete"].append("sources/" + k)
        elif len(ids) != len(set(ids)):
            issues["fail"].append("duplicate_source/" + k)
        else:
            sources[k] = frozenset(ids)
        for field, group in (("material", material), ("folded", folded)):
            tri = _triangle(p.get(field))
            if tri is None:
                issues["incomplete"].append(f"{field}/{k}")
            else:
                group[k] = tri
        if k not in folded:
            continue
        tip, a, b = folded[k]
        if poly is not None and not convex(poly, tip):
            issues["fail"].append("outline/" + k)
        for flag in ("convex", "distinct"):
            if p.get(flag) is not True:
                issues["fail" if p.get(flag) is False else "incomplete"].append(
                    f"{flag}/{k}"
                )
        width = math.dist(a, b)
        target = nodes[k].get("width")
        if _number(target) and target > 0:
            widths[k] = round(width - target, 9)
        if width <= EPS:
            issues["fail"].append("roots/" + k)
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = ((tip[0] - a[0]) * dx + (tip[1] - a[1]) * dy) / width**2
        t = min(1, max(0, t))
        foot = (a[0] + t * dx, a[1] + t * dy)
        for key, value in (("width", width), ("depth", math.dist(foot, tip))):
            if not _number(p.get(key)):
                issues["incomplete"].append(f"{key}/{k}")
            elif abs(value - p[key]) >= EPS:
                issues["fail"].append(f"{key}/{k}")
        supplied = p["folded"].get("foot")
        if not _point(supplied):
            issues["incomplete"].append("foot/" + k)
        elif math.dist(supplied, foot) >= EPS:
            issues["fail"].append("foot/" + k)
        if k not in material:
            continue
        if any(
            abs(math.dist(*m) - math.dist(*f)) >= EPS
            for m, f in zip(combinations(material[k], 2), combinations(folded[k], 2))
        ):
            issues["fail"].append("fan_distances/" + k)

    for a, b in combinations(sorted(sources), 2):
        if sources[a] == sources[b]:
            issues["fail"].append(f"reused_fan/{a}/{b}")

    def ordered(delta, label):
        if abs(delta) <= EPS:
            issues["ambiguous"].append(label)
        elif delta < 0:
            issues["fail"].append(label)

    def check_frame(group, frame, sign):
        for a, b in combinations(sorted(group), 2):
            if math.dist(group[a][0], group[b][0]) <= EPS:
                issues["fail"].append(f"{frame}/duplicate_tip/{a}/{b}")
        for s in SIDES:
            normal = 0 if s in ("left", "right") else 1
            direction = (-1 if s in ("left", "top") else 1) * (
                sign if normal == 0 else 1
            )
            baseline = None
            previous = None
            for k in layout[s]:
                if k not in group:
                    continue
                tip, a, b = group[k]
                if baseline is None:
                    baseline = a[normal]
                if max(abs(p[normal] - baseline) for p in (a, b)) >= EPS:
                    issues["fail"].append(f"{frame}/baseline/{k}")
                ordered(direction * (tip[normal] - baseline), f"{frame}/outward/{k}")
                if frame == "material" and abs(tip[normal] - direction * HALF) >= EPS:
                    issues["fail"].append("material/paper_edge/" + k)
                factor = 1 if normal == 0 else sign
                start, end = sorted(factor * p[1 - normal] for p in (a, b))
                pos = factor * tip[1 - normal]
                if previous:
                    name, prev_end, prev_tip = previous
                    ordered(start - prev_end, f"{frame}/root_order/{name}/{k}")
                    ordered(pos - prev_tip, f"{frame}/tip_order/{name}/{k}")
                previous = (k, end, pos)
        for a, b in zip(layout["left"], layout["right"]):
            if a in group and b in group:
                left, right = group[a], group[b]
                ordered(sign * (right[1][0] - left[1][0]), f"{frame}/opposite/{a}/{b}")
                lo, hi = sorted(p[1] for p in left[1:])
                low, high = sorted(p[1] for p in right[1:])
                ordered(min(hi, high) - max(lo, low), f"{frame}/alignment/{a}/{b}")

    check_frame(material, "material", 1)
    orientations = set()
    for k in sorted(folded):
        if side[k] in ("left", "right"):
            tip, root, _ = folded[k]
            dx = (tip[0] - root[0]) * (1 if side[k] == "right" else -1)
            if abs(dx) > EPS:
                orientations.add(1 if dx > 0 else -1)
    if len(orientations) == 1:
        sign = next(iter(orientations))
        check_frame(folded, "folded", sign)
    else:
        sign = None
        issues["fail" if orientations else "incomplete"].append(
            "horizontal_orientation"
        )
    if poly is not None and not missing and not unexpected and not any(issues.values()):
        # Recompute spans from all adjacent pairs. A short array must never
        # silently drop a valley or a body dimension.
        fresh = body_metrics(poly, parts)
        for key, value in fresh.items():
            if key == "nominal_gaps" and key not in r:
                continue  # older field reports
            if key not in r:
                issues["incomplete"].append(key)
            elif not _matches(value, r[key]):
                issues["fail"].append(key)
    width_status = (
        "fail"
        if any(abs(d) >= EPS for d in widths.values())
        else "pass"
        if len(widths) == len(essential)
        else "incomplete"
    )
    status = _status(issues)
    return {
        "correspondence": status,
        "width": width_status,
        "width_delta": widths,
        "required": len(essential),
        "present": len(essential & parts.keys()),
        "missing": missing,
        "unexpected": unexpected,
        "horizontal_sign": sign,
        "issues": issues,
    }


def _matches(a, b):
    """Compare JSON values without Python's True == 1 or zip truncation."""
    if isinstance(a, (list, tuple)):
        return (
            isinstance(b, (list, tuple))
            and len(a) == len(b)
            and all(_matches(x, y) for x, y in zip(a, b))
        )
    if isinstance(a, dict):
        return (
            isinstance(b, dict)
            and a.keys() == b.keys()
            and all(_matches(x, b[k]) for k, x in a.items())
        )
    if _number(a):
        return _number(b) and abs(a - b) < EPS
    return type(a) is type(b) and a == b


def assess(spec, r, *, layout=None):
    """Assess report consistency only. Use verify() for a saved CP and state."""
    spec, r = _load(spec), _load(r)
    if not isinstance(spec, dict):
        raise TypeError("brief must be an object")
    g, leaves, _, by = validate(spec)
    expected = {k for k in leaves if by[k]["priority"] == "essential"}
    limits = spec["gates"]
    if (
        not _point(spec["body"])
        or min(spec["body"]) <= 0
        or len(spec["surfaces"]) != 1
        or any(
            not _number(limits[k]) or limits[k] < 0
            for k in ("length_relative", "body_relative", "min_valley")
        )
    ):
        raise ValueError(
            "provide two positive body dimensions, one area and finite nonnegative gates"
        )
    roles = assess_parts(spec, r, layout=layout)
    status = roles["correspondence"]
    result = {
        "projection": status,
        "projection_with_width": status,
        "part_checks": roles,
        "missing": roles["missing"],
        "evidence": "report_only",
        "scope": "Head-up planar silhouette and named edge fans. Width is required only for projection_with_width. Layer order, access, motion, recognition and physical folding remain untested.",
    }
    if status != "pass":
        return result
    checks = {}
    for k in sorted(expected):
        x = r["parts"][k]
        target = g[k][0][1]
        checks[k] = {
            "tip": x["convex"] and x["distinct"],
            "depth": abs(x["depth"] / target - 1) <= limits["length_relative"],
            "width_delta": roles["width_delta"][k],
        }
    trunk = all(
        abs(v / t - 1) <= limits["body_relative"]
        for v, t in zip(r["body"], spec["body"])
    )
    area = r["body_covered_area"] >= spec["surfaces"][0]["min_area"]
    valleys = all(v >= limits["min_valley"] for v in r["gaps"])
    ok = (
        trunk
        and area
        and valleys
        and all(i["tip"] and i["depth"] for i in checks.values())
    )
    width = roles["width"] == "pass"
    return {
        **result,
        "measurements": checks,
        "trunk": trunk,
        "area": area,
        "valleys": valleys,
        "projection": "pass" if ok else "fail",
        "width_matched": width,
        "projection_with_width": "pass" if ok and width else "fail",
    }


def _cycle(indices):
    return frozenset(tuple(sorted(pair)) for pair in pairwise([*indices, indices[0]]))


def _verify_projection(cp, fold):
    """Reconstruct faces and reflected vertices independently of the layer solver."""
    v, vf = fold["V"], fold["Vf"]
    edges, faces = fold["EV"], fold["FV"]
    if not v or len(v) != len(vf) or not all(map(_point, [*v, *vf])):
        raise ValueError("invalid vertex arrays")
    for face in [*edges, *faces]:
        if any(type(i) is not int or not 0 <= i < len(v) for i in face) or len(
            face
        ) != len(set(face)):
            raise ValueError("invalid state vertex reference")
    if (
        len(edges) != len(fold["EA"])
        or any(len(e) != 2 for e in edges)
        or any(len(face) < 3 for face in faces)
        or signature(rows(fold)) != signature(read_cp(cp))
    ):
        raise ValueError("state edges or assignments differ from CP")
    check_isometry(fold)
    data = analyze(cp)
    if data["projection"]["status"] != "consistent":
        raise ValueError("inconsistent reflection around CP faces")

    # The edge designer writes all split vertices at seven decimal places.
    def key(p):
        return tuple(round(x, 7) for x in p)

    index = {key(p): i for i, p in enumerate(v)}
    if len(index) != len(v):
        raise ValueError("ambiguous material vertex")
    reference, cycles = {}, []
    for face in data["faces"]:
        indices = [index[key(p)] for p in face["polygon"]]
        cycles.append(_cycle(indices))
        for i, p in zip(indices, face["projected"]):
            reference[i] = complex(*p)
    if (
        len(reference) != len(v)
        or len(faces) != len(cycles)
        or set(map(_cycle, faces)) != set(cycles)
    ):
        raise ValueError("state faces differ from CP")
    # Fit the frame on a long baseline, then require *every* point to agree.
    # Include a global reflection because either face may be chosen as origin.
    j = max(reference, key=lambda i: abs(reference[i] - reference[0]))
    fixed = [complex(*p) for p in vf]

    def residual(reflect):
        def rel(i):
            z = reference[i] - reference[0]
            return z.conjugate() if reflect else z

        rot = (fixed[j] - fixed[0]) / rel(j)
        rot /= abs(rot)
        return max(abs(fixed[0] + rot * rel(i) - fixed[i]) for i in reference)

    error = min(residual(False), residual(True))
    if not math.isfinite(error) or error >= EPS:
        raise ValueError("independent CP reflection differs from state")
    return {
        "checked_vertices": len(v),
        "checked_faces": len(faces),
        "max_vertex_error": error,
    }


def verify(spec, report, *, state=None, cp=None, layout=None):
    """Audit a saved report, candidate CP and fixed state. No layer solver is run."""
    report = Path(report)
    state = Path(state) if state is not None else report.with_name("state.json")
    cp = Path(cp) if cp is not None else report.with_name("candidate.cp")
    r = _load(report)
    assessment = assess(spec, r, layout=layout)
    if assessment["part_checks"]["correspondence"] != "pass":
        return assessment
    result = assessment
    try:
        if hashlib.sha256(cp.read_bytes()).hexdigest() != r["cp_sha256"]:
            raise ValueError("CP digest differs from report")
        local = audit_exact(parse_exact(cp))["interior_vertex_status"]
        if local == "unknown":
            return {
                **result,
                "projection": "unknown",
                "projection_with_width": "unknown",
                "geometry_check": {
                    "status": "unknown",
                    "reason": "local CP check unresolved",
                },
            }
        if local != "pass":
            raise ValueError(f"local CP check: {local}")
        saved = _load(state)
        geometry_check = _verify_projection(cp, saved["fold"])
        _, meta = geometry(r["design"])
        fresh = measure(cp, meta, saved)
        for k in (
            "parts",
            "outline",
            "body",
            "gaps",
            "body_covered_area",
            "anchors",
            "summary",
        ):
            if not _matches(fresh[k], r[k]):
                raise ValueError(f"state remeasurement differs at {k}")
        # A rounded stored measurement near a gate must not change its verdict.
        result = {**assess(spec, fresh, layout=layout), "evidence": "cp_and_state"}
        result["geometry_check"] = {
            "status": "pass",
            **geometry_check,
            "cp_sha256": fresh["cp_sha256"],
            "state_sha256": hashlib.sha256(state.read_bytes()).hexdigest(),
        }
    except (
        KeyError,
        TypeError,
        IndexError,
        OSError,
        ValueError,
        ArithmeticError,
    ) as exc:
        status = "incomplete" if isinstance(exc, (OSError, KeyError)) else "fail"
        result.update(
            projection=status,
            projection_with_width=status,
            geometry_check={"status": status, "reason": str(exc)},
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--state", type=Path, help="defaults to state.json beside report"
    )
    parser.add_argument(
        "--cp", type=Path, help="defaults to candidate.cp beside report"
    )
    parser.add_argument(
        "--layout", type=Path, help="override the brief edge_order with a JSON object"
    )
    parser.add_argument("--out", type=Path, help="new JSON path (default stdout)")
    args = parser.parse_args()
    try:
        result = verify(
            args.brief,
            args.report,
            cp=args.cp,
            state=args.state,
            layout=_load(args.layout),
        )
        text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("x", encoding="utf-8") as out:
                out.write(text + "\n")
        else:
            print(text)
        return 0 if result["projection_with_width"] == "pass" else 1
    except (
        KeyError,
        TypeError,
        ValueError,
        ArithmeticError,
        OSError,
        IndexError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
