"""Generate and audit anonymous, one-view paired comparisons entirely offline."""

from __future__ import annotations

import json
import secrets
from collections import Counter, defaultdict
from hashlib import sha256
from html import escape
from itertools import product

from aesthetic import ASSETS, QUESTIONS, check, compare, digest

DIMS = ("beauty", "natural")
CHOICES = {"left": "左", "right": "右", "tie": "同じ", "unknown": "分からない"}
FORMAT = "origami.blind.forms.1"


def read(path):
    """Reject ambiguous JSON fields, including two choices for one item."""

    def distinct(pairs):
        obj = dict(pairs)
        check(len(obj) == len(pairs), "duplicate JSON key")
        return obj

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=distinct)


def figures(pair, view):
    """Render only the two visible drawings. No part, source, view or variant names."""
    outline = "outline" in pair
    tag = "polygon" if outline else "polyline"
    parts = {
        k: [pair["outline"][k][view]] if outline else list(pair[k][view].values())
        for k in ("a", "b")
    }
    centers, scales = {}, []
    for k, paths in parts.items():
        centers[k] = []
        for length, axis in zip((390, 280), zip(*(p for path in paths for p in path))):
            lo, hi = min(axis), max(axis)
            centers[k].append((lo + hi) / 2)
            if hi > lo:
                scales.append(length / (hi - lo))
    scale = min(scales)
    images = {}
    for k, paths in parts.items():
        cx, cy = centers[k]
        paths_svg = []
        for path in paths:
            points = " ".join(
                f"{220 + (x - cx) * scale:.6f},{160 - (y - cy) * scale:.6f}"
                for x, y in path
            )
            paths_svg.append(f'<{tag} points="{points}"/>')
        images[k] = "".join(sorted(paths_svg))
    return images


def render(template, images, subject, ticket, left):
    fields = []
    for dim in DIMS:
        labels = "".join(
            f'<label><input type="radio" required name="{dim}" value="{code}">{label}</label>'
            for code, label in CHOICES.items()
        )
        fields.append(
            f"<fieldset><legend>{escape(QUESTIONS[dim])}</legend><div>{labels}</div></fieldset>"
        )
    svgs = []
    for label, k in zip(("左", "右"), (left, "a" if left == "b" else "b")):
        svgs.append(
            f'<figure><figcaption>{label}</figcaption><svg viewBox="0 0 440 320" aria-label="{label}の案">{images[k]}</svg></figure>'
        )
    caption = "題材は「" + escape(subject) + "」です。" if subject else ""
    stamp = digest([ticket, svgs, fields, caption])
    return stamp, (
        template.replace("@@ticket@@", ticket)
        .replace("@@stamp@@", stamp)
        .replace("@@fields@@", "".join(fields))
        .replace("@@figures@@", "".join(svgs))
        .replace("@@caption@@", caption)
    ).encode("utf-8")


def assignments(pairs, blocks, caption, nonce):
    check(isinstance(pairs, list) and pairs, "supply at least one comparison")
    check(
        type(blocks) is int and blocks > 0 and type(caption) is bool,
        "invalid block settings",
    )
    check(isinstance(nonce, str) and len(nonce) == 64, "invalid randomization key")
    template = (ASSETS / "blind.html").read_text(encoding="utf-8")
    labels = ["blind", "named"] if caption else ["blind"]
    known = set()
    slots = {}
    for index, pair in enumerate(pairs):
        report = compare(pair)
        check(not caption or "subject" in pair, "named presentations require a subject")
        check(report["pair_sha256"] not in known, "duplicate pair")
        known.add(report["pair_sha256"])
        for view in sorted(pair["a"]):
            images = figures(pair, view)
            check(
                not report["same_drawing"][view] and images["a"] != images["b"],
                "drawings coincide",
            )
            for block, label, left in product(range(blocks), labels, ("a", "b")):
                slot = {
                    "block": block,
                    "pair": index,
                    "view": view,
                    "condition": label,
                    "left": left,
                }
                ticket = digest([nonce, slot])[:32]
                check(ticket not in slots, "ticket collision")
                title = pair["subject"] if label == "named" else None
                slot["stamp"], html = render(template, images, title, ticket, left)
                slots[ticket] = (slot, html)
    return slots


