"""Paired postselection and allocation invariants for one-square designs."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import economy
from compose_parts import layout
from creative_design import load
from pleated_limb import pattern

SUBJECT = [
    "植物",
    "葉と芽",
    190,
    214,
    [["芽", "T", 0.4, 18, 27], ["葉", "R", 0.6, 45, 28]],
]


def trial(t, hit, peak):
    return {
        "status": "verified",
        "finished_s": t,
        "parts": hit,
        "iou": 0.88,
        "layer_budget": {
            "coverage": 0.28,
            "peak": peak,
            "fragile_peak": peak,
            "concentration": 0.1,
        },
    }


class Economy(unittest.TestCase):
    def test_unique_compatible(self):
        choices = list(economy.propose(SUBJECT, thin=["芽"], allow=["葉"]))
        self.assertGreaterEqual(len(choices), 3)
        self.assertEqual(len(choices), len({x["key"] for x in choices}))
        for c in choices:
            _, meta = layout(c["spec"])
            self.assertEqual(meta["parts"].keys(), {"芽", "葉"})
            if c.get("returns"):
                pattern(c["spec"], c["returns"])
        self.assertEqual(choices[0], next(economy.propose(SUBJECT)))
        with self.assertRaises(ValueError):
            next(economy.propose(SUBJECT, allow=["extra"]))

    def test_frontier_and_deadline(self):
        c = {
            "budget": 3,
            "seconds": 4,
            "trials": [
                trial(2, 0.9, 17),
                trial(4, 0.9, 13),
                trial(5, 1, 21),
                trial(6, 1, 2),
            ],
        }
        self.assertEqual(economy._select(c, True), (1, [1]))
        i, frontier = economy._select(c, False)
        self.assertEqual(frontier, [1, 2])
        self.assertIn(i, frontier)
        c["trials"][0]["status"] = "unresolved"
        c["trials"][1].pop("layer_budget")
        self.assertEqual(economy._select(c, True), (None, []))

    def test_adaptive_rescored_and_audit_failure(self):
        rows = [trial(1, 0.8, 17), trial(2, 0.8, 5), trial(3, 0.9, 3)]
        effects = [r.pop("layer_budget") for r in rows]
        effects[2] = ValueError("partition mismatch")
        c = {
            "subject": SUBJECT,
            "trials": rows,
            "budget": 3,
            "seconds": 1.5,
            "best": 2,
            "timed_best": 0,
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(economy, "inspect", side_effect=effects),
        ):
            economy.assess(c, tmp)
            self.assertEqual(c["native_best"], 2)
            self.assertEqual(c["best"], 1)
            self.assertEqual(c["timed_best"], 0)
            self.assertIn("layer_error", c["trials"][2])
            self.assertEqual(load(Path(tmp) / "case.json"), c)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_real_trial(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "case"
            c = economy.plan(
                SUBJECT,
                out,
                Path(os.environ["FLAT_FOLDER_ROOT"]),
                budget=1,
                seconds=0.0001,
            )
            self.assertEqual(c["best"], 0)
            self.assertEqual(c["pareto"], [0])
            self.assertIsNone(c["timed_best"])
            row = c["trials"][0]
            z = row["layer_budget"]
            self.assertAlmostEqual(row["estimated"]["coverage"], z["coverage"])
            self.assertEqual(row["max_layers"], z["peak"])
            self.assertTrue(z["critique"][0]["paper_points"])
            self.assertEqual(
                json.loads(json.dumps(c, allow_nan=False)), load(out / "case.json")
            )


if __name__ == "__main__":
    unittest.main()
