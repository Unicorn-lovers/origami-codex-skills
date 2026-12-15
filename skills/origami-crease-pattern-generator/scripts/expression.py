"""Reinterpret an overlooked paper state and compare expressive intentions separately."""

import argparse
from itertools import combinations, product
from math import atan2, dist, hypot, pi
from pathlib import Path
from random import Random

from creative_design import save
from packet_fold import coords, divide, point, require, simulate, snapshot, transform
from practice_geometry import pose, program, replay
from practice_search import Goal, digest
from shapely import Polygon, union_all
from shapely.affinity import scale, translate
from trial_ratings import _load, _read_ballot, _save

# Ordered geometrical cues to inspect. No dimension is an aesthetic score.
INTENTS = {
    "motion": ("sweep", "taper", "slenderness"),
    "body": ("compactness", "gentle_turn", "fill"),
    "contrast": ("separation", "duality", "color_unity"),
    "relief": ("lift", "compactness", "area"),
    "abstraction": ("slenderness", "duality", "economy"),
    "departure": ("distance", "economy", "duality"),
}


def centered(shape):
    length = max(shape.bounds[2] - shape.bounds[0], shape.bounds[3] - shape.bounds[1])
    return scale(
        translate(shape, -shape.centroid.x, -shape.centroid.y),
        1 / length,
        1 / length,
        origin=(0, 0),
    )


def sharpness(shape):
    coords = list(shape.exterior.coords)[:-1]
    turns = []
    for i, (x, y) in enumerate(coords):
        a, b = coords[i - 1]
        c, d = coords[(i + 1) % len(coords)]
        turns.append(
            abs(
                atan2(
                    (x - a) * (d - y) - (y - b) * (c - x),
                    (x - a) * (c - x) + (y - b) * (d - y),
                )
            )
        )
    return max(turns) / pi


def raised(plan):
    """Hold the last fold midway. Recover material, height and pairwise isometry."""
    prior = pose(plan[:-1])[0]
    step = pose(plan)[1]
    (x, y), (u, v), (px, py) = [point(step[k]) for k in ("a", "b", "p")]
    a, b = y - v, u - x
    if a * (px - x) + b * (py - y) < 0:
        a, b = -a, -b
    norm = hypot(a, b)
    direction = -1 if step["under"] else 1
    faces = []
    points = {}
    error = 0
    for face in prior:
        for moving, uv in enumerate(divide(face, (a, b), a * x + b * y)):
            if len(uv) < 3:
                continue
            xyz = []
            for vertex in uv:
                m, n = transform(face.matrix, vertex)
                z = float(a * (m - x) + b * (n - y)) / norm if moving else 0.0
                out = [
                    float(m) - float(a) * z / norm,
                    float(n) - float(b) * z / norm,
                    direction * z,
                ]
                require(
                    dist(points.setdefault(vertex, out), out) < 1e-9,
                    "split material vertex",
                )
                xyz.append(out)
            for i, j in combinations(range(len(uv)), 2):
                error = max(error, abs(dist(uv[i], uv[j]) - dist(xyz[i], xyz[j])))
            faces.append({"moving": bool(moving), "uv": coords(uv), "xyz": xyz})
    require(error < 1e-9, "non-isometric raised face")
    return {
        "angle_degrees": 90,
        "faces": faces,
        "max_distance_error": error,
        "collision_check": None,
        "physical_test": None,
    }


