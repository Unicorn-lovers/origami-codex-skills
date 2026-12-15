"""Closed-loop flap practice with grouped rule retirement and a locked evaluation."""

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from math import dist
from pathlib import Path
from random import Random
from statistics import mean

import numpy as np
from creative_design import load, save
from dotfold import verify_flat
from packet_fold import require
from practice_search import digest
from workshop_form import FEATURES, attempt, check, proposals


def signature(subject):
    check(subject)
    return digest(
        [
            *map(float, subject[2:4]),
            sorted([p[1], *map(float, p[2:])] for p in subject[-1]),
        ]
    )


def split(spec):
    seen = set()
    identities = set()
    for section in ("development", "evaluation"):
        require(spec[section], "empty partition")
        for s in spec[section]:
            token = signature(s)
            require(
                token not in seen and s[1] not in identities,
                "duplicate subject or renamed target",
            )
            identities.add(s[1])
            seen.add(token)


def outcome(row):
    # A solver abstention yields no confirmed design. Keep its physical quality unknown.
    if row["status"] != "verified":
        return 0
    return (row["parts"] + row["iou"]) / 2


def fit(rows):
    x = np.array([r["features"] for r in rows])
    y = np.array([outcome(r) for r in rows])
    avg = x.mean(0)
    scale = x.std(0).clip(min=0.05)
    z = (x - avg) / scale
    coef = np.linalg.solve(z.T @ z + 5 * np.eye(z.shape[1]), z.T @ (y - y.mean()))
    return {
        "center": avg.tolist(),
        "scale": scale.tolist(),
        "coef": coef.tolist(),
        "intercept": float(y.mean()),
    }


def predict(model, row):
    return model["intercept"] + sum(
        c * (x - m) / s
        for x, m, s, c in zip(
            row["features"], model["center"], model["scale"], model["coef"], strict=True
        )
    )


def context(row):
    return "fine" if row["features"][10] >= 1 else "wide"


def order(choices, model):
    if not model or not choices:
        return choices
    rule = model["rules"][context(choices[0])]
    if not rule["active"]:
        return choices
    # Use the validated prior only within the observed range of part counts.
    if not model["range"][0] <= choices[0]["features"][11] <= model["range"][1]:
        return choices
    return sorted(choices, key=lambda r: (-predict(model["fit"], r), r["prior"]))


def learn(records, previous=None):
    families = sorted({case["subject"][0] for case in records})
    groups = defaultdict(lambda: defaultdict(list))
    all_trials = [t for case in records for t in case["trials"]]
    require(all_trials, "no structural trials")
    for family in families:
        train = [
            t
            for case in records
            if case["subject"][0] != family
            for t in case["trials"]
        ]
        if not train:
            continue
        model = fit(train)
        for case in records:
            if case["subject"][0] != family or len(case["trials"]) < 2:
                continue
            candidates = case["trials"]
            baseline = min(candidates, key=lambda r: r["prior"])
            pick = max(candidates, key=lambda r: predict(model, r))
            groups[case["context"]][family].append(outcome(pick) - outcome(baseline))
    rules = {}
    for k in ("fine", "wide"):
        gains = {name: mean(v) for name, v in groups[k].items()}
        wins = sum(g > 1e-6 for g in gains.values())
        losses = sum(g < -1e-6 for g in gains.values())
        active = len(gains) >= 3 and wins > losses and mean(gains.values()) > 0.01
        before = previous and previous["rules"][k]["active"]
        change = (
            ("retained" if before else "admit")
            if active
            else ("withdraw" if before else "abstain")
        )
        rules[k] = {"active": active, "change": change, "family_deltas": gains}
    density = [t["features"][11] for t in all_trials]
    return {
        "features": FEATURES,
        "fit": fit(all_trials),
        "range": [min(density), max(density)],
        "rules": rules,
    }


def diagnose(records):
    """Use the best verified attempt per exercise to avoid counting rejected alternatives as anatomy."""
    groups = defaultdict(list)
    for n, case in enumerate(records):
        trials = case["trials"]
        verified = [r for r in trials if r["status"] == "verified"]
        if not verified:
            groups["no_witness"].append((1, n))
            continue
        best = max(verified, key=outcome)
        details = best["part_details"]
        for thin in (True, False):
            sample = [r for r in details if r["slender"] == thin]
            if sample:
                for field in ("length", "width", "position"):
                    tol = 0.08 if field == "position" else 0.25
                    groups[("thin" if thin else "broad") + "_" + field].append(
                        (mean(d["errors"][field] > tol for d in sample), n)
                    )
        groups["body"].append((1 - best["iou"], n))
    return {
        k: {
            "rate": mean(x for x, n in v),
            "observations": len(v),
            "examples": [n for x, n in sorted(v, reverse=True) if x > 0],
        }
        for k, v in groups.items()
    }


