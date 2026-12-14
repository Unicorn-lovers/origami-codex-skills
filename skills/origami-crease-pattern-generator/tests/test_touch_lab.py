"""Check the published-figure audit without depending on network or paper trials."""

import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import touch_lab as lab  # noqa: E402


class TouchLabTests(unittest.TestCase):
    def test_axis_and_missing_points(self):
        self.assertEqual(lab.read_bend(340.293), 62)
        self.assertEqual(lab.read_bend(451.817), 30)
        with self.assertRaises(ValueError):
            lab.read_bend(0)
        with self.assertRaises(ValueError):
            lab.forecast([40.0, 40.0])
        with self.assertRaises(ValueError):
            lab.evaluate(0, lab.MARKERS_PT[0][0], [])

    def test_exact_log_curve(self):
        predicted = lab.forecast([50 - 2 * math.log(t) for t in lab.EARLY_S])
        self.assertEqual(len(predicted), 3)
        for p, t in zip(predicted, (2, 5, 10)):
            self.assertAlmostEqual(p, 50 - 2 * math.log(t))

    def test_later_angles_change_errors_but_never_forecasts(self):
        self.assertLess(max(lab.EARLY_S), min(lab.LATER_S))
        early, later = lab.MARKERS_PT[0]
        original = lab.evaluate(0, early, later)
        changed = lab.evaluate(0, early, (360, 361, 362))
        self.assertEqual(original["predicted_deg"], changed["predicted_deg"])
        for key in ("log_mae_deg", "constant_1s_mae_deg"):
            self.assertNotEqual(original[key], changed[key])

    def test_reproduce_figure_check_with_provenance(self):
        output = subprocess.check_output([sys.executable, ROOT / "scripts/touch_lab.py"])
        result = json.loads(output)
        self.assertIn("2019jamdsm0004", result["source"])
        self.assertEqual(result["basis"], "published_figure_digitized_means")
        self.assertEqual(result["local_paper_trial"], "not_run")
        short, long = result["series"]
        self.assertEqual((short["hold_s"], long["hold_s"]), (0, 20))
        self.assertEqual(short["early_digitized_deg"], [45.0, 42.8, 40.9])
        self.assertEqual(long["later_digitized_deg"], [50.4, 48.1, 46.6])
        for row, log_mae, baseline in ((short, 0.881, 2.967), (long, 0.877, 4.633)):
            self.assertEqual(row["log_mae_deg"], log_mae)
            self.assertEqual(row["constant_1s_mae_deg"], baseline)


if __name__ == "__main__":
    unittest.main()
