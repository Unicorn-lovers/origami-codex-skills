"""Numerical and protocol tests. No media or measurements from participants."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import material_experience as app
import touch
from intuition_memory import files
from touch_demo import sample


class MaterialExperience(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.manifest = self.root / "records.json"
        self.evidence = self.root / "source.txt"
        self.evidence.write_text("fixture")

    def test_empty_and_synthetic(self):
        spec, _, outcome = sample()
        folder = self.root / "trials"
        touch.start(folder, spec)
        touch.finish(folder / spec["id"], outcome, paths=[self.evidence])
        data = {"phase": "release_deg", "tolerance_deg": 3, "trials": []}
        self.manifest.write_text(json.dumps(data))
        self.assertIsNone(app.risk(app.fit(folder, self.manifest), {}, 3))
        data["trials"].append(
            {
                "id": spec["id"],
                "work": "test",
                "site": [0.1, 0.8],
                "sources": [{"kind": "note", "path": "source.txt"}],
            }
        )
        self.manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "authorized"):
            app.fit(folder, self.manifest)
        with self.assertRaisesRegex(ValueError, "synthetic"):
            app.fit(folder, self.manifest, observed=True)

    def test_evidence_coordinates_and_hash(self):
        hashes = [files([self.evidence])[0]["sha256"]]
        source = {
            "kind": "video",
            "path": "source.txt",
            "point": [0.1, 0.9],
            "time_s": 0,
        }
        self.assertEqual(app._evidence(self.root, source, hashes), hashes[0])
        for patch in (
            {"frame": 0},
            {"kind": "photo"},
            {"point": [1.2, 0.6]},
            {"time_s": -1},
            {"path": "../source.txt"},
        ):
            with self.assertRaises(ValueError):
                app._evidence(self.root, source | patch, hashes)
        self.evidence.write_text("changed")
        with self.assertRaisesRegex(ValueError, "match"):
            app._evidence(self.root, source, hashes)

    def test_phase_failure_and_censoring(self):
        spec, _, _ = sample()
        target = spec["context"]["turn_deg"]
        row = {
            "spec": spec,
            "reason": "complete",
            "values": {
                "release_deg": target - 2,
                "later_deg": target - 7,
                "held_deg": None,
            },
        }
        self.assertEqual(app._outcome(row, "release_deg", 3), (0, -2))
        self.assertEqual(app._outcome(row, "later_deg", 3), (1, -7))
        self.assertEqual(app._outcome(row, "held_deg", 3), (None, None))
        self.assertEqual(
            app._outcome(row | {"reason": "unsafe"}, "held_deg", 3), (1, None)
        )
        self.assertEqual(
            app._outcome(row | {"reason": "confounded"}, "later_deg", 3), (None, None)
        )

    def test_repetition_cannot_supply_independent_works(self):
        rows = [
            (work, layers, int(layers == 6)) for work in range(6) for layers in (1, 6)
        ]
        result = app._calibrate(rows)
        self.assertEqual(result["status"], "usable")
        self.assertLess(result["risks"]["1"], result["risks"]["6"])
        self.assertEqual(result, app._calibrate(rows + [rows[0]] * 10))
        self.assertEqual(app._calibrate(rows[:4] * 20)["status"], "insufficient_groups")
        self.assertEqual(
            app._calibrate([(i, n, 1) for i, n, _ in rows])["status"],
            "no_transfer_gain",
        )
        validation = result["leave_work_out"]
        self.assertAlmostEqual(validation["pooled_brier"], 0.25)
        self.assertAlmostEqual(validation["brier"], (0.5 / 6) ** 2)

    def test_reader_requires_one_supported_stratum(self):
        # In-memory format fixture only. No fitting or observation files.
        paper = {"stock": "fixture", "thickness_mm": 0.1}
        table = paper | {
            "status": "usable",
            "basis": "paper",
            "stiffness": None,
            "context": {},
            "works_per_layer": {"3": 4},
            "risks": {"3": 0.6},
        }
        model = {"basis": "observed_declared", "tables": [table]}
        self.assertEqual(app.risk(model, paper, 3), 0.6)
        self.assertIsNone(app.risk(model, paper, 4))
        self.assertIsNone(app.risk(model, paper | {"stiffness": 2}, 3))
        self.assertIsNone(app.risk(model, paper | {"thickness_mm": 0.2}, 3))
        self.assertIsNone(app.risk(model | {"basis": "synthetic"}, paper, 3))
        model["tables"].append(table | {"basis": "visual"})
        self.assertIsNone(app.risk(model, paper, 3))
        self.assertEqual(app.risk(model, paper | {"basis": "paper"}, 3), 0.6)
