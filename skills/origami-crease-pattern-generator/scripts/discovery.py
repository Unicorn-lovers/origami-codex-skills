#!/usr/bin/env python3
"""Explore sheet deformations. Keep the original goal and test new readings on the same moves."""

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import itertools
import json
import math
from pathlib import Path
import random

from shapely import MultiPoint
from shapely.errors import GEOSException
import discovery_sheet as sheet
from discovery_window import window
from discovery_vision import METRICS, observe
from intuition_memory import digest, encode, unseal

FORMAT = "origami.discovery.1"
LIMITS = {
    "depth": (3, 1, 5),
    "width": (4, 2, 8),
    "moves": (12, 3, 40),
    "samples": (3, 2, 6),
    "seed": (17, 0, 2**31 - 1),
}
LENS = tuple(k for k in METRICS if k != "crossing")
# Discontinuous switching to coplanar contact is useful evidence but not a smooth trend.
TREND_KEYS = tuple(k for k in LENS if k not in ("contact", "panel"))
EPS = 1e-7


def check(valid, msg):
    if not valid:
        raise ValueError(msg)


def unit(x):
    return type(x) in (float, int) and math.isfinite(x) and 0 <= x <= 1


def fields(obj, required, optional=()):
    check(
        isinstance(obj, dict) and set(required) <= obj.keys() <= set(required) | set(optional),
        f"expected {sorted(required)} with optional {sorted(optional)}",
    )


def load(path):
    def unique(pairs):
        obj = dict(pairs)
        check(len(obj) == len(pairs), "duplicate JSON key")
        return obj

    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)


def text(s):
    return isinstance(s, str) and 0 < len(s.strip()) <= 1500


def point(p):
    return (
        isinstance(p, list)
        and len(p) == 2
        and all(type(x) in (int, float) and math.isfinite(x) for x in p)
    )


def setup(spec, directory):
    fields(spec, ("source", "policy"), ("brief", "seek", "pins", "bounds", "watch", "budget"))
    check(spec["policy"] in ("free", "fixed"), "specify free or fixed")
    if "brief" in spec:
        check(text(spec["brief"]), "brief must be text")
    if spec["policy"] == "fixed":
        check(text(spec.get("brief")), "state the protected brief for fixed design")
    for config in ("seek", "bounds"):
        table = spec.get(config, {})
        check(isinstance(table, dict) and table.keys() <= set(LENS), f"invalid {config} metrics")
        for key, val in table.items():
            if config == "seek":
                check(unit(val), f"{key} target must be in [0,1]")
            else:
                check(
                    isinstance(val, list) and len(val) == 2 and all(map(unit, val)) and val[0] <= val[1],
                    "bounds require [minimum, maximum]",
                )
    raw = spec.get("budget", {})
    fields(raw, (), LIMITS.keys())
    budget = {}
    for k, (d, lo, hi) in LIMITS.items():
        v = raw.get(k, d)
        check(type(v) is int and lo <= v <= hi, f"{k} must be an integer in {lo}..{hi}")
        budget[k] = v
    source = spec["source"]
    check(isinstance(source, dict) and len(source) == 1, "provide exactly one source")
    kind, value = next(iter(source.items()))
    if kind == "square":
        check(type(value) in (int, float) and math.isfinite(value) and value > 0, "invalid size")
        state = sheet.square(value)
    elif kind == "state":
        state = deepcopy(value)
    elif kind == "fold":
        state = sheet.from_fold(load(directory / value))
    elif kind == "oriedita":
        state = sheet.from_oriedita(directory / value)
    else:
        raise ValueError("source must be square, state, fold or oriedita")
    sheet.validate(state)
    check(len(state["paper"]) <= 64, "use a local rigid patch or a simpler base (64 faces maximum)")
    watch = spec.get("watch", [])
    check(isinstance(watch, list) and len(watch) <= 16 and all(map(point, watch)), "invalid watch list")
    pins = spec.get("pins", [])
    check(isinstance(pins, list) and len(pins) <= 32, "invalid pins")
    for pin in pins:
        fields(pin, ("point", "tolerance"))
        check(point(pin["point"]) and unit(pin["tolerance"]), "pin tolerance is a sheet fraction")
    return state, budget


def landmarks(initial, extra):
    """The same paper coordinates survive new creases and arbitrary rotations of the sheet."""
    hull = MultiPoint(list(itertools.chain.from_iterable(initial["paper"]))).convex_hull
    side = math.sqrt(hull.area)
    xy = list(hull.simplify(side * 1e-7).exterior.coords)[:-1]
    check(len(xy) == 4, "expected a square hull")
    # Canonical point IDs must survive a re-root even if GEOS starts the ring elsewhere.
    i = min(range(4), key=lambda j: tuple(round(x / side, 7) for x in xy[j]))
    xy = xy[i:] + xy[:i]
    pts = []
    for a, b in zip(xy, xy[1:] + xy[:1]):
        pts += [list(a), [(v + w) / 2 for v, w in zip(a, b)]]
    for p in extra:
        if not any(math.dist(p, q) <= EPS * side for q in pts):
            pts.append(p)
    return side, pts


