"""Conservative continuous sweeps from a verified flat base to its static pose."""

import argparse
import hashlib
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from articulate import _arch, _joints, _source, articulate
from creative_design import load, save
from field_design import require
from shoulder import check

TOL = 1e-6


def _bounds(a, b, sweep):
    """Range of a cos(t) + b sin(t) over [0,sweep], with 0 < sweep < pi."""
    end = a * math.cos(sweep) + b * math.sin(sweep)
    t = np.arctan2(b, a) % math.pi
    v = np.where(t < sweep, a * np.cos(t) + b * np.sin(t), a)
    return np.minimum(np.minimum(a, end), v), np.maximum(np.maximum(a, end), v)


def _paper(model, f):
    uv = np.array(model["file_frames"][0]["vertices_coords"])
    p = np.array(f["V"])
    q = np.array(f["Vf"])
    xyz = np.full((len(uv), 3), np.nan)
    transforms = {}
    for face, j in zip(
        model["faces_vertices"], model["articulate:source_faces"], strict=True
    ):
        if j not in transforms:
            indices = f["FV"][j]
            t, _, rank, _ = np.linalg.lstsq(
                np.c_[p[indices], np.ones(len(indices))], q[indices], rcond=None
            )
            require(
                rank == 3 and np.max(abs(t[:2].T @ t[:2] - np.eye(2))) < TOL,
                "invalid material chart",
            )
            transforms[j] = t
        m = np.c_[uv[face], np.ones(len(face))] @ transforms[j]
        require(
            np.all(~np.isfinite(xyz[face, :2]) | (abs(xyz[face, :2] - m) < TOL)),
            "broken material seam",
        )
        xyz[face, :2] = m
        xyz[face, 2] = 0
    require(np.all(np.isfinite(xyz)), "orphan vertex")
    return xyz


def _operations(parts, anchors, summary):
    bends = summary.get("resolved", summary["profile"])
    joints = list(_joints(parts, bends))
    commands = [
        (k, delta)
        for k in sorted(bends, key=lambda k: (bool(parts[k].get("parent")), k))
        for _, delta in bends[k]
    ]
    for (name, delta), (i, s, d, lo, hi, _, _) in reversed(
        list(zip(commands, joints, strict=True))
    ):
        yield name, i, s, d, lo, hi, s * delta
    for row in summary.get("branches", []):
        yield (
            row["id"],
            row["normal"],
            1,
            row["offset"],
            -math.inf,
            math.inf,
            row["degrees"],
            row.get("root_bounds"),
        )
    arch = summary["arch"]
    spine = _arch(anchors, parts, arch, summary.get("body_panels"))
    for i, s, d, _ in spine:
        yield (
            None,
            i,
            s,
            d,
            -math.inf,
            math.inf,
            s * arch[1] / sum(row[1] == s for row in spine),
        )


