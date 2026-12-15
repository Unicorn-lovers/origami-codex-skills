"""Compare corresponding projected parts. Predictions are questions, never human votes."""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from hashlib import sha256
from itertools import chain, combinations, pairwise
from pathlib import Path

from shapely import LineString, Point, Polygon, union_all
from shapely.affinity import translate

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "aesthetic"
QUESTIONS = {
    "beauty": "形のまとまりが美しい",
    "natural": "姿勢や動きが自然に見える",
    "realism": "実物の形や構造に近く見える",
    "recognition": "この題材だと読み取りやすい",
}
# Each prediction has a scope. Even its direction can reverse under a different brief.
TESTS = {
    "tip_gap": {
        "unit": "投影長",
        "dimension": "recognition",
        "prefer": "increase",
        "condition": "二つの先端を別々に数えたい",
        "hypothesis": "先が離れ、二つの部位として読みやすい",
        "rival": "間を広げると、対になった一つの器官という印象が失われる",
        "probe": "根元と露出長を保ち、先の開きだけを変える。部位名を伏せて先の数を聞く。",
        "refute": "距離が増しても一つに見える。線幅、奥の面による遮蔽と付け根の重なりを調べる。",
    },
    "exposed_gap": {
        "unit": "投影長",
        "dimension": "recognition",
        "prefer": "increase",
        "condition": "輪郭上の二つの突出部を、間に背景を見せて区別したい",
        "hypothesis": "二つの先を結ぶ線上で背景が続き、二股を読みやすい",
        "rival": "背景を増やすと共通の付け根から出る一組という印象が薄れる",
        "probe": "両端を固定し、間に回り込む層だけ隠す。外形だけ縮小して二股が残るか問う。",
        "refute": "空きが増えても一本に見える。先の間より深い切れ込みや先端の太さを調べる。",
    },
    "tip_clearance": {
        "unit": "投影長",
        "dimension": "recognition",
        "prefer": "increase",
        "condition": "前の部位の先を後の部位の線から独立させたい",
        "hypothesis": "先が別の線に吸収されず、元の部位をたどれる",
        "rival": "接点が消えると、くわえる・つかむ・支える動作が消える",
        "probe": "先端を固定し、近くを横切る側だけ少し引く。先から根をたどってもらう。",
        "refute": "隙間ができても帰属を取り違える。根元側の接線と色境界を確認する。",
    },
    "peak_turn": {
        "unit": "度",
        "dimension": "natural",
        "prefer": "decrease",
        "condition": "関節を見せず一続きに流れる縁が欲しい",
        "hypothesis": "急な方向転換が弱まり、軟らかく連続した動きに見える",
        "rival": "曲がるべき関節まで丸めると、体重のかかり方や硬い外骨格が読めなくなる",
        "probe": "両端を止め、最大の方向転換を隣の二か所に分ける。角が必要な部位は残す。",
        "refute": "折れを弱めても硬く見える。線の途中を横切る影や層の切れ目を隠して比べる。",
    },
    "mirror_error": {
        "unit": "投影長",
        "dimension": "beauty",
        "prefer": "decrease",
        "condition": "左右を等しく見せる静かな正対姿勢で、指定軸が投影に合う",
        "hypothesis": "対が同じ身振りに揃い、輪郭がまとまって見える",
        "rival": "一歩踏み出した姿では、左右差が方向と緊張感を作る",
        "probe": "片方の根を固定し、先だけ鏡像へ寄せる。静止と動作の読みを別々に聞く。",
        "refute": "誤差が減ってもまとまりを失う。体軸の傾きと支持側の違いを残して再比較する。",
    },
    "reference_error": {
        "unit": "無次元",
        "dimension": "realism",
        "prefer": "decrease",
        "condition": "資料と同じ向きと動作で、根・中間・先が同じ部位を指す",
        "hypothesis": "手本に近い配置のため、実物の比率や動きが伝わる",
        "rival": "特徴を誇張した方が縮小しても何の形か分かる",
        "probe": "誤差の大きい部位だけ手本へ戻す。資料との近さと、資料なしの識別を別々に聞く。",
        "refute": "配置を合わせても似ない。幅、厚み、色の境界、隠れた部位の見える順を比較する。",
    },
}


def check(value, message):
    if not value:
        raise ValueError(message)


