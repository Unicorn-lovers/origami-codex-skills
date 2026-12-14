"""Put a measured or forecast angle back on one v11 hinge. No force simulation."""

from __future__ import annotations
from copy import deepcopy
import math
import discovery as d
import discovery_sheet as sheet
from touch_fit import PHASES, forecast


def binding(report, uid, spec):
    d.check(report["format"] == d.FORMAT and uid in report["nodes"], "unknown discovery state")
    row = report["nodes"][uid]
    d.check(row.get("action") and row.get("parent"), "choose the end of one action")
    parent = report["nodes"][row["parent"]]
    d.check(spec["policy"] == report["policy"], "keep the original policy")
    d.check(
        abs(abs(row["action"]["degrees"]) - spec["context"]["turn_deg"]) < 0.001,
        "turn_deg must match the magnitude of this relative rotation",
    )
    replay = sheet.apply(parent["state"], row["action"])
    d.check(
        row["key"]
        == d.fingerprint(replay, report["side"])
        == d.fingerprint(row["state"], report["side"]),
        "action does not reach the recorded endpoint",
    )
    return dict(
        report_sha256=d.digest(d.encode(report)),
        node=uid,
        key=row["key"],
        parent=parent["id"],
        action=row["action"],
        brief=report["brief"],
    )


def _sample(report, anchor, degrees):
    action = anchor["action"]
    parent = report["nodes"][anchor["parent"]]
    act = dict(action, degrees=degrees * (1 if action["degrees"] > 0 else -1))
    d.check(abs(degrees) <= sheet.closing_limit(parent["state"], act) + 1e-6, "past_closed_hinge")
    posed = sheet.apply(parent["state"], act)
    goal = report["aim"]
    row = d.observed_node(
        posed,
        "projected",
        parent["id"],
        act,
        pts=report["material"],
        pairs=report["pairs"],
        original=goal,
        goal=goal,
        side=report["side"],
    )
    guard = report["guards"]
    violation = d.violation(
        row, zip(guard["pins"], report["pin_origins"]), guard["bounds"], report["side"]
    )
    d.check(violation is None, violation)
    row.update(goal_error=d.error(row, goal), turn_deg=degrees)
    if "pair" in goal:
        a, b = report["pairs"][goal["pair"]]
        row["pair_distance"] = math.dist(row["points"][a], row["points"][b])
    if "paper" in row["views"]:
        row["open_span"] = row["views"]["paper"]["open_span"]
    return row


def _path(report, anchor, deg):
    # Bound the angular gaps between successive checks, including changes of sign.
    n = max(report["budget"]["samples"], math.ceil(abs(deg) / 10))
    for j in range(1, n + 1):
        row = _sample(report, anchor, deg * (j / n))
    return row