def _trace(start, faces, ops, frames, steps):
    # A face that spans a tangent boundary must not be torn away by
    # a vertex mask. Confirm the whole fixed/moving seam is on the line.
    width = max(map(len, faces))
    indices = np.array([face + [face[0]] * (width - len(face)) for face in faces])
    xyz = start.copy()
    for name, axis, s, d, lo, hi, turn, *bounds in ops:
        # A diagonal shoulder uses an orthonormal basis in the flat plane.
        # Test the entire sweep in this frame, then return to material axes.
        if isinstance(axis, list):
            x, y = axis
            basis = np.array([[x, y], [-y, x]])
            i, t = 0, 1
            reference = start[:, :2]
            if bounds and bounds[0] is not None:
                # Use root ownership for membership only. The displacement
                # and separation tests below use each actual posed vertex.
                box = bounds[0]
                reference = np.clip(reference, box[:2], box[2:])
            original = reference @ basis.T
            xyz[:, :2] = xyz[:, :2] @ basis.T
        else:
            i, t = axis, 1 - axis
            original = start
        active = (
            (s * (original[:, i] - d) > TOL)
            & (lo - TOL <= original[:, t])
            & (original[:, t] <= hi + TOL)
        )
        move = active[indices].any(axis=1)
        u, v = indices[move], indices[~move]
        ids = np.unique(u)
        seam = np.intersect1d(ids, v)
        require(
            len(seam) >= 2
            and max(abs(xyz[seam, i] - d)) < TOL
            and max(abs(xyz[seam, 2])) < TOL,
            "open or displaced hinge",
        )
        # Carry all previously folded descendants. Bound all angles of the
        # rigid sweep; touching boundary planes and stacked faces are allowed.
        angle = math.radians(abs(turn))
        require(0 < angle < math.pi, "turn outside supported interval")
        sign = math.copysign(1, turn)
        low, high = xyz.copy(), xyz.copy()
        dx = xyz[ids, i] - d
        z = xyz[ids, 2]
        mn, mx = _bounds(dx, -sign * z, angle)
        low[ids, i], high[ids, i] = d + mn, d + mx
        low[ids, 2], high[ids, 2] = _bounds(z, sign * dx, angle)
        a, b = low[u].min(axis=1), high[u].max(axis=1)
        c, e = xyz[v].min(axis=1), xyz[v].max(axis=1)
        separate = (b[:, None, :] <= c + TOL) | (e <= a[:, None, :] + TOL)
        spread = np.maximum(b[:, None, :], e) - np.minimum(a[:, None, :], c)
        ok = (separate & (spread > 2 * TOL)).any(axis=2)
        if not np.all(ok):
            j, k = np.argwhere(~ok)[0]
            raise ValueError(
                f"unseparated panels {np.flatnonzero(move)[j]}, {np.flatnonzero(~move)[k]} at turn {len(steps) + 1}"
            )
        cs, sn = math.cos(angle), sign * math.sin(angle)
        xyz[ids, i] = d + dx * cs - z * sn
        xyz[ids, 2] = z * cs + dx * sn
        if isinstance(axis, list):
            xyz[:, :2] = xyz[:, :2] @ basis
        steps.append(
            {
                "part": name,
                **({"normal": axis} if isinstance(axis, list) else {"axis_index": i}),
                **(
                    {"root_bounds": bounds[0]}
                    if bounds and bounds[0] is not None
                    else {}
                ),
                "at": d,
                "degrees_in_axis_z": turn,
                "moving_faces": np.flatnonzero(move).tolist(),
            }
        )
        frames.append({"vertices_coords": xyz.tolist()})
    return xyz


def trace(folder, pose=None):
    folder = Path(folder)
    pose = folder / "pose.fold" if pose is None else Path(pose)
    model = load(pose)
    f, parts, anchors, digest = _source(folder)
    summary = model["articulate:pose"]
    require(summary["cp_sha256"] == digest, "pose for different CP")
    # Do not certify a file merely because it repeats the source CP hash.
    with TemporaryDirectory() as tmp:
        copy = Path(tmp) / "recheck.fold"
        articulate(
            folder,
            summary["profile"],
            copy,
            arch=summary["arch"],
            shoulders=summary.get("shoulders"),
            body_panels=summary.get("body_panels"),
        )
        require(load(copy) == model, "pose or material correspondence changed")
    start = _paper(model, f)
    steps = []
    frames = [{"vertices_coords": start.tolist()}]
    report = {
        "cp_sha256": digest,
        "pose_sha256": hashlib.sha256(pose.read_bytes()).hexdigest(),
        "operations": steps,
        "from_square": "unknown",
        "physical": "unknown",
        "finish": "unresolved",
        "scope": "From flat base only. Continuous zero thickness bounds allow boundary contact. Layer access and thickness unknown.",
    }
    try:
        ops = _operations(parts, anchors, summary)
        end = _trace(start, model["faces_vertices"], ops, frames, steps)
        error = float(np.max(abs(end - np.array(model["vertices_coords"]))))
        require(error < TOL, "missed target")
        if summary.get("branches"):
            report["branches"] = check(summary["branches"], steps, model)
        report.update(finish="separated", max_final_error=error)
    except ValueError as e:
        report["reason"] = str(e)
    save(pose.with_suffix(".steps.json"), report)
    save(
        pose.with_suffix(".path.fold"),
        {
            "frame_classes": ["foldedForm"],
            "vertices_coords": start.tolist(),
            "faces_vertices": model["faces_vertices"],
            "edges_vertices": model["edges_vertices"],
            "file_frames": [
                dict(frame, frame_inherit=True, frame_parent=0) for frame in frames[1:]
            ],
        },
    )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    print(trace(p.parse_args().folder)["finish"])
