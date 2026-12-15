"""Retest two-turn candidates away from their source sequences."""

import argparse
import itertools
import json
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from random import Random
from statistics import median

from creative_design import load
from packet_fold import require
from practice_geometry import DIRECTIONS, pose, program, replay
from practice_learning import canonical, rotate
from practice_search import digest, sample
from shapely import Polygon
from structure_graph import Graph, cross, unit

REFERENCES = {
    "pleat": "https://origami-resource-center.com/pleat-fold/",
    "crimp": "https://origami-resource-center.com/crimp-fold/",
}


def signature(state):
    # Equal silhouettes up to isometry have the same area and circularity.
    # Intentionally reject collisions between geometrically different shapes.
    return tuple(round(state[k], 6) for k in ("area", "compactness"))


def _contexts(rows, extra, count, seed):
    banned = {signature(s) for row in rows for s in row["states"]}
    blocked = {
        canonical(program(row["plan"])[:n])
        for row in rows
        for n in range(1, len(row["plan"]) + 1)
    }
    for seq in extra:
        blocked.add(canonical(seq))
        try:
            banned.add(signature(pose(seq)[2]))
        except ValueError:
            pass
    rng = Random(seed)
    chosen = []
    skipped = Counter()
    for _ in range(500 * count):
        prefix = tuple(sample(rng) for _ in range(3))
        if canonical(prefix) in blocked:
            skipped["known_sequence"] += 1
            continue
        try:
            state = pose(prefix)[2]
            if signature(state) in banned:
                skipped["similar_outline"] += 1
                continue
            replay(prefix)
        except ValueError:
            skipped["unresolved"] += 1
            continue
        chosen.append(prefix)
        banned.add(signature(state))
        if len(chosen) == count:
            return chosen, dict(skipped)
    raise ValueError("could not isolate sufficient practice-independent prefixes")