def pairs_of(pts, side):
    return [
        (a, b)
        for a, b in itertools.combinations(range(len(pts)), 2)
        if math.dist(pts[a], pts[b]) >= 0.45 * side
    ]


def fingerprint(state, scale):
    """Keep identical poses with different *material crease graphs* as distinct histories."""
    faces = []
    for poly, pose in zip(state["paper"], state["pose"]):
        faces.append(
            sorted(tuple((round(x / scale, 7) or 0.0) for x in (*a, *b)) for a, b in zip(poly, pose))
        )
    return digest(encode(sorted(faces)))


def features(state, pts, pairs):
    obs = observe(state)
    m = obs["metrics"]
    check(
        m.keys() == METRICS.keys() and all(-EPS <= v <= 1 + EPS and math.isfinite(v) for v in m.values()),
        "invalid observation",
    )
    positions = [list(sheet.position(state, p)) for p in pts]
    distances = [math.dist(positions[a], positions[b]) / math.dist(pts[a], pts[b]) for a, b in pairs]
    check(all(d <= 1 + EPS for d in distances), "material distances exceed flat span")
    return obs, positions, [min(1.0, d) for d in distances]


def delta(a, b):
    """Contrast three-dimensional landmark relations and appearance; not physical energy."""
    return max(
        max(abs(a["metrics"][k] - b["metrics"][k]) for k in LENS),
        max(abs(x - y) for x, y in zip(a["distances"], b["distances"])),
    )


def error(node, aim):
    errs = [abs(node["metrics"][k] - v) for k, v in aim["seek"].items()]
    if "pair" in aim:
        errs.append(abs(node["distances"][aim["pair"]] - aim["ratio"]))
    if "relief_pair" in aim:
        vals = elevations(node["state"], aim["relief_pair"])
        if vals is None:  # Support no longer planar. This reading has lost its reference.
            errs.append(1.0)
        else:
            errs.append(max(abs(x - y) for x, y in zip(vals, aim["heights"])) / 2)
    if "window" in aim:
        view = node["sightlines"][digest(encode(aim))]
        errs.append(abs(view["fraction"] - aim["window"]["target"]) if view else 1.0)
    return sum(errs) / len(errs) if errs else 0.0


def elevations(state, support):
    """Measure two signed heights over the SAME material panel, even after face splitting."""
    import numpy as np

    paper = support["base"]
    pts = np.array([sheet.position(state, p) for p in paper + support["tips"]])
    # A boundary can remain level while a new pleat changes its internal metric.
    for i, j in itertools.combinations(range(len(paper)), 2):
        if abs(math.dist(pts[i], pts[j]) / math.dist(paper[i], paper[j]) - 1.0) > 1e-6:
            return None
    u = pts - pts[0]
    normal = max((np.cross(x, y) for x, y in itertools.combinations(u[1:-2], 2)), key=np.linalg.norm)
    length = np.linalg.norm(normal)
    if length == 0:
        return None
    return ((u[-2:] @ (normal / length)) / support["unit"]).tolist()


def flanks(node):
    """Anchor a two-sided relation in the original paper; don't rely on future face numbers."""
    from shapely import Polygon

    state = node["state"]
    for cue in node["cues"]:
        if cue["kind"] != "bridge":
            continue
        j, i, k = cue["faces"]
        base = state["paper"][i]
        unit = math.sqrt(sum(Polygon(f).area for f in state["paper"]) * 2)
        region = Polygon(base)
        from shapely import Point

        tips = [max(state["paper"][f], key=lambda p: region.distance(Point(p))) for f in (j, k)]
        support = dict(base=base, tips=tips, unit=unit)
        heights = elevations(state, support)
        if heights and min(map(abs, heights)) >= 0.025:
            return support, heights
    return None


