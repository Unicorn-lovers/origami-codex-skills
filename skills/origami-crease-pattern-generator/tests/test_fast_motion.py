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