def _bank(folders):
    records = []
    catalog = defaultdict(set)
    seen = set()
    extras = set()
    sources = []
    for folder in folders:
        hist = load(folder / "practice.json")
        memory = load(folder / "memory.json")
        token = hist["digest"]
        require(
            hist["basis"] == "simulated"
            and token == digest(hist["records"])
            and token not in seen,
            "invalid or repeated practice archive",
        )
        seen.add(token)
        sources.append({"practice_digest": token, "memory_digest": digest(memory)})
        records.extend(hist["records"])
        programs = [program(r["plan"]) for r in hist["records"]]
        for trial in memory["techniques"]:
            moves = program(trial["motif"])
            require(len(moves) == 2, "two moves required")
            for record in trial["checks"]:
                p = program(record["prefix"])
                a, b = rotate(moves, 2 * (p[-1][0] // 2))
                extras.update(
                    [
                        p,
                        p + (a,),
                        p + (b,),
                        p + (a, b),
                        p + (a, ((b[0] + 2) % 8, *b[1:])),
                    ]
                )
            if trial["active"] is not True:
                continue
            criterion, sign = trial["metric"], trial["sign"]
            source = program(trial["source"])
            require(
                criterion in ("area", "compactness", "reverse")
                and type(sign) is int
                and sign in (-1, 1)
                and any(p[: len(source)] == source for p in programs)
                and canonical(source[-2:]) == moves,
                "invalid motif source",
            )
            catalog[moves, criterion, sign].add(token)
    require(catalog, "no active motifs")
    return records, extras, catalog, sources


def material_match(prefix, moves, cp):
    """Match only *new* M/V pairs on one material face. Axis direction on
    the folded packet alone does not determine the original paper markings."""
    graph = Graph(cp.encode(), False)
    from crease_roles import _owners

    full = prefix + moves
    frames = []
    steps = []
    for n in range(len(full) + 1):
        faces, op, *_ = pose(full[:n])
        frames.append(
            {
                "faces": [
                    {
                        "paper": [[float(x), float(y)] for x, y in f.paper],
                        "matrix": list(map(float, f.matrix)),
                    }
                    for f in faces
                ]
            }
        )
        if op:
            steps.append(op)
    lines = _owners(cp, frames, steps)
    owner = {i["line"]: i["step"] for i in lines}
    pairs = set()
    for face in graph.faces:
        previous = []
        for a, b in face:
            mark, ids = graph.adj[a][b]
            if mark == "B":
                continue
            for line in ids:
                if owner[line] not in (len(full) - 1, len(full)):
                    continue
                for c, d, other, j in previous:
                    if (
                        owner[j] != owner[line]
                        and other != mark
                        and abs(cross(unit(b - a), unit(d - c))) < 1e-8
                        and abs(cross(c - a, unit(b - a))) > 1e-8
                    ):
                        pairs.add(tuple(sorted((j, line))))
                previous.append((a, b, mark, line))
    return {
        "parallel_mv": sorted(pairs),
        "new_lines": [
            line for line in lines if line["step"] in (len(full) - 1, len(full))
        ],
        "unattributed": sum(line["step"] is None for line in lines),
    }


def _aspect(shape):
    # Check hull-edge frames directly, including a deterministic tie-break.
    ring = [complex(*p) for p in shape.convex_hull.exterior.coords]
    boxes = []
    for p, q in itertools.pairwise(ring):
        coords = [(v - p) / unit(q - p) for v in ring]
        x, y = zip(*[(z.real, z.imag) for z in coords])
        short, long = sorted((max(x) - min(x), max(y) - min(y)))
        boxes.append((round(short * long, 12), long / short, long))
    _, aspect, long = min(boxes)
    return aspect, long


def measure(plan):
    row, cp = replay(plan)
    shape = Polygon(row["outline"])
    ratio, long = _aspect(shape)
    return {
        **row["states"][-1],
        "perimeter": shape.length,
        "peak_layers": max(y["layers"] for y in row["states"]),
        "aspect": ratio,
        "long_axis": long,
        "cp_sha256": row["cp_sha256"],
    }, cp


def _span(plan, direction):
    x, y = DIRECTIONS[direction]
    values = [u * x + v * y for u, v in pose(plan)[3].exterior.coords]
    return max(values) - min(values)


def _trial(prefix, moves, key, sign, measure):
    a, b = rotate(moves, 2 * (prefix[-1][0] // 2))
    result = {"prefix": prefix, "moves": (a, b), "status": "unresolved"}
    outcome = {}
    invalid = {}
    for label, suffix in [
        ("start", ()),
        ("first", (a,)),
        ("second", (b,)),
        ("rotated", (a, ((b[0] + 2) % 8, *b[1:]))),
        ("pair", (a, b)),
    ]:
        try:
            outcome[label], cp = measure(prefix + suffix)
        except ValueError as exc:
            invalid[label] = str(exc)
    result["states"] = outcome
    if invalid:
        return dict(result, reasons=invalid)
    start, end = outcome["start"], outcome["pair"]
    gain = round(
        sign * end[key] - max(sign * v[key] for k, v in outcome.items() if k != "pair"),
        9,
    )
    area_ratio = end["area"] / start["area"]
    perimeter_ratio = end["perimeter"] / start["perimeter"]
    try:
        evidence = material_match(prefix, (a, b), cp)
    except ValueError as exc:
        return dict(result, reasons={"material": str(exc)})
    ratio = _span(prefix + (a, b), a[0]) / _span(prefix, a[0])
    predicted = (1 - a[1] / 8) * (1 - b[1] / 8) if (a[0] - b[0]) % 4 == 0 else None
    return dict(
        result,
        first_axis_ratio=ratio,
        parallel_prediction=predicted,
        status="gain" if gain > 0.01 else "no_gain",
        gain=gain,
        delta=end[key] - start[key],
        extra_layers=end["layers"] - start["layers"],
        area_ratio=area_ratio,
        perimeter_ratio=perimeter_ratio,
        slim_candidate=end["aspect"] > max(1.5, start["aspect"] * 1.2)
        and end["long_axis"] >= 0.7 * start["long_axis"],
        **evidence,
    )


def transfer(folders, count=8, seed=71):
    require(type(count) is int and 1 <= count <= 64, "expected 1 to 64 contexts")
    rows, extra, bank, sources = _bank(folders)
    prefixes, skipped = _contexts(rows, extra, count, seed)

    cached = lru_cache(maxsize=1024)(measure)
    items = []
    for (moves, key, sign), origins in sorted(bank.items()):
        tests = [_trial(p, moves, key, sign, cached) for p in prefixes]
        wins = [t for t in tests if t["status"] == "gain"]
        complete = [t for t in tests if t["status"] != "unresolved"]
        slim = sum(t["slim_candidate"] for t in wins)
        parallel = sum(bool(t["parallel_mv"]) for t in complete)
        items.append(
            {
                "motif": moves,
                "metric": key,
                "sign": sign,
                "sources": sorted(origins),
                "new_contexts": tests,
                "wins": len(wins),
                "unresolved": len(tests) - len(complete),
                "supported": count >= 5 and len(wins) >= 0.625 * count,
                "median_extra_layers": median(t["extra_layers"] for t in wins)
                if wins
                else None,
                "slim_wins": slim,
                "parallel_mv_contexts": parallel,
                "applications_to_test": (["脚、茎、指の細長さを残す"] if slim else [])
                + (
                    ["広い投影面を縮める"]
                    if key == "area" and sign == -1 and wins
                    else []
                ),
                "known_technique": "parallel_pleat_feature"
                if parallel
                else "unresolved",
                "novelty": "unknown",
            }
        )
    return {
        "basis": "simulated",
        "sources": sources,
        "seed": seed,
        "prefixes": prefixes,
        "skipped": skipped,
        "references": REFERENCES,
        "items": items,
        "scope": "全層を返す二手の静的な試験。題材の認識、独立可動、実紙、新規性は未確認。",
    }


def reuse(report, prefix, metric, sign, max_layers=None):
    """Screen a fresh paper against all controls again before offering a fold."""
    prefix = program(prefix)
    require(
        report.get("basis") == "simulated" and 1 <= len(prefix) <= 10,
        "supply a transfer report and a non-empty prefix of up to ten moves",
    )
    require(
        metric in ("reverse", "area", "compactness")
        and type(sign) is int
        and sign in (-1, 1),
        "invalid direction or target",
    )
    require(
        max_layers is None or type(max_layers) is int and max_layers >= 1,
        "invalid layer limit",
    )
    tried = []
    cached = lru_cache(maxsize=256)(measure)
    for item in report["items"]:
        if item["supported"] is not True or (item["metric"], item["sign"]) != (
            metric,
            sign,
        ):
            continue
        moves = program(item["motif"])
        require(len(moves) == 2, "two moves required")
        t = _trial(prefix, moves, metric, sign, cached)
        if (
            t["status"] == "gain"
            and max_layers is not None
            and t["states"]["pair"]["peak_layers"] > max_layers
        ):
            t["status"] = "over_budget"
        tried.append(t)
    best = max(
        (t for t in tried if t["status"] == "gain"),
        key=lambda t: t["gain"],
        default=None,
    )
    return {"trials": tried, "plan": prefix + best["moves"] if best else None}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("practice", type=Path, nargs="+")
    p.add_argument("--count", type=int, default=8)
    p.add_argument("--seed", type=int, default=71)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    try:
        require(not a.out.exists(), "use a new output path")
        data = transfer(a.practice, a.count, a.seed)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        with a.out.open("x", encoding="utf8") as f:
            json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)
            f.write("\n")
    except (ValueError, OSError, TypeError, KeyError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
