"""Material support, local narrowing and through-motion selection."""

import os
import sys
import unittest
from itertools import combinations, product
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from creative_design import load
from delta_plan import local, select
from fan_motion import sweep
from reachable_design import make
from spoke_fold import RAYS, pattern

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


def study():
    rows = [
        ["a", "T", 0.32, 4.5, 18],
        ["b", "T", 0.68, 4.5, 18],
        ["c", "B", 0.32, 36, 12],
        ["d", "B", 0.68, 36, 12],
        ["e", "L", 0.66, 7.5, 15],
        ["f", "R", 0.66, 30, 12],
        ["g", "L", 0.88, 7.5, 15],
        ["h", "R", 0.88, 30, 12],
    ]
    sides = {"T": "top", "B": "bottom", "L": "left", "R": "right"}
    parts = [
        {
            "side": sides[s],
            "id": n,
            "at": round(t * (229 if s in "TB" else 250), 3),
            "length": d,
            "width": 36 if s in "TB" else 30,
        }
        for n, s, t, _, d in rows
    ]
    spec = {
        "parts": parts,
        "spokes": {n: RAYS[m] for n, m in zip("abeg", (4, 4, 2, 2))},
    }
    return ["study", "mixed", 229, 250, rows], spec


class Spokes(unittest.TestCase):
    def test_ridge_support(self):
        _, spec = study()
        _, meta = pattern(spec, {})
        self.assertEqual(meta["body"], [229, 250])
        self.assertEqual(meta["ribs"][0]["runs"][0], 144)
        a, b = meta["parts"]["a"]["roots"]
        self.assertAlmostEqual(abs(a[0] - b[0]), 4.5)
        spec["spokes"]["a"] = [0.6, 0.25]
        with self.assertRaisesRegex(ValueError, "invalid spoke"):
            pattern(spec, {})

    def test_oblique_margin_rotates_as_one_face(self):
        # At 3:4, the outer ray ends d²/b beyond the strip edge.
        # A new vertex inside that triangle must follow its plane.
        xy = np.array([[0, -200], [15, -180], [15 + 400 / 15, -200], [18, -192]])
        for axis in (0, 1):
            for t in (0.25, 0.5, 0.75, 1):
                q = sweep(xy[:, [axis, 1 - axis]], axis, ([(-15, 15)], [20, 15]), t)
                for i, j in combinations(range(4), 2):
                    self.assertAlmostEqual(dist(q[i], q[j]), dist(xy[i], xy[j]))

    def test_opposed_ridge_four_dimensions(self):
        # Change both depths and both root spans without moving either
        # source tip. The reflected edge limits the smallest usable slope.
        for a, w, b, v in product((20.79, 27.72), (27.72, 41.58), repeat=2):
            ends = (("top", a, w), ("bottom", b, v))
            parts = [
                {"id": n, "side": n, "at": 120, "length": d, "width": 41.58}
                for n, d, _ in ends
            ]
            spokes = {n: [k / (2 * d)] for n, d, k in ends if k < 41.58}
            _, meta = pattern({"parts": parts, "spokes": spokes}, {})
            for n, d, k in ends:
                row = meta["parts"][n]
                left, right = row["roots"]
                self.assertAlmostEqual(row["tip"][0], -38.42)
                self.assertAlmostEqual(abs(row["tip"][1] - left[1]), d)
                self.assertAlmostEqual(dist(left, right), k)
            if a == 27.72:
                with self.assertRaisesRegex(ValueError, "invalid spoke"):
                    pattern({"parts": parts, "spokes": {"top": [1 / 8]}}, {})

    @unittest.skipUnless(ROOT, "requires Flat-Folder")
    def test_oblique_rail_holds_fourfold_while_other_end_shortens(self):
        parts = [
            {"id": s, "side": s, "at": 105, "length": d, "width": w}
            for s, d, w in [
                ("top", 27.72, 41.58),
                ("bottom", 27.72, 41.58),
                ("left", 15, 30),
                ("right", 15, 30),
            ]
        ]
        subject = [
            "study",
            "return",
            275,
            285,
            [
                ["top", "T", 0.36, 6.93, 27.72],
                ["bottom", "B", 0.36, 16.17, 20.79],
                ["left", "L", 0.37, 30, 15],
                ["right", "R", 0.37, 30, 15],
            ],
        ]
        brief = {
            "subject": subject,
            "profile": {n: [[0, 22], [0.59, -33]] for n, *_ in subject[4]},
            "arch": ["x", -16],
            "z_gt": [],
        }
        plan = {
            "spec": {"parts": parts, "spokes": {"top": [1 / 3], "bottom": [0.5]}},
            "first": 0,
            "insets": {},
            "tuck": {"bottom": 20.79},
            "rails": [[0, 105, 18.48, 6.93]],
            "coordinated": True,
        }
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "shared"
            t = make(plan, brief, path, Path(ROOT), 30, ["top"], ["bottom"], joint=True)
            self.assertEqual(t["status"], "verified", t.get("reason"))
            self.assertEqual(t["retained_four"], ["top"])
            self.assertTrue(t["spine"])
            self.assertEqual(t["layer_budget"]["thin_peak"], 15)
            self.assertEqual(max(t["max_layers"], t["intermediate_peak"]), 33)
            report = load(path / "report.json")
            for s, _, _, w, d in subject[4]:
                p = report["projected"][s]
                self.assertAlmostEqual(p["width"], w)
                self.assertAlmostEqual(p["length"], d)
                self.assertAlmostEqual(
                    p["at"], 99.225 if s in ("top", "bottom") else 105
                )

    def test_cross_clearance(self):
        plan = next(local(study()[0]))
        self.assertTrue(plan["long_shapes"])
        for p in plan["spec"]["parts"]:
            i = int(p["side"] in ("left", "right"))
            lo, hi = plan["clearance"][1 - i]
            self.assertGreater(p["at"] - p["width"] / 2, lo)
            self.assertLess(p["at"] + p["width"] / 2, plan["body"][i] - hi)

    @unittest.skipUnless(ROOT, "requires Flat-Folder")
    def test_same_sheet(self):
        subject, spec = study()
        b = {
            "subject": subject,
            "profile": {n: [[0, 22], [0.59, -33]] for n, *_ in subject[4]},
            "shoulders": [
                {"id": name, "tips": list(tips), "depth": depth, "degrees": angle}
                for name, tips, depth, angle in [
                    ("one", "fh", 0.1, -19),
                    ("two", "ab", 16, 22),
                    ("three", "eg", 10.7, 22),
                    ("four", "cd", 0.08, -19),
                ]
            ],
        }
        item = {"spec": spec, "insets": {}, "first": 0, "tuck": {}, "rails": []}
        with TemporaryDirectory() as tmp:
            r = make(item, b, Path(tmp) / "study", Path(ROOT), timeout=30)
            self.assertEqual(r["status"], "verified", r.get("reason"))
            self.assertEqual(r["parts"], 1)
            self.assertEqual(r["retained_four"], ["a", "b"])
            self.assertEqual(len(r["completed_groups"]), 4)
            self.assertEqual(max(r["intermediate_peak"], r["max_layers"]), 38)
            seq = load(Path(tmp) / "study" / "order.json")["fan_passes"]
            self.assertTrue(
                any("path_hinge" in t for step in seq for t in step.get("insets", []))
            )
            case = {"trials": [dict(r, finished_s=3)], "subject": subject}
            self.assertEqual(select(case), 0)
            self.assertIsNone(select(case, seconds=2))
            self.assertIsNone(select(dict(case, peak_limit=37)))
