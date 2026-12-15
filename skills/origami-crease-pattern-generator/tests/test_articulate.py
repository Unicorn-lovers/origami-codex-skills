"""Check inverse support, nested attachment and uncut material across actual hinges."""

import math
import os
import sys
import tempfile
import unittest
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from articulate import _joints, _pose, _support, articulate
from compose_parts import compose
from creative_design import load
from shapely import Polygon, box, union_all


class TestArticulate(unittest.TestCase):
    def test_fingers_follow_elbow_and_move_independently(self):
        stem = {
            "side": "top",
            "roots": [[0, 0], [16, 0]],
            "end": [[2, -10], [14, -10]],
            "length": 10,
        }
        left = {
            "side": "top",
            "parent": "stem",
            "roots": [[3, -10], [7, -10]],
            "end": [[5, -16]] * 2,
            "length": 6,
        }
        right = {**left, "roots": [[9, -10], [13, -10]], "end": [[11, -16]] * 2}
        parts = {"left": left, "right": right, "stem": stem}
        bends = {"left": [[0, -30], [0.5, -30]], "stem": [[0, 30]]}
        joints = list(_joints(parts, bends))
        self.assertAlmostEqual(_pose([5, -16], joints, [], None)[2], 3.5)
        self.assertAlmostEqual(_pose([11, -16], joints, [], None)[2], 8)
        with self.assertRaises(ValueError):
            list(_joints(parts, {"stem": [[0, 50]], "left": [[0, 50]]}))
        with self.assertRaises(ValueError):
            _support(left, {"ground": -1, "run": 3}, [], None)

    def test_ik_preserves_run_and_rejects_unreachable_floor(self):
        p = {
            "side": "left",
            "roots": [[0, 0], [0, 8]],
            "end": [[-12, 4]] * 2,
            "length": 12,
        }
        for run, z in ((8, -6), (9, -4)):
            bends = _support(p, {"ground": z, "run": run, "joint": 0.43}, [], None)
            out = _pose(
                p["end"][0], list(_joints({"foot": p}, {"foot": bends})), [], None
            )
            self.assertLess(math.dist(out, [-run, 4, z]), 1e-8)
        with self.assertRaisesRegex(ValueError, "unreachable"):
            _support(p, {"ground": -8, "run": 11}, [], None)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_untrimmed_and_clipped_ends_share_floor(self):
        with tempfile.TemporaryDirectory() as root:
            d = Path(root) / "in"
            spec = load(ROOT / "assets/composition/parts.json")
            report = compose(spec, d, Path(os.environ["FLAT_FOLDER_ROOT"]))
            out = d / "pose.fold"
            feet = {
                k: {"ground": -5, "run": p["length"] * 0.73}
                for k, p in report["projected"].items()
                if "脚" in k
            }
            stats = articulate(
                d, {**feet, "左翅": [[0, 35], [0.55, -20]]}, out, arch=("y", -3)
            )
            self.assertAlmostEqual(stats["z_range"][0], -5)
            for name in feet:
                self.assertAlmostEqual(min(p[2] for p in stats["end_edges"][name]), -5)
            model = load(out)
            square = model["file_frames"][0]
            uv, xyz = square["vertices_coords"], model["vertices_coords"]
            self.assertEqual(square["faces_vertices"], model["faces_vertices"])
            panels = []
            for face in square["faces_vertices"]:
                panels.append(Polygon([uv[i] for i in face]))
                for i, j in combinations(face, 2):
                    self.assertAlmostEqual(
                        math.dist(uv[i], uv[j]), math.dist(xyz[i], xyz[j]), places=6
                    )
            self.assertAlmostEqual(sum(p.area for p in panels), 400**2)
            self.assertTrue(union_all(panels).equals(box(-200, -200, 200, 200)))
            self.assertGreater(
                sum(0 < abs(a) < 179 for a in model["edges_foldAngle"]), len(feet)
            )
            with self.assertRaisesRegex(ValueError, "ground"):
                articulate(d, {**feet, "左翅": [[0, -45]]}, d / "intersect.fold")
            (d / "candidate.cp").write_text("changed")
            with self.assertRaisesRegex(ValueError, "CP digest"):
                articulate(d, feet, d / "tampered.fold")
