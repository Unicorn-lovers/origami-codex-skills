#!/usr/bin/env python3
"""Compare declared origami design hypotheses. No geometry or recognition inference."""
import argparse
import itertools
import json
import re
from pathlib import Path

MAX_OPTIONS = 10
MAX_BYTES = 65536
DETAIL_LIMIT = 16


def check(ok, field):
    if not ok:
        raise ValueError("invalid " + field)


def name(value):
    check(isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", value), "ID")


def description(value):
    check(isinstance(value, str) and value.strip() and value.isprintable() and len(value) <= 300,
          "description or evidence ID")


def fields(obj, required, optional=()):
    check(isinstance(obj, dict) and set(required) <= obj.keys() <= set(required) | set(optional),
          "fields (required: " + ", ".join(required) + ")")


def ids(values, pool, label, empty=False):
    check(isinstance(values, list) and (values or empty) and
          all(isinstance(v, str) and v in pool for v in values) and len(set(values)) == len(values),
          label)
    return frozenset(values)


def validate(spec):
    fields(spec, ("subject", "budgets", "cues", "protect", "prefer", "contrasts", "options"))
    description(spec["subject"])
    for key, limit in (("budgets", 8), ("cues", 20), ("contrasts", 6), ("options", MAX_OPTIONS)):
        table = spec[key]
        check(isinstance(table, dict) and 1 <= len(table) <= limit, key)
        for key_id in table:
            name(key_id)
    for value in spec["budgets"].values():
        check(type(value) is int and 0 <= value <= 1000000, "budget")
    cues, options = spec["cues"], spec["options"]
    for value in cues.values():
        description(value)
    protected = ids(spec["protect"], cues, "protect")
    preferred = ids(spec["prefer"], cues, "prefer", empty=True)
    check(protected.isdisjoint(preferred), "overlapping protect and prefer")
    for key, groups in spec["contrasts"].items():
        check(isinstance(groups, list) and 1 <= len(groups) <= 6, "contrasts." + key)
        sets = [ids(group, cues, "contrasts." + key) for group in groups]
        check(len(set(sets)) == len(sets), "duplicate contrast sets")
    conflicts = set()
    for key, opt in options.items():
        fields(opt, ("plan", "gives", "uses", "complexity"), ("conflicts", "evidence"))
        description(opt["plan"])
        gives = ids(opt["gives"], cues, key + ".gives")
        uses = opt["uses"]
        check(isinstance(uses, dict) and uses.keys() == spec["budgets"].keys(), key + ".uses")
        for value in [opt["complexity"], *uses.values()]:
            check(type(value) is int and 0 <= value <= 1000000, "use or complexity")
        for other in ids(opt.get("conflicts", []), options, "conflicts", empty=True):
            check(other != key, "self conflict")
            conflicts.add(tuple(sorted((key, other))))
        evidence = opt.get("evidence", {})
        check(isinstance(evidence, dict) and evidence.keys() <= gives, "evidence")
        for ref in evidence.values():
            description(ref)
    return sorted(conflicts)


def compare(spec):
    conflicts = validate(spec)
    opts, budgets = spec["options"], spec["budgets"]
    protected, preferred = set(spec["protect"]), set(spec["prefer"])
    contrasts = spec["contrasts"]

    def evaluate(keys):
        cues = set().union(*(opts[k]["gives"] for k in keys))
        used = {r: sum(opts[k]["uses"][r] for k in keys) for r in budgets}
        over = {r: used[r] - b for r, b in budgets.items() if used[r] > b}
        clashes = [[a, b] for a, b in conflicts if a in keys and b in keys]
        missing = {}
        for rival, groups in contrasts.items():
            gaps = [sorted(set(group) - cues) for group in groups]
            if all(gaps):
                missing[rival] = gaps
        return dict(chosen=list(keys), cues=sorted(cues), preferred=sorted(cues & preferred),
                    complexity=sum(opts[k]["complexity"] for k in keys), used=used,
                    missing_protected=sorted(protected - cues), missing_contrasts=missing,
                    over=over, conflicts=clashes)

    def eligible(row):
        return not any(row[k] for k in ("missing_protected", "missing_contrasts", "over", "conflicts"))

    def details(row):
        keys, cues = row["chosen"], set(row["cues"])
        witnesses = {r: [g for g in groups if set(g) <= cues] for r, groups in contrasts.items()}
        remove = {}
        for key in keys:
            other = evaluate([k for k in keys if k != key])
            remove[key] = dict(lost=sorted(cues - set(other["cues"])),
                               missing_protected=other["missing_protected"],
                               missing_contrasts=other["missing_contrasts"],
                               freed=opts[key]["uses"], saved=opts[key]["complexity"])
        hide = {c: [r for r, groups in witnesses.items() if groups and all(c in g for g in groups)]
                for c in sorted(cues)}
        blocked, available = {}, {}
        for key in sorted(opts.keys() - set(keys)):
            trial = evaluate(keys + [key])
            if trial["over"] or trial["conflicts"]:
                blocked[key] = dict(over=trial["over"], conflicts=trial["conflicts"])
            else:
                available[key] = dict(gained=sorted(set(trial["cues"]) - cues),
                                      added_complexity=opts[key]["complexity"])
        refs = {k: opts[k].get("evidence", {}) for k in keys}
        return dict(chosen=keys, witnesses=witnesses, remove_option=remove,
                    lost_contrasts_if_hidden=hide, blocked_additions=blocked,
                    available_additions=available, omitted_cues=sorted(spec["cues"].keys() - cues),
                    references=refs, missing_evidence=sorted(cues.difference(*refs.values())))

    rows = [evaluate(combo) for n in range(len(opts) + 1)
            for combo in itertools.combinations(sorted(opts), n)]
    valid = [row for row in rows if eligible(row)]
    # Group equivalent objective values without discarding distinct paper allocations.
    def objective(row):
        return row["complexity"], frozenset(row["preferred"])

    objectives = {objective(row) for row in valid}
    frontier = {(cost, cues) for cost, cues in objectives
                if not any(other <= cost and more >= cues and (other < cost or more > cues)
                           for other, more in objectives)}
    selected = sorted((r for r in valid if objective(r) in frontier),
                      key=lambda r: (r["complexity"], r["chosen"]))
    nearest = None
    if not valid:
        # Diagnose failures while respecting paper limits. The empty set always fits.
        nearest = min((r for r in rows if not r["over"] and not r["conflicts"]),
                      key=lambda r: (len(r["missing_protected"]), len(r["missing_contrasts"]),
                                     r["complexity"], r["chosen"]))
    return dict(status="hypotheses_only", subject=spec["subject"],
                recognition="unknown", foldability="unknown",
                examined=len(rows), eligible=len(valid), frontier=selected,
                details=[details(r) for r in selected[:DETAIL_LIMIT]],
                details_omitted=max(0, len(selected) - DETAIL_LIMIT),
                diagnostic=nearest, diagnostic_details=details(nearest) if nearest else None)


def brief(result):
    lines = [result["subject"] + "（設計仮説。見分けやすさ・折り可能性は未検証）",
             f'全 {result["examined"]} 通り、仮定に合う案 {result["eligible"]}、'
             f'非劣解 {len(result["frontier"])}']
    for row in result["frontier"]:
        lines.append(f'{"+".join(row["chosen"])}  複雑さ {row["complexity"]}  '
                     f'重視した特徴 {", ".join(row["preferred"]) or "なし"}')
    if result["diagnostic"]:
        row = result["diagnostic"]
        lines.append(f'紙の制約内での不足例 {row["chosen"]}  保護 {row["missing_protected"]}  '
                     f'比較対象ごとの不足 {row["missing_contrasts"]}')
    return "\n".join(lines)


def unique_object(pairs):
    check(len(dict(pairs)) == len(pairs), "duplicate JSON key")
    return dict(pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--brief", action="store_true")
    args = parser.parse_args()
    try:
        check(args.input.is_file(), "input file")
        with args.input.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        check(len(raw) <= MAX_BYTES, "input size")
        result = compare(json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object))
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(brief(result) if args.brief else json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