def cues(plan, library=()):
    faces, last, state, shape = pose(plan)
    # Every packet edge is horizontal, vertical or diagonal. Compare those frames.
    coords = list(shape.exterior.coords)

    def extents(axis):
        u, v = axis
        values = [(x * u + y * v) / hypot(u, v) for x, y in coords]
        return max(values) - min(values)

    boxes = []
    for a, b in (((1, 0), (0, 1)), ((1, 1), (-1, 1))):
        long, short = sorted(((extents(d), d) for d in (a, b)), reverse=True)
        boxes.append((long[0] * short[0], long[0], short[0], long[1]))
    _, span, breadth, (w, h) = min(boxes)
    w, h = w * span / hypot(w, h), h * span / hypot(w, h)
    projected = [
        ((x - shape.centroid.x) * w + (y - shape.centroid.y) * h) / span
        for x, y in coords
    ]
    taper = abs(max(projected) + min(projected)) / span
    parts = [[], []]
    for c in snapshot(faces)["cells"]:
        parts[c["front"]].append(Polygon(c["polygon"]))
    patch, unity, dx, dy = None, 0, 0, 0
    if all(parts):
        front, back = [union_all(p, grid_size=1e-11) for p in parts]
        dx, dy = back.centroid.x - front.centroid.x, back.centroid.y - front.centroid.y
        patch = [dx, dy]
        unity = max(p.area for p in getattr(back, "geoms", [back])) / back.area
    # Final packet held at 90 degrees: furthest moving material point's height.
    prior = pose(plan[:-1])[3]
    (x, y), (u, v) = last["a"], last["b"]

    def side(p):
        return ((u - x) * (p[1] - y) - (v - y) * (p[0] - x)) / hypot(u - x, v - y)

    sign = 1 if side(last["p"]) > 0 else -1
    lift = max(sign * side(p) for p in prior.exterior.coords)
    uniform = centered(shape)
    # Relative to supplied outlines only. Duplicate records cannot raise novelty.
    distance = min(
        (1 - uniform.intersection(q).area / uniform.union(q).area for q in library),
        default=None,
    )
    values = {
        **state,
        "slenderness": 1 - breadth / span,
        "sweep": 2 * abs(w * h) / span**2 * (1 - breadth / span),
        "taper": taper,
        "gentle_turn": 1 - sharpness(shape),
        "fill": shape.area / (state["width"] * state["height"]),
        "duality": 2 * min(state["reverse"], 1 - state["reverse"]),
        "separation": hypot(dx, dy) / span,
        "color_unity": unity,
        "lift": lift,
        "economy": 1 / len(plan),
        "distance": distance,
    }
    return {
        "metrics": {
            k: round(v, 8) if v is not None else None for k, v in values.items()
        },
        "reverse_displacement": patch,
        "lift_side": "below" if last["under"] else "above",
    }


def title(intent, measure):
    """Compose a possible reading from the visible two-color relation and profile."""
    m = measure["metrics"]
    patch = measure["reverse_displacement"]
    prefix = ""
    if patch and m["separation"] > 0.08:
        x, y = patch
        axis = (
            ("右" if x > 0 else "左") if abs(x) > abs(y) else ("下" if y > 0 else "上")
        )
        prefix = f"{axis}に裏色を残す"
    if intent == "relief":
        return ("下に垂れる" if measure["lift_side"] == "below" else "立ち上がる") + (
            "帆" if m["taper"] > 0.05 else "波"
        )
    if intent == "contrast":
        return prefix + ("夕暮れの水面" if m["width"] >= m["height"] else "木漏れ日")
    if intent == "body":
        return prefix + ("川石" if m["compactness"] > 0.73 else "木の実")
    if intent == "motion":
        return prefix + ("風に舞う羽根" if m["slenderness"] > 0.4 else "舞い落ちる葉")
    return prefix + ("光の筋" if m["slenderness"] > 0.5 else "浮かぶ氷片")


def frontier(items, axes):
    def dominates(a, b):
        pairs = [(a["metrics"][k], b["metrics"][k]) for k in axes]
        return all(x >= y for x, y in pairs) and any(x > y for x, y in pairs)

    return [b for b in items if not any(dominates(a, b) for a in items)]


def choose(items, axes, *, allow_preference=True):
    elite = frontier(items, axes)
    # Preference is optional, and only used where *all* comparisons have support.
    use = (
        allow_preference
        and len(elite) > 1
        and all(e.get("preference") is not None for e in elite)
    )

    def key(e):
        return (
            e["preference"] if use else 0,
            *(e["metrics"][k] for k in axes),
            -len(e["plan"]),
        )

    return max(elite, key=key), [e["id"] for e in elite], use


def sources(data):
    if "records" in data:
        records = data["records"]
        require(
            data.get("basis") == "simulated" and data["digest"] == digest(records),
            "invalid archive",
        )
        goal = None
    else:
        goal = Goal(data["goal"])
        records = [r for r in data["trials"] if r["status"] == "pass"]
    old = []
    for r in records:
        plan = program(r["plan"])
        row, _ = replay(plan)
        require(row["cp_sha256"] == r["cp_sha256"], "changed CP")
        if goal:
            require(plan[: len(goal.prefix)] == goal.prefix, "changed fixed prefix")
            metrics = goal.evaluate(row)
            if not metrics["within_stack_limit"]:
                continue
        old.append({"plan": plan, "loss": metrics["loss"] if goal else None})
    require(old, "no replayable feasible source")
    if goal:
        low = min(e["loss"] for e in old)
        chosen = program((data.get("best") or {}).get("plan", []))
        pool = [e for e in old if e["loss"] > low + 1e-9 and e["plan"] != chosen]
        require(pool, "no lower-ranked alternative")
    else:
        pool = old
    return old, pool, goal