def prepare(pairs, out, blocks=1, caption=False):
    """Random ticket order within each complete block. Do not store participant identities."""
    config = {
        "pairs": pairs,
        "blocks": blocks,
        "caption": caption,
        "nonce": secrets.token_hex(32),
    }
    slots = assignments(**config)
    order = sorted(slots, key=lambda t: (slots[t][0]["block"], t))
    manifest = {
        "format": FORMAT,
        "config": config,
        "forms": {k: sha256(slots[k][1]).hexdigest() for k in order},
        "order": order,
    }
    commitment = digest(manifest)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    forms = out / "forms"
    forms.mkdir()
    for ticket in order:
        (forms / f"{ticket}.html").write_bytes(slots[ticket][1])
    (out / "private.json").write_text(
        json.dumps(
            {"sha256": commitment, "manifest": manifest},
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return {"forms": len(slots), "blocks": blocks, "sha256": commitment}


def verify(root, expected=None):
    envelope = read(root / "private.json")
    check(
        isinstance(envelope, dict) and set(envelope) == {"manifest", "sha256"},
        "invalid manifest",
    )
    m = envelope["manifest"]
    actual = digest(m)
    check(
        envelope["sha256"] == actual and (expected is None or expected == actual),
        "manifest changed",
    )
    check(isinstance(m, dict) and m.get("format") == FORMAT, "unknown format")
    cfg = m.get("config")
    check(
        isinstance(cfg, dict) and set(cfg) == {"pairs", "blocks", "caption", "nonce"},
        "invalid config",
    )
    slots = assignments(**cfg)
    order = sorted(slots, key=lambda t: (slots[t][0]["block"], t))
    check(m.get("order") == order, "allocation order changed")
    forms = root / "forms"
    check(
        {f.name for f in forms.iterdir()} == {f"{k}.html" for k in slots},
        "missing or extra form",
    )
    hashes = {k: sha256(content).hexdigest() for k, (_, content) in slots.items()}
    check(m.get("forms") == hashes, "rendered cards differ from manifest")
    for k, (_, content) in slots.items():
        path = forms / f"{k}.html"
        check(
            path.is_file() and not path.is_symlink() and path.read_bytes() == content,
            "modified form",
        )
    return cfg, {k: s for k, (s, _) in slots.items()}, actual


def admissible(row, stamp):
    return (
        set(row) == {"format", "ticket", "stamp", "basis", "answers"}
        and row["stamp"] == stamp
        and row["format"] == "origami.blind.vote.1"
        and row["basis"] == "self_report"
        and isinstance(row["answers"], dict)
        and set(row["answers"]) == set(DIMS)
        and all(isinstance(v, str) and v in CHOICES for v in row["answers"].values())
    )


def classify(paths, slots):
    errors = Counter()
    groups = defaultdict(list)
    for path in paths:
        try:
            row = read(path)
        except (ValueError, OSError, RecursionError):
            errors["unreadable"] += 1
            continue
        ticket = row.get("ticket") if isinstance(row, dict) else None
        if not isinstance(ticket, str) or ticket not in slots:
            errors["unknown_ticket"] += 1
            continue
        groups[ticket].append(row)
    accepted = {}
    status = {}
    for ticket in slots:
        rows = groups[ticket]
        if not rows:
            status[ticket] = "missing"
        elif len(rows) > 1:
            status[ticket] = "duplicate"
            errors["duplicate"] += len(rows)
        elif not admissible(rows[0], slots[ticket]["stamp"]):
            status[ticket] = "invalid"
            errors["invalid"] += 1
        else:
            status[ticket] = "usable"
            accepted[ticket] = rows[0]["answers"]
    return accepted, status, errors


def tally(rows):
    counts = {d: {"a": 0, "b": 0, "tie": 0, "unknown": 0} for d in DIMS}
    for left, answers in rows:
        decode = {
            "left": left,
            "right": "a" if left == "b" else "b",
            "tie": "tie",
            "unknown": "unknown",
        }
        for d in DIMS:
            counts[d][decode[answers[d]]] += 1
    return counts


def audit(root, paths, expected=None):
    cfg, slots, actual = verify(root, expected)
    accepted, status, errors = classify(paths, slots)
    grouped = defaultdict(list)
    for ticket, slot in slots.items():
        grouped[slot["pair"], slot["view"]].append(ticket)
    summaries = []
    for (index, view), tickets in grouped.items():
        incomplete = {slots[t]["block"] for t in tickets if t not in accepted}
        complete = cfg["blocks"] - len(incomplete)
        cells = []
        for condition in ("blind", "named") if cfg["caption"] else ("blind",):
            members = [t for t in tickets if slots[t]["condition"] == condition]
            usable = [t for t in members if t in accepted]
            matched = [t for t in usable if slots[t]["block"] not in incomplete]
            by_side = {}
            for side in ("a", "b"):
                keys = [t for t in members if slots[t]["left"] == side]
                by_side[side] = {
                    "assigned": len(keys),
                    "returns": Counter(status[t] for t in keys),
                    "choices": tally(
                        (side, accepted[t]) for t in keys if t in accepted
                    ),
                }
            cells.append(
                {
                    "condition": condition,
                    "by_left": by_side,
                    "usable": len(usable),
                    "all_valid": tally((slots[t]["left"], accepted[t]) for t in usable),
                    "balanced": tally((slots[t]["left"], accepted[t]) for t in matched)
                    if matched
                    else None,
                }
            )
        summaries.append(
            {
                "pair_sha256": digest(cfg["pairs"][index]),
                "view": view,
                "complete_blocks": complete,
                "incomplete_blocks": len(incomplete),
                "conditions": cells,
            }
        )
    return {
        "sha256": actual,
        "external_match": expected is not None,
        "forms": len(slots),
        "files": len(paths),
        "rejected_files": errors,
        "tickets": Counter(status.values()),
        "complete": not errors and len(slots) == len(accepted),
        "by_pair_view": summaries,
    }