def label(x):
    return isinstance(x, str) and 0 < len(x.strip()) <= 160


def points(x, n):
    check(isinstance(x, (list, tuple)) and len(x) >= 2, "need two or more points")
    for p in x:
        check(
            isinstance(p, (list, tuple))
            and len(p) == n
            and all(type(v) in (float, int) and -1e40 < v < 1e40 for v in p),
            f"expected {n} finite coordinates",
        )
    return x


def projected(a, b, parts, cameras=None):
    """Use the same orthographic cameras for two v11 observed nodes or v12 echo poses."""
    check(isinstance(parts, dict) and parts, "parts required")
    if cameras is None:
        cameras = {k: a["views"][k]["axes"][:2] for k in ("front", "tilt_x", "tilt_y")}
    check(isinstance(cameras, dict) and cameras, "cameras required")
    out = {"a": {}, "b": {}}
    for name, axes in cameras.items():
        check(len(points(axes, 3)) == 2, "expected horizontal and vertical axes")
        check(
            all(abs(math.hypot(*x) - 1) < 1e-7 for x in axes)
            and abs(sum(x * y for x, y in zip(*axes))) < 1e-7,
            "use orthonormal cameras",
        )
        for key, node in (("a", a), ("b", b)):
            pts = points(node["points"], 3)
            check(len(pts) == len(a["points"]), "landmark identities must match")
            view = out[key][name] = {}
            for part, ids in parts.items():
                check(
                    isinstance(ids, (list, tuple))
                    and len(ids) >= 2
                    and all(type(i) is int and 0 <= i < len(pts) for i in ids),
                    "bad point IDs",
                )
                view[part] = [
                    [sum(x * y for x, y in zip(pts[i], axis)) for axis in axes]
                    for i in ids
                ]
    return out


def turn(path):
    knots = [complex(*p) for p in path]
    segments = [(i, b - a) for i, (a, b) in enumerate(pairwise(knots)) if a != b]
    if not segments:
        return None, None
    peak = (0.0, None)
    for (_, u), (j, v) in pairwise(segments):
        z = u.conjugate() * v
        value = math.degrees(math.atan2(abs(z.imag), z.real))
        if value > peak[0]:
            peak = (value, j)
    return peak


def path_samples(line, n):
    return [
        line.interpolate(i / n, normalized=True)
        if line.length
        else Point(line.coords[0])
        for i in range(n + 1)
    ]


def normalized_distances(lines):
    marks = {
        k: [(p.x, p.y) for p in path_samples(line, 2)] for k, line in lines.items()
    }
    span = max(
        math.dist(p, q) for p, q in combinations(chain.from_iterable(marks.values()), 2)
    )
    if span == 0:
        return {}
    return {
        k: [
            math.dist(p, q) / span
            for p in marks[k]
            for name in sorted(marks)
            for q in marks[name]
        ]
        for k in marks
    }


def silhouette(raw):
    if raw is None:
        return None
    check(len(points(raw, 2)) >= 3, "need a polygon")
    poly = Polygon(raw)
    check(poly.is_valid and poly.area > 0, "use one simple outline without holes")
    return poly