def changes(parent, frames, end, pairs, active):
    """Predict the end from the first sample. Preserve transient turns as real search nodes."""
    m = parent["metrics"]
    initial, early, last = parent["distances"], frames[0]["distances"], end["distances"]
    n = len(frames)

    def signal(values):
        start, first, finish = values[0], values[1], values[-1]
        forecast = max(0.0, min(1.0, start + n * (first - start)))
        lengths = [max(0.0, v - max(start, finish), min(start, finish) - v) for v in values]
        return dict(
            trace=values,
            predicted=forecast,
            residual=finish - forecast,
            excursion=max(lengths),
            peak=lengths.index(max(lengths)),
        )

    signals = {k: signal([m[k], *(t["metrics"][k] for t in frames)]) for k in TREND_KEYS}
    pairs_delta = [abs(x - y) for x, y in zip(initial, last)]
    # Prefer a development outside the existing objective over re-stating it.
    pool = [k for k in TREND_KEYS if k not in active["seek"]] or list(TREND_KEYS)

    def value(k):
        a = signals[k]
        return max(abs(m[k] - end["metrics"][k]), abs(a["residual"]), a["excursion"])

    key = max(pool, key=value)
    best = max(range(len(pairs)), key=lambda i: pairs_delta[i])
    turn = max(TREND_KEYS, key=lambda k: signals[k]["excursion"])
    return dict(
        key=key,
        signal=signals[key],
        importance=value(key),
        turn_key=turn,
        turn=signals[turn],
        pair=best,
        pair_change=last[best] - initial[best],
        initial_ratio=initial[best],
        first_ratio=early[best],
        ratio=last[best],
    )


def hypothesis(parent, event, node, pts, pairs):
    """A material relationship plus a visual trend defines a new, falsifiable direction."""
    k = event["key"]
    m = node["metrics"][k]
    step = m - parent["metrics"][k]
    j = event["pair"]
    a, b = pairs[j]
    emerged = abs(step) >= 0.035
    relation = abs(event["pair_change"]) >= 0.04
    bridge = None
    if not any(c["kind"] == "bridge" for c in parent["cues"]):
        bridge = flanks(node)
    if not (emerged or relation or bridge):
        return None
    # Preserve the new relationship, while continuing the observed trend in a different feature.
    aim = {"seek": {}}
    pieces = []
    if emerged:
        target = max(0.0, min(1.0, m + step / 2))
        aim["seek"][k] = target
        if abs(m - target) < 0.005:
            pieces.append(f"{METRICS[k]}を {m:.2f} 付近に保つ")
        else:
            pieces.append(f"{METRICS[k]}を {m:.2f} から {target:.2f} 付近へ")
    if relation:
        aim.update(pair=j, ratio=event["ratio"])
        pieces.append(f"原紙の P{a} と P{b} の間隔を元の距離の {event['ratio']:.2f} 倍付近に保つ")
    if bridge:
        support, heights = bridge
        aim.update(relief_pair=support, heights=heights)
        orientation = "同じ側" if heights[0] * heights[1] > 0 else "逆側"
        pieces.append(f"中央の面を保ち、両脇の先を{orientation}に残す")
    return dict(
        aim=aim,
        focus="。".join(pieces),
        points=[pts[a], pts[b]] if relation else [],
        evidence=dict(
            metric=k,
            from_value=parent["metrics"][k],
            to_value=m,
            pair=pairs[j],
            initial_ratio=event["initial_ratio"],
            ratio=event["ratio"],
        ),
        question="同じ間隔や輪郭が残る別の姿勢で、見立ては続くか。支える面を変えて比較する。",
    )


def sample(moves, cap, seed):
    """Stratify by kind and distinct material axes instead of taking a prefix of one angle family."""
    rng = random.Random(seed)
    groups = defaultdict(lambda: defaultdict(list))
    for action in moves:
        name = action["kind"] + "/" + str(action.get("scope", ""))
        axis = action.get("material_axes") or action["axis"]
        groups[name][encode(axis)].append(action)
    streams = []
    for name, by_axis in sorted(groups.items()):
        axes = list(by_axis.values())
        rng.shuffle(axes)
        for variants in axes:
            rng.shuffle(variants)
        streams.append([v for group in itertools.zip_longest(*axes) for v in group if v])
    return [a for row in itertools.zip_longest(*streams) for a in row if a][:cap]


def separated(nodes, eps=0.13):
    representatives = []
    for node in nodes:
        if all(delta(node, r) >= eps for r in representatives):
            representatives.append(node)
    return [n["id"] for n in representatives]


def solve_angles(state, actions, a, b, ratio, limit=4):
    """On a fixed axis, squared separation is A+B cos(t)+C sin(t). Generate new angles."""
    known = {encode(dict(move, degrees=float(move["degrees"]))) for move in actions}
    attempted = set()
    target2 = (ratio * math.dist(a, b)) ** 2
    start = math.dist(sheet.position(state, a), sheet.position(state, b)) ** 2
    for move in actions:
        rule = dict(move, degrees=0)
        if encode(rule) in attempted:
            continue
        attempted.add(encode(rule))

        def squared(angle):
            trial = sheet.apply(state, dict(rule, degrees=angle))
            return math.dist(sheet.position(trial, a), sheet.position(trial, b)) ** 2

        if len(state["paper"]) + len(move.get("split", [])) > 64:
            continue
        try:
            plus, minus = squared(90), squared(-90)
        except (ValueError, GEOSException):
            continue
        offset, sine = (plus + minus) / 2, (plus - minus) / 2
        cosine = start - offset
        radius = math.hypot(sine, cosine)
        if radius <= 1e-9 * math.dist(a, b) ** 2 or abs(target2 - offset) > radius * (1 + 1e-8):
            continue
        phase = math.atan2(sine, cosine)
        half_range = math.acos(max(-1.0, min(1.0, (target2 - offset) / radius)))
        for angle in (phase + half_range, phase - half_range):
            degrees = round((math.degrees(angle) + 180) % 360 - 180, 7)
            result = dict(rule, degrees=degrees)
            if abs(degrees) > 0.0001 and encode(result) not in known:
                yield result
                known.add(encode(result))
                limit -= 1
                if not limit:
                    return


