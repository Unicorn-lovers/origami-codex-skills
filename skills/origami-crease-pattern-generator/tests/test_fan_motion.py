"""Check the square, flat layer witness and posed mesh as one trajectory."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from creative_design import load, save
from fan_motion import configure, handling, reconstruct, replay, sweep
from reachable_design import design, propose
from sweep_check import certify, triple_test

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


class FanMotion(unittest.TestCase):
    def test_unequal_margins_share_a_single_band(self):
        subject = [
            "植物",
            "芽",
            240,
            300,
            [["芽", "T", 0.4, 44, 32], ["根", "B", 0.4, 44, 22]],
        ]
        item = next(propose(subject))
        a, b = item["spec"]["parts"]
        self.assertEqual(a["at"], b["at"])
        self.assertNotEqual(a["length"], b["length"])
        self.assertEqual(item["tuck"], {})

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_same_opposed_pair_in_flat_and_raised_form(self):
        b = {
            "subject": [
                "植物",
                "芽",
                240,
                300,
                [["芽", "T", 0.4, 44, 32], ["根", "B", 0.4, 44, 22]],
            ],
            "profile": {"芽": [[0, 35]], "根": [[0, -22]]},
            "arch": ["x", 10],
        }
        with tempfile.TemporaryDirectory() as tmp:
            case = design(b, Path(tmp) / "paired", ROOT, 1)
            self.assertEqual(case["best"], 0, case)
            self.assertEqual(case["trials"][0]["parts"], 1)
            self.assertEqual(case["priorities"]["access"], 0)

    def test_incompatible_margins(self):
        with self.assertRaisesRegex(ValueError, "rates"):
            sweep(np.array([[0, 0]]), 0, ([(-60, -20), (30, 50)], [20, 30]), 0.6)

    def test_nonrigid_path_without_endpoint_drift(self):
        def sample(t):
            # One triangle vertex moves out and back.
            return np.array(
                [
                    [0.0, 0, 0],
                    [1.0, 0, 0],
                    [0, 1, 2 * t * (1 - t) / (t * t + (1 - t) ** 2)],
                ]
            )

        sample.rates = [1.0]
        block = np.zeros((2, 3, 3))
        block[1, 2, 2] = 1
        sample.weights = {1.0: block}
        with self.assertRaisesRegex(ValueError, "non-isometric"):
            triple_test(sample, [[0, 1, 2]])
        a = np.array([[[-1.0, 0, -1], [1, 0, -1], [0, 0, 1]]])
        b = np.array([[[0, -1, -1], [0, 1, 1], [0, -1, 1]]], float)
        values = np.array([[-1.0, -1.0, 1.0]])
        self.assertFalse(certify(a, b, values, values))

    def test_packet_pressure_and_material_map(self):
        sheet = np.array(
            [[-200.0, -200], [0, -200], [200, -200], [-200, 200], [0, 200], [200, 200]]
        )
        closed = sheet.copy()
        closed[:, 0] = abs(closed[:, 0])
        access = handling(closed, [[0, 1, 4, 3], [1, 2, 5, 4]], sheet, [0])
        self.assertEqual(access["peak"], 2)
        self.assertEqual(len(access["contacts"]), 1)
        self.assertAlmostEqual(access["contacts"][0]["paper"][0], -100)
        self.assertAlmostEqual(access["radius"], 100)

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_same_ten_tips_from_cp_without_history(self):
        spec = {
            "parts": [
                {"id": side + str(j), "side": side, "at": x, "width": 32, "length": 16}
                for sides, stations in [
                    (("top", "bottom"), [60, 180]),
                    (("left", "right"), [29, 88, 147]),
                ]
                for side in sides
                for j, x in enumerate(stations)
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            src.mkdir()
            configure(spec, src, ROOT)
            cp = root / "input.cp"
            cp.write_bytes((src / "candidate.cp").read_bytes())
            result = reconstruct(cp, root / "recovered", ROOT)
            self.assertEqual(result["status"], "same_cp", result)
            folder = root / "recovered" / result["path"]
            proof = load(folder / "order.json")
            self.assertEqual(len(proof["fan_passes"]), 2)
            self.assertEqual(proof["physical"], "unknown")
            self.assertLess(proof["max_distance_error"], 1e-6)
            model = load(folder / "pose.fold")
            model["vertices_coords"][0][2] += 0.3
            save(folder / "pose.fold", model)
            with self.assertRaisesRegex(ValueError, "pose digest"):
                replay(folder, folder)