def reframe(data, budget=24, seed=17, intent="auto", profile=None):
    require(type(budget) is int and 1 <= budget <= 128, "expected budget 1..128")
    require(intent == "auto" or intent in INTENTS, "unknown intent")
    old, pool, goal = sources(data)
    fixed = len(goal.prefix) if goal else 0
    # Examine final states as well as prefixes that a later operation hid.
    moments = {}
    for origin in pool:
        plan = origin["plan"]
        for n in range(max(1, fixed), min(11, len(plan)) + 1):
            p = plan[:n]
            if p not in moments:
                moments[p] = {**cues(p), "source": origin}
    require(moments, "no editable state")
    library = [centered(pose(e["plan"])[3]) for e in old]

    def signal(plan, mode):
        if mode == "departure":
            return cues(plan, library)["metrics"]["distance"]
        primary = INTENTS[mode][0]
        prior = moments.get(plan[:-1])
        return moments[plan]["metrics"][primary] - (
            prior["metrics"][primary] if prior else 0
        )

    modes = ("motion", "contrast", "relief") if intent == "auto" else (intent,)
    # Prefer changes with a measured predecessor, not a large first cut on a blank square.
    comparable = [p for p in moments if p[:-1] in moments]
    score, base, mode = max(
        (signal(p, m), p, m) for p in (comparable or moments) for m in modes
    )
    moment = moments[base]
    primary, *secondary = INTENTS[mode]
    axes = (*secondary, primary) if intent == "auto" else INTENTS[mode]
    floor = moment["metrics"][primary] * 0.75 if intent == "auto" else 0
    trials = []

    def test(plan, kind, dropped=None):
        t = {"id": len(trials), "plan": plan, "kind": kind}
        if dropped is not None:
            t["dropped"] = dropped
        trials.append(t)
        try:
            row, _ = replay(plan)
            t["cp_sha256"] = row["cp_sha256"]
            if goal:
                observed = goal.evaluate(row)
                t["original_loss"] = observed["loss"]
                if not observed["within_stack_limit"]:
                    t["status"] = "stack_limit"
                    return t
            t.update(cues(plan, library))
            t["preference"] = None
            if profile:
                from preference import score_outline

                t["preference"] = score_outline(profile, row["outline"])
            t["status"] = "pass"
        except ValueError as exc:
            t.update(status="unknown", reason=str(exc))
        return t

    start = test(base, "start")
    require(start["status"] == "pass", "unresolved intermediate state")
    rng = Random(seed)
    options = list(product(range(8), range(1, 5), range(2)))
    rng.shuffle(options)
    # Grow second steps from several non-dominated first steps.
    first = min(64, budget) if len(base) >= 11 else (budget + 1) // 2
    for op in options[:first]:
        test(base + (op,), "continue")
    valid = [t for t in trials if t["status"] == "pass"]
    if len(base) < 11:
        branches = frontier(valid[1:], axes)
        if branches:
            pairs = list(product(branches, options))
            rng.shuffle(pairs)
            for parent, op in pairs[: budget - first]:
                test(parent["plan"] + (op,), "continue")
    valid = [t for t in trials if t["status"] == "pass"]
    retained = [t for t in valid if t["metrics"][primary] >= floor]
    best, ids, used = choose(retained, axes)
    alternatives = {k: choose(valid, v)[0]["id"] for k, v in INTENTS.items()}
    # Keep the full candidate as the comparator. Do not accumulate tolerated losses.
    final = best
    omission_history = []
    while len(final["plan"]) > max(1, fixed):
        plan = final["plan"]
        reduced = [
            test(plan[:i] + plan[i + 1 :], "omit", i + 1)
            for i in range(fixed, len(plan))
        ]
        ok = [
            r
            for r in reduced
            if r["status"] == "pass"
            and r["metrics"][primary] >= floor
            and all(r["metrics"][k] >= best["metrics"][k] - 0.025 for k in axes)
            and (
                not used
                or (
                    r["preference"] is not None
                    and r["preference"] >= best["preference"] - 0.025
                )
            )
        ]
        if not ok:
            break
        final = choose(ok, axes, allow_preference=used)[0]
        omission_history.append(final["id"])
    row, cp = replay(final["plan"])
    report = {
        "basis": "simulated",
        "source_digest": digest(data),
        "seed": seed,
        "budget": budget,
        "original_goal": data.get("goal"),
        "intent_requested": intent,
        "old_ranking_winner": min(valid, key=lambda t: t["original_loss"])["id"]
        if goal
        else None,
        "source": moment["source"],
        "original_best_loss": min(e["loss"] for e in old) if goal else None,
        "signal": score,
        "retained": {primary: floor},
        "intent": mode,
        "axes": axes,
        "initial_hypothesis": title(mode, start),
        "final_hypothesis": title(mode, final),
        "frontier": ids,
        "before_omission": best["id"],
        "omission_history": omission_history,
        "alternative_choices": alternatives,
        "preference_used": used,
        "trials": trials,
        "selected": final["id"],
        "selected_state": row,
        "held_last_fold": raised(final["plan"]),
        "in_source_archive": any(t["plan"] == final["plan"] for t in old),
        "profile_digest": digest(profile) if profile else None,
        "human_judgment": None,
        "physical_test": None,
    }
    return report, cp


