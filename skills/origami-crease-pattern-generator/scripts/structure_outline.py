"""Find exposed material tips from a CP alone. Score only after extraction."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from shapely import Polygon, union_all
from shapely.geometry.polygon import orient
from structure import analyze


def detect(path):
    r = analyze(path)
    result = {
        "sha256": r["sha256"],
        "projection": r["projection"]["status"],
        "warnings": r["warnings"],
        "candidates": [],
    }
    if result["projection"] != "consistent":
        return result
    # Work in normalized coordinates. Exterior vertices come from the full cover,
    # independent of any design specification, saved state or semantic name.
    scale = r["tolerance"]["distance"] * 1e9
    origin = r["faces"][0]["projected"][0]

    def normalize(p):
        return tuple((x - a) / scale for x, a in zip(p, origin))

    m = {}
    boundary = set()
    polygons = []
    for f in r["faces"]:
        pts = [normalize(q) for q in f["projected"]]
        polygons.append(Polygon(pts))
        for i, p in enumerate(f["polygon"]):
            key = tuple(p)
            entry = m.setdefault(
                key,
                {
                    "point": p,
                    "projected": f["projected"][i],
                    "faces": [],
                    "sources": set(),
                },
            )
            entry["faces"].append(f["id"])
            for j in (i - 1, i):
                entry["sources"].update(f["edge_sources"][j])
                if f["across"][j] is None:
                    boundary.add(key)
    if any(not p.is_valid for p in polygons):
        result["projection"] = "invalid_faces"
        return result
    cover = union_all(polygons, grid_size=1e-9)
    if cover.geom_type != "Polygon":
        result["projection"] = "unresolved_outline"
        return result
    ring = list(orient(cover.simplify(1e-8), sign=1).exterior.coords)[:-1]
    convex = []
    for i, (x, y) in enumerate(ring):
        a, b = ring[i - 1]
        c, d = ring[(i + 1) % len(ring)]
        # Closed-ring simplification can retain an arbitrary starting point.
        # Reject a nominal corner within the simplification tolerance of its chord.
        if (x - a) * (d - y) - (y - b) * (c - x) > 1e-8 * math.hypot(c - a, d - b):
            convex.append((x, y))
    fans = {tuple(p["point"]): p for p in r["paired_fans"]}
    tips = {tuple(p["point"]) for p in r["boundary_tips"]}
    result.update(scale=scale, exterior_convex_vertices=len(convex))
    for key in sorted(boundary):
        p = m[key]
        p["sources"] = sorted(p["sources"])
        pos = normalize(p["projected"])
        p["wedge"] = key in tips
        p["paired"] = key in fans
        p["convex"] = any(math.dist(pos, v) < 1e-7 for v in convex)
        p["coincident"] = [
            q
            for q in sorted(boundary)
            if q != key and math.dist(pos, normalize(m[q]["projected"])) < 1e-7
        ]
        if p["paired"]:
            fan = fans[key]
            p.update(
                roots=fan["roots"],
                source_ids=fan["source_ids"],
                folded_roots=[m[tuple(x)]["projected"] for x in fan["roots"]],
            )
        # Coincident tips may share the outline. Retain ambiguity in the record.
        p["exposed_pair"] = p["paired"] and p["convex"] and not p["coincident"]
        if any(p[k] for k in ("convex", "wedge", "paired")):
            result["candidates"].append(p)
    return result


def score(r, parts):
    if r["projection"] != "consistent":
        return None
    result = {}
    for method in ("wedge", "convex", "paired", "exposed_pair"):
        unmatched = set(parts)
        records = [p for p in r["candidates"] if p[method]]
        for p in records:
            hits = [
                k
                for k in unmatched
                if math.dist(p["point"], parts[k]["material"]["tip"])
                <= r["scale"] * 1e-7
            ]
            if len(hits) == 1:
                unmatched.remove(hits[0])
        n = len(parts) - len(unmatched)
        result[method] = {
            "matched": n,
            "extra": len(records) - n,
            "missed": len(unmatched),
            "missing_ids": sorted(unmatched),
        }
    return result


def evaluate(path, parts):
    r = detect(path)
    r["scores"] = score(r, parts)
    return r


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    try:
        data = json.dumps(
            detect(args.input), allow_nan=False, ensure_ascii=False, indent=2
        )
        if args.out:
            args.out.parent.mkdir(exist_ok=True, parents=True)
            with args.out.open("x", encoding="utf-8") as f:
                f.write(data + "\n")
        else:
            print(data)
    except (OSError, ValueError, TypeError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
