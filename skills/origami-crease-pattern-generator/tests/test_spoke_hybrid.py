"""The same strip carries a broad shoulder and a fine tip."""

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from fan_motion import sweep
from reachable_design import make
from spoke_fold import pattern

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


class ReturnedRays(unittest.TestCase):
    def test_margin_is_rigid_through_strip_sweep(self):
        for side in (-1, 1):
            for bank in (-1, 1):
                xy = np.array(
                    [[0, 200], [20, 180], [40, 200], [21, 190], [15, 190]], float
                ) * [side, bank]
                expected = np.linalg.norm(xy[:, None] - xy[None, :], axis=-1)
                for axis in (0, 1):
                    for t in (0.18, 0.5, 0.82, 1):
                        q = sweep(
                            xy[:, ::-1] if axis else xy,
                            axis,
                            ([(-20, 20)], [20, 20]),
                            t,
                        )
                        distances = np.linalg.norm(q[:, None] - q[None, :], axis=-1)
                        np.testing.assert_allclose(
                            distances, expected, atol=1e-10, rtol=0
                        )

    @unittest.skipUnless(ROOT, "requires Flat-Folder")
    def test_one_return_and_local_rays(self):
        d = 24.75
        parts = [
            {"id": s, "side": s, "at": 150.5, "length": d, "width": 2 * d}
            for s in ("top", "bottom")
        ]
        spec = {"parts": parts, "spokes": {"bottom": [0.125, 0.375, 2 / 3]}}
        returns = {p["id"]: [0.75 * d] for p in parts}
        _, meta = pattern(spec, returns)
        self.assertEqual(meta["ribs"][0]["runs"][0], 6 * d)
        rows = [["top", "T", 0.5, 1.5 * d, d], ["bottom", "B", 0.5, d / 4, d]]
        brief = {
            "subject": ["study", "paired", 301, 350, rows],
            "profile": {k: [[0, 22], [0.59, -33]] for k in returns},
            "arch": ["y", -16],
        }
        plan = {"spec": spec, "insets": returns, "first": 0, "tuck": {}, "rails": []}
        with TemporaryDirectory() as tmp:
            result = make(plan, brief, Path(tmp) / "pair", Path(ROOT), timeout=30)
        self.assertEqual(result["status"], "verified", result.get("reason"))
        self.assertTrue(all(p["within"] for p in result["part_details"]))
        self.assertEqual(result["layer_budget"]["thin_peak"], 14)
        self.assertEqual(max(result["intermediate_peak"], result["max_layers"]), 38)

    def test_forecast_uses_returned_ridge_on_both_axes(self):
        from joint_plan import OPEN_LIP, _banks

        for i, sides in enumerate(("TB", "LR")):
            goal = [
                "study",
                "pair",
                220,
                220,
                [["s", sides[0], 0.48, 35, 24], ["t", sides[1], 0.51, 6, 26]],
            ]
            bank = next(
                b
                for b in _banks(goal, i)
                if b.route.margins == (24.75, 24.75)
                and b.route.wings[0].root == round(49.5 * OPEN_LIP, 7)
                and "t" in b.rays
            )
            self.assertEqual(bank.widths["t"], 24.75 / 4)
            self.assertGreater(bank.widths["s"], 30)
            self.assertAlmostEqual(bank.clear[1], 24.75 * (OPEN_LIP * 8 - 1))

    def test_selection_requires_one_replay(self):
        from joint_plan import select

        joint = {
            "status": "verified",
            "parts": 1,
            "iou": 0.92,
            "body": [120, 120],
            "spine": [{"degrees": 16}],
            "completed_groups": [["a", "b"]],
            "retained_four": ["a"],
            "retained_short": ["b"],
            "layer_budget": {"peak": 38, "thin_peak": 14},
            "intermediate_peak": 38,
            "finished_s": 13,
        }
        case = {
            "subject": [
                "study",
                "pair",
                120,
                120,
                [["a", "T", 0.5, 5, 20], ["b", "T", 0.8, 20, 20]],
            ],
            "peak_limit": 51,
            "trials": [
                dict(joint, status="unresolved"),
                dict(joint, intermediate_peak=70),
                dict(joint, retained_short=[], parts=0.5, finished_s=6),
                joint,
            ],
        }
        self.assertEqual(select(case), 3)
        self.assertEqual(select(case, seconds=12), 2)
        self.assertIsNone(select(case, seconds=5))

    def test_compaction_protects_already_fitted_transverse_root(self):
        from joint_plan import revise

        tips = [
            ["a", "L", 0.22, 6, 28],
            ["b", "L", 0.51, 19, 20],
            ["c", "L", 0.72, 16, 18],
            ["d", "T", 0.25, 20, 16],
        ]
        b = {
            "subject": ["study", "pair", 200, 140, tips],
            "branches": [["a", "b", "c"], ["a", "b"]],
            "arch": ["x", -16],
        }
        row = {
            "method": "joint",
            "spec": {
                "parts": [
                    {"id": "d", "side": "top", "at": 76, "width": 30, "length": 16}
                ]
            },
            "retained_four": ["a"],
            "retained_short": ["b"],
            "completed_groups": b["branches"],
            "status": "verified",
            "spine": [{}],
            "body": [300, 140],
            "insets": {},
            "rails": [],
            "tuck": {},
            "first": 1,
            "banks": ["local", "mixed"],
            "clearance": [[0, 0], [55, 100]],
            "depths": [[16, 0], [21, 21]],
            "part_details": [{"name": "d", "within": True}],
        }
        case = {"trials": [row]}
        self.assertIsNone(revise(case, b))
        row["part_details"][0]["within"] = False
        retry = revise(case, b)
        self.assertEqual(retry["parent"], 0)
        self.assertLess(retry["body"][0], 300)
        self.assertEqual(row["spec"]["parts"][0]["at"], 76)
        self.assertIsNone(revise(case, dict(b, shoulders=retry["shoulders"])))

    def test_spare_returns_are_real_tabs_and_rates_are_compatible(self):
        from joint_plan import propose
        from limb_plan import requests
        from sheet_plan import overlap

        rows = [
            ["outer", "T", 0.19, 24, 21],
            ["stem", "T", 0.51, 7, 30],
            ["leaf", "T", 0.78, 29, 24],
            ["root", "B", 0.24, 10, 24],
            ["fork", "B", 0.56, 12, 19],
            ["bud", "B", 0.81, 9, 17],
            ["side", "R", 0.49, 19, 17],
        ]
        groups = requests(
            {
                "branches": [
                    ["outer", "stem", "leaf"],
                    ["root", "fork", "bud"],
                    ["fork", "bud"],
                ]
            }
        )
        transpose = {"T": "L", "B": "R", "R": "B"}
        rotated = [[n, transpose[s], t, w, l] for n, s, t, w, l in rows]
        for axis, (dims, tips) in enumerate(
            [([220, 158], rows), ([158, 220], rotated)]
        ):
            target = ["study", "offset", *dims, tips]
            item = next(propose(target, groups=groups))
            self.assertEqual(item["first"], axis)
            self.assertIn("stem", item["long_shapes"])
            self.assertGreaterEqual(overlap(dims, item["body"]), 0.75)
            self.assertFalse(item["rails"])
            auxiliary = {n for n, k in item["tuck"].items() if not k}
            parts = item["spec"]["parts"]
            self.assertTrue(auxiliary)
            self.assertEqual(auxiliary, {p["id"] for p in parts} - {r[0] for r in rows})
            graph, meta = pattern(item["spec"], item["insets"])
            self.assertEqual(set(meta["parts"]), {p["id"] for p in parts})
            np.testing.assert_allclose(item["body"], meta["body"])
            self.assertGreater(
                len(
                    {
                        p["width"]
                        for p in parts
                        if p["length"] == item["depths"][axis][0]
                    }
                ),
                1,
            )
            self.assertEqual(*item["depths"][axis])
            self.assertLessEqual(np.abs(graph["vertices_coords"]).max(), 200)

    def test_a_single_excess_layer_blocks_joint_preference(self):
        from joint_plan import select

        goal = [
            "test",
            "mixed",
            160,
            160,
            [
                ["a", "L", 0.35, 5, 24],
                ["b", "R", 0.40, 18, 20],
                ["c", "L", 0.66, 10, 14],
            ],
        ]
        row = {
            "status": "verified",
            "body": [160, 160],
            "parts": 2 / 3,
            "iou": 0.79,
            "completed_groups": [["a", "c"]],
            "retained_four": ["a"],
            "retained_short": ["b"],
            "layer_budget": {"peak": 51, "thin_peak": 17},
            "intermediate_peak": 51,
            "spine": [{}],
            "finished_s": 10,
        }
        case = {
            "subject": goal,
            "requested_groups": row["completed_groups"],
            "trials": [
                dict(row, parts=1, iou=0.98, intermediate_peak=52, finished_s=6),
                row,
            ],
        }
        self.assertEqual(select(case), 1)
        self.assertEqual(select(case, seconds=7), 0)
        case["trials"][0]["intermediate_peak"] = 51
        self.assertEqual(select(case), 0)
