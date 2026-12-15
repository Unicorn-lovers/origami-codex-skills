"""Instantaneous panel contacts and an independent triangle edge-piercing oracle."""

import sys
import unittest
from itertools import combinations
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from panel_contact import screen


def pierces(a, b):
    # Segment parameter and two barycentric coordinates from a dense solve.
    # Random triangles below avoid roots at a vertex or along an edge.
    p, q, r = b
    for x, y in zip(a, np.roll(a, -1, axis=0)):
        t, u, v = np.linalg.solve(np.column_stack((x - y, q - p, r - p)), x - p)
        if 0 < t < 1 and 0 < u and 0 < v and u + v < 1:
            return True
    return False


class PanelContact(unittest.TestCase):
    def test_triangle_oracle(self):
        rng = np.random.default_rng(41)
        triangles = rng.normal(size=(27, 3, 3))
        expected = [
            [i, j]
            for i, j in combinations(range(len(triangles)), 2)
            if pierces(triangles[i], triangles[j])
            or pierces(triangles[j], triangles[i])
        ]
        self.assertTrue(expected)
        self.assertEqual(
            screen(
                triangles.reshape(-1, 3), np.arange(triangles.size // 3).reshape(-1, 3)
            ),
            expected,
        )

    def test_hinge_coplanar_touch_and_shared_vertex(self):
        square = [[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0]]
        face = [0, 1, 2, 3]
        self.assertEqual(
            screen(square + [[2, 0, 1], [0, 0, 1]], [face, [0, 1, 4, 5]]), []
        )
        self.assertEqual(screen(square, [face, [2, 1, 0]]), [])
        # Edge lies along a diagonal of the first panel but stays on one side.
        self.assertEqual(screen(square + [[1, 1, 1]], [face, [0, 2, 4]]), [])
        self.assertEqual(
            screen(square + [[1, 1, 1], [1, 1, -1]], [face, [0, 4, 5]]), [[0, 1]]
        )

    def test_concave_notch(self):
        # Both open arms straddle the other panel's plane. The notch floor
        # is collinear with the intersection line but is only a boundary.
        base = [(-3, -2), (3, -2), (3, 3), (1, 3), (1, 0), (-1, 0), (-1, 3), (-3, 3)]
        for y, x1, x2, cross in [
            (0, -1, 1, False),
            (1, -1, 1, False),
            (1, 1, 2, True),
            (1, -2, -1, True),
            (0, 0, 2, True),
            (0, -2, 2, True),
            (-1, -0.5, 0.5, True),
        ]:
            p = np.array(
                [[x, v, 0] for x, v in base]
                + [[x1, y, -1], [x2, y, -1], [x2, y, 1], [x1, y, 1]]
            )
            rot = np.linalg.qr(np.random.default_rng(7).normal(size=(3, 3)))[0]
            for xyz in [p, p @ rot + [31, 4, 2]]:
                self.assertEqual(
                    screen(xyz, [list(range(8)), [11, 10, 9, 8]]),
                    [[0, 1]] if cross else [],
                )

    def test_tolerance_and_bad_inputs(self):
        p = [
            [0, 0, 0],
            [2, 0, 0],
            [2, 2, 0],
            [0, 2, 0],
            [1, 0, -1],
            [1, 1, 1e-7],
            [1, 2, -1],
        ]
        rows = [[0, 1, 2, 3], [4, 5, 6]]
        self.assertEqual(screen(p, rows), [])
        self.assertEqual(screen(p, rows, tol=1e-9), [[0, 1]])
        self.assertEqual(screen([], []), [])
        for invalid in [[0, -1, 2], [0, 1, 2, 4], [0, 1, 20], [0, 1, 1]]:
            with self.assertRaises(ValueError):
                screen(p, [invalid])
