"""Small simulated sequences only."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from creative_design import save
from motif_transfer import _trial, material_match, measure, reuse, signature, transfer
from practice_geometry import replay
from practice_search import digest

A = ((1, 2, 0), (1, 3, 1))
ITEM = {
    "source": A,
    "motif": A,
    "metric": "compactness",
    "sign": -1,
    "active": True,
    "checks": [],
}


class TestMotifs(unittest.TestCase):
    def test_parallel_assignments_from_material(self):
        for pair, expected in [
            (A, True),
            (((0, 2, 0), (2, 2, 1)), False),
            (((0, 1, 0), (4, 1, 0)), False),
        ]:
            _, cp = replay(pair)
            evidence = material_match((), pair, cp)
            self.assertEqual(bool(evidence["parallel_mv"]), expected)
            marks = {e["line"]: e["assignment"] for e in evidence["new_lines"]}
            for i, j in evidence["parallel_mv"]:
                self.assertEqual({marks[i], marks[j]}, {"M", "V"})

    def test_width_prediction_and_controls(self):
        for motif in [A, ((0, 2, 0), (4, 1, 0))]:
            t = _trial(((3, 1, 1),), motif, "compactness", -1, measure)
            self.assertAlmostEqual(t["first_axis_ratio"], t["parallel_prediction"])
            self.assertEqual(
                set(t["states"]), {"start", "first", "second", "rotated", "pair"}
            )
            self.assertAlmostEqual(
                t["gain"],
                min(v["compactness"] for k, v in t["states"].items() if k != "pair")
                - t["states"]["pair"]["compactness"],
            )
            self.assertAlmostEqual(
                t["states"]["pair"]["compactness"]
                / t["states"]["start"]["compactness"],
                t["area_ratio"] / t["perimeter_ratio"] ** 2,
            )

    def test_holdout_and_provenance(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            row, _ = replay(A)
            save(
                folder / "practice.json",
                {"basis": "simulated", "records": [row], "digest": digest([row])},
            )
            save(folder / "memory.json", {"techniques": [ITEM]})
            report = transfer([folder], count=1)
            item = report["items"][0]
            self.assertFalse(item["supported"])
            self.assertEqual(item["novelty"], "unknown")
            self.assertNotIn(
                signature(item["new_contexts"][0]["states"]["start"]),
                [signature(s) for s in row["states"]],
            )
            with self.assertRaises(ValueError):
                transfer([folder, folder], count=1)
            save(
                folder / "memory.json",
                {"techniques": [{**ITEM, "source": [[1, 4, 0], [2, 1, 0]]}]},
            )
            with self.assertRaises(ValueError):
                transfer([folder], count=1)

    def test_layer_limit_and_unresolved_ablation(self):
        data = {"basis": "simulated", "items": [{**ITEM, "supported": True}]}
        start = ((0, 2, 0),)
        self.assertEqual(reuse(data, start, "compactness", -1)["plan"], start + A)
        self.assertIsNone(reuse(data, start, "compactness", -1, max_layers=2)["plan"])
        self.assertIsNone(reuse(data, start, "area", -1)["plan"])

        def incomplete(p):
            if p == start + A[:1]:
                raise ValueError("missing")
            return measure(p)

        row = _trial(start, A, "compactness", -1, incomplete)
        self.assertEqual(row["status"], "unresolved")
        self.assertEqual(row["reasons"], {"first": "missing"})
