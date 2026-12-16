"""A faster validation path must reject the same broken layer witnesses."""

import os
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from itertools import combinations, pairwise
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from creative_design import save
from creative_exact import _overlapping_boxes
from edge_layers import check_square
from field_design import Graph, solve

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


class MotionChecks(unittest.TestCase):
    def test_exact_sweep_includes_ties_and_sub_float_gaps(self):
        x = Fraction(1)
        y = x + Fraction(1, 10**27)
        self.assertEqual(float(x), float(y))
        pts = [(x, x), (x, y), (y, x), (y, y), (2 * x, 2 * x)]
        seg = [(1, a, b) for a in pts for b in pts]

        def overlap(a, b, c, d):
            return min(a, b) <= max(c, d) and min(c, d) <= max(a, b)

        expected = {
            (i, j)
            for i, j in combinations(range(len(seg)), 2)
            if all(overlap(*group) for group in zip(*seg[i][1:], *seg[j][1:]))
        }
        actual = list(_overlapping_boxes(seg))
        self.assertEqual(set(actual), expected)
        self.assertEqual(len(actual), len(expected))

    @unittest.skipUnless(ROOT, "requires Flat-Folder")
    def test_motion_tournament_and_typed_cache(self):
        graph = Graph()
        xs = (-200, -100, 0, 100, 200)
        for x in xs:
            graph.add((x, -200), (x, 200), "B" if abs(x) == 200 else "U")
        for y in (-200, 200):
            for a, b in pairwise(xs):
                graph.add((a, y), (b, y), "B")
        raw = graph.fold()
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            state = solve(ROOT, folder, "free", raw, fine=True)
            orders = [q[:2] for q in state["orders"]]
            self.assertEqual(len(orders), 6)
            for n in [1, 6]:
                fixed = solve(
                    ROOT,
                    folder,
                    f"fixed{n}",
                    dict(raw, motion_orders=orders[:n]),
                    fine=True,
                )
                self.assertEqual(check_square(fixed)["max_layers"], 4)
            fixed["orders"].sort()
            state["orders"].sort()
            self.assertEqual(fixed, state)
            result = check_square(state)
            result["max_layers"] = 0
            self.assertEqual(check_square(state)["max_layers"], 4)
            # Boolean True aliases index one under ordinary Python equality.
            stack = state["stacks"][0]
            idx = stack.index(1)
            stack[idx] = True
            with self.assertRaises(ValueError):
                check_square(state)
            stack[idx] = 1
            first, _, last = stack[:3]
            cycle = [p[::-1] if set(p) == {first, last} else p for p in orders]
            script = (
                Path(__file__).resolve().parents[1] / "scripts" / "field_layers.mjs"
            )
            save(folder / "cycle.fold", dict(raw, motion_orders=cycle))
            failed = subprocess.run(
                [
                    "node",
                    str(script),
                    ROOT,
                    str(folder / "cycle.fold"),
                    str(folder / "cycle.json"),
                    "fine",
                ],
                text=True,
                check=False,
                capture_output=True,
                timeout=20,
            )
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("Cyclic motion order", failed.stderr)

    def test_collinear_spoke_joint_preserves_covered_area(self):
        import numpy as np
        from fan_motion import handling
        from shapely import Polygon

        # The triangle returns along a subsegment of the trapezoid's left edge.
        # Sampling the resulting, almost-zero-width GEOS spike used to assign
        # an entire cell to the wrong stack.
        a, b, c = (81.285, 229), (77.91, 215.5), (79.26, 220.9)
        cap = [a, b, (90, 215.5), (90, 229)]
        flap = [c, a, (90, 215.5)]
        height = 400 - (Polygon(cap).area + Polygon(flap).area) / 400
        vertices = np.array(cap + flap + [(0, 0), (400, 0), (400, height), (0, height)])
        faces = [[0, 1, 2, 3], [4, 5, 6], [7, 8, 9, 10]]
        self.assertEqual(handling(vertices, faces, vertices)["peak"], 3)
        with self.assertRaisesRegex(ValueError, "missing intermediate paper"):
            handling(vertices, faces[1:], vertices)

    def test_ulp_on_trunk_cannot_join_two_tips(self):
        from math import nextafter

        from narrow_flap import measure
        from shapely import Polygon

        x = 230.41
        poly = Polygon(
            [
                (0, 0),
                (x, 0),
                (x, 10),
                (x + 4, 12),
                (x, 14),
                (x, 20),
                (x + 4, 22),
                (x, 24),
                (x, 30),
                (0, 30),
            ]
        )
        parts = [{"id": n, "length": 4, "side": "right"} for n in ("a", "b")]
        material = {
            n: {"roots": [(x, y), (x, y + 4)], "tip": (round(x + 4, 7), y + 2)}
            for n, y in [("a", 10), ("b", 20)]
        }
        vertices = {p: p for p in poly.exterior.coords}
        measured = measure(poly, [nextafter(x, 0), 30], parts, material, vertices)
        self.assertEqual([m["length"] for m in measured.values()], [4, 4])
        with self.assertRaisesRegex(ValueError, "merged or missing projection"):
            measure(poly, [x - 1e-7, 30], parts, material, vertices)

    def test_material_parents_must_be_unique_and_cover_entire_face(self):
        import numpy as np
        from fan_finish import lift

        source = {
            "V": [[0, 0], [1, 0], [2, 0], [0, 1], [1, 1], [2, 1]],
            "FV": [[0, 1, 4, 3], [1, 2, 5, 4]],
        }
        patch = np.array([[0.1, 0.1], [0.9, 0.1], [0.1, 0.8]])
        faces = [[0, 1, 2]]
        _, parents = lift(source, patch, faces)
        self.assertEqual(parents, [0])
        duplicated = {**source, "FV": [source["FV"][0]] * 2}
        with self.assertRaisesRegex(ValueError, "missing source face"):
            lift(duplicated, patch, faces)
        patch[1, 0] = 1.1
        with self.assertRaisesRegex(ValueError, "straddles"):
            lift(source, patch, faces)