def observed_node(state, uid, parent, act, *, pts, pairs, original, goal, side):
    obs, positions, distances = features(state, pts, pairs)
    sightlines = {}
    for target in (original, goal):
        if "window" in target:
            w = target["window"]
            row = window(
                state,
                target["camera_base"],
                [positions[i] for i in pairs[target["pair"]]],
                w["azimuth"],
                w["elevation"],
            )
            sightlines[digest(encode(target))] = row
            if target is goal and row:
                obs["views"]["paper"] = row
    return dict(
        id=uid,
        parent=parent,
        action=act,
        state=state,
        metrics=obs["metrics"],
        sightlines=sightlines,
        cues=obs["cues"],
        points=positions,
        distances=distances,
        views=obs["views"],
        center=obs["center"],
        unknown=obs["unknown"],
        key=fingerprint(state, side),
    )


def violation(row, pins, bounds, side):
    if row["metrics"]["crossing"] > 0.5:
        return "suspected_intersection"
    for pin, ref in pins:
        if math.dist(sheet.position(row["state"], pin["point"]), ref) > side * (pin["tolerance"] + EPS):
            return "pin"
    for k, (lo, hi) in bounds.items():
        if not lo - EPS <= row["metrics"][k] <= hi + EPS:
            return "bound:" + k
    return None


