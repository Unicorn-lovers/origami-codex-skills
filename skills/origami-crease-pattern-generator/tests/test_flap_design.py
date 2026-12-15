"""Recompute the part match from physical roots, including a second return."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from creative_design import load, save
from edge_layers import check_square
from flap_design import generate, produce, widths
from shapely import Polygon
from workshop_form import score, target


class FlapDesign(unittest.TestCase):
    def test_paper_and_ray_budgets_ignore_subject_identity(self):
        parts = [
            ["p", "T", 0.2, 21, 23],
            ["q", "B", 0.23, 20, 21],
            ["r", "T", 0.74, 40, 33],
        ]
        subject = ["a", "one", 200, 230, parts]
        proposals, _ = generate(subject)
        self.assertTrue(proposals)
        self.assertEqual(proposals, generate(["b", "two", *subject[2:]])[0])
        for row in proposals:
            spec = row["spec"]
            slots = {(p["width"], p["at"]) for p in spec["parts"]}
            self.assertLessEqual(spec["body"][0] + 2 * sum(w for w, _ in slots), 400)
            self.assertEqual(len(spec["parts"]), 3)
        self.assertIn(22.5, widths(18, 15))
        self.assertNotIn(20, widths(18, 15))

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned solver")
    def test_secondary_pleat_is_scored_from_its_new_frame(self):
        spec = {
            "parts": [
                {"id": "tooth", "side": "top", "length": 36, "width": 48, "at": 100}
            ]
        }
        subject = ["object", "pin", 280, 364, [["tooth", "T", 88 / 280, 24, 36]]]
        item = {"spec": spec, "pleat": {"part": "tooth", "width": 24}}
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "trial"
            row = produce(subject, item, dest, Path(os.environ["FLAT_FOLDER_ROOT"]), 12)
            self.assertEqual(row["status"], "verified")
            self.assertEqual(row["parts"], 1)
            self.assertEqual(
                load(dest.with_name("trial-base") / "trial.json")["parts"], 0
            )
            r = load(dest / "report.json")
            state = load(dest / "state.json")
            self.assertEqual(r["projected"]["tooth"]["width"], 24)
            self.assertEqual(r["projected"]["tooth"]["length"], 36)
            # Both the entire normalized outline and the support are observed.
            contour = Polygon(r["outline"])
            ideal = target(subject)
            self.assertAlmostEqual(
                row["iou"], contour.intersection(ideal).area / contour.union(ideal).area
            )
            self.assertEqual(row["iou"], score(subject, r, state)["iou"])
            for point in state["fold"]["V"]:
                point[0] += 4
            with self.assertRaisesRegex(ValueError, "square material changed"):
                check_square(state)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned solver")
    def test_cli_and_unmodified_scoring(self):
        subject = [
            "fixture",
            "bud",
            216,
            222,
            [["point", "T", 0.5, 40, 32], ["leaf", "L", 0.4, 32, 24]],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out = base / "result"
            save(base / "subject.json", subject)
            subprocess.run(
                [
                    sys.executable,
                    ROOT / "scripts/flap_design.py",
                    base / "subject.json",
                    out,
                    "--budget",
                    "1",
                    "--no-repair",
                    "--flat-folder-dir",
                    os.environ["FLAT_FOLDER_ROOT"],
                ],
                check=True,
                capture_output=True,
            )
            case = load(out / "case.json")
            self.assertFalse(case["repair_enabled"])
            self.assertEqual(case["best"], 0)
            root = out / "trial-0"
            report, state = load(root / "report.json"), load(root / "state.json")
            self.assertEqual(check_square(state)["status"], "pass")
            self.assertEqual(
                score(subject, report, state)["part_details"],
                case["trials"][0]["part_details"],
            )
