"""The material curve of an upright free tab can clear a through-pleat."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from creative_design import load
from fan_finish import _coordinate, move, refine, turns
from fan_motion import configure, replay
from reachable_design import assembly

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


class ParallelPackets(unittest.TestCase):
    def test_both_axes_multiple_returns_and_parked_margins(self):
        # One band [3,5], another [9,11], and one root on each end.
        points = np.array(
            [(x, y) for x in (-4, 0, 3, 5, 9, 11, 14, 18) for y in (0, 1, 2, 3)], float
        )
        faces = [
            [4 * i + j + k for k in (0, 1, 5, 4)]
            for i in range(7)
            for j in range(3)
            if i in range(1, 6) or (i, j) in [(0, 0), (6, 2)]
        ]
        used = sorted({j for f in faces for j in f})
        points = points[used]
        faces = [[used.index(j) for j in f] for f in faces]
        for axis in (0, 1):
            xyz = points[:, [axis, 1 - axis]]
            hidden = [
                {
                    "name": str(s),
                    "i": axis,
                    "sign": s,
                    "span": span,
                    "d": d,
                    "kind": "tuck",
                }
                for s, d, span in [(-1, 0, [0, 1]), (1, 14, [2, 3])]
            ]
            op = {
                "kind": "concertina",
                "i": axis,
                "hinges": [3, 5, 9, 11],
                "parked": hidden,
            }
            end, masks, frames, detail = move(xyz, faces, [op])
            self.assertEqual(len(masks), 6)
            self.assertEqual(len(detail[0]["parked_faces"]), 2)
            np.testing.assert_allclose(end[[0, -1], axis], [4, 2])
            self.assertTrue(all(p[0, 2] > 3.9 and p[-1, 2] > 3.9 for p in frames[:-1]))
            for frame in frames:
                for f in faces:
                    np.testing.assert_allclose(
                        np.linalg.norm(frame[f] - frame[f[0]], axis=1),
                        np.linalg.norm(xyz[f] - xyz[f[0]], axis=1),
                        atol=1e-8,
                    )
            with self.assertRaisesRegex(ValueError, "uncreased"):
                move(xyz, faces, [dict(op, hinges=[3, 6, 9, 11])])
            with self.assertRaisesRegex(ValueError, "ordered"):
                move(xyz, faces, [dict(op, hinges=[3, 5, 4, 9])])
            with self.assertRaisesRegex(ValueError, "invalid parked"):
                move(xyz, faces, [dict(op, parked=[hidden[0]] * 2)])

    def test_already_narrowed_margin_drives_second_return(self):
        r = {
            "design": {"parts": [{"id": "a", "side": "top", "at": 30, "width": 32}]},
            "material": {"body": [120, 90]},
            "projected": {"a": {"width": 16}},
        }
        rails = [[0, 30, 16, 8]]
        ops, dims = turns(r, {}, rails)
        self.assertEqual(dims, [112, 90])
        self.assertEqual(
            _coordinate(ops, rails),
            [{"kind": "concertina", "i": 0, "name": ["a"], "hinges": [28, 32]}],
        )
        with self.assertRaisesRegex(ValueError, "band missing"):
            turns(r, {}, [[0, 30, 14, 8]])
        r["projected"]["a"]["width"] = 18.1125
        turns(r, {}, [[0, 30, 18.1125, 6.0375]])
        with self.assertRaisesRegex(ValueError, "overlapping"):
            turns(r, {}, [[0, 30, 18.1125, 6.03749]])

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_use_the_open_tip_until_the_last_return(self):
        parts = [
            {"id": s + str(x), "side": s, "at": x, "width": 40, "length": 20}
            for s in ("top", "bottom")
            for x in (80, 160)
        ]
        brief = {"profile": {q["id"]: [[0, 23]] for q in parts}, "arch": ["x", -16]}
        parts.append(
            {"id": "spare", "side": "left", "at": 90, "width": 40, "length": 20}
        )
        rails = [[0, 13, 24, 8], [0, 202, 24, 8]]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "base"
            old = root / "old"
            folder.mkdir()
            old.mkdir()
            configure({"parts": parts}, folder, Path(ROOT), timeout=30)
            active = [[0, 80, 40, 20]]
            with self.assertRaisesRegex(ValueError, "requires a free trunk"):
                refine(folder, old, Path(ROOT), {"spare": 0}, active, corner=[3, 18])
            with self.assertRaisesRegex(ValueError, "touches corner return"):
                refine(
                    folder,
                    old,
                    Path(ROOT),
                    {"spare": 0},
                    rails[1:],
                    corner=[3, 18],
                    coordinated=True,
                )
            combined = root / "corner"
            combined.mkdir()
            result = refine(
                folder,
                combined,
                Path(ROOT),
                {"spare": 0},
                active,
                30,
                corner=[3, 18],
                directed=True,
                coordinated=True,
            )
            self.assertEqual(result["body"], [200, 280])
            self.assertEqual(result["material"]["corner_return"], [3, 18])
            assembly(combined, brief, result, relocate=True, joint=True)
            combined_path = replay(combined, folder)
            self.assertEqual(
                [v["kind"] for v in combined_path["packet_turns"]],
                ["corner", "concertina"],
            )
            self.assertLess(combined_path["max_distance_error"], 1e-6)
            with self.assertRaisesRegex(ValueError, "incomplete half-plane"):
                refine(folder, old, Path(ROOT), {"spare": 0}, rails, 30, directed=True)
            report = refine(
                folder,
                root,
                Path(ROOT),
                {"spare": 0},
                rails,
                30,
                directed=True,
                coordinated=True,
            )
            self.assertEqual(report["body"], [188, 280])
            self.assertEqual(set(report["projected"]), set(brief["profile"]))
            assembly(root, brief, report, relocate=True, joint=True)
            order = replay(root, folder)
            self.assertEqual(order["motion"], "continuous_model")
            self.assertLess(order["max_distance_error"], 1e-6)
            turn = order["packet_turns"][-1]
            self.assertEqual(turn["hinges"], [9, 17, 198, 206])
            self.assertEqual(turn["parked"][0]["name"], "spare")
            self.assertEqual(len(turn["parked_faces"]), 1)
            grip = turn["parked_access"][0]
            self.assertEqual(grip["name"], "spare")
            self.assertGreater(grip["radius"], 0)
            self.assertTrue(grip["contacts"])
            self.assertTrue(
                all(c["face"] in turn["parked_faces"][0] for c in grip["contacts"])
            )
            self.assertEqual(
                load(root / "report.json")["cp_sha256"], order["cp_sha256"]
            )
