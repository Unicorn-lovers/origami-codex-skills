"""Prepare masked fold sequences and summarize voluntary human ratings."""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
from pathlib import Path

from controlled_trial import ARMS, _encode, _targets, _unique

FIELDS = ("beauty", "likeness", "originality", "ease")


def _digest(value):
    return hashlib.sha256(_encode(value)).hexdigest()


def prepare(report):
    """Keep the condition, block, timing and automatic scores off the ballot."""
    _targets(report["targets"])
    targets = {t["id"]: t for t in report["targets"]}
    trials = report["trials"]
    if type(trials) is not int or trials < 1:
        raise ValueError("invalid trial count")
    blocks = {(t, i): {} for t in targets for i in range(1, trials + 1)}
    items = []
    hashes = {}
    for row in report["records"]:
        pair = row["target_id"], row["trial"]
        arm = row["arm"]
        if (
            type(pair[1]) is not int
            or pair not in blocks
            or arm not in set(ARMS)
            or arm in blocks[pair]
        ):
            raise ValueError("invalid or duplicate trial arm")
        code = None
        if row["status"] == "scored":
            code = secrets.token_hex(12)
            body = {"code": code, "target": targets[pair[0]], "steps": row["steps"]}
            hashes[code] = _digest(body)
            items.append({**body, "folded": None, **dict.fromkeys(FIELDS)})
        blocks[pair][arm] = code
    if not items or any(set(b) != set(ARMS) for b in blocks.values()):
        raise ValueError("no scored designs or incomplete report")
    secrets.SystemRandom().shuffle(items)
    key = {
        "salt": secrets.token_hex(16),
        "report_sha256": _digest(report),
        "hashes": hashes,
        "blocks": [
            {"target_id": t, "trial": i, "codes": b} for (t, i), b in blocks.items()
        ],
    }
    ballot = {
        "batch": _digest(key),
        "rater": None,
        "human_confirmed": False,
        "items": items,
    }
    return ballot, key


def _read_ballot(key, ballot):
    if ballot["batch"] != _digest(key) or ballot["human_confirmed"] is not True:
        raise ValueError("wrong ballot batch or unconfirmed human ratings")
    answers = {}
    for item in ballot["items"]:
        code = item["code"]
        body = {k: item[k] for k in ("code", "target", "steps")}
        if code in answers or key["hashes"].get(code) != _digest(body):
            raise ValueError("duplicate code or modified design")
        if set(item) != set(body) | {"folded", *FIELDS}:
            raise ValueError("unexpected ballot fields")
        if item["folded"] is not None and type(item["folded"]) is not bool:
            raise ValueError("folded must be true, false or null")
        for field in FIELDS:
            x = item[field]
            if x is not None and (type(x) is not int or not 1 <= x <= 5):
                raise ValueError("expected 1 to 5 or null")
        if item["ease"] is not None and item["folded"] is not True:
            raise ValueError("ease requires a physical fold")
        answers[code] = item
    return answers


def summarize(key, ballots):
    """Pair within each rater, target and trial separately for each question."""
    raters = {}
    for ballot in ballots:
        name = ballot["rater"]
        if (
            not isinstance(name, str)
            or not name.strip()
            or name.strip().casefold() in raters
        ):
            raise ValueError("missing or duplicate rater alias")
        raters[name.strip().casefold()] = _read_ballot(key, ballot)
    if not raters:
        raise ValueError("no responses")
    total = len(raters) * len(key["blocks"])
    result = {
        "report_sha256": key["report_sha256"],
        "raters": len(raters),
        "blocks": total,
        "ratings": {},
    }
    for field in FIELDS:
        stats = {
            arm: {"n": 0, "unavailable": 0, "unanswered": 0, "not_folded": 0}
            for arm in ARMS
        }
        sums = dict.fromkeys(ARMS, 0)
        paired = dict.fromkeys(ARMS, 0)
        complete = 0
        for answers in raters.values():
            for block in key["blocks"]:
                current = {}
                for arm in ARMS:
                    code = block["codes"][arm]
                    item = answers.get(code, {})
                    value = item.get(field)
                    if code is None:
                        stats[arm]["unavailable"] += 1
                    elif field == "ease" and item.get("folded") is False:
                        stats[arm]["not_folded"] += 1
                    elif value is None:
                        stats[arm]["unanswered"] += 1
                    else:
                        stats[arm]["n"] += 1
                        sums[arm] += value
                        current[arm] = value
                if len(current) == len(ARMS):
                    complete += 1
                    for arm in ARMS:
                        paired[arm] += current[arm]
        for arm, counts in stats.items():
            counts["mean"] = sums[arm] / counts["n"] if counts["n"] else None
            counts["paired_mean"] = paired[arm] / complete if complete else None
        result["ratings"][field] = {
            "complete": complete,
            "incomplete": total - complete,
            "arms": stats,
        }
    return result


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)


def _save(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, allow_nan=False, indent=2)
        f.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    p = modes.add_parser("prepare")
    p.add_argument("report", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p = modes.add_parser("summarize")
    p.add_argument("key", type=Path)
    p.add_argument("answers", type=Path, nargs="+")
    p.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.mode == "prepare":
            ballot, key = prepare(_load(args.report))
            args.out.mkdir(mode=0o700, parents=True)
            _save(args.out / "key.json", key)
            _save(args.out / "ballot.json", ballot)
        else:
            result = summarize(_load(args.key), map(_load, args.answers))
            _save(args.out, result)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