def lesson(records, round_no, seed):
    rng = Random(seed + round_no)
    weak = diagnose(records)
    ranked = sorted(
        weak,
        key=lambda k: (
            weak[k]["rate"] * weak[k]["observations"] / (2 + weak[k]["observations"])
        ),
        reverse=True,
    )
    tasks = []
    used = {signature(r["subject"]) for r in records}
    for focus in ranked:
        if len(tasks) >= 4:
            break
        for index in weak[focus]["examples"]:
            s = deepcopy(records[index]["subject"])
            s[1] = f"練習{round_no}-{len(tasks) + 1}"
            for p in s[4]:
                if focus == "no_witness":
                    p[4] = round(p[4] * 0.8, 3)
                elif focus.startswith("thin" if p[4] > p[3] else "broad"):
                    axis = {"length": 4, "width": 3, "position": 2}[focus.split("_")[1]]
                    p[axis] = (
                        round(p[axis] * rng.choice((0.85, 1.12)), 3)
                        if axis != 2
                        else round(0.5 + (p[axis] - 0.5) * 0.85, 3)
                    )
            s[2] = round(s[2] * rng.uniform(0.9, 1.1), 3)
            s[3] = round(s[3] * rng.uniform(0.9, 1.1), 3)
            try:
                key = signature(s)
            except ValueError:
                continue
            if key not in used and s[0] not in {t["subject"][0] for t in tasks}:
                used.add(key)
                tasks.append({"subject": s, "focus": focus, "parent": index})
                break
    return weak, tasks


def trial(group, out, source, model, budget, timeout, practice=False):
    subject = group["subject"]
    raw, excluded = proposals(subject)
    choices = order(raw, model)
    if model and model.get("repair") and choices:
        # Keep the first geometric choice. Apply the learned correction to other trials.
        choices = [choices[0]] + revise(subject, choices[1:], model)
    choices = screen(choices, model)
    info = {
        **group,
        "context": context(raw[0]) if raw else None,
        "preflight": excluded,
        "candidates": [
            {
                "action": c["action"],
                "key": c["key"],
                "prior": c["prior"],
                "defer": c.get("defer", []),
            }
            for c in raw
        ],
        "trials": [],
    }
    out.mkdir(parents=True)
    save(out / "case.json", info)
    picked = choices[:budget]
    if practice and len(choices) > budget >= 3:
        # Test an adjacent edit, plus a distant allocation, against an unchanged prior.
        picked = [choices[0]]
        if raw[0] != picked[0]:
            picked.append(raw[0])
        near = min(
            (r for r in choices if r not in picked),
            key=lambda r: sum(a != b for a, b in zip(r["action"], picked[0]["action"])),
        )
        if len(picked) < budget - 1:
            picked.append(near)
        while len(picked) < budget:
            picked.append(
                max(
                    (r for r in choices if r not in picked),
                    key=lambda r: min(
                        dist(r["features"], p["features"]) for p in picked
                    ),
                )
            )
    for i, item in enumerate(picked):
        if i and model and model.get("local") and not practice:
            changed, events = refine(subject, info["trials"], model)
            info.setdefault("edits", []).append(events)
            if changed:
                item = changed
            elif item["key"] in {p["key"] for p in info["trials"]}:
                item = next(
                    c
                    for c in choices
                    if c["key"] not in {p["key"] for p in info["trials"]}
                )
        row = attempt(subject, item, out / f"trial-{i}", source, timeout)
        info["trials"].append(row)
        save(out / "case.json", info)
    verified = [i for i, t in enumerate(info["trials"]) if t["status"] == "verified"]
    best = max(verified, key=lambda i: outcome(info["trials"][i]), default=None)
    info.update(
        best=best,
        first_witness=min(verified) + 1 if verified else None,
        untried=len({c["key"] for c in raw} - {t["key"] for t in info["trials"]}),
        status="verified" if verified else "unresolved",
    )
    save(out / "case.json", info)
    return info


