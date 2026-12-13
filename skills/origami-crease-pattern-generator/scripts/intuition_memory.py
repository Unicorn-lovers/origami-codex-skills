#!/usr/bin/env python3
"""Freeze a probe, then record its outcome once. Reuse local episodes by conditions."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from intuition_cards import by_id, nonempty, normalize, pair, rank

BASIS = {"paper", "visual", "calculation", "author_report", "synthetic"}
EFFECT = {"improved", "unchanged", "worse", "mixed", "unknown"}
SUPPORT = {"supports_a", "supports_b", "supports_both", "supports_neither", "inconclusive"}


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def seal(path, value):
    data = encode(value)
    with path.open("xb") as stream:
        stream.write(encode({"record": value, "sha256": digest(data)}) + b"\n")
    return value


def unseal(path):
    obj = json.loads(path.read_text(encoding="utf-8"))
    if digest(encode(obj["record"])) != obj["sha256"]:
        raise ValueError("record checksum mismatch")
    return obj["record"]


def files(paths):
    refs = []
    for path in paths:
        path = Path(path)
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"missing or empty evidence {path}")
        h = hashlib.sha256()
        with path.open("rb") as src:
            for chunk in iter(lambda: src.read(65536), b""):
                h.update(chunk)
        refs.append(dict(file=path.name, sha256=h.hexdigest()))
    return refs


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def require(item, fields):
    for k in fields.split():
        if not nonempty(item.get(k)):
            raise ValueError("nonempty text required for " + k)


def context_check(context):
    if not isinstance(context, dict) or not all(nonempty(k) and (
            v is None or nonempty(v) or number(v)) for k, v in context.items()):
        raise ValueError("context must contain strings, finite numbers or null")


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def plan(root, spec, before=()):
    """A new directory reserves a trial ID. No results are accepted at planning time."""
    require(spec, "id observation changed hold watch")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", spec["id"]):
        raise ValueError("use a short ASCII trial ID")
    ctx = spec.get("context")
    context_check(ctx)
    require(ctx, "stage structure")
    allowed = {"id", "observation", "changed", "hold", "watch", "context", "card",
               "alternatives", "expect", "probe", "stop", "metric"}
    if set(spec) - allowed:
        raise ValueError("unexpected plan fields: " + str(sorted(set(spec) - allowed)))
    card = by_id(spec["card"]) if spec.get("card") else {}
    trial = {k: card[k] for k in ("alternatives", "expect", "probe", "stop") if k in card}
    trial.update(spec)
    if card:
        trial["card_sha256"] = digest(encode(card))
        trial["title"] = card["title"]
        trial["origin"] = card["basis"]
    require(trial, "probe stop")
    if not pair(trial.get("alternatives")) or not pair(trial.get("expect")):
        raise ValueError("give two distinct alternatives and two distinct predictions")
    if "metric" in trial:
        m = trial["metric"]
        require(m, "name unit")
        for key in ("a", "b"):
            r = m.get(key)
            if (not isinstance(r, list) or len(r) != 2 or not all(map(number, r))
                    or r[0] > r[1]):
                raise ValueError("expected finite [low,high] per hypothesis")
        if m["a"] == m["b"]:
            raise ValueError("identical intervals do not discriminate")
    trial.update(before=files(before), planned_at=timestamp())
    dest = Path(root) / spec["id"]
    dest.mkdir(parents=True, exist_ok=False)
    return seal(dest / "plan.json", trial)


def metric_support(metric, measurement):
    if measurement is None:
        return "inconclusive"
    if not number(measurement):
        raise ValueError("use a finite measurement or null")
    a, b = [metric[k][0] <= measurement <= metric[k][1] for k in ("a", "b")]
    return {(True, True): "supports_both", (True, False): "supports_a",
            (False, True): "supports_b", (False, False): "supports_neither"}[a, b]


def finish(directory, result, evidence=()):
    directory = Path(directory)
    trial = unseal(directory / "plan.json")
    if trial["id"] != directory.name:
        raise ValueError("trial ID does not match directory")
    require(result, "basis observation effect next source")
    allowed = {"basis", "observation", "effect", "next", "source", "value",
               "outcome", "unexpected", "reuse", "confound"}
    if set(result) - allowed:
        raise ValueError("unexpected result fields: " + str(sorted(set(result) - allowed)))
    if result["basis"] not in BASIS or result["effect"] not in EFFECT:
        raise ValueError("unrecognized evidence basis or design effect")
    if "metric" in trial:
        if "outcome" in result:
            raise ValueError("numeric outcome is computed from value, not entered manually")
        outcome = metric_support(trial["metric"], result.get("value"))
    else:
        if "value" in result or result.get("outcome") not in SUPPORT:
            raise ValueError("a qualitative test needs an explicit outcome")
        outcome = result["outcome"]
    if result.get("confound") is not None:
        require(result, "confound")
        outcome = "inconclusive"
    if "unexpected" in result or "reuse" in result:
        require(result, "unexpected reuse")
    refs = files(evidence)
    if result["basis"] != "synthetic" and not refs:
        raise ValueError("attach a local observation, calculation, or source note")
    record = dict(result, plan_sha256=digest(encode(trial)), evidence=refs, outcome=outcome,
                  finished_at=timestamp())
    return seal(directory / "outcome.json", record)


def conditions(a, b):
    same, different, unknown = [], {}, []
    for k in sorted(a.keys() | b.keys()):
        x, y = a.get(k), b.get(k)
        if any(v is None or (isinstance(v, str) and normalize(v) in
                             ("unknown", "不明", "未確認")) for v in (x, y)):
            unknown.append(k)
        elif x == y:
            same.append(k)
        else:
            different[k] = {"then": x, "now": y}
    return dict(same=same, different=different, unknown=unknown)


def recall(root, query, context, limit=3):
    context_check(context)
    if not nonempty(query) or not 1 <= limit <= 10 or not Path(root).is_dir():
        raise ValueError("provide an existing memory directory, query and limit 1..10")
    data, docs, warnings = {}, {}, []
    for path in sorted(Path(root).glob("*/plan.json")):
        key = path.parent.name
        try:
            trial = unseal(path)
            if trial["id"] != key:
                raise ValueError("trial ID mismatch")
            done = path.with_name("outcome.json")
            if not done.is_file():
                warnings.append(f"{key}: not_run / no outcome")
                continue
            record = unseal(done)
            if record["plan_sha256"] != digest(encode(trial)):
                raise ValueError("outcome belongs to another plan")
            diff = conditions(trial["context"], context)
            primary = " ".join([trial["observation"], trial.get("title", ""), trial["changed"],
                                trial.get("card") or "", record["observation"],
                                record.get("unexpected", ""), record.get("reuse", "")])
            effect = {"improved": "改善", "unchanged": "変化なし", "worse": "失敗 悪化",
                      "mixed": "一部改善 副作用", "unknown": "不明"}[record["effect"]]
            docs[key] = (primary, " ".join([*trial["alternatives"], trial["probe"],
                                            trial["hold"], trial["watch"], record["next"],
                                            record["effect"], effect, record["outcome"],
                                            *map(str, trial["context"].values())]))
            data[key] = (trial, record, diff)
        except (ValueError, KeyError, OSError, TypeError, AttributeError) as exc:
            warnings.append(f"{key}: {exc}")
    groups = {"matched": [], "contrast": [], "incomplete": [], "synthetic": []}
    seen = {}
    for score, key in rank(query, docs):
        t, r, d = data[key]
        group = ("synthetic" if r["basis"] == "synthetic" else "contrast" if d["different"]
                 else "incomplete" if d["unknown"] else "matched")
        overlaps = set()
        for ref in r["evidence"]:
            h = ref["sha256"]
            if h in seen:
                overlaps.add(seen[h])
            else:
                seen[h] = key
        if overlaps:
            warnings.append(f"{key}: shared evidence with {', '.join(sorted(overlaps))}")
        entry = dict(id=key, relevance=score, card=t.get("card"), context=t["context"],
                     conditions=d, before=t["observation"], change=t["changed"], probe=t["probe"],
                     hold=t["hold"], watch=t["watch"],
                     alternatives=t["alternatives"], expect=t["expect"], stop=t["stop"],
                     metric=t.get("metric"), result=r)
        groups[group].append(entry)
    # Keep a counterexample visible when the first page would consist of improvements.
    for group, rows in groups.items():
        rows.sort(key=lambda e: (-len(e["conditions"]["same"]), -e["relevance"], e["id"]))
        if len(rows) > limit > 1 and all(e["result"]["effect"] == "improved" for e in rows[:limit]):
            other = next((e for e in rows[limit:] if e["result"]["effect"] != "improved"), None)
            if other:
                rows[limit-1] = other
        groups[group] = rows[:limit]
    return dict(groups=groups, warnings=warnings, completed=len(data),
                scope="一致は入力した条件のみ。basis ごとに読む。計算と実紙を合算しない。"
                      "共通資料は独立反復に数えず、仮説の支持と造形の改善を分ける。")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="cmd", required=True)
    for cmd in ("plan", "finish"):
        task = commands.add_parser(cmd)
        task.add_argument("directory", type=Path, help="memory root for plan, trial directory for finish")
        task.add_argument("json", type=Path)
        task.add_argument("--file", type=Path, action="append", default=[],
                          help="repeat to hash local evidence, leaving the original in place")
    args = p.parse_args()
    try:
        value = json.loads(args.json.read_text(encoding="utf-8"))
        action = plan if args.cmd == "plan" else finish
        print(json.dumps(action(args.directory, value, args.file), ensure_ascii=False, indent=2))
    except (TypeError, KeyError, AttributeError, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
