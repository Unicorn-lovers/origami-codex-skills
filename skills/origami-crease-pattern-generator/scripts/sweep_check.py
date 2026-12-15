"""Numerical all-angle sufficient conditions on rational panel paths.

Use homogeneous power coefficients in u=tan(margin_angle/2), u>=0.
A uniform sign of the scalar triple products separates a face plane
from every vertex of the other panel. Boundary contact is allowed.
"""

import math
from functools import lru_cache

import numpy as np
from field_design import require


def power(sample):
    """Build numerator polynomials with one common positive denominator."""
    ks = sample.rates
    m = 2 * len(ks) + 1

    def denominator(omit):
        v = [1.0]
        for h in ks:
            if h != omit:
                v = np.convolve(v, [h * h, 0, 1])
        return np.array(v)

    den = denominator(None)
    p = sample(0)
    num = p[None, :, :] * den[:, None, None]
    for k, block in sample.weights.items():
        poly = denominator(k)[:, None, None]
        cosine, sine = block
        num[2:] -= 2 * poly * cosine
        num[1:-1] += 2 * k * poly * sine
    # Check the polynomial construction against the independent simulator.
    for t in (0.1, 0.38, 0.6, 0.9):
        u = t / (1 - t)
        powers = u ** np.arange(m)
        require(
            np.max(
                abs(np.einsum("i,ijk->jk", powers, num) / (powers @ den) - sample(t))
            )
            < 1e-6,
            "trajectory coefficients disagree",
        )
    return num, den


def convolution(a, b, product):
    result = None
    for i, x in enumerate(a):
        values = product(x, b)
        if result is None:
            result = np.zeros((len(a) + len(b) - 1, *values.shape[1:]))
        result[i : i + len(b)] += values
    return result


def triple_test(sample, faces):
    n, d = power(sample)
    # Choose a large triangle in each panel; planes remain rigid throughout.
    triangles = []
    edges = set()
    p = sample(0)
    for face in faces:
        a = face[0]
        b = max(face, key=lambda j: np.linalg.norm(p[j] - p[a]))
        dist = np.linalg.norm(np.cross(p[face] - p[a], p[b] - p[a]), axis=1)
        c = face[np.argmax(dist)]
        require(max(dist) > 1e-6, "vanishing plane")
        triangles.append([a, b, c])
        edges.update((a, j) for j in face[1:])
        edges.update((b, j) for j in face if j != b)
        edges.update((c, j) for j in face if j != c)
    i, j = np.array(sorted(edges)).T
    q = n[:, i] - n[:, j]
    square = convolution(q, q, lambda x, y: np.einsum("ik,tik->ti", x, y))
    norm = np.sum((p[i] - p[j]) ** 2, axis=1)
    error = np.max(abs(square - np.outer(np.convolve(d, d), norm)), axis=0) / (
        np.max(d) ** 2
    )
    require(np.max(error) < 1e-5, "non-isometric trajectory")
    a, b, c = np.array(triangles).T
    normal = convolution(n[:, b] - n[:, a], n[:, c] - n[:, a], np.cross)
    normal /= np.linalg.norm(normal[-1], axis=1)[None, :, None]

    def dot(x, y):
        return np.einsum("ik,tjk->tij", x, y)

    signed = convolution(normal, n, dot)
    signed -= signed[:, np.arange(len(faces)), a][:, :, None]
    signed /= np.max(d) ** 3
    pad = max(map(len, faces))
    idx = np.array([f + [f[0]] * (pad - len(f)) for f in faces])

    def signs(p):
        lo = p.min(0)[:, idx].min(2)
        hi = p.max(0)[:, idx].max(2)
        return (lo >= -1e-7) | (hi <= 1e-7)

    sep = signs(signed)
    pairs = np.argwhere(np.triu(~(sep | sep.T), 1))
    if len(pairs):
        undecided = []
        for i, j in pairs:
            if not certify(
                n[:, faces[i]],
                n[:, faces[j]],
                signed[:, i, faces[j]],
                signed[:, j, faces[i]],
            ):
                undecided.append([i, j])
        pairs = np.array(undecided)
    return {
        "rate_count": len(sample.rates),
        "pairs": len(faces) * (len(faces) - 1) // 2,
        "max_squared_length_residual": float(max(error)),
        "unresolved": pairs.tolist(),
    }


@lru_cache
def halves(n):
    m = np.array(
        [
            [math.comb(n - 1 - i, j - i) if j >= i else 0 for i in range(n)]
            for j in range(n)
        ],
        float,
    )
    m *= 0.5 ** np.arange(n)[:, None]
    return [m, m[::-1, ::-1]]


def certify(a, b, fa, fb, depth=0):
    delta = a[:, :, None, :] - b[:, None, :, :]
    lo = delta.min(axis=(0, 1, 2))
    hi = delta.max(axis=(0, 1, 2))
    if np.any(((lo >= -1e-8) | (hi <= 1e-8)) & ((hi - lo) > 1e-6)):
        return True
    if any(f.min() >= -1e-7 or f.max() <= 1e-7 for f in (fa, fb)):
        return True
    if depth == 6:
        return False
    for half, cut in zip(halves(len(a)), halves(len(fa))):

        def divide(q, half=half):
            return (half @ q.reshape(len(q), -1)).reshape(q.shape)

        if not certify(divide(a), divide(b), cut @ fa, cut @ fb, depth + 1):
            return False
    return True
