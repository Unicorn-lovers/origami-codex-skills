#!/usr/bin/env python3
"""Read CP/FOLD as overlapping structural hypotheses, with source-line provenance."""

from __future__ import annotations

import argparse
import cmath
import hashlib
import json
import math
from collections import defaultdict
from itertools import combinations, pairwise
from pathlib import Path

from structure_graph import ANGLE, EPS, Graph, cross, straight, unit


def face_records(g):
    for i, edges in enumerate(g.faces):
        yield {
            "id": i,
            "polygon": [g.point(p) for p, q in edges],
            "projected": None
            if g.projection is None
            else [g.point(g.projection[p]) for p, q in edges],
            "source_ids": g.ids(edges),
            "across": [g.left[q, p] for p, q in edges],
            "edge_sources": [g.ids([(p, q)]) for p, q in edges],
        }


def find_runs(g):
    """Connect straight creases through junctions. Keep each change in polarity."""
    next_edge = {}
    for p, ring in g.ring.items():
        folds = [q for q in ring if g.adj[p][q][0] != "B"]
        for a, b in combinations(folds, 2):
            if straight(a - p, b - p):
                if (a, p) in next_edge or (b, p) in next_edge:
                    raise ValueError("ambiguous straight continuation")
                next_edge[a, p] = b
                next_edge[b, p] = a
    records, paths, used = [], [], {}
    for p, ring in g.ring.items():
        for q in ring:
            if g.adj[p][q][0] == "B" or (q, p) in next_edge or (p, q) in used:
                continue
            path = [p, q]
            while tuple(path[-2:]) in next_edge:
                path.append(next_edge[tuple(path[-2:])])
            rid = len(paths)
            paths.append(path)
            sequence = []
            for a, b in pairwise(path):
                used[a, b] = used[b, a] = rid
                k = g.adj[a][b][0]
                sequence.append(k)
            records.append(
                {
                    "id": rid,
                    "source_ids": g.ids(pairwise(path)),
                    "path": [g.point(z) for z in path],
                    "assignments": "".join(sequence),
                    "edge_sources": [g.ids([(a, b)]) for a, b in pairwise(path)],
                    "faces": sorted(
                        {g.left[a, b] for a, b in pairwise(path)}
                        | {g.left[b, a] for a, b in pairwise(path)}
                    ),
                    "switches": [
                        g.point(p)
                        for p, (a, b) in zip(path[1:], pairwise(sequence))
                        if a != b and "U" not in (a, b)
                    ],
                }
            )
    return records, paths, used


def directions(paths):
    rays = sorted(
        (cmath.phase(path[-1] - path[0]) % math.pi, i) for i, path in enumerate(paths)
    )
    if not rays:
        return []
    groups = [[rays[0]]]
    for a, i in rays[1:]:
        if a - groups[-1][0][0] > ANGLE:
            groups.append([])
        groups[-1].append((a, i))
    if len(groups) > 1 and math.pi + groups[0][-1][0] - groups[-1][0][0] < ANGLE:
        groups[0] += groups.pop()
    return groups


def source_union(ids, records):
    return sorted({j for i in ids for j in records[i]["source_ids"]})


