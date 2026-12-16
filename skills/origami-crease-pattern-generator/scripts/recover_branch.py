"""Retry disconnected shoulder strips on a frozen flat CP, outside the design budget."""

import argparse
import json
from itertools import islice, product, zip_longest
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from articulate import _arch, _source, source_cache
from create_origami import FAILURES, aim
from creative_design import load, save
from fan_motion import replay
from field_design import EPS, require
from limb_plan import requests
from shoulder import _connections, finish, plan


def _threshold(row, connected):
    """For this normal only, deeper strips admit a superset of material edges."""
    low, high = row["depth"], row["clearance"] - 2 * EPS

    def reaches(depth):
        return connected(dict(row, offset=row["offset"] + row["depth"] - depth))

    if high <= low or not reaches(high):
        return None
    for _ in range(24):
        mid = (low + high) / 2
        if reaches(mid):
            high = mid
        else:
            low = mid
    return high


def _repairs(source, brief, groups, alternate=False):
    f, parts, anchors, _ = source
    connected = _connections(f, parts)
    arch = brief["arch"]
    arches = [arch]
    panels = [None]
    if not brief.get("lock_axis"):
        arches.append(["y" if arch[0] == "x" else "x", *arch[1:]])
        if arch[2:] in ([], [1]):
            panels.extend(map(list, product((0.24, 0.33, 0.40, 0.44), repeat=2)))
            for width in (0.24, 0.16, 0.19, 0.33):
                panels.extend(([width, 0], [0, width]))

    seen = set()
    for turn, widths in product(arches, panels):
        try:
            spine = _arch(anchors, parts, turn, widths)
        except ValueError:
            continue
        for slack in (0.05, 0.25, 0.65):
            current = groups
            changes = []
            # Replan descendants after each move. If a child cannot reach
            # the next pleat, enlarge its parent before solving the child.
            for _ in range(2 * len(groups)):
                try:
                    strips = plan(anchors, parts, current, brief["profile"], spine)
                except ValueError:
                    break
                blocked = next((s for s in reversed(strips) if not connected(s)), None)
                if blocked is None:
                    key = tuple(g.get("clearance_fraction") for g in current)
                    if (changes or alternate) and key not in seen:
                        seen.add(key)
                        yield (
                            current,
                            {"arch": turn, "panels": widths, "changes": changes},
                        )
                    break
                threshold = _threshold(blocked, connected)
                row = blocked
                if threshold is None:
                    if not blocked["parent"]:
                        break
                    row = next(s for s in strips if s["id"] == blocked["parent"])
                low = threshold if threshold is not None else row["depth"]
                fraction = (low + slack * (row["clearance"] - low)) / row["clearance"]
                name = row["id"]
                if any(g["id"] == name and "depth" in g for g in groups):
                    break
                changes.append(
                    {
                        "id": name,
                        "blocked": blocked["id"],
                        "depth": row["depth"],
                        "clearance": row["clearance"],
                        "graph_threshold": threshold,
                        "fraction": fraction,
                    }
                )
                current = [
                    dict(g, clearance_fraction=fraction) if g["id"] == name else g
                    for g in current
                ]


def _proposals(source, brief, groups, explicit):
    variants = [groups]
    if not explicit:
        rooted = [dict(g, root_carrier=True) for g in groups]
        variants.append(rooted)
        # The planner sorts by size, preserving input order on ties.
        if len({len(g["tips"]) for g in groups}) < len(groups):
            variants.extend((groups[::-1], rooted[::-1]))
    # Share a bounded number of mesh attempts across independent layouts.
    searches = [_repairs(source, brief, v, v != groups) for v in variants]
    for batch in zip_longest(*searches):
        yield from (pair for pair in batch if pair is not None)


def _groups(rows):
    return {frozenset(row) for row in rows}


@source_cache()
def recover(trial, out):
    trial, out = Path(trial).resolve(), Path(out).resolve()
    require(
        not out.exists() and trial not in out.parents,
        "need a new output outside the trial",
    )
    old = load(trial / "trial.json")
    require(
        old.get("status") == "verified" and old.get("flat") == "verified",
        "need a verified source trial",
    )
    brief = load(trial.parent / "brief.json")
    item = load(trial / "plan.json")
    explicit = brief.get("shoulders") or item.get("shoulders")
    groups = explicit or requests(brief)
    expected = _groups(g["tips"] for g in requests(brief))
    require(
        brief.get("arch") and expected == _groups(g["tips"] for g in groups),
        "need the full branch request and body arch",
    )
    require(_groups(old["completed_groups"]) < expected, "no missing branch")
    source = _source(trial)
    digest = source[3]
    require(
        old["cp_sha256"] == load(trial / "order.json")["cp_sha256"] == digest
        and old["max_layers"] == load(trial / "report.json")["layers"]["max_layers"]
        and old["completed_groups"]
        == [r["tips"] for r in load(trial / "finish.json").get("branches", [])]
        and all(old[k] == v for k, v in item.items()),
        "trial and flat design differ",
    )
    target = aim(trial, brief["profile"], None, brief.get("z_gt"))
    failures = []
    for revised, proposal in islice(_proposals(source, brief, groups, explicit), 6):
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as temp:
            dest = Path(temp) / "trial"
            base = dest / "base" if (trial / "base").is_dir() else dest
            base.mkdir(parents=True)
            for folder in {dest, base}:
                src = trial / folder.relative_to(dest)
                for name in ("candidate.cp", "state.json", "report.json", "state.fold"):
                    if name != "state.fold" or (src / name).is_file():
                        copyfile(src / name, folder / name)
            try:
                result = finish(
                    dest, dict(brief, profile=target, shoulders=revised), joint=True
                )
                pose = result["pose"]
                completed = [r["tips"] for r in result["branches"]]
                require(
                    pose["arch"]
                    and pose["body_turns"]
                    and _groups(completed) == expected,
                    "incomplete branch or arch",
                )
                proof = replay(dest, base, item["first"])
                require(
                    proof["cp_sha256"] == digest
                    and proof["motion"] == "continuous_model",
                    "replay differs",
                )
            except FAILURES as exc:
                failures.append(str(exc))
                continue
            peak = max(
                t["closed"]["peak"] for t in proof["fan_passes"] + proof["packet_turns"]
            )
            row = dict(
                old,
                shoulders=revised,
                completed_groups=completed,
                arch=pose["arch"],
                spine=pose["body_turns"],
                motion=proof["motion"],
                frames=proof["frames"],
                intermediate_peak=peak,
                max_distance_error=proof["max_distance_error"],
            )
            report = {
                "outside_budget": True,
                "cp_sha256": digest,
                "proposal": proposal,
                "failed_attempts": failures,
                "previous_groups": old["completed_groups"],
                "completed_groups": completed,
                "arch": pose["arch"],
                "body_panels": pose.get("body_panels"),
                "closed_peak": max(peak, old["max_layers"]),
                "max_distance_error": proof["max_distance_error"],
                "frames": proof["frames"],
                "motion": proof["motion"],
                "physical": "unknown",
                "aesthetic": "unknown",
            }
            save(dest / "plan.json", dict(item, shoulders=revised))
            save(dest / "trial.json", row)
            save(dest / "finish.json", result)
            save(dest / "recovery.json", report)
            require(not out.exists(), "output already exists")
            dest.rename(out)
            return report
    raise ValueError(f"no verified strip repair ({len(failures)} replay candidates)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(recover(args.trial, args.out), ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))