def consolidate(records, model):
    weak = diagnose(records)
    weight = {
        k: v["rate"] * v["observations"] / (v["observations"] + 2)
        for k, v in weak.items()
    }
    stages = Counter(t.get("stage", "verified") for r in records for t in r["trials"])
    risk = fit(
        [
            {
                **t,
                "parts": int(t["status"] == "verified"),
                "iou": int(t["status"] == "verified"),
            }
            for r in records
            for t in r["trials"]
        ]
    )
    return {
        **model,
        "weakness": weight,
        "status_counts": dict(stages),
        "verification": risk,
    }


def revise(subject, candidates, model):
    """Seek corrections for measured weaknesses and discount structurally risky plans."""
    if not candidates or "verification" not in model:
        return candidates

    def utility(row):
        score = []
        pressure = []
        plan = row["spec"]
        parts = {p["id"]: p for p in plan["parts"]}
        for name, s, t, w, l in subject[4]:
            p = parts[name]
            side = plan["body"][int(s in "LR")]
            kind = "thin_" if l > w else "broad_"
            for field, err, tol in (
                ("length", abs(p["length"] / l - 1), 0.25),
                ("width", abs(p["width"] / w - 1), 0.25),
                ("position", abs(p["at"] / side - t), 0.08),
            ):
                weight = model["weakness"].get(kind + field, 0)
                pressure.append(weight)
                score.append(weight * min(err / tol, 1.0))
        debt = sum(score) / sum(pressure) if sum(pressure) > 0 else 0
        risk = max(0, min(1, 1 - predict(model["verification"], row)))
        return row["prior"] + debt * 0.25 + risk * 0.25

    return sorted(candidates, key=utility)


def consolidate_test(records, model, out, source, timeout, seed, mode="repair"):
    """Compare a single proposed repair to the original ranking on new sibling tasks."""
    rng = Random(seed)
    evidence = []
    for index, row in enumerate(records):
        s = deepcopy(row["subject"])
        s[1] = f"校正-{index}"
        s[2] = round(s[2] * rng.uniform(0.90, 1.10))
        s[3] = round(s[3] * rng.uniform(0.90, 1.10))
        for p in s[4]:
            p[3] = round(p[3] * rng.uniform(0.85, 1.15))
            p[4] = round(p[4] * rng.uniform(0.85, 1.15))
        a = trial({"subject": s}, out / str(index) / "prior", source, None, 2, timeout)
        b = trial(
            {"subject": s},
            out / str(index) / "revised",
            source,
            {**model, mode: True},
            2,
            timeout,
        )

        def value(case):
            return max(map(outcome, case["trials"]), default=0)

        evidence.append(
            {"family": s[0], "signature": signature(s), "gain": value(b) - value(a)}
        )
    by_family = defaultdict(list)
    for item in evidence:
        by_family[item["family"]].append(item["gain"])
    gains = [mean(v) for v in by_family.values()]
    gate = (
        len(gains) >= 4
        and sum(d > 1e-6 for d in gains) > sum(d < -1e-6 for d in gains)
        and mean(gains) > 0.01
    )
    return {**model, mode + "_checks": evidence, mode: gate}


def refine(subject, previous, model):
    from workshop_form import features, layout, variations

    valid = [t for t in previous if t["status"] == "verified"]
    if not valid:
        return None, []
    top = max(valid, key=outcome)
    seen = {t["key"] for t in previous}
    candidates = []
    events = []
    for spec, edit in variations(subject, top, model["weakness"]):
        token = digest(spec)
        if token in seen:
            continue
        seen.add(token)
        base = {"key": token, "parent": top["key"], "change": edit}
        try:
            _, meta = layout(spec)
            f, prior = features(subject, spec, meta, top["action"])
        except ValueError as exc:
            events.append({**base, "status": "rejected", "reason": str(exc)})
            continue
        # Never accept a predicted success as a solved design.
        events.append({**base, "status": "candidate", "projected_hits": f[14]})
        if f[14] > top["parts"] + 1e-6:
            candidates.append(
                {
                    **base,
                    "action": top["action"],
                    "spec": spec,
                    "features": f,
                    "prior": prior,
                }
            )

    def rank(c):
        confidence = max(0, min(1, predict(model["verification"], c)))
        return c["features"][14] - c["prior"] + 0.1 * confidence

    return max(candidates, key=rank, default=None), events