def bands(g, paths, runs):
    """Find adjacent parallel marks spanning a shared open interval, not a point."""
    for group in directions(paths):
        if len(group) < 3:
            continue
        direction = cmath.rect(1, group[0][0])
        spans = []
        offsets = {}
        for _, i in group:
            offsets[i] = (paths[i][0] / direction).imag
            for (p, q), kind in zip(pairwise(paths[i]), runs[i]["assignments"]):
                a, b = sorted(((p / direction).real, (q / direction).real))
                spans.append((a, b, i, kind))
        cuts = sorted({n for a, b, *_ in spans for n in (a, b)})
        hits = defaultdict(list)
        for a, b in pairwise(cuts):
            if b - a <= EPS:
                continue
            here = {i: k for lo, hi, i, k in spans if lo < (a + b) / 2 < hi}
            active = tuple(sorted(here, key=offsets.get))
            if len(active) >= 3:
                sequence = "".join(here[i] for i in active)
                hits[active].append((a, b, sequence))
                # A repeated assignment can separate two genuine pleats.
                start = 0
                for end in range(1, len(sequence) + 1):
                    if (
                        end == len(sequence)
                        or sequence[end - 1] == sequence[end]
                        or "U" in sequence[end - 1 : end + 1]
                    ):
                        if 3 <= end - start < len(active):
                            hits[active[start:end]].append((a, b, sequence[start:end]))
                        start = end
        # Retain the maximal groups. Shorter marks often stop near a paper corner.
        maximal = []
        for ids in sorted(hits, key=len, reverse=True):
            current = set(ids)
            evidence = []
            for a, b, seq in hits[ids]:
                evidence.append(
                    {
                        "start": g.point(direction * complex(a, offsets[ids[0]])),
                        "end": g.point(direction * complex(b, offsets[ids[0]])),
                        "assignments": seq,
                        "alternating": None
                        if "U" in seq
                        else all(k != m for k, m in pairwise(seq)),
                    }
                )
            alternating = {s["alternating"] for s in evidence}
            if alternating == {True}:
                kind = "alternating"
            elif True in alternating:
                kind = "partial"
            elif None in alternating:
                kind = "unresolved"
            else:
                kind = "parallel"
            if any(
                current < other and (kind != "alternating" or parent == "alternating")
                for other, parent in maximal
            ):
                continue
            maximal.append((current, kind))
            yield {
                "runs": list(ids),
                "source_ids": source_union(ids, runs),
                "kind": kind,
                "spacing": [
                    g.scale * (offsets[b] - offsets[a]) for a, b in pairwise(ids)
                ],
                "sections": evidence,
                "probe": "隣り合う二筋の間の面を追い、帯を寄せたときに次の山谷が反転する位置と端の逃げを比べる。"
                if kind == "alternating"
                else "平行なだけの可能性。隣接する山谷が続けて交替する区間と、中断する筋を別々に追う。",
            }


def crossings(g, band_list, paths, runs):
    interior = [set(path[1:-1]) for path in paths]
    switches = [set(map(tuple, r["switches"])) for r in runs]
    for a, b in combinations(band_list, 2):
        if set(a["runs"]) & set(b["runs"]):
            continue
        hits = []
        for i in a["runs"]:
            for j in b["runs"]:
                for p in interior[i] & interior[j]:
                    pt = g.point(p)
                    hits.append(
                        {
                            "point": pt,
                            "runs": [i, j],
                            "switched": [r for r in (i, j) if pt in switches[r]],
                            "degree": len(g.ring[p]),
                        }
                    )
        if any(len({h["runs"][k] for h in hits}) < 2 for k in (0, 1)):
            continue
        full = len(hits) == len(a["runs"]) * len(b["runs"])
        parity = (
            full
            and all("U" not in runs[i]["assignments"] for i in a["runs"] + b["runs"])
            and all(h["degree"] == 4 and len(h["switched"]) == 1 for h in hits)
        )
        switched = {r for h in hits for r in h["switched"]}
        switching_band = next(
            (x["id"] for x in (a, b) if parity and switched == set(x["runs"])), None
        )
        yield {
            "bands": [a["id"], b["id"]],
            "complete": full,
            "switching_band": switching_band,
            "source_ids": sorted(set(a["source_ids"] + b["source_ids"])),
            "intersections": hits,
            "probe": "片方向だけ山谷が入れ替わる。変わらない側を先に寄せ、もう一方が束の同じ側へ来るか断面で確認する。"
            if switching_band is not None
            else "二方向の帯を一括で畳めるかは未確認。交点の次数・山谷が揃わない場所を先に調べる。",
        }


def sectors(p, ring):
    return [
        math.degrees(cmath.phase((b - p) / (a - p)) % math.tau)
        for a, b in zip(ring, ring[1:] + ring[:1])
    ]


def arm_signature(g, p, ring):
    """A rotation/reflection invariant description of local, not global, symmetry."""
    gaps = sectors(p, ring)
    longest = max(abs(q - p) for q in ring)
    arms = [
        (
            g.adj[p][q][0],
            round(abs(q - p) / longest, 6),
            len(g.ring[q]),
            q in g.boundary,
        )
        for q in ring
    ]
    n = len(ring)
    forward = [(arm, round(gap, 5)) for arm, gap in zip(arms, gaps)]
    reverse = [(arms[-i], round(gaps[-i - 1], 5)) for i in range(n)]
    reverse_rot = [reverse[i:] + reverse[:i] for i in range(n)]
    signature = min(reverse_rot + [forward[i:] + forward[:i] for i in range(n)])
    return tuple(signature), forward in reverse_rot