def run(spec, *, directory=Path("."), compare_to=None, pin_origins=None, resumed_aim=None):
    initial, budget = setup(spec, Path(directory))
    side, pts = landmarks(initial, spec.get("watch", []))
    pairs = pairs_of(pts, side)
    pins = [(p, sheet.position(initial, p["point"])) for p in spec.get("pins", [])]
    if pin_origins is not None:
        check(len(pins) == len(pin_origins), "pin reference mismatch")
        pins = [(p, ref) for (p, _), ref in zip(pins, pin_origins)]
    goal = {"seek": dict(spec.get("seek", {}))}
    if resumed_aim is not None:
        check(compare_to is None and goal["seek"] == resumed_aim["seek"], "inconsistent resumed aim")
        goal = deepcopy(resumed_aim)
    # Replay uses the same candidate generation; only the selected objective can change.
    if compare_to is not None:
        original = compare_to["aim"]
        if "bridge" in compare_to:
            goal["relief_pair"], goal["heights"] = compare_to["bridge"]
        if "window" in compare_to:
            goal["window"] = compare_to["window"]
            if "face" in goal["window"]:
                goal["camera_base"] = dict(
                    base=initial["paper"][goal["window"]["face"]], unit=side * math.sqrt(2)
                )
            else:
                goal["camera_base"] = goal["relief_pair"]
        if "points" in compare_to:
            a, b = [
                next(i for i, q in enumerate(pts) if math.dist(p, q) < EPS * side)
                for p in compare_to["points"]
            ]
            goal.update(pair=pairs.index(tuple(sorted([a, b]))), ratio=compare_to["ratio"])
    else:
        original = goal
    graph, events, levels = {}, [], []

    def snap(state, uid, parent=None, act=None):
        return observed_node(
            state, uid, parent, act, pts=pts, pairs=pairs, original=original, goal=goal, side=side
        )

    def reject(row):
        return violation(row, pins, spec.get("bounds", {}), side)

    root = snap(initial, "n0")
    check(not reject(root), f"initial state violates a guard: {reject(root)}")
    root.update(depth=0, goal_error=error(root, goal), original_error=error(root, original))
    graph["n0"] = root
    frontier = ["n0"]
    counter = 0
    counts = Counter()
    for depth in range(1, budget["depth"] + 1):
        next_pool, by_parent = [], {}
        for pid in frontier:
            parent = graph[pid]
            used, seen = set(), {parent["key"]}
            ancestor = parent
            while ancestor["parent"] is not None:
                ancestor = graph[ancestor["parent"]]
                seen.add(ancestor["key"])
            all_moves = sheet.actions(parent["state"])
            candidates = sample(all_moves, budget["moves"], budget["seed"] + int(parent["key"][:12], 16))
            extra = []
            if "pair" in goal:
                i, j = pairs[goal["pair"]]
                extra = list(solve_angles(parent["state"], candidates, pts[i], pts[j], goal["ratio"]))
            kids = []
            audit = Counter()
            for idx, action in enumerate(candidates + extra):
                counts["tried"] += 1
                if len(parent["state"]["paper"]) + len(action.get("split", [])) > 64:
                    audit["face_limit"] += 1
                    continue
                frames = []
                limit = sheet.closing_limit(parent["state"], action)
                for i in range(1, budget["samples"] + 1):
                    actual = dict(action, degrees=action["degrees"] * i / budget["samples"])
                    if abs(actual["degrees"]) > limit + 1e-6:
                        why = "past_closed_hinge"
                        audit[why] += 1
                        break
                    try:
                        state = sheet.apply(parent["state"], actual)
                        node = snap(state, "", pid, actual)
                        why = reject(node)
                    except (ValueError, GEOSException) as exc:
                        why = "geometry: " + str(exc)[:140]
                    if why:
                        audit[why] += 1
                        break
                    frames.append(node)
                if not frames:
                    continue
                end = frames[-1]
                event = changes(parent, frames, end, pairs, goal)
                steps = [len(frames)]
                turning = event["turn"]["peak"]
                if turning and event["turn"]["excursion"] >= 0.04:
                    steps.insert(0, turning)
                for s in steps:
                    node = frames[s - 1]
                    if node["key"] in seen or node["key"] in used:
                        audit["duplicate_or_ancestor"] += 1
                        continue
                    used.add(node["key"])
                    counter += 1
                    uid = node["id"] = "n" + str(counter)
                    node["generated_by"] = "pair_inverse" if idx >= len(candidates) else "axis_sample"
                    node["depth"] = depth
                    node["observed_steps"] = s
                    node["event"] = (
                        event if s == len(frames) else changes(parent, frames[:s], node, pairs, goal)
                    )
                    node["discovery"] = hypothesis(parent, node["event"], node, pts, pairs)
                    node["original_error"] = error(node, original)
                    node["goal_error"] = error(node, goal)
                    node["trace"] = dict(
                        requested=action["degrees"],
                        actual=node["action"]["degrees"],
                        sampled=[f["action"]["degrees"] for f in frames],
                        stopped_by=why,
                        feature=event["turn_key"],
                        values=event["turn"]["trace"],
                        transient=s != len(frames),
                    )
                    graph[uid] = node
                    kids.append(node)
                    next_pool.append(node)
            counts.update(audit)
            reps = separated(kids)
            by_parent[pid] = dict(
                available=len(all_moves),
                sampled=len(candidates),
                inverse=len(extra),
                valid=len(kids),
                excluded=dict(audit),
                different_next_states=reps,
            )
            parent["options"] = dict(
                representatives=len(reps),
                near_goal=[],
                span=max((delta(v, parent) for v in kids), default=None),
            )
            if not kids:
                continue

            def closest(aim):
                return min(kids, key=lambda n: (error(n, aim), n["id"]))

            offers = []
            if compare_to is not None and depth == 1:
                offers.append((pid, original, goal, compare_to["reason"]))
            if "inherited" in parent:
                offers.append((pid, goal, parent["inherited"]["aim"], parent["inherited"]["focus"]))
            if parent.get("discovery"):
                d = parent["discovery"]
                offers.append((pid, goal, d["aim"], d["focus"]))
            for cur, previous, revised, focus in offers:
                if cur != pid:
                    continue
                old, new = closest(previous), closest(revised)
                improvement = error(old, revised) - error(new, revised)
                events.append(
                    dict(
                        at=pid,
                        depth=depth,
                        focus=focus,
                        prior_aim=previous,
                        proposed_aim=revised,
                        prior_choice=old["id"],
                        new_choice=new["id"],
                        gain=improvement,
                        prior_cost=error(new, previous) - error(old, previous),
                        changed=old != new and improvement > EPS,
                        transient_source=(
                            compare_to["transient_source"]
                            if depth == 1 and compare_to
                            else parent.get("trace", {}).get("transient", False)
                        ),
                        stop_preferred=error(parent, revised) <= error(new, revised) + EPS,
                        progress=error(parent, revised) - error(new, revised),
                        different_shapes=len(reps),
                        pool=[v["id"] for v in kids],
                        comparison="same_sample"
                        if previous.get("seek") or "pair" in previous or "relief_pair" in previous
                        else "unconstrained_tie",
                        scope="exploration" if spec["policy"] == "free" else "side_study",
                    )
                )
        # Distinguish total number of moves from the number of genuinely different shapes reachable.
        level = dict(depth=depth, parents=by_parent, selected={})
        levels.append(level)
        if not next_pool:
            break
        threshold = min(w["goal_error"] for w in next_pool) + 0.06
        level["near_goal_max"] = threshold
        for pid in frontier:
            near = [n for n in next_pool if n["parent"] == pid and n["goal_error"] <= threshold]
            graph[pid]["options"]["near_goal"] = separated(near)
        picked = {}

        def keep(row, why):
            if len(picked) < budget["width"] and row["id"] not in picked:
                if all(row["key"] != graph[k]["key"] for k in picked):
                    picked[row["id"]] = why

        if goal["seek"] or "pair" in goal or "relief_pair" in goal:
            keep(min(next_pool, key=lambda n: n["goal_error"]), "goal")
        else:
            keep(max(next_pool, key=lambda n: delta(parent_of(graph, n), n)), "shape_change")
        pivots = sorted(
            [x for x in events if x["depth"] == depth and x["changed"]],
            key=lambda x: (-x["gain"], x["prior_cost"], x["at"]),
        )
        if pivots and spec["policy"] == "free":
            pivot = max(pivots, key=merit)
            choice = graph[pivot["new_choice"]]
            keep(choice, "new_direction")
            if choice["id"] in picked:
                choice["inherited"] = dict(
                    aim=pivot["proposed_aim"], focus=pivot["focus"], via=pivot["at"]
                )
        if budget["width"] >= 4 and spec["policy"] == "free":
            # Retain an intermediate which acquired an independent attitude on each side
            # of a panel, before horizontal or fully closed states drown out the signal.
            bends = [
                n
                for n in next_pool
                if n["trace"]["transient"] and n["discovery"] and "relief_pair" in n["discovery"]["aim"]
            ]
            if bends:
                keep(max(bends, key=lambda n: n["event"]["importance"]), "transient_bridge")
        if budget["width"] > 2:
            outliers = [n for n in next_pool if n["discovery"]]
            if outliers:
                keep(
                    max(
                        outliers,
                        key=lambda n: (abs(n["event"]["signal"]["residual"]), n["event"]["importance"]),
                    ),
                    "prediction_error",
                )
        while len(picked) < budget["width"]:
            keys = {graph[k]["key"] for k in picked}
            remaining = [n for n in next_pool if n["key"] not in keys]
            if not remaining:
                break
            keep(max(remaining, key=lambda n: min(delta(n, graph[k]) for k in picked)), "diversity")
        level["selected"] = picked
        frontier = list(picked)
        for k in frontier:
            graph[k]["selection"] = picked[k]

    # Choose between expanded branches by the number of distinct continuations where
    # the current aim survives. Never compare an unexpanded leaf to a dead end.
    prospects = []
    for level in levels[1:]:
        options = [graph[k] for k in level["parents"] if graph[k]["options"]["near_goal"]]
        if options:
            most = max(
                options,
                key=lambda v: (
                    len(v["options"]["near_goal"]),
                    -v["goal_error"],
                    v["options"]["representatives"],
                ),
            )
            immediate = min((graph[k] for k in level["parents"]), key=lambda v: v["goal_error"])
            prospects.append(
                dict(
                    lookahead_at=level["depth"] - 1,
                    immediate=immediate["id"],
                    room=most["id"],
                    cost=most["goal_error"] - immediate["goal_error"],
                    continuations=most["options"]["near_goal"],
                )
            )
    # Retain all counterfactual sibling outcomes for audit; only a small subset needs inspection.
    pivot = (
        next((e for e in events if e["at"] == "n0"), None)
        if compare_to is not None
        else best_event(events)
    )
    inspect = []
    for change in [pivot] if pivot else []:
        inspect += [change["at"], change["prior_choice"], change["new_choice"]]
    for choice in prospects:
        inspect.append(choice["room"])
    if pivot and "window" in goal:
        selected = graph[pivot["new_choice"]]
        reference = selected["views"].get("paper")
        j = goal["pair"]
        controls = []
        for uid in pivot["pool"]:
            candidate = graph[uid]
            test = candidate["views"].get("paper")
            if reference and test and abs(selected["distances"][j] - candidate["distances"][j]) < 1e-5:
                contrast = reference["open_span"] - test["open_span"]
                if abs(contrast) > 0.001 * side:
                    controls.append(
                        dict(
                            other=uid,
                            difference=contrast,
                            same_ratio=selected["distances"][j],
                            open_span=test["open_span"],
                        )
                    )
        if controls:
            pivot["control"] = max(controls, key=lambda v: abs(v["difference"]))
            inspect.append(pivot["control"]["other"])
    for level in levels:
        inspect.extend(level["selected"])
    for uid in graph:
        graph[uid]["successors"] = next(
            (
                level["parents"][uid]["different_next_states"]
                for level in levels
                if uid in level["parents"]
            ),
            None,
        )
    return dict(
        format=FORMAT,
        status="geometry_hypotheses_only",
        policy=spec["policy"],
        brief=spec.get("brief", ""),
        seek=spec.get("seek", {}),
        budget=budget,
        reading=None,
        watch=spec.get("watch", []),
        aim=goal,
        pin_origins=[r for p, r in pins],
        guards={k: spec.get(k, d) for k, d in (("pins", []), ("bounds", {}))},
        source_sha256=digest(encode(initial)),
        side=side,
        material=pts,
        pairs=pairs,
        metrics=METRICS,
        nodes=graph,
        levels=levels,
        counts=dict(counts),
        comparisons=events,
        focus=pivot,
        inspect=list(dict.fromkeys(inspect)),
        prospects=prospects,
        comparison_input=compare_to,
        limitations=[
            "変形は厚さゼロの剛体面。途中の検査は離散標本。層順・衝突のない経路・実紙の保持は未確認。",
            "数値は手掛かり。意味付け、独創性、題材認識、作者の意図を認定しない。",
        ],
    )


