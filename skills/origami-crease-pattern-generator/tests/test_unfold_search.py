"""Recover ordering from static evidence with the construction history withheld."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from creative_design import load, save
from fold_path import build, recipes
from unfold_search import _mask, solve

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


class Inversion(unittest.TestCase):
    def test_crease_cannot_open_across_an_odd_cycle(self):
        graph = [[(0, 1), (2, 2)], [(1, 2), (0, 0)], [(2, 0), (1, 1)]]
        self.assertIsNone(_mask(graph, {1}))
        self.assertEqual(_mask(graph, {1, 2}), {2})

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_same_crease_same_material_same_pose(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for family, style in (("bird", "dynamic"), ("insect", "geometric")):
                model = d / family
                r = build(recipes(family, style), model, ROOT)
                self.assertEqual(r["status"], "verified")
                target = d / (family + "-input")
                target.mkdir()
                for key in ("candidate.cp", "state.json", "pose.fold"):
                    shutil.copyfile(model / key, target / key)
                out = d / (family + "-output")
                replay = solve(target, out, ROOT)
                self.assertEqual(replay["status"], "verified", replay)
                self.assertEqual(replay["finish"], "verified", replay)
                self.assertEqual(replay["cp_sha256"], replay["replay_sha256"])
                self.assertEqual(replay["physical"], "unknown")
                self.assertLess(replay["max_position_error"], 1e-8)
                sequence = load(out / "order.json")
                self.assertEqual(len(sequence["reverse"]), r["flat_steps"])
                self.assertEqual(
                    len(sequence["operations"]), r["bends"] + r["flat_steps"]
                )
                if family == "insect":
                    self.assertTrue(
                        any(
                            "pick" in item["operation"]
                            for item in sequence["operations"][: r["flat_steps"]]
                        )
                    )

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_changed_landmark_and_wrong_cp(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            src = d / "input"
            build(recipes("plant"), src, ROOT)
            model = load(src / "pose.fold")
            model["vertices_coords"][0][2] += 0.01
            save(src / "pose.fold", model)
            r = solve(src, d / "flat-only", ROOT)
            self.assertEqual(r["status"], "verified")
            self.assertEqual(r["finish"], "unknown")
            cp = src / "candidate.cp"
            cp.write_text("\n".join(cp.read_text().splitlines()[1:]))
            wrong = solve(src, d / "mismatch", ROOT)
            self.assertEqual(wrong["status"], "unresolved")
            self.assertFalse((d / "mismatch" / "order.json").exists())