def failure_rules(records, prior=()):
    """Only defer an allocation if it consistently failed across development families."""
    from workshop_form import signals

    obs = {}
    for case in records:
        for t in case["trials"]:
            if t.get("reason") == "timeout":
                continue
            s = signals(t["spec"])
            known = obs.get(t["key"])
            if known and known[1]:
                continue
            obs[t["key"]] = (s, t["status"] == "verified", case["subject"][0])
    result = []
    for name in sorted({k for s, ok, g in obs.values() for k in s}):
        values = sorted({s[name] for s, ok, g in obs.values() if name in s})
        for threshold in values[1:]:
            examples = [
                (k, ok, g)
                for k, (s, ok, g) in obs.items()
                if s.get(name, -1) >= threshold
            ]
            if (
                len(examples) < 3
                or len({g for _, _, g in examples}) < 2
                or any(ok for _, ok, _ in examples)
            ):
                continue
            result.append(
                {
                    "signal": name,
                    "minimum": threshold,
                    "support": [k for k, ok, g in examples],
                    "families": sorted({g for k, ok, g in examples}),
                }
            )
            break
    return {
        "active": result,
        "withdrawn": [
            old
            for old in prior
            if not any(
                r["signal"] == old["signal"] and r["minimum"] == old["minimum"]
                for r in result
            )
        ],
    }


def screen(choices, model):
    from workshop_form import signals

    active = model.get("warnings", {}).get("active", []) if model else []
    if not active:
        return choices
    for c in choices:
        s = signals(c["spec"])
        c["defer"] = [
            r["signal"] for r in active if s.get(r["signal"], -1) >= r["minimum"]
        ]
    return sorted(choices, key=lambda t: bool(t["defer"]))


def import_case(folder):
    # A stopped run can have a completed prefix. Keep only recorded solver attempts.
    case = load(folder / "case.json")
    require(case.get("partition") == "practice", "evaluation observations are locked")
    check(case["subject"])
    require(bool(case.get("trials")), "case has no recorded trials")
    for index, row in enumerate(case["trials"]):
        child = folder / f"trial-{index}"
        require(
            row == load(child / "trial.json") and digest(row["spec"]) == row["key"],
            "trial changed",
        )
        if row["status"] == "verified":
            from hashlib import sha256

            from workshop_form import score

            state = load(child / "state.json")
            report = load(child / "report.json")
            require(
                sha256((child / "candidate.cp").read_bytes()).hexdigest()
                == report["cp_sha256"],
                "CP changed",
            )
            measured = score(case["subject"], report, state)
            require(all(measured[k] == row[k] for k in measured), "score mismatch")
        else:
            require(row["status"] == "unresolved", "unrecognized trial status")
    return case


def train(
    development, out, source, rounds=3, seed=91, timeout=12, resume=None, includes=()
):
    require(0 <= rounds <= 20 and timeout > 0, "invalid training limits")
    out.mkdir(parents=True)
    raw = load(resume / "history.json") if resume else None
    if resume:
        require(
            digest(raw["cases"]) == load(resume / "memory.json")["history_digest"],
            "history changed",
        )
    records = raw["cases"] if raw else []
    require(
        all(t["partition"] == "practice" for t in records),
        "only practice trials may be incorporated",
    )
    known = {signature(t["subject"]) for t in records}
    for folder in includes:
        case = import_case(folder)
        token = signature(case["subject"])
        require(token not in known, "duplicate imported subject")
        records.append(case)
        known.add(token)
    original = len(records)
    model = learn(records) if records else None
    warnings = failure_rules(records) if records else {"active": []}
    for i in range(rounds + 1):
        tasks = (
            [{"subject": s} for s in development]
            if i == 0
            else lesson(records, i, seed)[1]
        )
        for j, task in enumerate(tasks):
            item = trial(
                {**task, "partition": "practice"},
                out / f"cycle-{i}" / f"case-{j}",
                source,
                model,
                4,
                timeout,
                True,
            )
            records.append(item)
        model = learn(records, model)
        warnings = failure_rules(records, warnings["active"])
        save(
            out / f"cycle-{i}/model.json",
            {**model, "warnings": warnings, "weakness": diagnose(records)},
        )
    model = consolidate(records, model)
    supplied = records[original : original + len(development)]
    for label, suffix, initial in [
        ("repair", "check", seed),
        ("local", "local", seed + 637),
    ]:
        model = consolidate_test(
            supplied, model, out / suffix, source, timeout, initial, mode=label
        )
    model["warnings"] = warnings
    model["seen"] = [signature(t["subject"]) for t in records] + [
        c["signature"] for opt in ("repair_checks", "local_checks") for c in model[opt]
    ]
    model["names"] = sorted({t["subject"][1] for t in records})
    model["history_digest"] = digest(records)
    model["training_evidence"] = "simulated"
    save(out / "history.json", {"cases": records, "seed": seed, "rounds": rounds})
    save(out / "memory.json", model)
    return model