def parent_of(graph, node):
    return graph[node["parent"]]


def merit(v):
    # Insist on alternative shapes when possible. Small gains from ties are weaker evidence.
    return (
        v["comparison"] == "same_sample",
        v["different_shapes"] >= 2,
        v["prior_cost"] > 0.01,
        "relief_pair" in v["proposed_aim"],
        v["transient_source"],
        v["gain"],
        -v["prior_cost"],
    )


def best_event(events):
    changed = [v for v in events if v["changed"] and v["at"] != "n0"]
    if not changed:
        return None
    return max(changed, key=merit)


def path_ids(report, uid):
    chain = []
    while uid is not None:
        check(uid not in chain and uid in report["nodes"], "invalid ancestry")
        chain.append(uid)
        uid = report["nodes"][uid]["parent"]
    return chain[::-1]


def experience(directory):
    """A v10 episode can motivate a new test. It does not validate a geometric guess."""
    plan = unseal(Path(directory) / "plan.json")
    result = unseal(Path(directory) / "outcome.json")
    check(result["plan_sha256"] == digest(encode(plan)), "outcome belongs to another plan")
    return dict(
        trial=plan["id"],
        context=plan["context"],
        plan_sha256=result["plan_sha256"],
        **{
            k: result[k]
            for k in (
                "basis",
                "outcome",
                "observation",
                "effect",
                "confound",
                "next",
                "unexpected",
                "reuse",
            )
            if k in result
        },
    )


