#!/usr/bin/env python3
"""Synthetic rehearsal. Parameters below are invented for testing, not a paper model."""

from pathlib import Path
import argparse

import discovery as d
from intuition_memory import encode
import touch
from touch_echo import binding, resume

EXAMPLES = Path(__file__).resolve().parents[1] / "assets/examples"
TOUCH = EXAMPLES / "touch"


def sample():
    return (d.load(TOUCH / (name + ".json")) for name in ("plan", "sense", "result"))


def fixtures():
    """Cross three fictional stocks, three turns and two different stop sensations."""
    for i, thickness in enumerate([0.08, 0.10, 0.12]):
        for turn in [42, 63, 86]:
            for stuck in (False, True):
                plan, note, result = sample()
                uid = f"prior-{i}-{turn}-{int(stuck)}"
                plan.update(id=uid, specimen="sheet-" + uid)
                plan["context"].update(
                    stock=["demo-a", "demo-b", "demo-c"][i], thickness_mm=thickness, turn_deg=turn
                )
                # Artificial response law only. The fitted predictor never sees these coefficients.
                held = turn - (6.8 + 0.4 * (i - 1))
                note["held_deg"] = held
                if not stuck:
                    note.update(signs=["lag"], observation="合成例。初めに遅れて動く。", onset_deg=4)
                release = held - 2.5 - 0.9 * i - 3.5 * stuck
                result.update(
                    release_deg=release,
                    later_deg=release - 2 - 0.5 * i - 1.2 * stuck,
                    source="合成した校正例。実紙なし。",
                    observation="合成例。離した後も少し開く。",
                )
                result.pop("unexpected")
                result.pop("reuse")
                yield plan, note, result


def rehearse(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    root = out / "synthetic"
    first = d.run(d.load(EXAMPLES / "discovery-jaw-start.json"))
    report = d.follow(first, d.load(EXAMPLES / "discovery-jaw-reading.json"))
    d.save(report, out / "start")
    for case, pause, result in fixtures():
        touch.start(root, case)
        folder = root / case["id"]
        touch.pause_at(folder, pause)
        touch.finish(folder, result)
    plan, note, result = sample()
    folder = root / plan["id"]
    anchor = binding(report, report["focus"]["new_choice"], plan)
    before = touch.start(root, plan, binding=anchor)
    during = touch.pause_at(folder, note)
    after = touch.finish(folder, result)
    comparison = touch.echo(folder, report)
    (out / "echo.json").write_bytes(encode(comparison) + b"\n")
    new = resume(report, comparison, "later_deg", "from_reading")
    d.save(new, out / "branch")
    touch.review_page(folder, out / "review.html", report)
    summary = touch.audit(root)
    (out / "audit.json").write_bytes(encode(summary) + b"\n")
    return before, during, after, comparison, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    before, during, after, report, audit = rehearse(args.output)
    print("合成例のみ。実紙なし。")
    for record in (before, during):
        print(record["prediction"]["stage"], record["prediction"]["forecasts"]["later_deg"])
    print(after["errors"])
    print(report["tests"])


if __name__ == "__main__":
    main()
