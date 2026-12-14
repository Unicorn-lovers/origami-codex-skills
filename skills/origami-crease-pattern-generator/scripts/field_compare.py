"""Replay the two design routes on a common, explicit planar silhouette requirement."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from aesthetic import compare, sheet
from creative_cp_engine import construct
from creative_design import load, plan, save, validate
from creative_exact import audit_exact, parse_exact, tree_certificate
from creative_geometry import read_cp
from dotfold import flat_source
from field_design import Graph, build, rows, signature, solve
from field_measure import convex, outline
from shapely import LineString, Polygon

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def assess(spec, r):
    g, leaves, _, by = validate(spec)
    expected = {k for k in leaves if by[k]["priority"] == "essential"}
    if not expected or not expected.issubset(r["parts"]):
        return {
            "missing": sorted(expected - r["parts"].keys()),
            "projection": "incomplete",
        }
    limits = spec["gates"]
    checks = {}
    for k in sorted(expected):
        x = r["parts"][k]
        target = g[k][0][1]
        checks[k] = {
            "tip": x["convex"] and x["distinct"],
            "depth": abs(x["depth"] / target - 1) <= limits["length_relative"],
            "width_delta": x["width"] - by[k]["width"],
        }
    trunk = all(
        abs(v / t - 1) <= limits["body_relative"]
        for v, t in zip(r["body"], spec["body"])
    )
    area = r["body_covered_area"] >= spec["surfaces"][0]["min_area"]
    valleys = bool(r["gaps"]) and min(r["gaps"]) >= limits["min_valley"]
    ok = (
        trunk
        and area
        and valleys
        and all(i["tip"] and i["depth"] for i in checks.values())
    )
    return {
        "measurements": checks,
        "trunk": trunk,
        "area": area,
        "valleys": valleys,
        "projection": "pass" if ok else "fail",
        "width_matched": all(abs(i["width_delta"]) < 1e-6 for i in checks.values()),
        "scope": "Projection uses convexity, separation, depth, body bounds and area. Width deviations reported separately. Tree realization, layer access, recognition and physical results unknown.",
    }


def inspect_baseline(path, source, need):
    result = {
        "file": path.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "projection": "unknown",
    }
    audit = audit_exact(parse_exact(path))
    result["local"] = audit["interior_vertex_status"]
    if result["local"] != "pass":
        return result
    raw = read_cp(path)
    graph = Graph()
    for k, x, y, u, v in raw:
        graph.add((x, y), (u, v), " BMV"[k])
    try:
        f = solve(source, path.parent, path.stem, graph.fold())["fold"]
        if signature(rows(f)) != signature(raw):
            raise ValueError("edge mismatch")
        poly = outline(f)
        count = sum(convex(poly, p) for p in list(poly.exterior.coords)[:-1])
        result.update(
            convex_corners=count,
            outline=list(poly.exterior.coords),
            projection="insufficient_corners" if count < need else "mapping_required",
        )
    except (ValueError, subprocess.SubprocessError) as exc:
        result["reason"] = type(exc).__name__
    return result


def contrast(subject, out):
    """Isolate the trunk treatment, keeping every projected tip fixed."""
    pair = {
        "subject": subject,
        "axis": [[0, 0], [0, 1]],
        "pairs": [["左後縁", "右後縁"]],
        "focus": {"peak_turn": ["左後縁"], "mirror_error": ["左後縁", "右後縁"]},
        "outline": {},
    }
    anchor = None
    for key, variant in [("a", "sweep"), ("b", "corners")]:
        r = load(out / variant / "report.json")
        tips = {
            k: [round(t, 6) for t in item["folded"]["tip"]]
            for k, item in r["parts"].items()
        }
        if anchor is not None and tips != anchor:
            raise ValueError("tip control changed")
        anchor = tips
        center = (max(p[0] for p in r["outline"]) + min(p[0] for p in r["outline"])) / 2
        contour = [[x - center, -y] for x, y in r["outline"]]
        poly = Polygon(contour)
        # These experiments use an axial rear edge, with a short tail on one brief.
        w = r["body"][0] / 2
        y = min(p[1] for p in contour) + r["design"]["margins"][3]
        start = min(
            p[1] for p in contour if p[0] == -w and p[1] > y + r["design"]["corners"][1]
        )
        k = r["design"]["corners"][1]
        left = [[-w, start], [-w, y + k]]
        if k:
            left.append([-w + k, y])
        left.append([-w / 2, y])
        lines = {"左後縁": left, "右後縁": [[-x, y] for x, y in left]}
        if any(
            LineString(line).difference(poly.boundary).length > 1e-6
            for line in lines.values()
        ):
            raise ValueError("rear segment not on the contour")
        pair[key] = {"front": lines}
        pair["outline"][key] = {"front": contour}
    report = compare(pair)
    save(out / "pair.json", pair)
    save(out / "measurements.json", report)
    (out / "ballot.html").write_text(sheet(pair, report), encoding="utf-8")


def run(subject, out, source):
    spec = load(ASSETS / "examples" / f"field-{subject}.json")
    recipe = load(ASSETS / "field" / f"{subject}.json")
    out.mkdir(parents=True, exist_ok=False)
    save(out / "brief.json", spec)
    proposals = plan(spec, seed=17, restarts=6)
    save(out / "plans.json", proposals)
    best = proposals["continuous"][0]
    save(out / "layout.json", best)
    save(
        out / "tree.json",
        tree_certificate(spec, best["points"], best["audit"]["scale"]),
    )
    subprocess.run(
        [
            sys.executable,
            str(Path(__file__).with_name("creative_river_regions.py")),
            str(out / "brief.json"),
            str(out / "layout.json"),
            str(out / "regions.json"),
        ],
        check=True,
        timeout=60,
    )
    baseline = construct(spec, best["points"], best["audit"]["scale"], out / "v12")
    need = sum(n.get("priority") == "essential" for n in spec["nodes"])
    ref = [
        inspect_baseline(out / "v12" / c["path"], source, need)
        for c in baseline["candidates"]
    ]
    routes = {}
    for name, design in recipe.items():
        try:
            result = build(design, out / name, source)
            routes[name] = {
                "sha256": result["cp_sha256"],
                **result["summary"],
                **assess(spec, result),
            }
        except (ValueError, subprocess.SubprocessError) as err:
            routes[name] = {"projection": "unknown", "reason": str(err)}
    report = {
        "subject": spec["subject"],
        "required_tips": need,
        "v12_auto": ref,
        "edge_design": routes,
        "scope": "v12 automatic construction only, versus author-specified edge allocations. Different input effort. No claim of aggregate superiority, physical success, novelty or human judgement.",
    }
    if all(routes[key].get("sha256") for key in ("sweep", "corners")):
        try:
            contrast(spec["subject"], out)
            report["ballot"] = "ballot.html"
        except ValueError as error:
            report["ballot_skipped"] = str(error)
    save(out / "comparison.json", report)
    return report


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("subject", choices=["stag", "turtle"])
    a.add_argument("out", type=Path)
    a.add_argument("--flat-folder-dir", type=Path, required=True)
    args = a.parse_args()
    try:
        r = run(
            args.subject, args.out, flat_source(args.out.parent, args.flat_folder_dir)
        )
        print(json.dumps(r, ensure_ascii=False))
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
        a.error(str(exc))


if __name__ == "__main__":
    main()
