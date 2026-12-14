#!/usr/bin/env python3
"""Forecast a hand-guided turn, freeze a pause, then learn from observed discrepancies."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

from discovery import check, fields, load, text
from intuition_memory import digest, encode, files, number, seal, timestamp, unseal
from touch_fit import MATCH, NUMERIC, PHASES, REQUIRED, forecast, tight_stack

FORMAT = "origami.touch.1"
TACTILE = {"resistance", "slip", "snap"}


def validate(spec):
    fields(
        spec,
        ("id", "specimen", "basis", "policy", "brief", "context", "resolution_deg", "watch", "stop"),
        ("observer", "notes"),
    )
    check(
        text(spec["id"]) and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", spec["id"]),
        "use a short ASCII id",
    )
    check(
        spec["policy"] in ("free", "fixed") and spec["basis"] in ("synthetic", "paper", "visual"),
        "bad policy or basis",
    )
    for k in ("brief", "specimen", "observer", "watch", "stop", "notes"):
        if k in spec:
            check(text(spec[k]), "empty " + k)
    check(
        number(spec["resolution_deg"]) and 0 < spec["resolution_deg"] <= 180, "invalid angular resolution"
    )
    c = spec["context"]
    fields(c, ("turn_deg",), set(REQUIRED) - {"turn_deg"} | {"gap_mm"})
    for k in ("stock", *MATCH[:-1]):
        if c.get(k) is not None:
            check(
                text(c[k]) and c[k].strip().lower() not in ("?", "不明", "unknown", "未確認"),
                "unknown values must be null: " + k,
            )
    if c.get("crease") is not None:
        check(
            c["crease"] in ("new", "refold", "reverse", "open"),
            "give crease history relative to this turn",
        )
    for k in (*NUMERIC, "read_s", "gap_mm"):
        v = c.get(k)
        if v is None and k != "turn_deg":
            continue
        check(number(v) and abs(v) < 1e8, "invalid " + k)
        if k in ("layers", "passes"):
            check(type(v) is int and v >= int(k == "layers"), "invalid " + k)
        elif k == "start_deg":
            check(abs(v) <= 180, "invalid start angle")
        elif k == "turn_deg":
            check(0 < v <= 180, "turn_deg is a positive magnitude <=180")
        elif k in ("gap_mm", "hold_s"):
            check(v >= 0, "invalid " + k)
        else:
            check(v > 1e-8, "invalid " + k)
    if c.get("crease") == "new":
        check(c.get("passes") in (0, None), "new crease cannot have earlier passes")


def signs_check(spec, signs):
    from touch_probe import SIGNS

    check(
        isinstance(signs, list)
        and signs
        and all(text(s) and s in SIGNS for s in signs)
        and len(set(signs)) == len(signs),
        "invalid or missing signs",
    )
    check("unknown" not in signs or signs == ["unknown"], "unknown cannot accompany a sign")
    if TACTILE.intersection(signs):
        check(spec["basis"] != "visual", "images cannot report tactile sensations")
        check(text(spec.get("observer")), "record a pseudonymous observer for tactile reports")


def check_angle(x):
    check(x is None or (number(x) and -180 <= x <= 180), "measured angle must be null or in [-180,180]")


def proof(spec, paths):
    refs = files(paths)
    check(
        refs or spec["basis"] == "synthetic",
        "attach a nonempty observation or measurement file with --file",
    )
    return refs


def key(value):
    return digest(encode(value))


def read_trial(folder):
    folder = Path(folder)
    plan = unseal(folder / "plan.json")
    check(plan["format"] == FORMAT and plan["spec"]["id"] == folder.name, "trial or format mismatch")
    validate(plan["spec"])
    pause = unseal(folder / "sense.json") if (folder / "sense.json").exists() else None
    if pause:
        check(pause["plan_sha256"] == key(plan), "pause belongs to another plan")
    outcome = unseal(folder / "outcome.json") if (folder / "outcome.json").exists() else None
    if outcome:
        check(
            outcome["plan_sha256"] == key(plan) and outcome["sense_sha256"] == key(pause),
            "outcome belongs to another forecast",
        )
    return plan, pause, outcome


def history(root, snapshot=None):
    """Reload the immutable completed records, optionally as of planning time."""
    root = Path(root)
    rows, issues = [], []
    check(not root.exists() or root.is_dir(), "memory must be a directory")
    groups = defaultdict(set)
    have = {}
    for path in sorted(root.glob("*/plan.json")):
        if snapshot is not None and path.parent.name not in snapshot:
            continue
        try:
            plan, pause, outcome = read_trial(path.parent)
            if outcome is None:
                issues.append(dict(id=path.parent.name, reason="not_run"))
                if pause and "unsafe" in pause["note"]["signs"]:
                    rows.append(
                        dict(
                            spec=plan["spec"],
                            usable=False,
                            reason="pending_unsafe",
                            hashes=[],
                            fingerprint=key(pause),
                        )
                    )
                continue
            spec = plan["spec"]
            fingerprint = key(outcome)
            have[spec["id"]] = fingerprint
            refs = outcome["evidence"] + (pause["evidence"] if pause else [])
            hashes = {f["sha256"] for f in refs}
            for h in hashes:
                groups[h].add(spec["specimen"])
            result = outcome["result"]
            reported = set(result["signs"]) | set(pause["note"]["signs"] if pause else [])
            rows.append(
                dict(
                    spec=spec,
                    values=outcome["values"],
                    sense=pause["note"] if pause else None,
                    reported=sorted(reported),
                    observation=result["observation"],
                    effect=result["effect"],
                    reuse=result.get("reuse"),
                    next=result["next"],
                    usable=outcome["reason"] == "complete",
                    reason=outcome["reason"],
                    at=outcome["at"],
                    hashes=sorted(hashes),
                    fingerprint=fingerprint,
                    errors=outcome["errors"],
                )
            )
        except (ValueError, KeyError, TypeError, OSError) as exc:
            issues.append(dict(id=path.parent.name, reason="invalid: " + str(exc)[:150]))
    for row in rows:
        if any(len(groups[h]) > 1 for h in row["hashes"]):
            if row["usable"]:
                row.update(usable=False, reason="shared_evidence")
            issues.append(dict(id=row["spec"]["id"], reason="shared_evidence"))
    if snapshot is not None:
        check(have == snapshot, "the pre-trial data changed; do not silently refit this pause")
    return rows, issues


def predict(root, spec):
    validate(spec)
    rows, issues = history(root)
    result = forecast(rows, spec)
    return dict(
        result,
        issues=issues,
        training={r["spec"]["id"]: r["fingerprint"] for r in rows if r["reason"] != "pending_unsafe"},
    )


def start(root, spec, *, binding=None):
    predicted = predict(root, spec)
    directory = Path(root) / spec["id"]
    directory.mkdir(parents=True, exist_ok=False)
    return seal(
        directory / "plan.json",
        dict(format=FORMAT, spec=spec, binding=binding, prediction=predicted, at=timestamp()),
    )


def shares_proof(refs, rows, spec):
    hashes = {f["sha256"] for f in refs}
    return any(
        r["spec"]["specimen"] != spec["specimen"] and hashes.intersection(r["hashes"]) for r in rows
    )


def veto(prediction, reason):
    for v in prediction["forecasts"].values():
        base = v.get("base_deg")
        v.clear()
        v.update(status="abstain", reason=reason, estimate_deg=None, base_deg=base)


def probe_for(spec, signs, stop):
    from touch_probe import suggest

    probes = suggest(signs, policy=spec["policy"], brief=spec["brief"])
    if stop and probes["decision"] != "stop":
        probes.update(
            decision="stop",
            next=None,
            ranked=[],
            ideas=[],
            reason="試行中止または先行記録の注意。新しい危険の観測とは区別する。",
        )
    return probes


def pause_at(folder, note, paths=()):
    """A prospective second forecast, before the hand releases the sheet."""
    plan, pause, outcome = read_trial(folder)
    check(pause is None and outcome is None, "already paused or closed")
    spec = plan["spec"]
    fields(note, ("held_deg", "signs", "observation"), ("onset_deg", "location"))
    check_angle(note["held_deg"])
    if "onset_deg" in note:
        check_angle(note["onset_deg"])
    signs_check(spec, note["signs"])
    check("rebound" not in note["signs"], "post-release rebound cannot be known at pause")
    check(
        text(note["observation"]) and ("location" not in note or text(note["location"])),
        "record the pause",
    )
    rows, _ = history(Path(folder).parent, plan["prediction"]["training"])
    refs = proof(spec, paths)
    result = forecast(rows, spec, note)
    if plan["prediction"]["stop"]:
        result["stop"] = True
        veto(result, "stop_signal")
    if shares_proof(refs, rows, spec):
        veto(result, "shared_evidence")
    control = forecast(rows, spec, note, match_cues=False)
    if plan["prediction"]["stop"] or shares_proof(refs, rows, spec):
        veto(control, "stop_signal" if plan["prediction"]["stop"] else "shared_evidence")
    probes = probe_for(spec, note["signs"], result["stop"])
    borrow = (
        [] if result["stop"] or shares_proof(refs, rows, spec) else analogies(rows, spec, note["signs"])
    )
    return seal(
        Path(folder) / "sense.json",
        dict(
            note=note,
            plan_sha256=key(plan),
            at=timestamp(),
            evidence=refs,
            prediction=result,
            without_signs=control,
            probes=probes,
            analogies=borrow,
        ),
    )


def compare(observed, forecast):
    audit = {}
    for k, v in forecast["forecasts"].items():
        y = observed[k]
        p = v["estimate_deg"]
        baseline = v["base_deg"]
        if y is None or baseline is None:
            continue
        audit[k] = dict(
            actual_deg=y,
            baseline_error_deg=y - baseline,
            reason=v.get("reason"),
            transfer=v.get("transfer"),
            learned_error_deg=None if p is None else y - p,
            outside_band=None if p is None else not v["band_deg"][0] <= y <= v["band_deg"][1],
        )
    return audit


def finish(folder, result, paths=()):
    plan, pause, prior = read_trial(folder)
    check(prior is None, "already closed")
    fields(
        result,
        ("status", "signs", "observation", "source", "effect", "next"),
        (*PHASES, "offset_mm", "confound", "unexpected", "reuse"),
    )
    spec = plan["spec"]
    check(result["status"] in ("complete", "stopped", "off_axis", "unmeasured"), "invalid status")
    check(result["effect"] in ("improved", "unchanged", "worse", "mixed", "unknown"), "invalid effect")
    for k in ("observation", "source", "next", "confound", "unexpected", "reuse"):
        if k in result:
            check(text(result[k]), "record " + k)
    check(
        ("unexpected" in result) == ("reuse" in result), "pair the surprise with a use or its rejection"
    )
    signs_check(spec, result["signs"])
    values = {k: result.get(k) for k in PHASES}
    if pause:
        check("held_deg" not in result, "held angle is already frozen")
        values["held_deg"] = pause["note"]["held_deg"]
    for val in values.values():
        check_angle(val)
    if result.get("offset_mm") is not None:
        check(number(result["offset_mm"]), "invalid offset")
    if result["status"] == "complete":
        check(any(x is not None for x in values.values()), "record an angle or use unmeasured")
    signs = set(result["signs"]) | set(pause["note"]["signs"] if pause else [])
    reason = "confounded" if "confound" in result else result["status"]
    refs = proof(spec, paths)
    rows, _ = history(Path(folder).parent)
    if reason == "complete" and result.get("offset_mm") not in (0, None):
        reason = "off_axis"
    if reason == "complete" and tight_stack(spec["context"]):
        reason = "negative_nominal_gap"
    if shares_proof(refs + (pause["evidence"] if pause else []), rows, spec):
        reason = "shared_evidence"
    if result["status"] == "stopped":
        reason = "stopped"
    if plan["prediction"]["stop"] and reason == "complete":
        reason = "prior_stop_review"
    if "unsafe" in signs:
        reason = "unsafe"
    errors = {"before": compare(values, plan["prediction"])}
    if pause:
        errors["during"] = compare(values, pause["prediction"])
        if "without_signs" in pause:
            errors["without_signs"] = compare(values, pause["without_signs"])
    # Separate failure to reach the intended bend from immediate and delayed return.
    sequence = [spec["context"]["turn_deg"], *(values[k] for k in PHASES)]
    increments = [None if a is None or b is None else b - a for a, b in zip(sequence, sequence[1:])]
    probes = probe_for(
        spec,
        sorted(signs - {"unknown"}) or ["unknown"],
        plan["prediction"]["stop"] or reason in ("unsafe", "stopped"),
    )
    return seal(
        Path(folder) / "outcome.json",
        dict(
            result=result,
            values=values,
            reason=reason,
            basis=spec["basis"],
            increments=dict(zip(("under_hand", "on_release", "over_time"), increments)),
            errors=errors,
            plan_sha256=key(plan),
            sense_sha256=key(pause),
            at=timestamp(),
            evidence=refs,
            probes=probes,
        ),
    )


def audit(root):
    """Prospective errors only. Weight sheets equally even if an author repeats one many times."""
    rows, issues = history(root)
    scores = defaultdict(lambda: defaultdict(list))
    coverage = defaultdict(list)
    skipped = defaultdict(list)
    paired = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if not r["usable"]:
            skipped[r["reason"]].append(r["spec"]["id"])
            continue
        for phase, v in r["errors"].get("during", {}).items():
            own = v["learned_error_deg"]
            pooled = r["errors"].get("without_signs", {}).get(phase, {}).get("learned_error_deg")
            if own is not None and pooled is not None:
                paired[(r["spec"]["basis"], phase)][r["spec"]["specimen"]].append(abs(pooled) - abs(own))
        for at, entries in r["errors"].items():
            for k, err in entries.items():
                coverage[(r["spec"]["basis"], at, k)].append(err)
                if err["learned_error_deg"] is None:
                    continue
                group = (r["spec"]["basis"], at, k, err["transfer"])
                scores[group][r["spec"]["specimen"]].append(err)
    checks = []
    for (basis, at, phase, transfer), sheets in scores.items():

        def mae(k):
            return sum(sum(abs(v[k]) for v in vals) / len(vals) for vals in sheets.values()) / len(sheets)

        checks.append(
            dict(
                basis=basis,
                stage=at,
                phase=phase,
                transfer=transfer,
                specimens=len(sheets),
                baseline_mae_deg=mae("baseline_error_deg"),
                learned_mae_deg=mae("learned_error_deg"),
                outside_band=sum(v["outside_band"] for vals in sheets.values() for v in vals),
                forecasts=sum(map(len, sheets.values())),
            )
        )
    from collections import Counter

    totals = [
        dict(
            basis=a,
            stage=b,
            phase=c,
            measured=len(v),
            predicted=sum(e["learned_error_deg"] is not None for e in v),
            abstained=dict(Counter(e["reason"] for e in v if e["learned_error_deg"] is None)),
        )
        for (a, b, c), v in coverage.items()
    ]
    paired_gains = [
        dict(
            basis=basis,
            phase=phase,
            specimens=len(groups),
            mae_reduction_deg=sum(sum(deltas) / len(deltas) for deltas in groups.values()) / len(groups),
        )
        for (basis, phase), groups in paired.items()
    ]
    return dict(
        cue_comparison=paired_gains,
        completed=sum(r["reason"] != "pending_unsafe" for r in rows),
        coverage=totals,
        skipped=dict(skipped),
        issues=issues,
        prospective=checks,
    )


def echo(folder, report):
    from touch_echo import compare as compare_poses

    plan, pause, outcome = read_trial(folder)
    check(plan["binding"] is not None, "bind a v11 --report and --node when planning")
    rows, _ = history(Path(folder).parent, plan["prediction"]["training"])
    if outcome:
        live, _ = history(Path(folder).parent)
        trial = next(r for r in live if r["spec"]["id"] == plan["spec"]["id"])
        if trial["reason"] == "shared_evidence":
            outcome = outcome | dict(reason="shared_evidence")
    projected = compare_poses(report, plan["binding"], plan, pause, outcome, rows)
    if pause and shares_proof(pause["evidence"], rows, plan["spec"]):
        check("shared_evidence" in projected["blocked"], "shared pause evidence; do not use projection")
    return projected


def analogies(rows, spec, signs):
    """Borrow a test or a motive across structures, never a numerical effect or inferred result."""
    from touch_probe import M
    from intuition_memory import conditions

    q = set(signs) - {"unknown", "unsafe"}
    suggestions = []
    for r in rows:
        other = r["spec"]
        if other["basis"] != spec["basis"] or other["specimen"] == spec["specimen"]:
            continue
        if r["reason"] not in ("complete", "off_axis", "unmeasured"):
            continue
        old = set(r["reported"]) - {"unknown", "unsafe"}
        # Felt and seen events cannot be interchanged. Ask for a differentiating observation.
        links = [
            dict(
                mechanism=k,
                hypothesis=m.hypothesis,
                then=sorted(old.intersection(m.signs.split())),
                now=sorted(q.intersection(m.signs.split())),
                check=m.check,
            )
            for k, m in M.items()
            if old.intersection(m.signs.split()) and q.intersection(m.signs.split())
        ]
        if not links:
            continue
        match = conditions(other["context"], spec["context"])
        suggestions.append(
            dict(
                id=other["id"],
                specimen=other["specimen"],
                basis=other["basis"],
                observation=r["observation"],
                effect=r["effect"],
                reuse=r["reuse"],
                next_then=r["next"],
                shared_signs=sorted(old & q),
                links=links,
                conditions=match,
                scope="side_study" if spec["policy"] == "fixed" else "hypothesis_only",
            )
        )
    # A negative comparison is useful even if its surface appearance was slightly different.
    suggestions.sort(key=lambda v: (-len(v["shared_signs"]), -len(v["conditions"]["same"]), v["id"]))
    keep = []
    for desired in (None, {"mixed", "worse", "unchanged"}, {"improved"}):
        for v in suggestions:
            if desired is not None and v["effect"] not in desired:
                continue
            if all(t["specimen"] != v["specimen"] and t["effect"] != v["effect"] for t in keep):
                keep.append(v)
                break
    return keep


def review_page(folder, out, report=None):
    from touch_lab import benchmark

    plan, note, result = read_trial(folder)
    check(result is not None, "finish or explicitly record an unmeasured trial first")
    projection = echo(folder, report) if report else None
    bundle = dict(plan=plan, sense=note, outcome=result, echo=projection, lab=benchmark())
    template = Path(__file__).resolve().parents[1] / "assets/templates/touch-review.html"
    page = template.read_text(encoding="utf-8")
    check(page.count("__TOUCH_DATA__") == 1, "invalid review template")
    with Path(out).open("x", encoding="utf-8") as stream:
        stream.write(page.replace("__TOUCH_DATA__", encode(bundle).decode().replace("<", r"\u003c")))
    return dict(basis=plan["spec"]["basis"], output=str(out))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("predict", "plan", "sense", "finish", "audit", "echo", "view"):
        p = sub.add_parser(command)
        p.add_argument(
            "path", type=Path, help="journal root for plan/predict/audit; trial folder otherwise"
        )
        if command not in ("audit", "view"):
            p.add_argument("input", type=Path, help="JSON input (v11 report for echo)")
        if command == "view":
            p.add_argument("--report", type=Path)
            p.add_argument("--out", required=True, type=Path)
        if command == "plan":
            p.add_argument("--report", type=Path)
            p.add_argument("--node")
        if command in ("sense", "finish"):
            p.add_argument("--file", type=Path, action="append", default=[])
        if command == "echo":
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--branch", choices=["before", "during", "from_reading"])
            p.add_argument("--phase", choices=PHASES, default="later_deg")
    args = parser.parse_args()
    try:
        cmd, folder = args.command, args.path
        data = load(args.input) if cmd not in ("audit", "view") else None
        if cmd == "view":
            response = review_page(folder, args.out, load(args.report) if args.report else None)
        elif cmd == "predict":
            response = predict(folder, data)
        elif cmd == "plan":
            from touch_echo import binding

            validate(data)
            check(bool(args.report) == bool(args.node), "specify --report and --node together")
            link = binding(load(args.report), args.node, data) if args.report else None
            response = start(folder, data, binding=link)
        elif cmd == "sense":
            response = pause_at(folder, data, args.file)
        elif cmd == "finish":
            response = finish(folder, data, args.file)
        elif cmd == "audit":
            response = audit(folder)
        else:
            import discovery
            from touch_echo import resume

            projected = echo(folder, data)
            branch = resume(data, projected, args.phase, args.branch) if args.branch else None
            args.out.mkdir(parents=True, exist_ok=False)
            (args.out / "echo.json").write_bytes(encode(projected) + b"\n")
            if branch:
                discovery.save(branch, args.out / "branch")
            response = {k: projected[k] for k in ("status", "basis", "blocked", "tests", "limitations")}
        print(json.dumps(response, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError, IndexError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