def compare(report, anchor, plan, pause, outcome, rows):
    from touch import key

    spec = plan["spec"]
    d.check(anchor == binding(report, anchor["node"], spec), "changed report, node or plan")
    d.check(
        plan["prediction"]["training"] == {r["spec"]["id"]: r["fingerprint"] for r in rows},
        "use only the calibration set known when planning",
    )
    turn = spec["context"]["turn_deg"]
    goal = report["aim"]
    model = plan["prediction"]
    block = []
    if model["stop"] or (pause and pause["prediction"]["stop"]):
        block.append("stop_signal")
    if outcome and outcome["reason"] != "complete":
        block.append(outcome["reason"])
    if outcome and outcome["result"].get("offset_mm") not in (None, 0):
        block.append("off_axis_offset")
    if (model["stack"] or {}).get("gap_minus_stack_mm", 1) < -1e-9:
        block.append("negative_nominal_gap")
    result = dict(
        format="origami.touch.echo.1",
        trial=spec["id"],
        basis=spec["basis"],
        policy=spec["policy"],
        status="single_axis_projection_only",
        plan_sha256=key(plan),
        anchor=anchor,
        goal=goal,
        material=report["material"],
        pairs=report["pairs"],
        blocked=block,
        limitations=[
            "一軸の角度だけを置き換えた仮説。紙の厚みを持つ面や摩擦力は解いていない。",
            "離散的に検査した区間以外、実際の動き、層順、自立や触感は未検証。",
        ],
        projections={},
        tests=[],
        alternative=None,
    )
    if block:
        return result
    cache = {}

    def project(angle):
        if angle not in cache:
            try:
                cache[angle] = _path(report, anchor, angle)
            except (ValueError, d.GEOSException) as e:
                cache[angle] = dict(rejected=str(e), turn_deg=angle)
        return cache[angle]

    ideal = project(turn)
    result["ideal"] = ideal
    if "rejected" in ideal:
        block.append("path:" + ideal["rejected"])
        return result
    for phase in PHASES:
        by_stage = {}
        for name, prediction in (("before", model), ("during", pause and pause["prediction"])):
            if not prediction:
                continue
            entry = prediction["forecasts"].get(phase)
            if entry and entry["estimate_deg"] is not None:
                by_stage[name] = project(entry["estimate_deg"])
        observed = (
            outcome["values"][phase]
            if outcome
            else (pause["note"]["held_deg"] if pause and phase == "held_deg" else None)
        )
        if observed is not None:
            by_stage["from_reading"] = project(observed)
            if "rejected" in by_stage["from_reading"]:
                block.append(phase + ":" + by_stage["from_reading"]["rejected"])
                result["projections"][phase] = by_stage
                return result
        result["projections"][phase] = by_stage
    # Invert only an already validated before-touch prediction. A stronger press is never inferred.
    current = model["forecasts"]["later_deg"]
    if current["estimate_deg"] is None or not (goal["seek"] or "pair" in goal):
        return result
    later = project(current["estimate_deg"])
    if "rejected" in later:
        return result
    # Test an offset, then feed the remaining discrepancy back up to twice on the SAME axis.
    # Keep only settings inside the local data range, including the predicted test envelope.
    angle = turn
    for step in range(3):
        candidate = deepcopy(spec)
        candidate["context"]["turn_deg"] = angle
        fitted = forecast(rows, candidate)["forecasts"]["later_deg"]
        if fitted["estimate_deg"] is None:
            result["tests"].append(dict(turn_deg=angle, reason=fitted["reason"]))
            break
        trial = project(angle)
        views = [project(v) for v in [fitted["estimate_deg"], *fitted["band_deg"]]]
        if any("rejected" in r for r in [trial, *views]):
            result["tests"].append(dict(turn_deg=angle, reason="guard_or_closure"))
            break
        risk = max(r["goal_error"] for r in views)
        result["tests"].append(
            dict(
                turn_deg=angle,
                later_deg=fitted["estimate_deg"],
                sampled_worst_error=risk,
                goal_error=views[0]["goal_error"],
            )
        )
        if (
            step
            and risk < result["tests"][0]["sampled_worst_error"] - 1e-7
            and views[0]["goal_error"] < later["goal_error"] - 1e-7
        ):
            old = result["alternative"]
            if old is None or risk < old["sampled_worst_error"]:
                result["alternative"] = dict(
                    turn_deg=angle,
                    forecast=views[0],
                    sampled_worst_error=risk,
                    scope="separate_copy_hypothesis",
                    band_deg=fitted["band_deg"],
                )
        correction = turn - fitted["estimate_deg"]
        if abs(correction) <= spec["resolution_deg"] or not 0 < angle + correction <= 180:
            break
        angle += correction
    return result


def resume(report, projection, phase, stage):
    """Reopen the search from an unexpected shape, keeping the reference for every pin."""
    d.check(binding_hash(report) == projection["anchor"]["report_sha256"], "different exploratory report")
    d.check(not projection["blocked"], "cannot branch on a rejected motion")
    row = projection["projections"][phase][stage]
    d.check("rejected" not in row, "projected motion rejected")
    spec = dict(
        source=dict(state=row["state"]),
        policy=report["policy"],
        budget=report["budget"],
        watch=report["watch"],
        seek=report["seek"],
        **report["guards"],
    )
    if report["brief"]:
        spec["brief"] = report["brief"]
    new = d.run(spec, pin_origins=report["pin_origins"], resumed_aim=report["aim"])
    d.check(
        [list(p) for p in new["pairs"]] == [list(p) for p in report["pairs"]]
        and all(
            math.dist(a, b) < d.EPS * report["side"] for a, b in zip(new["material"], report["material"])
        ),
        "lost landmark registration",
    )
    note = (
        f"起点は {projection['basis']} / {phase} / {stage} の一軸投影。実紙の姿勢を復元したものではない。"
    )
    new["touch_origin"] = dict(
        anchor=projection["anchor"],
        basis=projection["basis"],
        phase=phase,
        stage=stage,
        plan_sha256=projection["plan_sha256"],
        notice=note,
    )
    new["limitations"].append(note)
    return new


def binding_hash(report):
    return d.digest(d.encode(report))