def measure(view, axis, pairs, reference, outline):
    lines = {k: LineString(points(v, 2)) for k, v in view.items()}
    check(any(line.length > 0 for line in lines.values()), "entire view collapsed")
    result = {}
    tips = {k: Point(line.coords[-1]) for k, line in lines.items()}
    poly = silhouette(outline)
    if poly is not None:
        tolerance = 1e-8 * poly.length
        check(
            all(poly.distance(tip) <= tolerance for tip in tips.values()),
            "part tips must lie on or inside the silhouette",
        )
    for k, path in view.items():
        result["peak_turn", k] = turn(path)
    for p, q in combinations(sorted(view), 2):
        result["tip_gap", p, q] = (tips[p].distance(tips[q]), None)
        if poly is not None:
            chord = LineString([tips[p], tips[q]])
            exposed = 0.0
            if chord.length:
                outside = chord.difference(poly)
                pieces = getattr(outside, "geoms", [outside])
                exposed = max((part.length for part in pieces), default=0.0)
            result["exposed_gap", p, q] = (
                0.0 if exposed <= tolerance else exposed,
                None,
            )
        for k, j in ((p, q), (q, p)):
            line = lines[j]
            t = line.project(tips[k], normalized=True) if line.length else None
            nearest = line.interpolate(t, normalized=True) if t is not None else tips[j]
            result["tip_clearance", k, j] = (nearest.distance(tips[k]), t)
    if axis is not None:
        check(len(points(axis, 2)) == 2 and pairs, "axis needs mirrored pairs")
        origin, end = (complex(*p) for p in axis)
        d = end - origin
        check(abs(d) > 0, "zero axis")
        for p, q in pairs:
            a, b = (path_samples(lines[k], 16) for k in (p, q))
            errors = []
            for u, v in zip(a, b):
                reflected = (
                    origin
                    + d / d.conjugate() * (complex(u.x, u.y) - origin).conjugate()
                )
                errors.append(abs(reflected - complex(v.x, v.y)))
            result["mirror_error", p, q] = (
                sum(errors) / len(errors),
                errors.index(max(errors)) / 16,
            )
    if reference is not None:
        x = normalized_distances(lines)
        y = normalized_distances(
            {k: LineString(points(v, 2)) for k, v in reference.items()}
        )
        check(y, "reference landmarks coincide")
        for k in lines:
            err = sum(abs(a - b) for a, b in zip(x[k], y[k])) / len(x[k]) if x else None
            result["reference_error", k] = (err, None)
    return result


def drawing(pair, key, name):
    """Repeat the ballot's bounding-box centering, without part IDs or layer order."""
    if "outline" in pair:
        shape = Polygon(pair["outline"][key][name])
    else:
        lines = [LineString(path) for path in pair[key][name].values()]
        shape = union_all(
            [line if line.length else Point(line.coords[0]) for line in lines]
        )
    x, y, u, v = shape.bounds
    return translate(shape, -(x + u) / 2, -(y + v) / 2)