def metrics(cases):
    attempts = [t for case in cases for t in case["trials"]]
    winners = [
        case["trials"][case["best"]] for case in cases if case["best"] is not None
    ]

    def avg(values):
        vals = list(values)
        return mean(vals) if vals else None

    return {
        "tasks": len(cases),
        "solved": len(winners),
        "attempts": len(attempts),
        "verified_trials": sum(t["status"] == "verified" for t in attempts),
        "first_witness": avg(c["first_witness"] for c in cases if c["first_witness"]),
        "rejections": dict(
            Counter(x.get("stage", "duplicate") for c in cases for x in c["preflight"])
        ),
        "unresolved": dict(
            Counter(t["stage"] for t in attempts if t["status"] != "verified")
        ),
        "confirmed_yield": avg(
            max(map(outcome, c["trials"]), default=0) for c in cases
        ),
        **{
            key: avg(r[key] for r in winners)
            for key in ("parts", "iou", "utilization", "faces", "creases", "max_layers")
        },
    }


def compare(subjects, model, out, source, budget=3, timeout=12):
    require(type(budget) is int and 1 <= budget <= 12 and timeout > 0, "bad limits")
    seen = set(model["seen"])
    names = set(model["names"])
    for s in subjects:
        token = signature(s)
        require(
            token not in seen and s[1] not in names, "training or duplicate subject"
        )
        seen.add(token)
        names.add(s[1])
    require(bool(subjects), "no evaluation subjects")
    out.mkdir(parents=True)
    # The unguarded arm is diagnostic only, including updates declined on validation.
    unguarded = {
        **model,
        "local": True,
        "repair": True,
        "rules": {k: {"active": True} for k in model["rules"]},
    }
    arms = {"before": None, "unfiltered": unguarded, "after": model}
    save(
        out / "lock.json",
        {
            "model": digest(model),
            "evaluation": subjects,
            "budget": budget,
            "timeout_per_solver": timeout,
        },
    )
    results = {k: [] for k in arms}
    for i, s in enumerate(subjects):
        offset = i % len(arms)
        for k in list(arms)[offset:] + list(arms)[:offset]:
            t = trial(
                {"subject": s, "partition": "evaluation"},
                out / f"case-{i}" / k,
                source,
                arms[k],
                budget,
                timeout,
            )
            results[k].append(t)
    complete = [
        i
        for i in range(len(subjects))
        if all(r[i]["status"] == "verified" for r in results.values())
    ]
    summary = {
        k: {"all": metrics(rows), "paired": metrics([rows[i] for i in complete])}
        for k, rows in results.items()
    }
    save(out / "summary.json", summary)
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("train", "compare", "design"))
    p.add_argument("spec", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--memory", type=Path)
    p.add_argument("--include", type=Path, action="append", default=[])
    p.add_argument("--flat-folder-dir", required=True, type=Path)
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--seed", type=int, default=91)
    p.add_argument("--budget", type=int, default=3)
    p.add_argument("--timeout", type=int, default=12)
    a = p.parse_args()
    require(not a.include or a.mode == "train", "--include is for training only")
    spec = load(a.spec)
    source = verify_flat(a.flat_folder_dir)
    require(
        not a.out.exists() and 1 <= a.budget <= 12 and a.timeout > 0,
        "check output and limits",
    )
    if a.mode == "design":
        trial(
            {"subject": spec, "partition": "practice"},
            a.out,
            source,
            load(a.memory / "memory.json") if a.memory else None,
            a.budget,
            a.timeout,
        )
    elif a.mode == "train":
        split(spec)
        train(
            spec["development"],
            a.out,
            source,
            a.rounds,
            a.seed,
            a.timeout,
            a.memory,
            a.include,
        )
    else:
        require(a.memory, "supply --memory")
        split(spec)
        compare(
            spec["evaluation"],
            load(a.memory / "memory.json"),
            a.out,
            source,
            a.budget,
            a.timeout,
        )


if __name__ == "__main__":
    main()
