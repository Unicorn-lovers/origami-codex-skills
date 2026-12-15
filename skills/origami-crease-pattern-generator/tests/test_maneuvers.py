"""Probe layer access, material correspondence, static witnesses and spatial limits."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import itertools

from maneuvers import DIAGONAL, examples, omissions, select, simulate, verify
from packet_fold import simulate as old_simulate


class Maneuvers(unittest.TestCase):
    def test_remove_keeps_flat_color_separate_from_depth(self):
        report = simulate(examples()["split"] + [{"op": "curve", "degrees": 30}])
        a, b, c = omissions(report)
        self.assertEqual(a["status"], "unresolved")
        self.assertGreater(b["outline_change"], 0)
        self.assertAlmostEqual(c["reverse_change"], 0)
        self.assertLess(c["delta"]["depth"], 0)

    def test_all_recipes_material_and_limits(self):
        for label, steps in examples().items():
            with self.subTest(name=label):
                r = simulate(steps)
                json.dumps(r, allow_nan=False)
                self.assertEqual(r["audit"]["interior_vertex_status"], "pass")
                self.assertEqual(r["motion"], "unknown")
                self.assertEqual(r["physical"], "unknown")
                self.assertEqual(r["audit"]["global_status"], "unknown")
                for op in r["operations"]:
                    self.assertAlmostEqual(sum(s["area"] for s in op["material"]), 1)
        copy = examples()
        copy["inside"][0]["under"] = True
        self.assertNotIn("under", examples()["inside"][0])

    def test_lifting_only_the_exposed_sheet(self):
        steps = examples()["selective"]
        top = simulate(steps)
        self.assertEqual(top["metrics"]["area"], 0.5)
        self.assertAlmostEqual(top["metrics"]["reverse"], 0.75)
        moved = [p for p in top["operations"][-1]["material"] if p["moved_in_plane"]]
        self.assertEqual([p["from"] for p in moved], [1])
        self.assertAlmostEqual(moved[0]["area"], 0.25 * 0.5 / 2)
        both = [DIAGONAL, {k: v for k, v in steps[1].items() if k != "faces"}]
        self.assertEqual(simulate(both)["cp"], old_simulate(both)["cp"])
        self.assertLess(simulate(both)["metrics"]["area"], 0.5)
        with self.assertRaisesRegex(ValueError, "covered"):
            simulate([DIAGONAL, {**steps[1], "faces": [0]}])
        with self.assertRaisesRegex(ValueError, "shared vertex|material edge"):
            simulate(
                [DIAGONAL, {"a": [0.5, 0], "b": [0.5, 1], "p": [1, 0], "faces": [1]}]
            )

    def test_order_at_reverse_hinge(self):
        inside, outside = [
            simulate([DIAGONAL, {"op": k, "tilt": -1}]) for k in ("inside", "outside")
        ]
        self.assertEqual(inside["metrics"]["area"], outside["metrics"]["area"])
        self.assertNotEqual(inside["cp"], outside["cp"])
        self.assertNotEqual(inside["metrics"]["reverse"], outside["metrics"]["reverse"])
        with self.assertRaisesRegex(ValueError, "through a hinge"):
            simulate([DIAGONAL, {"op": "outside", "tilt": 0}])
        with self.assertRaisesRegex(ValueError, "through a hinge"):
            simulate([DIAGONAL, {"op": "inside", "tilt": -2}])

    def test_open_and_sink(self):
        steps = examples()["squash"]
        sq = simulate(steps)
        self.assertEqual([len(f["faces"]) for f in sq["frames"]], [1, 2, 4, 6])
        for d in (0.125, 0.25):
            new = simulate([*steps, {"op": "sink", "depth": d}])
            self.assertEqual(new["metrics"]["max_layers"], 8)
            self.assertAlmostEqual(new["metrics"]["area"], 0.25 - d * d / 2)
            self.assertAlmostEqual(
                sum(
                    p["area"]
                    for p in new["operations"][-1]["material"]
                    if p["turned_over"]
                ),
                2 * d * d,
            )
        with self.assertRaisesRegex(ValueError, "squashed square"):
            simulate([DIAGONAL, {"op": "sink"}])

    def test_twist_rotation_and_split(self):
        a = simulate(examples()["twist"])
        center = a["frames"][-1]["faces"][4]["matrix"]
        self.assertAlmostEqual(center[0], -0.6)
        self.assertAlmostEqual(center[2], -0.8)
        self.assertEqual(a["metrics"]["max_layers"], 9)
        split = simulate(examples()["split"])
        self.assertGreater(split["metrics"]["concavity"], 0)
        self.assertEqual(split["metrics"]["max_layers"], 4)
        with self.assertRaises(ValueError):
            simulate([DIAGONAL, {"op": "split", "narrow": 0.25, "wide": 0.25}])

    def test_accordion(self):
        for n in (2, 4, 7):
            r = simulate([{"op": "accordion", "count": n, "width": 0.125}])
            self.assertEqual(r["metrics"]["max_layers"], n + 1)
            self.assertEqual(r["metrics"]["width"], 1 - n * 0.125)
            marks = [s[0] for s in r["cp"].splitlines() if s[0] != "1"]
            self.assertEqual(len(marks), n)
            self.assertTrue(all(a != b for a, b in itertools.pairwise(marks)))
        with self.assertRaises(ValueError):
            simulate([{"op": "accordion", "count": 4, "width": 0.25}])

    def test_strip_geometry(self):
        for op in ("bulge", "curve"):
            result = simulate(examples()[op])
            pose = result["pose"]
            self.assertLess(pose["max_error"], 1e-9)
            self.assertAlmostEqual(pose["area"], 1)
            self.assertLess(pose["width"], result["metrics"]["width"])
            self.assertEqual(pose["collision"], "unknown")
            self.assertEqual(pose["opening"] > 0, op == "bulge")
            z = {
                index: [
                    p[2]
                    for t in pose["patches"]
                    if t["face"] == index
                    for p in t["xyz"]
                ]
                for index in (0, 1)
            }
            if op == "bulge":
                self.assertAlmostEqual(max(z[1]), -min(z[0]))
                self.assertGreater(max(z[1]), 0.05)
        with self.assertRaisesRegex(ValueError, "two aligned"):
            simulate([DIAGONAL, {"op": "bulge"}])
        with self.assertRaisesRegex(ValueError, "last"):
            simulate([{"op": "curve"}, DIAGONAL])

    def test_closed_loop_local_errors(self):
        choices = {"split": examples()["split"] + [{"op": "curve", "degrees": 35}]}
        study = select({"depth": 0.2, "reverse": 0.81}, choices, extend=False, rounds=2)
        self.assertEqual(study["practice"][0]["focus"], "depth")
        self.assertTrue(any("change" in r for r in study["trials"]))
        self.assertLess(
            min(t["errors"]["depth"] for t in study["trials"] if "errors" in t),
            study["trials"][0]["errors"]["depth"],
        )
        self.assertEqual(choices["split"][-1]["degrees"], 35)

    def test_selection_includes_failures(self):
        picks = select(
            {"opening": 0.15},
            {"bulge": examples()["bulge"], "flat": examples()["inside"]},
        )
        self.assertEqual(picks["pareto"], ["bulge"])
        self.assertTrue(any(r["status"] == "unresolved" for r in picks["trials"]))
        picks = select(
            {"concavity": 0.02, "depth": 0.2}, {"split": examples()["split"]}
        )
        self.assertIn("split+curve", picks["pareto"])

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_same_order_as_external_solver(self):
        for name, steps in examples().items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                r = simulate(steps)
                (root / "candidate.cp").write_text(r["cp"], encoding="utf-8")
                testimony = verify(r, root, Path(os.environ["FLAT_FOLDER_ROOT"]))
                self.assertEqual(testimony["static"]["status"], "pass")
                self.assertTrue(testimony["same_order"])
