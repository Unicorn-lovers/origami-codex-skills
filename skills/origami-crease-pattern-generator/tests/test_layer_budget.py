"""Area weighting, material provenance and local frames in checked flat states."""

import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

from shapely import Point, Polygon

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compose_parts import compose
from creative_design import load, save
from layer_budget import _stats, inspect
from narrow_flap import narrow
from pleated_limb import build


class TestLayerBudget(unittest.TestCase):
    def test_weights_at_boundary(self):
        a = _stats([(0, 90), (1, 10), (2, 1)], [list(range(n)) for n in (1, 9, 10)])
        self.assertEqual(a["area"], 101)
        self.assertEqual(a["paper"], 190)
        self.assertAlmostEqual(a["concentration"], 10 / 190)
        self.assertEqual(a["hotspot"], 2)
        self.assertEqual(a["histogram"], {"1": 90, "9": 10, "10": 1})

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_cell_partition_and_trace(self):
        src = Path(os.environ["FLAT_FOLDER_ROOT"])
        spec = {
            "parts": [
                {"id": "stem", "side": "top", "width": 60, "length": 30, "at": 116}
            ]
        }
        subject = ["plant", "stem", 200, 300, [["stem", "T", 0.5, 12, 30]]]
        with tempfile.TemporaryDirectory() as tmp:
            base, trim, pleat = [Path(tmp) / s for s in ("base", "trim", "pleat")]
            compose(spec, base, src)
            narrow(base, "stem", 20, trim, src)
            build(spec, {"stem": [6, 18]}, pleat, src)
            for path in (base, trim, pleat):
                with self.subTest(method=path.name):
                    r = load(path / "report.json")
                    s = load(path / "state.json")
                    fold = s["fold"]
                    data = json.loads(
                        json.dumps(inspect(path, subject), allow_nan=False)
                    )
                    self.assertAlmostEqual(
                        data["coverage"], r["layers"]["coverage_area"] / 160000
                    )
                    self.assertEqual(data["peak"], r["layers"]["max_layers"])
                    stem = data["parts"]["stem"]
                    self.assertAlmostEqual(
                        stem["area"], r["projected"]["stem"].get("area", 900)
                    )
                    self.assertAlmostEqual(
                        stem["paper"] + data["body"]["paper"], 160000
                    )
                    self.assertEqual(data["thin_peak"], stem["peak"])
                    self.assertEqual(data["fragile_peak"], stem["peak"])
                    self.assertEqual(
                        inspect(path, subject, allow=["stem"])["fragile_peak"], 0
                    )
                    self.assertEqual(inspect(path, subject, thin=[])["thin_peak"], 0)
                    self.assertTrue(any(h["creases"] for h in data["critique"]))
                    for h in data["critique"]:
                        self.assertEqual(s["stacks"][h["cell"]], h["faces"])
                        for j, q in zip(h["faces"], h["paper_points"], strict=True):
                            ring = fold["FV"][j]
                            self.assertTrue(
                                Polygon([fold["V"][v] for v in ring]).covers(Point(q))
                            )
                            for v in ring:
                                self.assertAlmostEqual(
                                    math.dist(q, fold["V"][v]),
                                    math.dist(h["projected"], fold["Vf"][v]),
                                )
                        for crease in h["creases"]:
                            self.assertEqual(
                                crease["paper"],
                                [fold["V"][i] for i in fold["EV"][crease["index"]]],
                            )
            with self.assertRaisesRegex(ValueError, "missing part"):
                inspect(base, subject, thin=["unknown"])
            r["projected"]["stem"]["roots"][0][0] += 1
            save(pleat / "report.json", r)
            with self.assertRaisesRegex(ValueError, "root material"):
                inspect(pleat, subject)