def digest(pair):
    return sha256(
        json.dumps(pair, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def compare(pair):
    check(isinstance(pair, dict) and {"a", "b"} <= pair.keys(), "need a and b")
    check(
        pair.keys()
        <= {"a", "b", "pairs", "axis", "reference", "subject", "focus", "outline"},
        "unexpected input fields",
    )
    check("subject" not in pair or label(pair["subject"]), "empty subject")
    sources = [pair[k] for k in ("a", "b", "reference") if k in pair]
    a = sources[0]
    check(
        all(isinstance(s, dict) and s and s.keys() == a.keys() for s in sources),
        "view mismatch",
    )
    check(all(label(name) for name in a), "invalid view")
    parts = next(iter(a.values()))
    check(
        all(
            isinstance(v, dict) and v and v.keys() == parts.keys()
            for s in sources
            for v in s.values()
        ),
        "use corresponding parts in every view",
    )
    check(all(label(k) for k in parts), "invalid part")
    axis, pairs = pair.get("axis"), pair.get("pairs", [])
    check(
        isinstance(pairs, list) and bool(pairs) == (axis is not None),
        "supply pairs and axis together",
    )
    check(
        all(
            isinstance(p, (list, tuple))
            and len(p) == 2
            and all(label(k) and k in parts for k in p)
            for p in pairs
        ),
        "unknown pair",
    )
    check(len({k for p in pairs for k in p}) == 2 * len(pairs), "pair each part once")
    if isinstance(axis, dict):
        check(
            axis
            and axis.keys() <= a.keys()
            and all(v is not None for v in axis.values()),
            "unknown or missing axis view",
        )
    if "outline" in pair:
        outer = pair["outline"]
        check(
            isinstance(outer, dict)
            and outer.keys() == {"a", "b"}
            and all(
                isinstance(v, dict)
                and v.keys() == a.keys()
                and all(p is not None for p in v.values())
                for v in outer.values()
            ),
            "supply both outlines for every view",
        )
    observed = {}
    for name in sorted(a):
        line = axis.get(name) if isinstance(axis, dict) else axis
        ref = pair.get("reference", {}).get(name)
        x, y = (
            measure(
                pair[key][name],
                line,
                pairs,
                ref,
                pair.get("outline", {}).get(key, {}).get(name),
            )
            for key in ("a", "b")
        )
        for key in x:
            metric = key[0]
            row = observed.setdefault(
                key, {"metric": metric, "parts": list(key[1:]), "views": {}}
            )
            (p, i), (q, j) = x[key], y[key]
            delta = q - p if p is not None and q is not None else None
            side = "unknown"
            if delta is not None:
                lower = TESTS[metric]["prefer"] == "decrease"
                side = (
                    "tie"
                    if math.isclose(p, q, rel_tol=1e-8, abs_tol=1e-10)
                    else "b"
                    if (q < p) == lower
                    else "a"
                )
            row["views"][name] = {
                "a": p,
                "b": q,
                "delta": delta,
                "at_a": i,
                "at_b": j,
                "if_applicable": side,
            }

    rows = []
    for key, row in sorted(observed.items()):
        directions = {r["if_applicable"] for r in row["views"].values()}
        row["reversal"] = {"a", "b"} <= directions
        row["all_views"] = len(row["views"]) == len(a) and directions in ({"a"}, {"b"})
        rows.append(row)
    highlighted = {}
    focus = pair.get("focus")
    if focus is not None:
        check(isinstance(focus, dict) and focus, "select at least one contrast")
        for metric, names in focus.items():
            check(
                isinstance(names, list) and all(label(k) for k in names),
                "use part names",
            )
            key = (metric, *names)
            if (
                metric in {"tip_gap", "exposed_gap", "mirror_error"}
                and key not in observed
            ):
                key = (metric, *reversed(names))
            check(key in observed, "requested contrast unavailable")
            highlighted[metric] = observed[key]
    for metric in TESTS if focus is None else ():
        changes = [
            r
            for r in rows
            if r["metric"] == metric
            and any(v["if_applicable"] in ("a", "b") for v in r["views"].values())
        ]
        if changes:
            highlighted[metric] = max(
                changes,
                key=lambda r: max(abs(v["delta"] or 0) for v in r["views"].values()),
            )
    return {
        "format": "origami.aesthetic.1",
        "pair_sha256": digest(pair),
        "measurements": rows,
        "same_drawing": {
            name: drawing(pair, "a", name).equals(drawing(pair, "b", name))
            for name in sorted(a)
        },
        "selection": "explicit" if focus is not None else "largest_change",
        "stimulus": "outline" if "outline" in pair else "paths",
        "hypotheses": {k: dict(**TESTS[k], contrast=r) for k, r in highlighted.items()},
        "human": "not_run",
        "limits": "投影線での条件付き予想。美しさ、自然さ、写実性、識別の実測は別途必要。",
    }


def sheet(pair, report):
    # Only paths are shown. Do not disclose part names, predictions or a winner.
    views = [
        {
            s: (
                [pair["outline"][s][name]]
                if "outline" in pair
                else list(pair[s][name].values())
            )
            for s in ("a", "b")
        }
        for name in sorted(pair["a"])
    ]
    data = {
        "pair_sha256": report["pair_sha256"],
        "views": views,
        "outline": "outline" in pair,
        "subject": pair.get("subject"),
        "questions": QUESTIONS,
    }
    encoded = json.dumps(data, allow_nan=False, ensure_ascii=False).replace(
        "<", r"\u003c"
    )
    return (
        (ASSETS / "ballot.html")
        .read_text(encoding="utf-8")
        .replace("/*DATA*/null", encoded)
    )


def summarize(pair, ballots):
    report = compare(pair)
    seen = set()
    totals = {}
    notes = []
    names = sorted(pair["a"])
    dims = list(QUESTIONS) if "subject" in pair else ["beauty", "natural"]
    for name in names:
        totals[name] = {d: Counter() for d in dims}
    divergences = []
    for vote in ballots:
        check(
            isinstance(vote, dict) and vote.get("pair_sha256") == report["pair_sha256"],
            "ballot belongs to another pair",
        )
        token = vote.get("session")
        check(
            isinstance(token, str)
            and re.fullmatch("[0-9a-f]{32}", token)
            and token not in seen,
            "bad or duplicate session",
        )
        seen.add(token)
        check(
            vote.get("basis") == "self_report"
            and isinstance(vote.get("rows"), list)
            and len(vote["rows"]) == len(names),
            "need one self-report per view",
        )
        by_dimension = {d: {} for d in dims}
        for name, row in zip(names, vote["rows"]):
            check(
                isinstance(row, dict)
                and row.get("left") in ("a", "b")
                and isinstance(row.get("answers"), dict)
                and set(row["answers"]) == set(dims),
                "incomplete ballot",
            )
            mapping = {
                "left": row["left"],
                "right": "b" if row["left"] == "a" else "a",
                "tie": "tie",
                "unknown": "unknown",
            }
            answers = {}
            for d, v in row["answers"].items():
                check(isinstance(v, str) and v in mapping, "unexpected choice")
                answers[d] = mapping[v]
                totals[name][d][mapping[v]] += 1
                by_dimension[d][name] = mapping[v]
            note = {
                "view": name,
                "session": token,
                "answers": answers,
                "left": row["left"],
            }
            for k in ("first_left", "first_right", "reason"):
                txt = row.get(k, "")
                check(isinstance(txt, str) and len(txt) <= 400, "invalid note")
                note[k] = txt
            notes.append(note)
            if {"a", "b"} <= set(answers.values()):
                divergences.append(
                    {"session": token, "view": name, "split_dimensions": answers}
                )
        for d, answers in by_dimension.items():
            if {"a", "b"} <= set(answers.values()):
                divergences.append(
                    {"session": token, "dimension": d, "split_views": answers}
                )
    checks = []
    for metric, h in report["hypotheses"].items():
        d = h["dimension"]
        if d not in dims:
            continue
        for name, value in h["contrast"]["views"].items():
            side = value["if_applicable"]
            if side in ("a", "b") and not report["same_drawing"][name]:
                counts = totals[name][d]
                checks.append(
                    {
                        "metric": metric,
                        "parts": h["contrast"]["parts"],
                        "view": name,
                        "dimension": d,
                        "conditional_prediction": side,
                        "same": counts[side],
                        "opposite": counts["b" if side == "a" else "a"],
                        "tie": counts["tie"],
                        "unknown": counts["unknown"],
                    }
                )
    return {
        "pair_sha256": report["pair_sha256"],
        "sessions": len(seen),
        "same_drawing": report["same_drawing"],
        "by_view": totals,
        "comparisons": checks,
        "raw_reports": notes,
        "within_session_splits": divergences,
        "limits": "自己申告のセッション数。別人の保証や個々の幾何量が選好を生んだ証明はない。",
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="mode", required=True)
    compare_cmd = subs.add_parser("compare")
    compare_cmd.add_argument("pair", type=Path)
    compare_cmd.add_argument("--html", type=Path)
    summary = subs.add_parser("summarize")
    summary.add_argument("pair", type=Path)
    summary.add_argument("votes", type=Path, nargs="+")
    blind = subs.add_parser("blind", help="one-view anonymous forms in balanced blocks")
    blind.add_argument("pairs", nargs="+", type=Path)
    blind.add_argument("--out", required=True, type=Path)
    blind.add_argument("--blocks", default=1, type=int)
    blind.add_argument("--with-caption", action="store_true")
    audit = subs.add_parser(
        "audit", help="verify forms, assignments and available responses"
    )
    audit.add_argument("folder", type=Path)
    audit.add_argument("votes", nargs="*", type=Path)
    audit.add_argument("--sha256")
    audit.add_argument(
        "--strict",
        action="store_true",
        help="return status 1 unless every card has one valid reply and no file was rejected",
    )
    args = cli.parse_args()
    try:
        if args.mode in ("blind", "audit"):
            import aesthetic_blind as blind_tools

            if args.mode == "blind":
                data = blind_tools.prepare(
                    [blind_tools.read(p) for p in args.pairs],
                    args.out,
                    args.blocks,
                    args.with_caption,
                )
            else:
                data = blind_tools.audit(args.folder, args.votes, args.sha256)
        elif args.mode == "compare":
            pair = json.loads(args.pair.read_text(encoding="utf-8"))
            data = compare(pair)
            if args.html:
                with args.html.open("x", encoding="utf-8") as f:
                    f.write(sheet(pair, data))
        else:
            data = summarize(
                json.loads(args.pair.read_text(encoding="utf-8")),
                [json.loads(p.read_text(encoding="utf-8")) for p in args.votes],
            )
        print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
        if args.mode == "audit" and args.strict and not data["complete"]:
            raise SystemExit(1)
    except (ValueError, OSError, OverflowError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
