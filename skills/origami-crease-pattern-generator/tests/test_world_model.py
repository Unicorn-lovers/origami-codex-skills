"""World projection, rigid cycles and independent layer comparisons."""

import json
import math
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from shapely import Point, Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from world_model import predict, score_state

BOX = """1 0 0 2 0
1 2 0 2 1
1 2 1 0 1
1 0 1 0 0
"""


class TestWorld(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sheet.cp"

    def run_cp(self, lines, **kwargs):
        self.path.write_text(BOX + lines)
        result = predict(self.path, **kwargs)
        return json.loads(json.dumps(result, allow_nan=False))

    def test_material_recovery_and_peak(self):
        r = self.run_cp("3 0.5 0 0.5 1\n2 1 0 1 1\n", thickness_mm=0.08)["flat"]
        self.assertEqual(r["max_layers"], 3)
        self.assertAlmostEqual(r["max_thickness_mm"], 0.24)
        self.assertAlmostEqual(r["interior_layer_area"], 0.5)
        self.assertAlmostEqual(r["area_by_layers"]["1"], 0.5)
        self.assertAlmostEqual(r["area_by_layers"]["3"], 0.5)
        self.assertEqual(len(r["hotspots"]), 1)
        for candidate in r["reserve_candidates"]:
            self.assertEqual(candidate["cells"], [r["hotspots"][0]["cell"]])
            self.assertAlmostEqual(candidate["area"], 0.5)
            self.assertTrue(set(candidate["boundary_sources"]) <= {1, 2, 3, 4})
        self.assertEqual(len(r["reserve_candidates"]), 3)
        material = r["hotspots"][0]["material"]
        self.assertEqual(len(material), 3)
        for m in material:
            self.assertTrue(
                Polygon(r["regions"][m["face"]]["polygon"]).contains(Point(m["point"]))
            )
        for x, want in zip(sorted(m["point"][0] for m in material), [0.25, 0.75, 1.25]):
            self.assertAlmostEqual(x, want)
        for i, part in enumerate(r["parts"]):
            for f in part["faces"]:
                self.assertIn(i, r["regions"][f]["parts"])

    def test_signed_poses_and_distance(self):
        fold = "3 0.5 0 0.5 1\n2 1 0 1 1\n"
        data = self.run_cp(fold, angles={"5": 90, "6": -90})
        p = data["pose"]
        self.assertEqual(p["status"], "predicted")
        self.assertLess(p["closure_residual"], 1e-12)
        self.assertAlmostEqual(p["bounds"][1][2], 0.5)
        self.assertAlmostEqual(p["bounds"][1][0], 1.5)
        for face in p["faces"]:
            for i, point in enumerate(face["xyz"]):
                self.assertAlmostEqual(
                    math.dist(point, face["xyz"][i - 1]),
                    math.dist(face["polygon"][i], face["polygon"][i - 1]),
                )
        flat = self.run_cp(fold, angles={5: 180, 6: -180})
        for f, r in zip(flat["pose"]["faces"], flat["flat"]["regions"]):
            for (x, y, z), q in zip(f["xyz"], r["projected"]):
                self.assertLess(math.dist((x, y, z), [*q, 0]), 1e-9)

    def test_cycles(self):
        cross = "3 1 0 1 1\n2 0 .5 2 .5\n"
        self.assertEqual(
            self.run_cp(cross, angles={5: 90})["pose"]["status"], "predicted"
        )
        r = self.run_cp(cross, angles={5: 90, 6: -90})
        self.assertTrue(r["warnings"])
        self.assertEqual(r["pose"]["status"], "unknown")
        self.assertNotIn("faces", r["pose"])
        bad = self.run_cp("3 1 0 1 1\n2 0 .5 1 .5\n")
        self.assertEqual(bad["flat"]["status"], "unknown")
        self.assertNotIn("max_layers", bad["flat"])

    def test_invalid_input(self):
        for kwargs in [
            {"thickness_mm": 0},
            {"thickness_mm": math.nan},
            *(
                {"angles": c}
                for c in ({5: 1}, {1: 90}, {0: 10}, {5: True}, {5: -181}, {5: math.nan})
            ),
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.run_cp("2 1 0 1 1\n", **kwargs)
        with self.assertRaisesRegex(ValueError, "joined"):
            self.run_cp("2 1 0 1 .5\n2 1 .5 1 1\n", angles={5: -80})

    def test_fold_declared_angles(self):
        path = self.path.with_suffix(".fold")
        path.write_text(
            json.dumps(
                {
                    "vertices_coords": [[0, 0], [2, 0], [2, 1], [0, 1], [1, 0], [1, 1]],
                    "edges_vertices": [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5]],
                    "edges_assignment": list("BBBBM"),
                    "edges_foldAngle": [0, 0, 0, 0, -90],
                }
            )
        )
        self.assertAlmostEqual(predict(path)["pose"]["bounds"][0][2], -1.0)
        self.assertAlmostEqual(predict(path, angles={})["pose"]["bounds"][0][2], 0.0)

    def test_witness(self):
        # Two cells, one face set, rotated reference and reversed face IDs.
        state = {
            "fold": {
                "V": [[0, 0], [1, 0], [2, 0], [0, 1], [1, 1], [2, 1]],
                "Vf": [[3, 0], [3, 1], [3, 0], [2, 0], [2, 1], [2, 0]],
                "FV": [[1, 2, 5, 4], [0, 1, 4, 3]],
                "Ff": [True, False],
                "EV": [[0, 1], [1, 2], [2, 5], [5, 4], [4, 3], [3, 0], [1, 4]],
                "EA": list("BBBBBBM"),
                "EF": [[1], [0], [0], [0], [1], [1], [1, 0]],
            },
            "cell": {
                "P": [[3, 0], [3, 0.5], [3, 1], [2, 0], [2, 0.5], [2, 1]],
                "CP": [[0, 1, 4, 3], [1, 2, 5, 4]],
                "CF": [[1, 0], [0, 1]],
                "FC": [[0, 1], [1, 0]],
            },
            "stacks": [[1, 0], [1, 0]],
            "orders": [[0, 1, -1]],
        }
        d = self.run_cp("2 1 0 1 1\n")
        self.assertEqual(score_state(d, state)["status"], "pass")
        d["flat"]["cells"][0]["faces"] = [0]
        self.assertEqual(score_state(d, state)["status"], "mismatch")
        with self.assertRaisesRegex(ValueError, "assignment"):
            score_state(self.run_cp("3 1 0 1 1\n"), state)
        state["stacks"][0].reverse()
        with self.assertRaises(ValueError):
            score_state(d, state)
