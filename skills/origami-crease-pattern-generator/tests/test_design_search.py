"""Differentiate paper allocation, clipping, finishing and whole-sheet success."""

import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from create_origami import create, finish, orient
from creative_design import load, save
from finish_path import _bounds, trace
from pleated_limb import build, pattern, rails
from tree_form import separated

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


def leaf(side="top", name="先端"):
    return {"id": name, "side": side, "at": 120, "width": 60, "length": 30}


class Design(unittest.TestCase):
    def test_intersecting_return_and_opposing_coupling(self):
        self.assertEqual(rails(30, 30, 6), [6, 6])
        with self.assertRaises(ValueError):
            rails(30, 10, 5)
        with self.assertRaises(ValueError):
            pattern({"parts": [leaf(), leaf("bottom", "尾")]}, {"先端": [6, 18]})

    def test_lateral_branch(self):
        b = {
            "subject": [
                "植物",
                "芽",
                162,
                142,
                [["a", "L", 0.2, 16, 14], ["b", "L", 0.7, 16, 14]],
            ],
            "branches": [["a", "b"]],
            "arch": ["x", -17],
        }
        new = orient(b)
        self.assertEqual(new["subject"][2:4], [142, 162])
        self.assertEqual(new["subject"][4][0][1:3], ["T", 0.8])
        self.assertEqual(new["arch"], ["y", -17])
        self.assertEqual(b["subject"][4][0][1], "L")

    def test_separate_paired_roots(self):
        rows = [
            [label, "T", pos, 15, 22]
            for label, pos in zip("abcd", (0.15, 0.32, 0.68, 0.85))
        ]
        b = {
            "subject": ["植物", "若芽", 166, 180, rows],
            "branches": [["a", "b"], ["c", "d"]],
        }
        spec = separated(b)
        self.assertEqual(
            [[p["id"] for p in f["top"]["tips"]] for f in spec["forks"]], b["branches"]
        )

    def test_swept_extremum(self):
        lo, hi = _bounds(-1.0, -1.0, math.radians(140))
        self.assertAlmostEqual(float(lo), -math.sqrt(2))
        self.assertGreater(hi, 0)

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_multi_strip_and_hinges(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "unit"
            r = build({"parts": [leaf()]}, {"先端": [6, 18]}, p, Path(ROOT))
            m = r["projected"]["先端"]
            self.assertEqual((m["width"], m["length"]), (12, 30))
            b = {"arch": ["y", -19], "profile": {"先端": [[0, 35], [0.7, -55]]}}
            v = finish(p, b, r)
            self.assertEqual(len(v["pose"]["body_hinges"]), 6)
            self.assertEqual(v["sweep"]["status"], "separated")
            self.assertEqual(load(p / "pose.steps.json")["from_square"], "unknown")
            self.assertEqual(len(load(p / "pose.path.fold")["file_frames"]), 8)
            model = load(p / "pose.fold")
            model["faces_vertices"].pop()
            save(p / "altered.fold", model)
            with self.assertRaisesRegex(ValueError, "correspondence changed"):
                trace(p, p / "altered.fold")

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_create(self):
        with tempfile.TemporaryDirectory() as d:
            b = {
                "family": "plant",
                "subject": [
                    "植物",
                    "芽",
                    180,
                    204,
                    [["a", "T", 0.24, 22, 15], ["b", "T", 0.76, 22, 15]],
                ],
                "branches": [["a", "b"]],
                "z_gt": [["b", "a"]],
                "arch": ["y", -16],
                "intent": {"style": "natural"},
                "profile": {"a": [[0, 16]], "b": [[0, 10]]},
            }
            p = Path(d) / "bud"
            r = create("芽", p, ROOT, design=b, budget=1)
            studies = {a["method"]: a for a in r["studies"]}
            self.assertEqual(studies["motion"]["motion"], "separated")
            self.assertEqual(studies["shape"]["motion"], "unknown")
            edges = studies["shape"]["finish"]["pose"]["end_edges"]
            self.assertGreater(edges["b"][0][2], edges["a"][0][2])
            self.assertEqual(r["physical"], "unknown")
