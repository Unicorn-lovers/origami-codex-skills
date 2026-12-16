"""Material support, local narrowing and through-motion selection."""

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from creative_design import load
from delta_plan import local, select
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
