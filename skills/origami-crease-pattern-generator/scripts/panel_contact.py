"""Sample transverse crossings of zero-thickness, simple planar panels.

Each call tests one pose. Coplanar overlap, edge contact, clearance for paper
thickness and any event between samples remain unresolved.
"""

import numpy as np


def _slices(x, y):
    """Interior intervals on both sides of a plane's intersection line.

    x measures position along the line, y is signed distance to the other
    plane. Each half-open sign convention pairs crossing events by parity.
    A collinear boundary span belongs to only one side. Intersecting both
    slices keeps the interior even at concavities, without triangulation.
    """
    u, v = np.roll(x, -1, axis=1), np.roll(y, -1, axis=1)
    alpha = np.divide(y, y - v, out=np.zeros_like(y), where=y != v)
    hit = x + alpha * (u - x)
    positive = np.sort(np.where((y > 0) != (v > 0), hit, np.inf), axis=1)
    if not np.any(y == 0):
        return [positive]
    negative = np.sort(np.where((y < 0) != (v < 0), hit, np.inf), axis=1)
    return [positive, negative]


def _overlap(slices, tol):
    # The first pair suffices for ordinary convex panels.
    left = np.maximum.reduce([v[:, 0] for v in slices])
    right = np.minimum.reduce([v[:, 1] for v in slices])
    crossed = right - left > tol
    multi = ~crossed & np.logical_or.reduce([np.isfinite(v[:, 2]) for v in slices])
    if np.any(multi):
        # Sweep all starts (+1) and ends (-1). Intervals of positive
        # common length are separated by consecutive, distinct events.
        events = np.concatenate([v[multi] for v in slices], axis=1)
        order = np.argsort(events, axis=1)
        xs = np.take_along_axis(events, order, axis=1)
        depth = np.cumsum(1 - 2 * ((order % slices[0].shape[1]) % 2), axis=1)
        crossed[multi] = np.any(
            (depth[:, :-1] == len(slices))
            & (xs[:, 1:] > xs[:, :-1] + tol)
            & np.isfinite(xs[:, 1:]),
            axis=1,
        )
    return crossed


def screen(vertices, faces, tol=1e-6):
    """Return sorted [i,j] pairs with transverse interior overlap.

    Both faces must straddle the other plane beyond tol and share an open
    interval longer than tol. Use a tolerance in the input length units.
    Simple rings are assumed. Nonplanar or degenerate panels are rejected.
    """
    if not np.isfinite(tol) or tol < 0:
        raise ValueError("expected nonnegative finite tolerance")
    if not len(faces):
        return []
    v = np.asarray(vertices, dtype=float)
    if v.ndim != 2 or v.shape[1] != 3 or not np.isfinite(v).all():
        raise ValueError("expected finite 3D points")
    sizes = np.array([len(row) for row in faces])
    flat = np.concatenate(faces)
    if (
        sizes.min() < 3
        or flat.dtype.kind not in "iu"
        or flat.min() < 0
        or flat.max() >= len(v)
    ):
        raise ValueError("invalid face indices")
    starts = sizes.cumsum() - sizes
    # Pad closed rings with copies of their first vertex. Zero length edges
    # never generate a sign change.
    index = flat[starts[:, None] + np.arange(sizes.max()) % sizes[:, None]]
    index = np.where(np.arange(sizes.max()) < sizes[:, None], index, index[:, :1])
    v = v - v[flat[0]]
    p = v[index]
    r = p - p[:, :1]
    normal = np.cross(r, np.roll(r, -1, axis=1)).sum(axis=1)
    area2 = np.linalg.norm(normal, axis=1)
    eps = 64 * np.finfo(float).eps
    if np.any(area2 <= eps * np.max(np.abs(r), axis=(1, 2)) ** 2):
        raise ValueError("degenerate panel")
    normal /= area2[:, None]
    fuzz = eps * np.max(np.abs(p))
    tol = max(tol, fuzz)
    if np.max(np.abs(np.einsum("ijk,ik->ij", r, normal))) > tol:
        raise ValueError("nonplanar panel")
    lo, hi = p.min(axis=1), p.max(axis=1)
    overlap = (lo[:, None, :] <= hi[None, :, :] + fuzz).all(axis=2)
    i, j = np.nonzero(np.triu(overlap & overlap.T, 1))
    if not len(i):
        return []
    planes = (
        np.einsum("ik,jk->ij", normal, v)
        - np.einsum("ik,ik->i", normal, p[:, 0])[:, None]
    )
    a, b = planes[j[:, None], index[i]], planes[i[:, None], index[j]]
    both = (
        (a.min(axis=1) < -tol)
        & (a.max(axis=1) > tol)
        & (b.min(axis=1) < -tol)
        & (b.max(axis=1) > tol)
    )
    if not np.any(both):
        return []
    a, b, i, j = a[both], b[both], i[both], j[both]
    direction = np.cross(normal[i], normal[j])
    direction /= np.linalg.norm(direction, axis=1)[:, None]
    slices = []
    for ids, dist in ((i, a), (j, b)):
        dist[np.abs(dist) <= fuzz] = 0
        x = np.einsum("ijk,ik->ij", p[ids], direction)
        slices.extend(_slices(x, dist))
    return np.column_stack((i, j))[_overlap(slices, tol)].tolist()
