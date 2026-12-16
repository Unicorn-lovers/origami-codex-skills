"""Check conservation, shared stock and finite bend screens independently."""

import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

from shapely.geometry import shape

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from paper_flow import _bend, _seam_layers, analyze, forecast
from reachable_design import make


def paired():
    rows = [
        {"id": side + str(i), "side": side, "width": 20, "length": 10, "at": x}
        for side in ("top", "bottom")
        for i, x in enumerate((60, 240))
    ]
    return {
        "spec": {"parts": rows},
        "body": [320, 380],
        "first": 0,
        "tuck": {},
        "rails": [],
    }


class PaperFlow(unittest.TestCase):
    def test_strip_budget_and_bend_limits(self):
        plan = paired()
        plan["insets"] = {"top0": [1, 3, 5, 7, 9]}
        r = forecast(plan, sheet_mm=200, thickness_mm=0.2)
        self.assertEqual(r["reserved_run"], [80, 0])
        self.assertEqual(r["parts"]["top0"]["root_slack"], [50, 160])
        self.assertEqual(r["parts"]["top0"]["shared"], ["bottom0"])
        self.assertLess(r["min_margin_mm"], 0)
        self.assertEqual(r["risk_count"], 1)
        self.assertGreater(
            forecast(plan, sheet_mm=2000, thickness_mm=0.2)["min_margin_mm"], 0
        )
        with self.assertRaisesRegex(ValueError, "invalid sheet"):
            forecast(plan, gap_mm=-1)
        packet = _bend((1, 0.1, 0, 0.25), 5, 180, 4)
        self.assertAlmostEqual(packet["reserve_mm"], math.pi / 4)
        self.assertEqual(packet["stiffness_ratio"], [5, 125])
        self.assertAlmostEqual(packet["slip_mm"], math.pi * 0.4)
        self.assertGreater(
            packet["margin_mm"], _bend((1, 0.1, 0.1, 0.25), 5, 180, 4)["margin_mm"]
        )

    def test_adjacent_seams_share_a_point_not_a_ply(self):
        import numpy as np

        xy = np.array([[i, 0] for i in range(4)])
        edges = {(0, 1): {1, 2}, (1, 2): {3, 4}, (0, 2): {5, 6}, (2, 3): {6, 7}}
        self.assertEqual(
            _seam_layers({"moving_faces": [1, 3, 5], "axis_index": 1}, edges, xy), 2
        )

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_source_area_and_replay(self):
        item = paired()
        rows = [
            [p["id"], p["side"][0].upper(), p["at"] / 320, 20, 10]
            for p in item["spec"]["parts"]
        ]
        subject = ["study", "pairs", 320, 380, rows]
        b = {
            "subject": subject,
            "profile": {name: [[0, 12]] for name, *_ in rows},
            "arch": ["y", -12],
            "branches": [["top0", "top1"], ["bottom0", "bottom1"]],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mapped"
            row = make(item, b, path, Path(os.environ["FLAT_FOLDER_ROOT"]), joint=True)
            self.assertEqual(row["status"], "verified", row.get("reason"))
            data = json.loads(json.dumps(analyze(path, subject), allow_nan=False))
            zones = [data["body"], *data["parts"].values()]
            self.assertAlmostEqual(sum(z["paper"] for z in zones), 400**2)
            for z in zones:
                self.assertAlmostEqual(shape(z["source"]).area, z["paper"], places=4)
            self.assertEqual(data["parts"]["top0"]["shared"], ["bottom0"])
            self.assertEqual(len(data["stations"]), 2)
            self.assertEqual(data["thickness"]["physical"], "unknown")
            with (path / "pose.fold").open("ab") as ff:
                ff.write(b" ")
            with self.assertRaisesRegex(ValueError, "different CP or pose"):
                analyze(path, subject)
