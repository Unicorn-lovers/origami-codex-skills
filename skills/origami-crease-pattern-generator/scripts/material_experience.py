"""Predict failure to keep a requested turn from locally documented paper trials."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import touch
from discovery import check, fields, load, text, unit
from intuition_memory import files, number

# Match all recorded mechanics except stack size. Never transfer an outcome to
# another grip, angle or observation time to fill a sparse bin.
CONTEXT = tuple(
    k for k in touch.REQUIRED if k not in ("stock", "thickness_mm", "layers")
)
MIN_WORKS = 4


def _xy(point):
    return isinstance(point, list) and len(point) == 2 and all(unit(v) for v in point)


def _evidence(root, item, hashes):
    fields(item, ("kind", "path"), ("point", "frame", "time_s"))
    kind = item["kind"]
    check(
        text(item["path"]) and kind in ("video", "photo", "note"),
        "invalid local source",
    )
    path = Path(item["path"])
    base = root.resolve()
    check(
        not path.is_absolute() and (base / path).resolve().is_relative_to(base),
        "keep sources under annotation directory",
    )
    fingerprint = files([base / path])[0]["sha256"]
    check(fingerprint in hashes, "attachment does not match sealed trial")
    if kind == "note":
        check(set(item) == {"kind", "path"}, "a note has no frame coordinates")
    else:
        check(
            _xy(item.get("point")),
            "mark the visible point in normalized image coordinates",
        )
    timing = set(item) & {"frame", "time_s"}
    check(
        len(timing) == int(kind == "video"), "identify video by one frame or timestamp"
    )
    if "frame" in timing:
        check(type(item["frame"]) is int and item["frame"] >= 0, "invalid frame")
    if "time_s" in timing:
        check(number(item["time_s"]) and item["time_s"] >= 0, "invalid timestamp")
    return fingerprint


def _outcome(row, phase, tolerance):
    reason = row["reason"]
    if reason in ("stopped", "off_axis", "unsafe"):
        return 1, None
    if reason != "complete" or row["values"][phase] is None:
        return None, None
    delta = row["values"][phase] - row["spec"]["context"]["turn_deg"]
    return int(abs(delta) > tolerance), delta


def _rate(values):
    # A symmetric one-observation prior. Inputs are equally weighted work means.
    return (sum(values) + 0.5) / (len(values) + 1)


def _calibrate(rows):
    # Each tuple is (work, layers, failure). Keep the entire work out even when
    # it was measured at several stack heights or folded on several sheets.
    grouped = defaultdict(lambda: defaultdict(list))
    for work, layers, event in rows:
        grouped[layers][work].append(event)
    counts = {str(k): len(v) for k, v in grouped.items()}
    eligible = {
        k: {w: mean(outcomes) for w, outcomes in records.items()}
        for k, records in grouped.items()
        if len(records) >= MIN_WORKS
    }
    status = {"works_per_layer": counts}
    if len(eligible) < 2:
        return status | {"status": "insufficient_groups"}
    works = sorted({w for cell in eligible.values() for w in cell})
    per_work = {
        w: mean(cell[w] for cell in eligible.values() if w in cell) for w in works
    }
    held, base = [], []
    for w in works:
        prior = _rate([v for other, v in per_work.items() if other != w])
        by_layer, pooled = [], []
        for k, cell in eligible.items():
            if w not in cell:
                continue
            pred = _rate([v for other, v in cell.items() if other != w])
            by_layer.append(mean((pred - y) ** 2 for y in grouped[k][w]))
            pooled.append(mean((prior - y) ** 2 for y in grouped[k][w]))
        held.append(mean(by_layer))
        base.append(mean(pooled))
    wins = sum(a < b - 1e-6 for a, b in zip(held, base))
    status["leave_work_out"] = {
        "groups": len(works),
        "brier": mean(held),
        "pooled_brier": mean(base),
        "groups_improved": wins,
    }
    if mean(held) >= mean(base) - 1e-6 or wins <= len(works) / 2:
        return status | {"status": "no_transfer_gain"}
    return status | {
        "status": "usable",
        "risks": {str(k): _rate(list(v.values())) for k, v in eligible.items()},
    }


def _grade(value):
    return value is None or (type(value) is int and 1 <= value <= 5)


def fit(root, annotations, *, observed=False):
    """Read checked touch trials and media references. No automatic media decoding."""
    annotations = Path(annotations)
    data = load(annotations)
    fields(data, ("phase", "tolerance_deg", "trials"))
    phase, limit = data["phase"], data["tolerance_deg"]
    check(
        phase in touch.PHASES and number(limit) and 0 < limit <= 180,
        "invalid reading or tolerance",
    )
    check(isinstance(data["trials"], list), "supply a list of annotations")
    check(not data["trials"] or observed is True, "use only authorized observations")
    rows, issues = touch.history(root)
    index = {row["spec"]["id"]: row for row in rows}
    shared = {i["id"] for i in issues if i["reason"] == "shared_evidence"}
    readings = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    excluded = Counter()
    cases, models, seen, specimens = [], defaultdict(list), set(), {}
    for item in data["trials"]:
        fields(item, ("id", "work", "site", "sources"), ("stiffness",))
        uid, work, grade = item["id"], item["work"], item.get("stiffness")
        check(
            text(uid) and uid in index and uid not in seen and text(work),
            "unknown, invalid or repeated trial",
        )
        seen.add(uid)
        row = index[uid]
        check(
            uid not in shared and row["reason"] != "pending_unsafe",
            "shared evidence or pending outcome",
        )
        spec = row["spec"]
        basis = spec["basis"]
        check(basis in ("paper", "visual"), "synthetic trials are ineligible")
        check(
            _grade(grade) and _xy(item["site"]),
            "invalid stiffness or material location",
        )
        check(
            isinstance(item["sources"], list) and item["sources"], "missing observation"
        )
        anchors = []
        for source in item["sources"]:
            digest = _evidence(annotations.parent, source, row["hashes"])
            anchors.append(
                {k: v for k, v in source.items() if k != "path"} | {"sha256": digest}
            )
        check(
            {anchor["sha256"] for anchor in anchors} == set(row["hashes"]),
            "include all sealed evidence",
        )
        check(
            specimens.setdefault(spec["specimen"], work) == work,
            "same specimen must share one work ID",
        )
        signs = sorted(set(row["reported"]) & touch.TACTILE)
        check(not signs or basis == "paper", "visual evidence cannot establish feel")
        if basis == "visual":
            check(
                any(s["kind"] != "note" for s in item["sources"]),
                "missing visual evidence",
            )
        c = spec["context"]
        failed, delta = _outcome(row, phase, limit)
        reason = row["reason"]
        if failed is None:
            reason = reason if reason != "complete" else "missing_reading"
        elif any(c.get(k) is None for k in touch.REQUIRED):
            reason = "missing_context"
        elif spec["resolution_deg"] > limit:
            reason = "coarse_resolution"
        else:
            key = (
                basis,
                c["stock"],
                c["thickness_mm"],
                grade,
                *(c[k] for k in CONTEXT),
                c.get("gap_mm"),
            )
            models[key].append((work, c["layers"], failed))
            if delta is not None:
                readings[key][c["layers"]][work].append(delta)
            reason = None
        if reason:
            excluded[reason] += 1
        cases.append(
            {
                "id": uid,
                "basis": basis,
                "site": item["site"],
                "outcome": row["reason"],
                "sources": anchors,
                "tactile": signs if basis == "paper" else None,
                "error_deg": delta,
                "failed": failed,
                "excluded": reason,
            }
        )
    tables = []
    for key, observations in models.items():
        basis, stock, thickness, grade, *ctx = key
        errors = {}
        for layer, by_work in readings[key].items():
            errors[str(layer)] = {
                "groups": len(by_work),
                "signed_error_deg": mean(mean(values) for values in by_work.values()),
                "mae_deg": mean(
                    mean(abs(x) for x in values) for values in by_work.values()
                ),
            }
        tables.append(
            {
                "basis": basis,
                "stock": stock,
                "thickness_mm": thickness,
                "stiffness": grade,
                "context": dict(zip((*CONTEXT, "gap_mm"), ctx)),
                "measured": errors,
                **_calibrate(observations),
            }
        )
    return {
        "basis": "observed_declared" if seen else "no_observations",
        "phase": phase,
        "tolerance_deg": limit,
        "history_issues": len(issues),
        "excluded": dict(excluded),
        "cases": cases,
        "tables": tables,
    }


def risk(model, paper, layers):
    """Return the smoothed failure rate in one supported stratum. Never extrapolate."""
    try:
        if (
            not model
            or model["basis"] != "observed_declared"
            or type(layers) is not int
            or layers < 1
        ):
            return None
        if (
            not text(paper["stock"])
            or not number(paper["thickness_mm"])
            or not _grade(paper.get("stiffness"))
        ):
            return None
        matches = [
            table
            for table in model["tables"]
            if all(
                table[k] == paper.get(k) for k in ("stock", "thickness_mm", "stiffness")
            )
            and ("basis" not in paper or paper["basis"] == table["basis"])
            and ("context" not in paper or paper["context"] == table["context"])
        ]
        if len(matches) != 1:
            return None
        table = matches[0]
        if (
            table["status"] != "usable"
            or table["works_per_layer"].get(str(layers), 0) < MIN_WORKS
        ):
            return None
        value = table["risks"][str(layers)]
        return value if unit(value) else None
    except (TypeError, KeyError, AttributeError, ValueError, OverflowError):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    train = sub.add_parser("fit")
    train.add_argument("root", type=Path)
    train.add_argument("annotations", type=Path)
    train.add_argument("--out", type=Path, required=True)
    train.add_argument(
        "--observed",
        action="store_true",
        help="Confirm authorized observations of real paper",
    )
    score = sub.add_parser("score")
    score.add_argument("model", type=Path)
    score.add_argument("paper", type=Path)
    score.add_argument("layers", type=int)
    args = parser.parse_args()
    try:
        if args.mode == "fit":
            result = fit(args.root, args.annotations, observed=args.observed)
            with args.out.open("x", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
        else:
            result = {"risk": risk(load(args.model), load(args.paper), args.layers)}
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