def wedge(g, p, ring):
    # Start with the border whose left side is in the sheet. Alternate the
    # orientation on each face. The range of *all* rays determines the wedge.
    start = next(
        i
        for i, q in enumerate(ring)
        if g.adj[p][q][0] == "B" and g.left[p, q] is not None
    )
    ordered = ring[start:] + ring[:start]
    gaps = sectors(p, ordered)[:-1]
    angles = [0.0]
    for i, gap in enumerate(gaps):
        angles.append(angles[-1] + gap * (-1) ** i)
    return ordered, gaps, max(angles) - min(angles)


def tip(g, p, ring):
    _, gaps, width = wedge(g, p, ring)
    if width > 60 + 1e-5:
        return None
    return {
        "kind": "boundary_wedge",
        "sectors_deg": gaps,
        "span_deg": width,
        "projected": None if g.projection is None else g.point(g.projection[p]),
        "probe": "先端の両側の面と根元を追う。重なった別の先端を押さえたまま、一方だけ開けるかを層図か実紙で確認する。",
    }


def junctions(g, used):
    fans, tips, groups = [], [], defaultdict(list)
    for p, ring in g.ring.items():
        if len(ring) < 3:
            continue
        sig, mirror = arm_signature(g, p, ring)
        run_ids = sorted({used[p, q] for q in ring if (p, q) in used})
        record = {
            "point": g.point(p),
            "degree": len(ring),
            "runs": run_ids,
            "mirror_local": mirror,
            "source_ids": g.ids((p, q) for q in ring),
            "faces": sorted(g.left[p, q] for q in ring if g.left[p, q] is not None),
        }
        groups[sig].append(record)
        if p in g.boundary:
            t = tip(g, p, ring)
            if t:
                tips.append(dict(record, **t))
        elif len(ring) >= 4 and len(run_ids) >= 3:
            fans.append(
                dict(
                    record,
                    sectors_deg=sectors(p, ring),
                    assignments="".join(g.adj[p][q][0] for q in ring),
                    rays=[g.point(q) for q in ring],
                    probe="交点を支え、対になる扇の両端を少し開く。対応する端が連動するか、片側だけ隣の面に引かれるかを比較する。"
                    if mirror
                    else "同じ中心から出る二筋を追い、一方を開いたときに反対側のどの端が先に動くか確認する。",
                )
            )
    repeats = [
        {
            "members": members,
            "source_ids": sorted({i for m in members for i in m["source_ids"]}),
            "probe": "一単位の変形を別の単位に移す前に、隣の面と層の出入りを照合し、端に近い一組で試す。",
        }
        for members in groups.values()
        if len(members) > 1
    ]
    for i, t in enumerate(tips):
        t["id"] = i
        t["coincident"] = (
            None
            if t["projected"] is None
            else [
                j
                for j, s in enumerate(tips)
                if j != i
                and math.dist(t["projected"], s["projected"]) <= 1e-7 * g.scale
            ]
        )
    return fans, tips, repeats


def paired_fans(g, fans):
    """Two interior radiating vertices framing adjacent triangles on one edge."""
    by_point = {tuple(f["point"]): i for i, f in enumerate(fans)}
    for p, ring in g.ring.items():
        if p not in g.boundary or len(ring) != 4:
            continue
        (left, a, b, right), gaps, width = wedge(g, p, ring)
        if not straight(left - p, right - p) or not all(
            g.point(q) in by_point for q in (a, b)
        ):
            continue
        adjacent = [g.left[p, q] for q in (left, a, b)]
        if any(len(g.faces[j]) != 3 for j in (adjacent[0], adjacent[-1])):
            continue
        ids = [by_point[g.point(q)] for q in (a, b)]
        result = {
            "point": g.point(p),
            "fans": ids,
            "faces": adjacent,
            "source_ids": sorted(
                set(g.ids((p, q) for q in ring) + source_union(ids, fans))
            ),
            "roots": [g.point(a), g.point(b)],
            "span_deg": width,
            "sectors_deg": gaps,
            "base": abs(a - b) * g.scale,
            "depth": abs(cross(p - a, unit(b - a))) * g.scale,
            "projected": None,
            "probe": "両側の根元を同時に押さえ、紙端が輪郭に残るか、片側だけ沈むかを見る。隣の突出との谷の深さも測る。",
        }
        if g.projection is not None:
            result["projected"] = g.point(g.projection[p])
        yield result


