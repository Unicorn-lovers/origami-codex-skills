"""Check fork geometry in the paper and in the folded view."""

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from branch_fold import articulation, build, plan
from creative_design import load
from creative_exact import audit_exact, parse_exact
from shapely import Polygon, box, union_all


def spec():
    return {
        "height": 190,
        "corners": [8, 18],
        "forks": [
            {
                "at": 88,
                "width": 80,
                "top": {
                    "id": "stem",
                    "length": 16,
                    "inset": [16, 16],
                    "tips": [
                        {"id": "a", "offset": -14, "width": 16, "length": 12},
                        {"id": "b", "offset": 14, "width": 16, "length": 9},
                    ],
                },
            }
        ],
    }


class TestBranch(unittest.TestCase):
    def test_inverse_return(self):
        _, meta, tips, _, tree = plan(spec())
        self.assertEqual(tree["body"], [176, 190])
        self.assertEqual(meta["body"], [336, 206])
        self.assertEqual([t["at"] for t in tips], [182, 154])
        self.assertEqual(meta["foldbacks"], {"b": 9})
        self.assertEqual(tree["stems"]["stem"]["rim"], [64, 112])

    def test_clearances(self):
        s = spec()
        fork = s["forks"][0]["top"]
        fork["tips"][1]["offset"] = 17
        with self.assertRaisesRegex(ValueError, "shoulder"):
            plan(s)
        fork["tips"][1]["offset"] = 14
        s["corners"][0] = 48
        with self.assertRaisesRegex(ValueError, "corner"):
            plan(s)
        s["corners"][0] = 8
        fork["length"] = 48
        with self.assertRaisesRegex(ValueError, "rays"):
            plan(s)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_nested_anchors_and_flat_material(self):
        with TemporaryDirectory() as dst:
            folder = Path(dst) / "branch"
            report = build(spec(), folder, Path(os.environ["FLAT_FOLDER_ROOT"]))
            self.assertEqual(report["silhouette_error_area"], 0)
            self.assertEqual(report["motion"], "unknown")
            self.assertEqual(
                audit_exact(parse_exact(folder / "candidate.cp"))[
                    "interior_vertex_status"
                ],
                "pass",
            )
            f = load(folder / "state.json")["fold"]
            patches = [Polygon([f["V"][i] for i in face]) for face in f["FV"]]
            self.assertAlmostEqual(sum(p.area for p in patches), 160000)
            self.assertAlmostEqual(
                union_all(patches).symmetric_difference(box(-200, -200, 200, 200)).area,
                0,
            )
            _, parts, _ = articulation(spec(), f)
            self.assertEqual(parts["a"]["parent"], "stem")
            self.assertEqual(parts["a"]["material_tip"], [74, -28])
            self.assertEqual(parts["b"]["material_tip"], [102, -22])
            self.assertEqual([p[1] for p in parts["b"]["end"]], [-25, -25])
            self.assertEqual(parts["stem"]["roots"], [[48, 0], [128, 0]])
            f["Vf"][f["V"].index(list(report["material"]["parts"]["b"]["tip"]))][0] += 1
            with self.assertRaisesRegex(ValueError, "identity"):
                articulation(spec(), f)
