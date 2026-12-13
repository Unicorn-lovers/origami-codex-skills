"""Analytic checks for conditional 2-D predictions, independent of Oriedita."""

import copy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import intuition_motion as motion

EXAMPLE = ROOT / "assets/examples/intuition-motion.json"


def simple():
    return {
        "points": {"a": [0, 0], "b": [8, 0], "ref": [0, -1],
                   "near": [1, 2], "far": [7, 2]},
        "held": ["ref"],
        "folds": [{"id": "h", "axis": ["a", "b"], "moving": ["near", "far"]}],
        "measurements": [
            {"id": "height", "kind": "dy", "points": ["ref", "near"],
             "target": 1, "tolerance": 0.1},
            {"id": "span", "kind": "distance", "points": ["near", "far"], "max_change": 0},
        ],
        "alternatives": [
            {"id": "up", "fold": "h", "kind": "shift", "amount": 1},
            {"id": "down", "fold": "h", "kind": "shift", "amount": -1},
        ],
    }


def worked():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def run_example(spec=None):
    return motion.predict(worked() if spec is None else spec, base_dir=EXAMPLE.parent)


class MotionTests(unittest.TestCase):
    def test_signed_parallel_shift_moves_by_twice_offset(self):
        spec = simple()
        before = copy.deepcopy(spec)
        result = motion.predict(spec)
        self.assertEqual(spec, before)
        self.assertEqual(result["status"], "predictions_only")
        self.assertEqual(result["baseline"]["points"]["near"], [1, -2])
        self.assertEqual(result["recommended"], "up")
        for alt, dy in zip(result["alternatives"], [2, -2]):
            self.assertEqual(alt["nominal"]["motion"]["ref"]["drift"], 0)
            self.assertEqual(alt["nominal"]["deltas"], {"height": dy, "span": 0})
            self.assertEqual(alt["change_per_unit"]["height"], 2)
        spec["folds"][0]["axis"].reverse()
        self.assertEqual(motion.predict(spec)["recommended"], "down")
        self.assertEqual(result["folds"][0]["axis"], ["a", "b"])

    def test_rotation_amplifies_distant_motion_and_preserves_span(self):
        spec = simple()
        spec["alternatives"] = [{"id": "swing", "fold": "h", "kind": "turn_deg", "amount": -9}]
        result = motion.predict(spec)
        alt = result["alternatives"][0]
        self.assertTrue(alt["eligible"])
        for name in ("near", "far"):
            radius = math.hypot(*spec["points"][name])
            self.assertAlmostEqual(alt["nominal"]["motion"][name]["drift"],
                                   2 * radius * math.sin(math.radians(9)))
        self.assertAlmostEqual(alt["nominal"]["deltas"]["span"], 0)

    def test_crease_carried_in_material_coordinates(self):
        result = run_example()
        self.assertEqual(result["folds"][0]["assignment"], "V")
        self.assertEqual(result["folds"][1]["assignment"], "M")
        self.assertEqual(result["baseline"]["steps"]["return"]["stage_axis"],
                         [[72, 246], [258, 144]])
        self.assertEqual(result["baseline"]["points"]["tip"], [114, 102])
        self.assertIn("body", result["baseline"]["steps"]["return"]["stationary_on_moving_side"])
        root, tip = result["alternatives"][:2]
        self.assertAlmostEqual(root["nominal"]["motion"]["tip"]["dx"], 4.8)
        self.assertAlmostEqual(root["nominal"]["motion"]["tip"]["dy"], 6.4)
        self.assertAlmostEqual(root["nominal"]["deltas"]["gap"], 0)
        # Composition in the original paper frame: reflect at x+y=150-5√2,
        # then at 0.6x+0.8y=180. The orientation flips at the carried hinge.
        v = 150 - 5 * math.sqrt(2)
        self.assertAlmostEqual(tip["nominal"]["points"]["tip"][0], v + 1.2 * (180 - 1.4*v))
        self.assertAlmostEqual(tip["nominal"]["points"]["tip"][1], v + 1.6 * (180 - 1.4*v))

    def test_guard_precedes_target_and_witness_is_separate(self):
        result = run_example()
        root = result["alternatives"][0]
        self.assertTrue(root["within_targets"])
        self.assertFalse(root["eligible"])
        self.assertIn("max_drift:cheek", root["failures"][0]["reasons"])
        self.assertEqual(result["ranking"], ["tip_in", "pivot", "reverse"])
        self.assertEqual(result["recommended"], "tip_in")
        self.assertEqual(result["witness"]["point"], "near")
        self.assertAlmostEqual(result["witness"]["min_sample_separation"], 9.105254353679188)
        with_gap = worked()
        with_gap["measurements"][2]["max_change"] = 5
        self.assertEqual(run_example(with_gap)["recommended"], "pivot")

    def test_cp_and_fold_correspondence_and_identity(self):
        spec = worked()
        spec["source"] = "two-ear-result/candidate.cp"
        spec["points"]["tip"] = [0, 0]
        for row, fold in enumerate(spec["folds"], 15):
            fold["axis"] = {"line": row}
        spec["source_sha256"] = hashlib.sha256((EXAMPLE.parent / spec["source"]).read_bytes()).hexdigest()
        cp, fold = run_example(spec), run_example()
        self.assertEqual(cp["baseline"], fold["baseline"])
        self.assertEqual(cp["alternatives"], fold["alternatives"])
        spec["source_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "mismatch"):
            run_example(spec)

    def test_no_robust_result_or_no_unmet_target_means_no_recommendation(self):
        spec = simple()
        spec["alternatives"][0]["uncertainty"] = 0.1
        result = motion.predict(spec)
        self.assertAlmostEqual(result["alternatives"][0]["worst_error"], 2)
        self.assertIsNone(result["recommended"])
        spec["max_drift"] = {"far": 2.1}
        result = motion.predict(spec)
        self.assertFalse(result["alternatives"][0]["eligible"])
        self.assertEqual(result["alternatives"][0]["failures"][0]["amount"], 1.1)
        spec = simple()
        spec["measurements"][0]["tolerance"] = 3
        self.assertIsNone(motion.predict(spec)["recommended"])
        spec["measurements"].pop(0)
        result = motion.predict(spec)
        self.assertEqual(result["ranking"], [])
        self.assertIsNone(result["recommended"])
        self.assertIsNone(result["witness"])

    def test_every_target_must_pass(self):
        spec = simple()
        spec["measurements"].append({"id": "other", "kind": "dy", "points": ["ref", "far"],
                                     "target": -3, "tolerance": 1})
        result = motion.predict(spec)
        self.assertEqual(result["alternatives"][0]["worst_error"], 4)
        self.assertIsNone(result["recommended"])

    def test_split_or_reversed_packets_cannot_win(self):
        spec = simple()
        spec["alternatives"][0]["amount"] = 3
        spec["alternatives"][1].update(kind="turn_deg", amount=30)
        result = motion.predict(spec)
        self.assertEqual(result["ranking"], [])
        self.assertTrue(all(a["failures"] for a in result["alternatives"]))
        spec = worked()
        spec["alternatives"][0].update(amount=-65, uncertainty=0)
        # All named points remain on one side except the cheek; also test
        # an axis crossing with the cheek omitted from the moving packet.
        spec["folds"][0]["moving"].remove("cheek")
        self.assertFalse(run_example(spec)["alternatives"][0]["eligible"])

    def test_material_point_has_one_motion_history(self):
        for vertex in (0, 10):
            spec = worked()
            spec["points"]["alias"] = {"vertex": vertex}
            spec["held"].append("alias")
            with self.assertRaises(ValueError):
                run_example(spec)

    def test_invalid_inputs_fail_closed(self):
        for make_bad in (
            lambda s: s.update(held=["tip"]),
            lambda s: s.update(held=[]),
            lambda s: s.update(max_drift={"missing": 1}),
            lambda s: s["points"].update(tip={"vertex": -1}),
            lambda s: s["points"].update(tip={"vertex": True}),
            lambda s: s["points"].update(tip=[math.nan, 2]),
            lambda s: s["points"].update(far=[900, 900]),
            lambda s: s["folds"][0].update(axis={"edge": 0}),
            lambda s: s["folds"][0].update(axis={"edge": -1}),
            lambda s: s["folds"][0].update(carried_by=["return"]),
            lambda s: s["folds"][1].update(axis=["tip", "body"]),
            lambda s: s["folds"][1].update(id="root"),
            lambda s: s["measurements"][0].update(tolerance=0),
            lambda s: s["measurements"][0].update(mx_change=2),
            lambda s: s["alternatives"][0].update(uncertainty=-1),
            lambda s: s["alternatives"][0].update(amount=math.inf),
            lambda s: s["alternatives"][0].update(fold="missing"),
        ):
            spec = worked()
            make_bad(spec)
            with self.subTest(malformed=spec), self.assertRaises(ValueError):
                run_example(spec)

    def test_cli_resolves_source_relative_to_spec_and_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "report.json"
            cmd = [sys.executable, str(ROOT / "scripts/intuition_motion.py"),
                   str(EXAMPLE), "--out", str(out)]
            completed = subprocess.run(cmd + ["--brief"], check=True, cwd=temp,
                                       text=True, capture_output=True)
            self.assertIn("tip_in", completed.stdout)
            self.assertIn("near", completed.stdout)
            self.assertIn("max_drift:cheek", completed.stdout)
            self.assertEqual(json.loads(out.read_text())["recommended"], "tip_in")
            out.write_text("unchanged")
            self.assertNotEqual(subprocess.run(cmd, cwd=temp, capture_output=True).returncode, 0)
            self.assertEqual(out.read_text(), "unchanged")


if __name__ == "__main__":
    unittest.main()
