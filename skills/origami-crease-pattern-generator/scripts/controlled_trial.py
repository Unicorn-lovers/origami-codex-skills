"""Compare four explicitly supplied local folding agents on paired outline tasks."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import signal
import subprocess
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

from packet_fold import MAX_STEPS, simulate
from shapely import Polygon, union_all
from shapely.errors import GEOSException

ARMS = "ABCD"
MAX_RESPONSE = 65536


def _digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def _encode(obj):
    return (
        json.dumps(
            obj,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
        + "\n"
    ).encode()


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate key {k}")
        out[k] = v
    return out


def _targets(targets):
    if not isinstance(targets, list) or not targets:
        raise ValueError("expected a nonempty list of outline tasks")
    shapes = {}
    for t in targets:
        if not isinstance(t, dict) or set(t) != {"id", "outline"}:
            raise ValueError("each task needs just id and outline")
        key = t["id"]
        if not isinstance(key, str) or not key.strip() or key in shapes:
            raise ValueError("invalid or duplicate target id")
        ring = t["outline"]
        if (
            not isinstance(ring, list)
            or not 3 <= len(ring) <= 4096
            or any(
                not isinstance(p, list)
                or len(p) != 2
                or any(type(x) not in (int, float) or not -10 <= x <= 10 for x in p)
                for p in ring
            )
        ):
            raise ValueError("invalid outline coordinates")
        shape = Polygon(ring)
        if not shape.is_valid or shape.area <= 1e-10:
            raise ValueError("invalid target polygon")
        if any(shape.equals(other) for other in shapes.values()):
            raise ValueError("duplicate target polygon")
        shapes[key] = shape
    return shapes


def _local(raw, shape):
    """Only the submitted sequence is accepted. Rebuild its CP and union."""
    try:
        answer = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return {"status": "malformed"}
    if not isinstance(answer, dict) or set(answer) != {"steps"}:
        return {"status": "malformed"}
    steps = answer["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        return {"status": "invalid_sequence"}
    try:
        result = simulate(steps, audit=True)
        audit = result["audit"]
        local = audit["interior_vertex_status"]
        if audit["topology_issues"] or not audit["graph_connected"]:
            local = "fail"
        cover = union_all(
            [Polygon(c["polygon"]) for c in result["frames"][-1]["cells"]]
        )
        iou = cover.intersection(shape).area / cover.union(shape).area
        if not math.isfinite(iou):
            raise ValueError("nonfinite IoU")
    except (ValueError, ArithmeticError, GEOSException):
        return {"status": "invalid_sequence"}
    return {
        "status": "scored",
        "steps": steps,
        "cp_sha256": hashlib.sha256(result["cp"].encode()).hexdigest(),
        "local": local,
        "iou": min(1.0, max(0.0, iou)),
    }


def _run(exe, request, seconds):
    """Apply the same wall clock cap to startup and response in each arm."""
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile() as out:
        env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": folder,
            "TMPDIR": folder,
            "PYTHONUTF8": "1",
        }
        start = time.monotonic()
        try:
            proc = subprocess.Popen(
                [str(exe)],
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=subprocess.DEVNULL,
                cwd=folder,
                env=env,
                start_new_session=True,
            )
        except OSError:
            return {
                "status": "launch_failed",
                "elapsed": time.monotonic() - start,
            }, None
        timeout = False
        try:
            proc.communicate(
                input=request, timeout=max(0.0, seconds - (time.monotonic() - start))
            )
        except subprocess.TimeoutExpired:
            timeout = True
        finally:
            # A timed-out adapter may have a local inference worker of its own.
            if os.name == "posix":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            elif proc.poll() is None:
                proc.kill()
            proc.wait()
            if proc.stdin:
                proc.stdin.close()
        row = {"elapsed": time.monotonic() - start, "returncode": proc.returncode}
        if timeout:
            return {**row, "status": "timeout"}, None
        if proc.returncode:
            return {**row, "status": "process_error"}, None
        out.seek(0)
        raw = out.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            return {**row, "status": "oversize"}, None
        if not raw.strip():
            return {**row, "status": "missing"}, None
        return {**row, "response_sha256": hashlib.sha256(raw).hexdigest()}, raw


def _summary(records):
    attempts = len(records)
    scored = [r for r in records if r["status"] == "scored"]
    passes = sum(r["local"] == "pass" for r in scored)
    return {
        "attempts": attempts,
        "statuses": dict(Counter(r["status"] for r in records)),
        "local_counts": dict(Counter(r["local"] for r in scored)),
        "local_pass_per_attempt": passes / attempts,
        "mean_iou_scored": math.fsum(r["iou"] for r in scored) / len(scored)
        if scored
        else None,
    }


def compare(targets, executables, *, trials, seconds):
    """Use one fresh process per attempt. The experimenter supplies offline agents."""
    shapes = _targets(targets)
    if set(executables) != set(ARMS):
        raise ValueError("expected A, B, C and D executables")
    if (
        type(trials) is not int
        or trials <= 0
        or type(seconds) not in (int, float)
        or not math.isfinite(seconds)
        or seconds <= 0
    ):
        raise ValueError("expected positive trials and seconds")
    paths = {}
    hashes = {}
    identical = defaultdict(list)
    for arm in ARMS:
        path = Path(executables[arm])
        if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError(f"{arm} requires an absolute executable file")
        paths[arm] = path.resolve(strict=True)
        hashes[arm] = _digest(paths[arm])
        identical[hashes[arm]].append(arm)

    records = []
    blocks = 0
    paired = []
    for target in targets:
        for trial in range(1, trials + 1):
            request = _encode({"target": target, "trial": trial, "seconds": seconds})
            offset = blocks % len(ARMS)
            order = ARMS[offset:] + ARMS[:offset]
            blocks += 1
            group = {}
            for arm in order:
                path = paths[arm]
                row = {
                    "target_id": target["id"],
                    "trial": trial,
                    "arm": arm,
                    "request_sha256": hashlib.sha256(request).hexdigest(),
                }
                if not path.is_file() or _digest(path) != hashes[arm]:
                    row["status"] = "executable_changed"
                else:
                    run, raw = _run(path, request, seconds)
                    row.update(run)
                    if not path.is_file() or _digest(path) != hashes[arm]:
                        row["status"] = "executable_changed"
                    elif raw is not None:
                        row.update(_local(raw, shapes[target["id"]]))
                records.append(row)
                group[arm] = row
            if all(r["status"] == "scored" for r in group.values()):
                paired.append(group)

    return {
        "targets": targets,
        "trials": trials,
        "seconds": seconds,
        "executable_sha256": hashes,
        "identical_executables": [v for v in identical.values() if len(v) > 1],
        "summary": {
            arm: _summary([r for r in records if r["arm"] == arm]) for arm in ARMS
        },
        "complete_blocks": len(paired),
        "mean_iou_paired": {
            arm: math.fsum(g[arm]["iou"] for g in paired) / len(paired)
            if paired
            else None
            for arm in ARMS
        },
        "records": records,
        "unmeasured": ["human_aesthetics", "originality", "physical_folding"],
        "unverified": [
            "held_out_targets",
            "condition_fidelity",
            "model_independence",
            "internal_compute",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", type=Path)
    for arm in ARMS:
        parser.add_argument("--" + arm, required=True, type=Path)
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument("--trials", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.out.exists():
            raise ValueError("choose a new report path")
        targets = json.loads(
            args.targets.read_text(encoding="utf8"), object_pairs_hook=_unique
        )
        agents = {a: getattr(args, a) for a in ARMS}
        result = compare(targets, agents, trials=args.trials, seconds=args.seconds)
        text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf8") as f:
            f.write(text + "\n")
    except (ValueError, OSError, TypeError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
