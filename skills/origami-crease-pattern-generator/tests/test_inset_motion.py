"""An exposed packet has to move on the same sheet that carries both children."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from creative_design import load
from fan_motion import motion, stages
from inset_motion import exposed
from limb_plan import frontier, offsets, propose, requests, roots, select_motion
from reachable_design import make


class ExposedReturns(unittest.TestCase):
    def test_cutoff_and_branch_coverage(self):
        a = {
            "status": "verified",
            "parts": 1,
            "iou": 1,
            "intermediate_peak": 10,
            "layer_budget": {
                "peak": 10,
                "coverage": 0.4,
                "concentration": 0.1,
                "fragile_peak": 4,
            },
            "completed_groups": [],
            "part_details": [],
            "finished_s": 6,
        }
        b = dict(a, parts=0.5, completed_groups=[["a", "b"]], finished_s=9)
        case = {"trials": [dict(b, status="unresolved", parts=1, finished_s=1), a, b]}
        self.assertIsNone(select_motion(case, 5))
        self.assertEqual(select_motion(case, 6), 1)
        self.assertEqual(select_motion(case), 2)
        self.assertEqual(frontier(case), [1, 2])
        case.update(require_joint=True, requested_groups=[["a", "b"]])
        self.assertIsNone(select_motion(case))
        b["part_details"] = [{"name": "c", "slender": True, "within": True}]
        self.assertIsNone(select_motion(case))
        b["part_details"][0]["name"] = "b"
        self.assertEqual(select_motion(case), 2)
        case.update(peak_limit=9)
        self.assertIsNone(select_motion(case))
        self.assertEqual(frontier(case), [])

    def test_return_must_stop_inside_sheet(self):
        self.assertNotIn(18, roots(50, 20))
        self.assertTrue(roots(50, 20))
        self.assertTrue(all(r > 18 for r in roots(50, 20)))

    def test_thin_opposing_roots(self):
        self.assertEqual(offsets(40, 8), [4, 12])
        self.assertEqual(offsets(42, 6), [3, 9, 15])
        goal = [
            "test",
            "claws",
            240,
            360,
            [
                [side + str(i), side, u, 8, 20]
                for side in "TB"
                for i, u in enumerate((0.25, 0.75))
            ],
        ]
        groups = requests({"branches": [["T0", "T1"], ["B0", "B1"]]})
        seq = propose(goal, groups=groups)
        item = next(seq)
        self.assertEqual(item["forecast"], 4)
        self.assertEqual(item["planned_groups"], 2)
        self.assertEqual(item["insets"]["T0"], item["insets"]["B0"])
        self.assertEqual(len(item["insets"]["B0"]), 2)
        lighter = next(seq)
        self.assertEqual(lighter["priority"], "redistribute")
        self.assertLess(
            lighter["spec"]["parts"][0]["width"], item["spec"]["parts"][0]["width"]
        )
        self.assertEqual(lighter["insets"]["T0"], lighter["insets"]["B0"])
        self.assertEqual(lighter["planned_groups"], 2)

    @unittest.skipUnless(
        os.environ.get("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder"
    )
    def test_two_stops_and_a_joint_on_one_material_mesh(self):
        parts = [
            {"id": k, "side": "top", "at": x, "width": w, "length": 20}
            for k, x, w in [("a", 60, 40), ("b", 180, 32)]
        ]
        goal = [
            "test",
            "joint",
            256,
            380,
            [["a", "T", 60 / 256, 8, 20], ["b", "T", 180 / 256, 16, 20]],
        ]
        brief = {
            "subject": goal,
            "profile": {"a": [[0, 20]], "b": [[0, 12]]},
            "branches": [["a", "b"]],
        }
        item = {
            "spec": {"parts": parts},
            "insets": {"a": [4, 12], "b": [8]},
            "tuck": {},
            "rails": [],
            "first": 0,
        }
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "motion"
            row = make(item, brief, folder, Path(os.environ["FLAT_FOLDER_ROOT"]))
            self.assertEqual(row["status"], "verified", row.get("reason"))
            self.assertEqual(row["parts"], 1)
            self.assertEqual(row["completed_groups"], brief["branches"])
            order = load(folder / "order.json")
            self.assertEqual(
                [len(t.get("insets", [])) for t in order["fan_passes"]], [0, 2, 4]
            )
            self.assertEqual(order["physical"], "unknown")
            self.assertLess(order["max_distance_error"], 1e-6)
            state = load(folder / "state.json")["fold"]
            meta = load(folder / "report.json")["material"]
            seq = stages(item["spec"], meta, 0, item["insets"])
            turns = motion(state, seq)[1].turns
            self.assertGreater(exposed(state, seq, turns, 1), 0)
            turns[0]["direction"] *= -1
            with self.assertRaisesRegex(ValueError, "under another layer"):
                exposed(state, seq, turns, 1)
            with self.assertRaisesRegex(ValueError, "unsupported spacing"):
                stages(item["spec"], meta, 0, {"a": [4, 11]})
