"""Intervention checks on one-sheet CPs and material histories."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from crease_roles import probe_pattern, probe_steps
from creative_design import load

BOUNDARY = "1 0 0 2 0\n1 2 0 2 1\n1 2 1 0 1\n1 0 1 0 0\n"
PLEAT = "3 0.5 0 0.5 1\n2 1 0 1 1\n"


class TestRoles(unittest.TestCase):
    def pattern(self, lines, **options):
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "study.cp"
            f.write_text(BOUNDARY + lines, encoding="utf-8")
            result = probe_pattern(f, **options)
            self.assertEqual(f.read_text(encoding="utf-8"), BOUNDARY + lines)
            return json.loads(json.dumps(result, allow_nan=False))

    def test_unchanged_outline_can_move_a_remote_tip(self):
        result = self.pattern(PLEAT)
        first = result["probes"][0]
        self.assertEqual(first["sources"], [5])
        end = first["samples"][-1]
        self.assertEqual(end["remote_faces"], [2])
        self.assertEqual(end["new_area"], 0)
        self.assertEqual(end["lost_area"], 0)
        self.assertAlmostEqual(end["part_shift"]["4"], 1)
        self.assertFalse(end["omission_candidate"])
        self.assertEqual(result["parts"][4]["influences"], [0, 1])
        self.assertTrue(result["reserve"])
        role = result["source_roles"][0]
        self.assertEqual(role["source"], 5)
        self.assertEqual(role["remote_faces"], [2])
        self.assertEqual(role["part_response"], [0])
        self.assertEqual(role["deep_boundary_faces"], [0, 1])
        relaxed = self.pattern(PLEAT, protect=[0, 1])
        trial = relaxed["probes"][0]
        self.assertEqual(trial["preserved_at_deg"], [30, 90, 180])
        self.assertTrue(trial["samples"][-1]["omission_candidate"])

    def test_blocked_single_runs_and_cooperating_hinges(self):
        path = ROOT / "assets/examples/validated-crane-base.cp"
        result = probe_pattern(path)
        self.assertTrue(
            any(
                t["kind"] == "linked" and t["samples"][-1]["status"] == "predicted"
                for t in result["probes"]
            )
        )
        blocked = [
            t
            for t in result["probes"]
            if t["kind"] == "run" and t["samples"][-1]["status"] == "unknown"
        ]
        self.assertTrue(blocked)
        self.assertTrue(
            all("omission_candidate" not in t["samples"][-1] for t in blocked)
        )
        self.assertTrue(any("witness" in t["samples"][-1] for t in blocked))

    def test_no_extrapolation_on_inconsistent_baseline(self):
        result = self.pattern("3 0 0.5 2 0.5\n2 1 0 1 0.5\n")
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(result["probes"])
        with self.assertRaises(ValueError):
            self.pattern(PLEAT, protect=[123])

    def test_unknown_sign_and_boundary_indices(self):
        data = {
            "vertices_coords": [[0, 0], [1, 0], [1, 1], [0, 1]],
            "edges_vertices": [[0, 1], [1, 2], [2, 3], [3, 0], [1, 3]],
            "edges_assignment": ["B", "B", "B", "B", "U"],
        }
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sheet.fold"
            path.write_text(json.dumps(data), encoding="utf-8")
            t = probe_pattern(path)["probes"][0]
            self.assertEqual(list(t["sources"]), [4])
            self.assertEqual(t["samples"][0]["reason"], "unsigned_hinge")
            self.assertEqual(t["samples"][-1]["status"], "predicted")

    def test_material_and_stack_versus_outline(self):
        steps = load(ROOT / "assets/colors/boat.json")["steps"]
        r = probe_steps(steps, protect=[0, 2])
        self.assertEqual({h["step"] for h in r["hinges"]}, set(range(1, 6)))
        self.assertAlmostEqual(r["hidden_area"], 0.125)
        self.assertAlmostEqual(
            r["probes"][-1]["opened"]["exposed_material_area"], 0.0625
        )
        swap = r["probes"][0]["reverse_stack"]
        self.assertFalse(swap["part_shift"])
        self.assertEqual(swap["outline_change"], 0)
        self.assertAlmostEqual(swap["front_reverse_change"], 0.1875)
        self.assertFalse(swap["measured_match"])
        self.assertEqual(
            r["probes"][3]["preserved_offsets"], [-2 / 64, -1 / 64, 1 / 64, 2 / 64]
        )

    def test_prefix_and_unresolved_subsequent_step(self):
        # A later line depends on a preceding diagonal moving material outside
        # its initial footprint. Omitting that diagonal blocks replay.
        steps = [
            {"a": [0, 0], "b": [1, 0.5], "p": [0.5, 1]},
            {"a": [0, -0.25], "b": [1, -0.25], "p": [0, -1]},
        ]
        earlier = probe_steps(steps, through=1)
        self.assertEqual(len(earlier["steps"]), 1)
        self.assertEqual(
            probe_steps(steps)["probes"][0]["deletion"]["status"], "unknown"
        )
        with self.assertRaises(ValueError):
            probe_steps(steps, through=3)
