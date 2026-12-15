"""Material correspondence, open sweep bounds and constructive route repair."""

import math
import os
import sys
import tempfile
import unittest
from itertools import combinations
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from creative_design import load
from edge_layers import check_square
from fold_path import _draft, _separated, build, recipes
from maneuver_flat import DIAGONAL


class FoldPath(unittest.TestCase):
    def test_seeded_patch_cannot_leave_through_a_cover(self):
        turn = {"a": [0.4, 0], "b": [0, 0.4], "p": [0, 0]}
        with self.assertRaisesRegex(ValueError, "covered"):
            _draft([DIAGONAL, dict(turn, pick=[0.1, 0.1])], [], 0.1, 1)
        _, _, frames, (_, _, order, _) = _draft(
            [DIAGONAL, dict(turn, pick=[0.9, 0.9])], [], 0.1, 1
        )
        self.assertEqual(len(order[1]["moving_panels"]), 1)
        self.assertEqual(len(frames[-1]["faces"]), 3)

    def test_crossing_between_disjoint_start_and_end(self):
        base = np.array(
            [[0.1, 0.0, 0.0], [0.8, 0.0, 0.0], [0.8, 1.0, 0.0], [0.1, 1.0, 0.0]]
        )
        frame = (np.zeros(3), np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]))
        shelf = base + [0.0, 0.0, 0.4]
        self.assertTrue(_separated(shelf, base, frame, math.pi / 8))
        self.assertFalse(_separated(shelf, base, frame, math.pi / 2))
        self.assertTrue(_separated(shelf + [0, 0, 0.5], base, frame, math.pi / 2))

        # The stationary support can occur in the second quadrant.
        tilted = np.array(
            [[-0.5, 0, 0.56], [-0.56, 0, 0.5], [-0.56, 1, 0.5], [-0.5, 1, 0.56]]
        )
        self.assertFalse(_separated(tilted, base, frame, math.pi))

    def test_unsupported_step_stops_before_a_new_sheet_appears(self):
        bend = {"a": [0.4, 0], "b": [0.4, 1], "p": [0, 0], "degrees": 24}
        cross = {"a": [0, 0.5], "b": [1, 0.5], "p": [0, 0], "degrees": 25}
        with self.assertRaisesRegex(ValueError, "distinct poses"):
            _draft([DIAGONAL], [bend, cross], 0.1, 1)
        with self.assertRaisesRegex(ValueError, "thickness"):
            _draft([DIAGONAL], [], 0.2, 0.3)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_trace_to_both_wings_and_nested_tips(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "wings"
            report = build(
                recipes("insect", "dynamic"), out, os.environ["FLAT_FOLDER_ROOT"]
            )
            self.assertEqual(report["status"], "verified")
            self.assertEqual(report["physical"], "unknown")
            self.assertEqual(check_square(load(out / "state.json"))["status"], "pass")
            self.assertEqual(report["order_differences"], 0)
            order = load(out / "order.json")["operations"]
            self.assertTrue(order[-1]["parent_bends"])
            self.assertFalse(
                set(order[-2]["moving_panels"]) & set(order[-4]["moving_panels"])
            )
            path = load(out / "path.fold")
            self.assertEqual(4 * len(order), len(path["file_frames"]))
            p = path["vertices_coords"]
            self.assertGreater(report["depth"], 0.35)
            for frame in path["file_frames"]:
                q = frame["vertices_coords"]
                for face in path["faces_vertices"]:
                    for a, b in combinations(face, 2):
                        self.assertAlmostEqual(
                            math.dist(p[a], p[b]), math.dist(q[a], q[b])
                        )
            self.assertEqual(
                path["file_frames"][-1]["vertices_coords"],
                load(out / "pose.fold")["vertices_coords"],
            )

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_thickness_can_require_a_different_crease_pattern(self):
        spec = {
            "steps": [
                {"a": [0.6, 0], "b": [0, 0.6], "p": [0, 0]},
                {"a": [1, 0.4], "b": [0.4, 1], "p": [1, 1]},
            ],
            "limit_mm": 0.2,
            "thickness_mm": 0.1,
            "adjust": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "adjusted"
            report = build(spec, out, os.environ["FLAT_FOLDER_ROOT"])
            self.assertEqual(report["status"], "verified")
            self.assertIn("thickness", report["attempts"][0]["reason"])
            self.assertTrue(report["attempts"][-1]["order"].startswith("shorten"))
            self.assertEqual(report["peak_mm"], 0.2)
            self.assertNotEqual(
                spec["steps"],
                [t["operation"] for t in load(out / "order.json")["operations"]],
            )