def follow(previous, reading, *, trial=None):
    """Explicitly update a soft goal; bind it to this observed state and retain the original guards."""
    check(previous.get("format") == FORMAT, "expected an exploration report")
    check(previous["policy"] == "free", "fixed brief: record the idea separately; no change of aim")
    fields(
        reading,
        ("node", "state_key", "observation", "interpretations", "focus", "falsifier", "seek"),
        ("pair", "ratio", "retain_flanks", "window"),
    )
    check(
        all(text(reading[k]) for k in ("node", "state_key", "observation", "focus", "falsifier")),
        "provide an observation, focus and falsifier",
    )
    readings = reading["interpretations"]
    check(
        isinstance(readings, list)
        and len(readings) == 2
        and all(map(text, readings))
        and readings[0].strip() != readings[1].strip(),
        "give two distinct interpretations",
    )
    uid = reading["node"]
    check(uid in previous["nodes"], "unknown observation")
    node = previous["nodes"][uid]
    state = node["state"]
    check(
        node["key"] == reading["state_key"] == fingerprint(state, previous["side"]),
        "wrong state fingerprint; inspect the new run first",
    )
    check(type(reading.get("retain_flanks", False)) is bool, "retain_flanks must be boolean")
    old = previous["aim"]
    compare = dict(
        aim=old,
        reason=reading["focus"],
        previous_sha256=digest(encode(previous)),
        previous_node=uid,
        path=path_ids(previous, uid),
    )
    compare["transient_source"] = node.get("trace", {}).get("transient", False)
    if "window" in reading:
        w = reading["window"]
        fields(w, ("azimuth", "elevation", "target"), ("face",))
        if "face" in w:
            index = w["face"]
            check(type(index) is int and 0 <= index < len(state["paper"]), "unknown reference face")
        else:
            check(reading.get("retain_flanks"), "give window.face or select retain_flanks")
        check(
            "pair" in reading
            and unit(w["target"])
            and all(
                type(w[k]) in (int, float) and abs(w[k]) <= m
                for k, m in (("azimuth", 180), ("elevation", 90))
            ),
            "a viewing target needs a valid orientation, two tips and a reference panel",
        )
        compare["window"] = w
    if trial is not None:
        compare["episode"] = experience(trial)
    check(("pair" in reading) == ("ratio" in reading), "supply pair and ratio together")
    if "pair" in reading:
        p = reading["pair"]
        check(
            isinstance(p, list)
            and len(p) == 2
            and all(type(i) is int for i in p)
            and sorted(p) in [list(v) for v in previous["pairs"]]
            and unit(reading["ratio"]),
            "invalid pair or ratio",
        )
        compare.update(points=[previous["material"][i] for i in p], ratio=reading["ratio"])
    if reading.get("retain_flanks"):
        bridge = flanks(node)
        check(bridge is not None, "no measured three-panel relation at that node")
        compare["bridge"] = bridge
    check(
        reading["seek"] or "pair" in reading or reading.get("retain_flanks"),
        "give the interpretation a testable consequence",
    )
    spec = dict(
        source=dict(state=state),
        policy="free",
        budget=previous["budget"],
        watch=previous["watch"],
        brief=previous["brief"],
        seek=reading["seek"],
        **previous["guards"],
    )
    if not spec["brief"]:
        del spec["brief"]
    report = run(spec, compare_to=compare, pin_origins=previous["pin_origins"])
    check(
        report["pairs"] == [tuple(v) for v in previous["pairs"]]
        and all(
            math.dist(a, b) < EPS * previous["side"]
            for a, b in zip(previous["material"], report["material"])
        ),
        "landmark correspondence lost",
    )
    report["prelude"] = [previous["nodes"][k] for k in compare["path"]]
    if "touch_origin" in previous:
        report["touch_origin"] = previous["touch_origin"]
        report["limitations"].append(previous["touch_origin"]["notice"])
    report["reading"] = reading
    return report


