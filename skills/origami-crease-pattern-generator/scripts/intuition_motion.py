#!/usr/bin/env python3
"""指定した点と軸だけを平面で反射し、編集候補による目印のずれを比較する。"""

import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path


def _keys(obj, required, optional="", where="spec"):
    if not isinstance(obj, dict):
        raise ValueError(f"{where} must be an object")
    missing = set(required.split()) - obj.keys()
    extra = obj.keys() - set((required + " " + optional).split())
    if missing or extra:
        raise ValueError(f"{where}: missing {sorted(missing)}, unknown {sorted(extra)}")


def _name(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected a nonempty ID or path")
    return value


def _number(value, minimum=-math.inf):
    if type(value) not in (float, int) or not math.isfinite(value) or value < minimum:
        raise ValueError(f"expected a finite number >= {minimum}")
    return float(value)


def _xy(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("expected two paper coordinates [x, y]")
    return [_number(x) for x in value]


def _items(values, where, required, optional=""):
    if not isinstance(values, list) or not values:
        raise ValueError(f"expected a nonempty list of {where}")
    seen = set()
    for value in values:
        _keys(value, "id " + required, optional, where)
        name = _name(value["id"])
        if name in seen:
            raise ValueError(f"duplicate {where} ID {name}")
        seen.add(name)
        yield value


def _names(names, allowed, where, count=None):
    if not isinstance(names, list) or not names or (count is not None and len(names) != count):
        raise ValueError(f"invalid {where} list")
    if any(_name(n) not in allowed for n in names) or len(set(names)) != len(names):
        raise ValueError(f"unknown or duplicate {where} ID in {names}")
    return names


def _at(seq, index, where):
    if not isinstance(seq, list) or type(index) is not int or not 0 <= index < len(seq):
        raise ValueError(f"invalid {where} index {index}")
    return seq[index]


def _read_source(spec, base_dir):
    """Return metadata, optional FOLD vertices and axis lookup by CP line / FOLD edge."""
    if "source" not in spec:
        if "source_sha256" in spec:
            raise ValueError("source_sha256 requires a source path")
        return None, [], {}
    path = Path(base_dir) / _name(spec["source"])
    raw = path.read_bytes()
    meta = {"path": spec["source"], "sha256": hashlib.sha256(raw).hexdigest()}
    if spec.get("source_sha256", meta["sha256"]) != meta["sha256"]:
        raise ValueError("source_sha256 mismatch: check crease and landmark IDs")
    axes = {}
    vertices = []
    if path.suffix.lower() == ".cp":
        for i, row in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
            if not row.strip():
                continue
            fields = row.split()
            if len(fields) != 5 or fields[0] not in ("1", "2", "3"):
                raise ValueError(f"invalid .cp row {i}")
            coords = [float(x) for x in fields[1:]]
            axes["line", i] = ("BMV"[int(fields[0]) - 1], [_xy(coords[:2]), _xy(coords[2:])])
    elif path.suffix.lower() == ".fold":
        fold = json.loads(raw)
        if not isinstance(fold, dict) or not all(isinstance(fold.get(k), list) for k in
                ("vertices_coords", "edges_vertices", "edges_assignment")):
            raise ValueError("expected top-level FOLD coordinate, edge and assignment arrays")
        vertices = [_xy(v) for v in fold["vertices_coords"]]
        if len(fold["edges_assignment"]) != len(fold["edges_vertices"]):
            raise ValueError("FOLD assignment and edge counts differ")
        for i, edge in enumerate(fold["edges_vertices"]):
            if not isinstance(edge, list) or len(edge) != 2:
                raise ValueError(f"invalid FOLD edge {i}")
            axes["edge", i] = (fold["edges_assignment"][i],
                               [_at(vertices, j, "vertex") for j in edge])
    else:
        raise ValueError("source must be a .cp or .fold file")
    return meta, vertices, axes


def _axis(ref, points, axes):
    if isinstance(ref, list):
        names = _names(ref, points, "axis point", 2)
        return None, [points[name] for name in names]
    if not isinstance(ref, dict) or len(ref) != 1:
        raise ValueError("axis must be two point IDs, {line: i} or {edge: i}")
    key, index = next(iter(ref.items()))
    if type(index) is not int or (key, index) not in axes:
        raise ValueError(f"unknown axis {ref}")
    assignment, axis = axes[key, index]
    if assignment not in ("M", "V"):
        raise ValueError(f"axis {ref} must be a mountain or valley")
    return assignment, axis


def _normal(a, b):
    length = math.dist(a, b)
    if length <= 1e-10:
        raise ValueError("degenerate fold axis")
    return [(a[1] - b[1]) / length, (b[0] - a[0]) / length]


def _edit(axis, kind, amount):
    a, b = axis
    if kind == "shift":
        nx, ny = _normal(a, b)
        return [[x + nx * amount, y + ny * amount] for x, y in axis]
    angle = math.radians(amount)
    c, s = math.cos(angle), math.sin(angle)
    x, y = b[0] - a[0], b[1] - a[1]
    return [a, [a[0] + c * x - s * y, a[1] + s * x + c * y]]


def _measure(points, metrics):
    result = {}
    for m in metrics:
        a, b = (points[k] for k in m["points"])
        result[m["id"]] = {"dx": b[0] - a[0], "dy": b[1] - a[1],
                           "distance": math.dist(a, b)}[m["kind"]]
    return result


def _simulate(points, folds, metrics, edit=None, amount=0, baseline=None):
    # Edit in paper coordinates. A preceding reflection reverses orientation.
    paper = {f["id"]: f["paper_axis"] for f in folds}
    if edit:
        k = edit["fold"]
        paper[k] = _edit(paper[k], edit["kind"], amount)
    axes, pos = paper.copy(), points.copy()
    steps, errors = {}, []
    for i, f in enumerate(folds):
        key = f["id"]
        moving = f["moving"]
        carried = [g["id"] for g in folds[i + 1:] if key in g["carried_by"]]
        a, b = axes[key]
        nx, ny = _normal(a, b)

        def offset(p):
            return (p[0] - a[0]) * nx + (p[1] - a[1]) * ny

        def reflect(p):
            d = 2 * offset(p)
            return [p[0] - d * nx, p[1] - d * ny]

        marks = [pos[n] for n in moving] + [p for name in carried for p in axes[name]]
        offsets = [offset(p) for p in marks]
        farthest = max(offsets, key=abs)
        side = baseline["steps"][key]["side"] if baseline else (1 if farthest > 0 else -1)
        if abs(farthest) <= 1e-10 or any(side * d < -1e-10 for d in offsets):
            errors.append(f"{key}: moving packet on axis, split or reversed")
        stationary = [n for n, p in pos.items() if n not in moving and side * offset(p) > 1e-10]
        pos.update({n: reflect(pos[n]) for n in moving})
        axes.update({name: [reflect(p) for p in axes[name]] for name in carried})
        steps[key] = {
            "paper_axis": paper[key], "stage_axis": [a, b], "side": side,
            "stationary_on_moving_side": stationary, "carried_axes": carried,
            "after": {n: pos[n] for n in moving},
        }
    values = _measure(pos, metrics)
    residuals = {m["id"]: (values[m["id"]] - m["target"]) / m["tolerance"]
                 for m in metrics if "target" in m}
    return {"points": pos, "steps": steps, "values": values,
            "residuals_in_tolerances": residuals, "errors": errors}


def _worst(states):
    return max((abs(r) for s in states for r in s["residuals_in_tolerances"].values()),
               default=None)


def _compare(edit, points, folds, metrics, guards, base):
    amount = _number(edit["amount"])
    uncertainty = _number(edit.get("uncertainty", 0), 0)
    if edit["kind"] not in ("shift", "turn_deg") or not amount:
        raise ValueError("edit requires shift or turn_deg with nonzero amount")
    samples = [amount]
    if uncertainty:
        samples.extend([amount - uncertainty, amount + uncertainty])
    runs, failures = [], []
    for x in samples:
        state = _simulate(points, folds, metrics, edit, _number(x), base)
        state["amount"] = x
        state["deltas"] = {k: v - base["values"][k] for k, v in state["values"].items()}
        state["motion"] = {}
        for k, p in state["points"].items():
            old = base["points"][k]
            drift = math.dist(old, p)
            state["motion"][k] = {"dx": p[0] - old[0], "dy": p[1] - old[1], "drift": drift}
            if k in guards and drift > guards[k] + 1e-10:
                state["errors"].append(f"max_drift:{k}")
        for m in metrics:
            if abs(state["deltas"][m["id"]]) > m.get("max_change", math.inf) + 1e-10:
                state["errors"].append(f"max_change:{m['id']}")
        if state["errors"]:
            failures.append({"amount": x, "reasons": state["errors"]})
        runs.append(state)
    central = runs[0]
    worst = _worst(runs)
    return {
        "id": edit["id"], "edit": edit, "eligible": not failures, "failures": failures,
        "worst_error": worst, "within_targets": None if worst is None else worst <= 1 + 1e-10,
        "nominal": central,
        "change_per_unit": {k: d / amount for k, d in central["deltas"].items()},
        "samples": [{k: state[k] for k in ("amount", "points", "values", "errors")}
                    for state in runs],
    }


def _witness(a, b, untargeted):
    """An observable that separates two hypotheses, assuming the mark can be seen."""
    distances = {k: min(math.dist(p["points"][k], q["points"][k])
                        for p in a["samples"] for q in b["samples"]) for k in untargeted}
    if not distances or max(distances.values()) <= 1e-10:
        return None
    k = max(distances, key=distances.get)
    return {"point": k, "min_sample_separation": distances[k],
            "nominal": {r["id"]: r["nominal"]["points"][k] for r in (a, b)}}


def predict(spec, *, base_dir=Path(".")):
    """Compare independent edits against one baseline. No CP editing or validation."""
    # Keep this report stable if the caller revises a later trial in place.
    spec = deepcopy(spec)
    _keys(spec, "points held folds measurements alternatives", "source source_sha256 max_drift")
    source, vertices, axes = _read_source(spec, base_dir)
    if not isinstance(spec["points"], dict):
        raise ValueError("points must be an object")
    points = {}
    for name, ref in spec["points"].items():
        if isinstance(ref, dict):
            _keys(ref, "vertex", where="point")
            ref = _at(vertices, ref["vertex"], "vertex")
        points[_name(name)] = _xy(ref)
    if len({tuple(xy) for xy in points.values()}) != len(points):
        raise ValueError("name each material point only once, including FOLD vertex references")
    held = _names(spec["held"], points, "held")
    folds, ids = [], set()
    for f in _items(spec["folds"], "fold", "axis moving", "carried_by"):
        moving = _names(f["moving"], points, "moving")
        if set(held).intersection(moving):
            raise ValueError(f"{f['id']}: a held point cannot move")
        carried_by = f.get("carried_by", [])
        if carried_by != []:
            _names(carried_by, ids, "carried_by (earlier folds)")
        mv, axis = _axis(f["axis"], points, axes)
        # The very same material point cannot be stationary as a landmark
        # but transported as a later axis endpoint (also for CP/FOLD axes).
        # On a prior hinge itself, either packet convention is equivalent.
        for earlier in folds:
            carried = earlier["id"] in carried_by
            a, b = earlier["paper_axis"]
            nx, ny = _normal(a, b)
            for n, pt in points.items():
                if pt not in axis or (n in earlier["moving"]) == carried:
                    continue
                if abs((pt[0]-a[0])*nx + (pt[1]-a[1])*ny) > 1e-10:
                    raise ValueError(f"{f['id']}: axis point {n} conflicts with carried_by")
        folds.append({**f, "assignment": mv, "paper_axis": axis, "carried_by": carried_by})
        ids.add(f["id"])

    guards = spec.get("max_drift", {})
    if not isinstance(guards, dict) or not guards.keys() <= points.keys():
        raise ValueError("max_drift must map known point IDs to limits")
    for v in guards.values():
        _number(v, 0)
    metrics = list(_items(spec["measurements"], "measurement", "kind points",
                          "target tolerance max_change"))
    unasked = [k for k in points if k not in held]
    for m in metrics:
        _names(m["points"], points, "measurement point", 2)
        if m["kind"] not in ("dx", "dy", "distance"):
            raise ValueError("unknown measurement kind")
        if ("target" in m) != ("tolerance" in m):
            raise ValueError("target and tolerance are required together")
        if "target" in m:
            _number(m["target"], 0 if m["kind"] == "distance" else -math.inf)
            if _number(m["tolerance"], 0) == 0:
                raise ValueError("target tolerance must be positive")
            unasked = [k for k in unasked if k not in m["points"]]
        if "max_change" in m:
            _number(m["max_change"], 0)

    base = _simulate(points, folds, metrics)
    if base["errors"]:
        raise ValueError("invalid baseline: " + ", ".join(base["errors"]))
    base["worst_error"] = _worst([base])
    alternatives = []
    for edit in _items(spec["alternatives"], "alternative", "fold kind amount", "uncertainty"):
        if _name(edit["fold"]) not in ids:
            raise ValueError(f"unknown fold {edit['fold']}")
        alternatives.append(_compare(edit, points, folds, metrics, guards, base))

    ranked = sorted((a for a in alternatives if a["eligible"] and a["worst_error"] is not None),
                    key=lambda a: a["worst_error"])
    recommended = None
    if ranked and ranked[0]["within_targets"] and base["worst_error"] > 1 + 1e-10:
        recommended = ranked[0]["id"]
    result = {
        "status": "predictions_only", "source": source, "paper_points": points, "held": held,
        "folds": folds, "measurements": metrics, "max_drift": guards, "baseline": base,
        "alternatives": alternatives, "ranking": [r["id"] for r in ranked],
        "recommended": recommended,
        "witness": _witness(ranked[0], ranked[1], unasked) if len(ranked) >= 2 else None,
        "limitations": [
            "指定した点と動く層の仮定に基づく平面反射。軸は無限直線で、端点の再作図は行わない。",
            "誤差は指定値と両端の標本のみ。区間全体を保証しない。",
            "層順・露出・衝突・厚み・折りやすさ・編集後の展開図は未検証。",
        ],
    }
    # Catch overflows in derived quantities for API callers too.
    json.dumps(result, allow_nan=False)
    return result


def _brief(report):
    def numbers(values, signed=False):
        fmt = "+.5g" if signed else ".6g"
        return "  ".join(f"{k}≈0" if 0 < abs(v) < 1e-10 else f"{k}={v:{fmt}}"
                         for k, v in values.items())

    lines = ["平面反射による仮説（層順・露出・実紙は未確認）",
             "基準  " + numbers(report["baseline"]["values"])]
    for choice in report["alternatives"]:
        edit = choice["edit"]
        axis = next(f["axis"] for f in report["folds"] if f["id"] == edit["fold"])
        if isinstance(axis, dict):
            key, index = next(iter(axis.items()))
            axis = f"{key} {index}"
        else:
            axis = "→".join(axis)
        reason = sorted({r for item in choice["failures"] for r in item["reasons"]})
        status = "除外 " + ", ".join(reason) if reason else "比較可"
        if choice["worst_error"] is not None:
            status += f"  標本の最大誤差={choice['worst_error']:.4g}倍（許容幅比）"
        lines.append(f"{choice['id']}  {edit['fold']} {axis}  {edit['kind']} "
                     f"{edit['amount']:+g} ± {edit.get('uncertainty', 0):g}  {status}")
        lines.append("  変化  " + numbers(choice["nominal"]["deltas"], signed=True))
    lines.append("試す候補  " + (report["recommended"] or "指定なし"))
    w = report["witness"]
    if w:
        lines.append(f"見分ける点  {w['point']}（{' / '.join(w['nominal'])}、"
                     f"標本間の最小距離 {w['min_sample_separation']:.5g}）")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--out", type=Path, help="新規の出力ファイル。省略時は標準出力。")
    parser.add_argument("--brief", action="store_true", help="比較の要点を標準出力に表示する。")
    args = parser.parse_args()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        result = predict(spec, base_dir=args.spec.parent)
        report = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if args.out:
            with args.out.open("x", encoding="utf-8") as stream:
                print(report, file=stream)
        if args.brief:
            print(_brief(result))
        elif not args.out:
            print(report)
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
