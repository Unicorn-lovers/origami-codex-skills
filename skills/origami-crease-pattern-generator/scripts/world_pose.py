"""Propagate signed crease rotations over a material graph, testing all loops."""

from __future__ import annotations

import math
from collections import deque

import numpy as np


def _xyz(z):
    return np.array([z.real, z.imag, 0.0])


def _hinge(p, q, angle):
    # The next face is on the right of p->q. V folds raise this side toward +z.
    x, y, _ = _xyz((q - p) / abs(q - p))
    skew = np.array([[0.0, 0.0, y], [0.0, 0.0, -x], [-y, x, 0.0]])
    a = math.radians(-angle)
    rotation = np.eye(3) + math.sin(a) * skew + (1 - math.cos(a)) * (skew @ skew)
    return rotation, _xyz(p) - rotation @ _xyz(p)


def _angles(g, angles):
    if not isinstance(angles, dict):
        raise TypeError("expected a map of source IDs to signed angles in degrees")
    marks = {i: k for nb in g.adj.values() for k, ids in nb.values() for i in ids}
    marks.update(dict.fromkeys(g.ignored, "F"))
    selected = {}
    for raw, value in angles.items():
        if (
            type(raw) not in (str, int)
            or not str(raw).isdecimal()
            or int(raw) not in marks
            or int(raw) in selected
        ):
            raise ValueError(f"unknown or repeated angle source {raw}")
        i = int(raw)
        k = marks[i]
        if type(value) not in (int, float) or not -180 <= value <= 180:
            raise ValueError(f"invalid angle at source {i}")
        if (
            (k == "M" and value > 0)
            or (k == "V" and value < 0)
            or (k in ("B", "F") and value)
        ):
            raise ValueError(f"angle contradicts assignment at source {i}")
        selected[i] = float(value)
    return selected


def pose(g, angles):
    """Each source rotates from the opened sheet. Omitted edges remain flat."""
    values = _angles(g, angles)
    transforms = {0: (np.eye(3), np.zeros(3))}
    queue = deque([0])
    worst = 0.0
    where = []
    while queue:
        i = queue.popleft()
        r, t = transforms[i]
        for p, q in g.faces[i]:
            j = g.left[q, p]
            if j is None:
                continue
            ids = g.adj[p][q][1]
            hinges = {values.get(k, 0.0) for k in ids}
            if len(hinges) != 1:
                raise ValueError(f"incompatible angles on joined segments {ids}")
            rot, shift = _hinge(p, q, hinges.pop())
            new_r, new_t = r @ rot, r @ shift + t
            if j not in transforms:
                transforms[j] = (new_r, new_t)
                queue.append(j)
            else:
                existing_r, existing_t = transforms[j]
                residual = max(
                    float(np.linalg.norm(new_r - existing_r)),
                    float(np.linalg.norm(new_t - existing_t)),
                )
                if residual > worst:
                    worst, where = residual, ids
    result = {
        "anchor_face": 0,
        "angles_deg": {str(i): v for i, v in values.items()},
        "closure_residual": worst,
        "scope": "剛体面の静的配置。衝突・層順・到達経路は未検証。",
    }
    if worst > 1e-7:
        return dict(
            result, status="unknown", reason="incompatible_cycle", witness_sources=where
        )

    faces = []
    for i, face in enumerate(g.faces):
        r, t = transforms[i]
        xyz = [(_xyz(g.origin) + g.scale * (r @ _xyz(p) + t)).tolist() for p, _ in face]
        faces.append(
            {
                "id": i,
                "polygon": [g.point(p) for p, _ in face],
                "xyz": xyz,
                "normal": r[:, 2].tolist(),
            }
        )
    points = np.array([p for f in faces for p in f["xyz"]])
    return dict(
        result,
        status="predicted",
        faces=faces,
        bounds=[points.min(axis=0).tolist(), points.max(axis=0).tolist()],
    )
