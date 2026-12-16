"""Asymmetric opposing margins retain shared-axis kinematics."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from edge_return import proposals
from fan_motion import stages, sweep
from pleated_limb import pattern


class Opposing(unittest.TestCase):
    def test_distinct_margins_and_clips(self):
        rows = [
            [s + str(j), s, t, 6, 24 if s == "T" else 12]
            for s in "TB"
            for j, t in enumerate((0.28, 0.72))
        ]
        plan = next(proposals(["practice", "antennae", 220, 215, rows]))
        self.assertEqual(plan["depths"], [24, 22.5])
        self.assertEqual(plan["long_shapes"], ["T0", "T1"])
        self.assertLess(plan["tuck"]["B1"], 22.5)
        self.assertLess(abs(plan["body"][1] - 215), 2)
        from numpy import array

        graph, meta = pattern(plan["spec"], plan["insets"])
        axis, folds = stages(plan["spec"], meta, plan["first"], plan["insets"])[0]
        # Every station must give the same ratio of the two margin rates.
        sweep(array(graph["vertices_coords"]), axis, folds, 0.5)

    def test_wide_tips_need_no_deep_return(self):
        self.assertIsNone(
            next(
                proposals(
                    ["practice", "wings", 200, 200, [["wing", "T", 0.5, 20, 50]]]
                ),
                None,
            )
        )
