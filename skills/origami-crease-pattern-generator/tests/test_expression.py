"""Numerical fixtures only. The test ballots do not come from participants."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from creative_design import load, save
from expression import choose, cues, main, profiles, reframe
from packet_fold import simulate
from practice_geometry import replay
from practice_search import design, digest
from trial_ratings import prepare


class Expression(unittest.TestCase):
    def test_pose_and_color_depend_on_stack_direction(self):
        above, below = [cues(((0, 2, u),)) for u in range(2)]
        self.assertAlmostEqual(above["metrics"]["lift"], 0.25)
        self.assertEqual(above["lift_side"], "above")
        self.assertEqual(below["lift_side"], "below")
        self.assertGreater(above["metrics"]["duality"], 0.5)
        self.assertEqual(below["metrics"]["duality"], 0)
        self.assertIsNone(below["reverse_displacement"])
        self.assertIsNone(below["metrics"]["distance"])

    def test_intents_and_abstention(self):
        items = [
            {"id": i, "plan": [1], "metrics": {"a": a, "b": b}, "preference": s}
            for i, (a, b, s) in enumerate(
                [(1, 0.2, None), (0.4, 0.6, 0.7), (0.2, 0.1, 0.9)]
            )
        ]
        top, frontier, used = choose(items, ("a", "b"))
        self.assertEqual(top["id"], 0)
        self.assertFalse(used)
        self.assertEqual(frontier, [0, 1])
        self.assertEqual(choose(items, ("b", "a"))[0]["id"], 1)
        items[0]["preference"] = 0.2
        top, _, used = choose(items, ("a", "b"))
        self.assertTrue(used)
        self.assertEqual(top["id"], 1)
        self.assertEqual(choose(items, ("a", "b"), allow_preference=False)[0]["id"], 0)

    def test_reframe_preserves_prefix_and_limits(self):
        source = design(
            {
                "targets": {"reverse": 0.4},
                "prefix": [[2, 1, 0]],
                "paper": {"thickness_mm": 0.1},
                "max_stack_mm": 0.7,
            },
            8,
            32,
        )
        original = deepcopy(source)
        report, cp = reframe(source, 8)
        self.assertEqual(source, original)
        self.assertGreater(report["source"]["loss"], report["original_best_loss"])
        for t in report["trials"]:
            self.assertEqual(t["plan"][0], (2, 1, 0))
        final = report["selected_state"]
        self.assertLessEqual(max(t["layers"] for t in final["states"]), 7)
        self.assertEqual(simulate(final["steps"])["cp"], cp)
        self.assertIsNone(report["human_judgment"])
        self.assertIsNone(report["physical_test"])
        for k, floor in report["retained"].items():
            self.assertGreaterEqual(
                report["trials"][report["selected"]]["metrics"][k], floor
            )
        source["trials"][0]["cp_sha256"] = "altered"
        with self.assertRaises(ValueError):
            reframe(source, 2)

    def test_reproduce_and_omit(self):
        records = [replay(((0, 1, 1), (4, 2, 0), (3, 1, 1)))[0]]
        archive = {"basis": "simulated", "digest": digest(records), "records": records}
        report, cp = reframe(archive, 6, 43, "departure")
        self.assertIn("omit", [t["kind"] for t in report["trials"]])
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "source.json"
            folder = Path(tmp) / "paper"
            save(file, archive)
            with patch.object(
                sys,
                "argv",
                [
                    "expression.py",
                    "branch",
                    str(file),
                    str(folder),
                    "--budget",
                    "6",
                    "--seed",
                    "43",
                    "--intent",
                    "departure",
                ],
            ):
                main()
            self.assertEqual((folder / "candidate.cp").read_text(), cp)
            self.assertEqual(
                load(folder / "branch.json")["selected"], report["selected"]
            )
        archive["digest"] = "changed"
        with self.assertRaises(ValueError):
            reframe(archive, 1)

    def test_people_stay_separate_and_consent_is_required(self):
        self.assertEqual(profiles([])["basis"], "no_responses")
        records = [
            {
                "target_id": "trial",
                "trial": 1,
                "arm": arm,
                "status": "scored",
                "steps": replay(((0, i, 0),))[0]["steps"],
            }
            for i, arm in enumerate("ABCD", 1)
        ]
        ballot, key = prepare(
            {
                "targets": [{"id": "trial", "outline": [[0, 0], [1, 0], [1, 1]]}],
                "trials": 1,
                "records": records,
            }
        )
        ballot.update(rater="first", human_confirmed=True)
        for i, row in enumerate(ballot["items"], 1):
            row["beauty"] = i
        same = deepcopy(ballot)
        same["rater"] = "second"
        for row in same["items"]:
            row["beauty"] = 2
        ratings = profiles([(key, [ballot, same])], True)
        individual = ratings["raters"]
        self.assertEqual(
            individual["first"]["dimensions"]["beauty"]["balanced_binary_blocks"], 6
        )
        self.assertEqual(
            individual["second"]["dimensions"]["beauty"]["balanced_binary_blocks"], 0
        )
        self.assertEqual(
            individual["first"]["dimensions"]["beauty"]["status"], "insufficient_groups"
        )
        with self.assertRaises(ValueError):
            profiles([(key, [ballot])])
        with self.assertRaises(ValueError):
            profiles([(key, [ballot, ballot])], True)
        ballot["items"][0]["steps"] = []
        with self.assertRaises(ValueError):
            profiles([(key, [ballot])], True)

    def test_opposite_ranking_on_supported_shapes(self):
        # Synthetic fixture only. Keep every trial and work separate.
        from preference import score_outline

        targets = [
            {"id": str(k), "outline": [[0, 0], [1, 0], [1, 0.60 + k * 0.01]]}
            for k in range(6)
        ]
        records = []
        for k, t in enumerate(targets):
            for arm, offset in zip("ABCD", [0.55, 0.64, 0.75, 0.83]):
                x = offset + k * 0.005
                records.append(
                    {
                        "target_id": t["id"],
                        "trial": 1,
                        "arm": arm,
                        "status": "scored",
                        "steps": [{"a": [x, 0], "b": [x, 1], "p": [1, 1]}],
                    }
                )
        a, key = prepare({"targets": targets, "trials": 1, "records": records})
        a.update(rater="a", human_confirmed=True)
        b = deepcopy(a)
        b["rater"] = "b"
        for p, q in zip(a["items"], b["items"]):
            p["beauty"] = 1 if p["steps"][0]["a"][0] < 0.7 else 5
            q["beauty"] = 6 - p["beauty"]
        models = profiles([(key, [a, b])], True)["raters"]
        outline = [[0, 0], [0.8, 0], [0.8, 1], [0, 1]]
        self.assertGreater(score_outline(models["a"], outline), 0.5)
        self.assertLess(score_outline(models["b"], outline), 0.5)

    def test_raised_material_pose(self):
        from expression import raised
        from shapely import Polygon

        for under in (0, 1):
            plan = ((3, 2, 0), (4, 2, 1), (1, 3, under))
            model = raised(plan)
            self.assertAlmostEqual(
                sum(Polygon(f["uv"]).area for f in model["faces"]), 1
            )
            zs = [p[2] for f in model["faces"] for p in f["xyz"]]
            self.assertAlmostEqual(max(map(abs, zs)), cues(plan)["metrics"]["lift"])
            self.assertAlmostEqual(max(zs) if under else min(zs), 0)
            self.assertLess(model["max_distance_error"], 1e-9)
            self.assertIsNone(model["collision_check"])