def distinct_crossings(candidates):
    # A local alternating subfamily may simply repeat a larger crossing.
    kept = []
    for item in sorted(candidates, key=lambda t: len(t["intersections"]), reverse=True):
        key = {tuple(sorted(hit["runs"])) for hit in item["intersections"]}
        if any(key <= other for other in kept):
            continue
        kept.append(key)
        yield item


def warnings(g):
    # Diagnostic counts on the interpreted graph only. The original CP
    # may be invalid even when these necessary conditions do not flag it.
    for p, ring in g.ring.items():
        if p in g.boundary:
            continue
        marks = [g.adj[p][q][0] for q in ring]
        error = abs(sum(sectors(p, ring)[::2]) - 180)
        reasons = []
        if len(ring) % 2:
            reasons.append("odd_degree")
        elif error > 1e-5:
            reasons.append("sector_sum")
        if "U" in marks:
            reasons.append("unknown_assignment")
        elif abs(marks.count("M") - marks.count("V")) != 2:
            reasons.append("mv_difference")
        if reasons:
            yield {
                "point": g.point(p),
                "source_ids": g.ids((p, q) for q in ring),
                "reasons": reasons,
            }


def analyze(path):
    path = Path(path)
    if path.suffix.lower() not in (".cp", ".fold"):
        raise ValueError("expected .cp or .fold")
    data = path.read_bytes()
    fold = path.suffix.lower() == ".fold"
    g = Graph(data, fold)
    runs, paths, used = find_runs(g)
    strips = [dict(id=i, **s) for i, s in enumerate(bands(g, paths, runs))]
    fans, tips, groups = junctions(g, used)
    results = {
        "runs": runs,
        "faces": list(face_records(g)),
        "bands": strips,
        "crossings": list(distinct_crossings(crossings(g, strips, paths, runs))),
        "paired_fans": list(paired_fans(g, fans)),
        "fans": fans,
        "boundary_tips": tips,
        "repeated_groups": groups,
    }
    return dict(
        sha256=hashlib.sha256(data).hexdigest(),
        source_index="fold_edge_0" if fold else "cp_line_1",
        ignored_flat=g.ignored,
        warnings=list(warnings(g)),
        virtual_splits=g.ncuts,
        merged_joints=g.removed,
        tolerance={"distance": g.scale * EPS, "straight_sine": ANGLE},
        projection={
            "closure_residual": g.error,
            "status": "consistent" if g.projection is not None else "inconsistent",
            "assumption": "全折り筋を180度裏返す仮定。山谷・層の順・外から見えるかは未判定。",
        },
        scope="数値による紙面の構造仮説。折り可否・独立したカド・作品名や作者の意図は未確認。",
        counts={k: len(v) for k, v in results.items()},
        **results,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument(
        "--out", type=Path, help="new JSON report path (default stdout)"
    )
    parser.add_argument(
        "--html", type=Path, help="new standalone interactive structure map"
    )
    args = parser.parse_args()
    try:
        report = analyze(args.input)
        text = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
        if args.out or args.html:
            if args.html and args.out and args.html.resolve() == args.out.resolve():
                parser.error("use distinct paths for JSON and HTML")
            for name in (args.out, args.html):
                if name and name.exists():
                    parser.error(f"refusing overwrite of {name}")
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                with args.out.open("x", encoding="utf8") as dest:
                    dest.write(text + "\n")
            if args.html:
                from structure_view import render

                args.html.parent.mkdir(parents=True, exist_ok=True)
                with args.html.open("x", encoding="utf8") as dest:
                    dest.write(render(report))
            print(json.dumps(report["counts"]))
        else:
            print(text)
    except (ValueError, TypeError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