def profiles(batches, human=False):
    """Compare judgments only within rater, work and trial. Balance work groups."""
    from collections import defaultdict

    from preference import FEATURES, _learn, _work_groups, features

    pairs = defaultdict(list)
    seen = set()
    for key, ballots in batches:
        for ballot in ballots:
            require(human is True, "use only authorized human ballots")
            name = ballot["rater"]
            require(isinstance(name, str) and name.strip(), "missing rater alias")
            code = name.strip().casefold()
            stamp = (code, key["report_sha256"])
            require(stamp not in seen, "duplicate rater in the same report")
            seen.add(stamp)
            answers = _read_ballot(key, ballot)
            group = pairs[code]
            for block in key["blocks"]:
                choices = []
                for slot in block["codes"].values():
                    r = answers.get(slot)
                    if not r or r["beauty"] is None:
                        continue
                    sim = simulate(r["steps"])
                    if sim["audit"]["interior_vertex_status"] != "pass":
                        continue
                    poly = union_all(
                        [Polygon(c["polygon"]) for c in sim["frames"][-1]["cells"]],
                        grid_size=1e-11,
                    )
                    if poly.geom_type == "Polygon" and not poly.interiors:
                        choices.append(
                            (
                                r["beauty"],
                                [list(v) for v in list(poly.exterior.coords)[:-1]],
                            )
                        )
                for (a, x), (b, y) in combinations(choices, 2):
                    if a != b:
                        group.append(
                            {
                                "subject": block["target_id"],
                                "outline": {"a": {"front": x}, "b": {"front": y}},
                                "winner": int(a > b),
                            }
                        )
    raters = {}
    for key, items in pairs.items():
        groups = _work_groups(items)
        rows = [
            (
                i,
                features(pair["outline"]["a"]["front"]),
                features(pair["outline"]["b"]["front"]),
                pair["winner"],
            )
            for i, pair in zip(groups, items)
        ]
        raters[key] = {
            "basis": "human_declared",
            "features": list(FEATURES),
            "dimensions": {"beauty": _learn(rows)},
        }
    return {"raters": raters, "basis": "human_declared" if seen else "no_responses"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    branch = commands.add_parser("branch")
    branch.add_argument("archive", type=Path)
    branch.add_argument("out", type=Path)
    branch.add_argument("--intent", choices=["auto", *INTENTS], default="auto")
    branch.add_argument("--budget", type=int, default=24)
    branch.add_argument("--seed", type=int, default=17)
    branch.add_argument("--profiles", type=Path)
    branch.add_argument("--rater")
    fit = commands.add_parser("fit")
    fit.add_argument("key", type=Path)
    fit.add_argument("ballots", type=Path, nargs="+")
    fit.add_argument("--more", type=Path, nargs="+", action="append", default=[])
    fit.add_argument("--human", action="store_true")
    fit.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    try:
        require(not args.out.exists(), "choose a new output location")
        if args.action == "fit":
            batches = [[args.key, *args.ballots], *args.more]
            require(all(len(b) > 1 for b in batches), "missing ballots")
            result = profiles(
                [(_load(b[0]), map(_load, b[1:])) for b in batches], args.human
            )
            args.out.parent.mkdir(exist_ok=True, parents=True)
            _save(args.out, result)
        else:
            require(
                bool(args.rater) == bool(args.profiles),
                "provide both --rater and --profiles",
            )
            profile = (
                _load(args.profiles)["raters"][args.rater.strip().casefold()]
                if args.profiles
                else None
            )
            report, cp = reframe(
                _load(args.archive), args.budget, args.seed, args.intent, profile
            )
            args.out.mkdir(parents=True)
            save(args.out / "branch.json", report)
            save(args.out / "steps.json", report["selected_state"]["steps"])
            (args.out / "candidate.cp").write_text(cp, encoding="utf-8")
    except (ValueError, KeyError, OSError, TypeError, ArithmeticError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