def save(report, out):
    # HTML contains data only. Never execute caller strings as markup or script.
    template = Path(__file__).resolve().parents[1] / "assets/templates/discovery.html"
    html = template.read_text(encoding="utf-8")
    data = encode(report)
    check(html.count("__DISCOVERY_DATA__") == 1, "invalid HTML template")
    html = html.replace("__DISCOVERY_DATA__", data.decode().replace("<", r"\u003c"))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    (out / "report.json").write_bytes(data + b"\n")
    (out / "gallery.html").write_text(html, encoding="utf-8")


def study(report, node=None):
    """Inspect observations before displaying an inferred purpose. Keep context size bounded."""
    check(report.get("format") == FORMAT, "expected an exploration report")
    if node:
        check(node in report["nodes"], "unknown node")
        n = report["nodes"][node]
        return dict(
            node=node,
            state_key=n["key"],
            path=path_ids(report, node),
            material=report["material"],
            action=n["action"],
            state=n["state"],
            trace=n.get("trace"),
            cues=n["cues"],
            metrics=n["metrics"],
            views=n["views"],
            unknown=n["unknown"],
            next_options=n.get("options"),
        )
    transient = [v for v in report["nodes"].values() if v.get("trace", {}).get("transient")]
    transient.sort(key=lambda n: (n["depth"], -n["event"]["importance"], n["id"]))
    unusual = [v["id"] for v in transient if any(c["kind"] in ("bridge", "aperture") for c in v["cues"])]
    keys = list(dict.fromkeys(unusual[:5] + [v["id"] for v in transient[:4]] + report["inspect"]))
    rows = []
    for k in keys[:18] or ["n0"]:
        n = report["nodes"][k]
        rows.append(
            dict(
                node=k,
                parent=n["parent"],
                degrees=(n["action"] or {}).get("degrees"),
                intermediate=n.get("trace", {}).get("transient", False),
                cues=[
                    c["text"]
                    for c in n["cues"]
                    if c["kind"] in ("bridge", "gap", "aperture", "return_close")
                ][:3],
                explored=len(n["successors"]) if n["successors"] is not None else None,
            )
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    explore = commands.add_parser("explore", help="start from a sheet, FOLD or registered pose")
    explore.add_argument("spec", type=Path)
    explore.add_argument("--out", required=True, type=Path)
    explore.add_argument("--blind", action="store_true", help="show observations before proposals")
    reframe = commands.add_parser("follow", help="test two aims at a saved posture")
    reframe.add_argument("report", type=Path)
    reframe.add_argument("reading", type=Path)
    reframe.add_argument("--trial", type=Path, help="v10 trial directory (context only)")
    reframe.add_argument("--out", required=True, type=Path)
    inspect = commands.add_parser("study", help="view observations without the brief or proposed goals")
    inspect.add_argument("report", type=Path)
    inspect.add_argument("--node")
    args = parser.parse_args()
    try:
        if args.mode == "study":
            print(json.dumps(study(load(args.report), args.node), ensure_ascii=False, indent=2))
            return
        check(not args.out.exists(), "choose a new output directory")
        if args.mode == "explore":
            report = run(load(args.spec), directory=args.spec.parent)
        else:
            report = follow(load(args.report), load(args.reading), trial=args.trial)
        save(report, args.out)
    except (ValueError, KeyError, TypeError, IndexError, OSError, OverflowError, GEOSException) as exc:
        parser.error(str(exc))
    if args.mode == "explore" and args.blind:
        print(json.dumps(study(report), ensure_ascii=False, indent=2))
        return
    summary = {k: report[k] for k in ("status", "policy", "counts", "focus", "inspect", "limitations")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
