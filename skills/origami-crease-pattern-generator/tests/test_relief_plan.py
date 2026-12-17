"""Material spacing and independent tip dimensions on a single sheet."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from delta_plan import _place
from relief_plan import _cross, _feed, _pack, _shift, _spacing, offers, select


class ReliefPlan(unittest.TestCase):
    def test_two_edge_rays_share_one_clearance_interval(self):
        edge = [("edge", "T", 0.4, 28.8, 24)]
        tip = [("tip", "T", 0.6, 6, 24)]
        dims = (24, 0)
        outer = next(x for x in _feed(edge, 0, dims, 24) if x[0] == 14.4)
        inner = next(_feed(tip, 0, dims, 24))
        bank, rails = _pack([edge, tip], dims, [outer, inner], "relief")
        self.assertEqual(rails, {1: (16, 6)})
        self.assertAlmostEqual(bank.route.free, 400 - 4 * (14.4 + 18) - 10)
        # The edge rays extend 25.6 and 14. The return at the second
        # station takes 5 from the centre distance in the shortened chart.
        gaps = _spacing(bank)
        self.assertAlmostEqual(gaps[0], 25.6 + 14 - 5)

        def place(room):
            clear = (0, bank.route.free - room)
            return _place(bank, 0, (0, 0), clear, True, separations=gaps)

        # Guards and three half-unit clearances require 63.5.
        self.assertIsNone(place(63))
        left, right = place(64)[1]
        self.assertAlmostEqual(right["at"] - left["at"], 35.1)

    def test_one_strip_can_draw_from_unequal_depths(self):
        rows = [("near", "L", 0.5, 36, 18), ("far", "R", 0.5, 36, 24)]
        bank = next(
            b
            for b in _cross(rows, 1, 72)
            if b.route.margins == (18, 24) and len(b.route.wings) == 1
        )
        self.assertEqual(bank.route.free, 328)
        self.assertEqual(bank.ends, {"near": 18, "far": 24})
        self.assertEqual(bank.widths, {"near": 36, "far": 36})

    def test_active_return_preserves_two_independent_tips_after_renaming(self):
        for tip, pad in (("x", "y"), ("ridge", "fan")):
            rows = [(tip, "T", 0.5, 6.93, 27.72), (pad, "B", 0.5, 16.17, 20.79)]
            p = next(offers(["study", tip, 305.29, 344.56, rows], []))
            self.assertEqual(p["forecast"], 2)
            self.assertEqual(p["long_shapes"], [tip])
            self.assertEqual(p["tuck"], {pad: 20.79})
            ((axis, at, raw, final),) = p["rails"]
            self.assertEqual(axis, 0)
            self.assertAlmostEqual(at - (raw - final) / 2, 305.29 / 2)
            for part in p["spec"]["parts"]:
                self.assertEqual(part["at"], at)
                name = part["id"]
                (slope,) = p["spec"]["spokes"][name]
                root = 2 * part["length"] * slope - (raw - final)
                self.assertAlmostEqual(root, 6.93 if name == tip else 16.17)
                self.assertEqual(part["length"], 27.72)

    def test_freeing_a_corner_preserves_opposite_end_and_next_station(self):
        rows = [
            ("near", "T", 0.23, 6, 24),
            ("back", "B", 0.20, 22, 20),
            ("next", "T", 0.55, 6, 24),
        ]
        for offset, expected in ((69, 32.99), (63, 32.5)):
            parts = [
                {"id": n, "side": side, "width": 30, "at": at}
                for n, side, at in [
                    ("near", "top", 28),
                    ("back", "bottom", 28),
                    ("next", "top", offset),
                ]
            ]
            item = {
                "first": 0,
                "body": [100, 150],
                "depths": [(20, 20), (0, 0)],
                "clearance": [(0, 0), (0, 0)],
                "spec": {"parts": parts},
                "rails": [[0, 28, 16, 6], [0, offset, 16, 6]],
            }
            self.assertTrue(_shift(item, rows, 0, 1, 0.08, outer=True))
            x = item["rails"][0][1]
            self.assertAlmostEqual(x, expected, places=5)
            self.assertEqual([p["at"] for p in parts], [x, x, offset])
            self.assertEqual(item["rails"][1][1], offset)
            self.assertLess(abs((x - 5) / 100 - 0.20), 0.08)

    def test_one_verified_sheet_must_meet_every_limit(self):
        subject = [
            "test",
            "shape",
            100,
            100,
            [("a", "T", 0.35, 5, 24), ("b", "T", 0.65, 14, 18)],
        ]
        partial = {
            "status": "verified",
            "intermediate_peak": 33,
            "max_layers": 33,
            "layer_budget": {"thin_peak": 15, "concentration": 0.3},
            "body": [100, 100],
            "retained_four": ["a"],
            "retained_short": ["b"],
            "completed_groups": [["a", "b"]],
            "spine": [{}],
            "parts": 0.8,
            "iou": 0.97,
            "finished_s": 1,
        }
        full = dict(partial, parts=1, iou=0.84, finished_s=3)
        case = {
            "subject": subject,
            "requested_groups": [["a", "b"]],
            "trials": [
                partial,
                dict(full, intermediate_peak=52, finished_s=2),
                dict(full, status="unresolved"),
                full,
            ],
        }
        self.assertEqual(select(case), 3)
        self.assertEqual(select(case, seconds=2), 0)
        self.assertIsNone(select(case, seconds=0.5))
