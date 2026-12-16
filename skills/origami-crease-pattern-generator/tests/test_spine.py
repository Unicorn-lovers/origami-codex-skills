"""Three independent carriers leave just one end of the body free."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from articulate import _arch
from creative_design import load, save
from fan_finish import _contained_triangle, lift
from fan_motion import configure, replay
from finish_path import trace
from shoulder import finish

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


class Spine(unittest.TestCase):
    def test_coincident_oblique_edges_preserve_the_material_parent(self):
        # Two edges of the child lie on edges of the parent. Some overlay
        # implementations report the entire area of this child as outside.
        parent = np.array([[94.8125, -13.221], [164.9375, -13.221], [200, 7.8165]])
        child = np.array(
            [[192.524675, 3.331305], [200, 7.8165], [191.374625, 6.091425]]
        )
        faces = [[0, 1, 2]]
        for ring in (parent, parent[::-1]):
            self.assertTrue(_contained_triangle(ring, child))
            matrix, ids = lift({"V": ring, "FV": faces}, child, faces)
            self.assertEqual(ids, [0])
            np.testing.assert_allclose(matrix @ ring, child, rtol=0, atol=1e-9)
        self.assertFalse(_contained_triangle(parent, child[[0, 1, 1]]))
        self.assertFalse(_contained_triangle(parent[[0, 0, 1]], child))
        self.assertFalse(_contained_triangle(parent[[0, 1, 2, 0]], child))
        # The exact fallback grants no epsilon to a protruding vertex.
        outside = child.copy()
        outside[1, 0] = np.nextafter(200.0, np.inf)
        self.assertFalse(_contained_triangle(parent, outside))
        outside[1, 0] = 200.1
        with self.assertRaisesRegex(ValueError, "straddles"):
            lift({"V": parent, "FV": faces}, outside, faces)

    def test_unilateral_turn_requires_a_body_panel(self):
        anchors = [(0, 0), (100, 0), (0, 100), (100, 100)]
        parts = {"wide": {"roots": [[12, 0], [70, 0]]}}
        with self.assertRaisesRegex(ValueError, "insufficient body panel"):
            _arch(anchors, parts, ["x", -18], [0.24, 0])
        with self.assertRaisesRegex(ValueError, "invalid body panels"):
            _arch(anchors, parts, ["x", -18], True)
        self.assertEqual(len(_arch(anchors, parts, ["x", -18], [0, 0.24])), 1)

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_replay_three_carriers_and_tip_order_on_same_sheet(self):
        parts = [
            {"id": side + str(i), "side": side, "at": x, "width": 20, "length": 10}
            for side in ("left", "right", "bottom", "top")
            for i, x in enumerate([75, 210] if side in ("left", "right") else [94, 188])
        ]
        groups = [
            {"id": k, "tips": [k + "0", k + "1"], "degrees": 12}
            for k in ("left", "right", "bottom")
        ]
        goals = [["left0", "left1"], ["right1", "right0"], ["bottom0", "bottom1"]]
        brief = {
            "arch": ["x", -16],
            "profile": {p["id"]: [[0, 15]] for p in parts},
            "shoulders": groups,
            "z_gt": goals,
        }
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            configure({"parts": parts}, folder, ROOT)
            result = finish(folder, brief, joint=True)
            pose = result["pose"]
            self.assertEqual(pose["arch"], ["y", -16])
            self.assertEqual(pose["roll_side"], 1)
            self.assertEqual(len(pose["body_turns"]), 1)
            self.assertEqual(len(result["branches"]), len(groups))
            self.assertTrue(all(r["connected_strip"] for r in result["branches"]))
            z = {k: sum(q[2] for q in e) / len(e) for k, e in pose["end_edges"].items()}
            self.assertTrue(all(z[a] > z[b] for a, b in goals))
            proof = replay(folder, folder)
            self.assertEqual(proof["motion"], "continuous_model")
            self.assertEqual(proof["physical"], "unknown")
            self.assertTrue(proof["finish"][-1]["moving_faces"])
            model = load(folder / "pose.fold")
            model["articulate:pose"]["body_panels"] = [0.24, 0]
            save(folder / "pose.fold", model)
            with self.assertRaises(ValueError):
                trace(folder)
