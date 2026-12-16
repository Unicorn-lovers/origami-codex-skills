"""The two projected ends, intervening pleats and body share one material budget."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from delta_plan import Bank
from sheet_plan import Route
from split_plan import offers
from weave_plan import _channels, _locate, _prepare, _representable, select, train, trim


def paired(name):
    rows = [[name, "T", 0.5, 5.25, 21], ["short", "B", 0.5, 15.75, 13]]
    subject = ["study", name, 300, 358, rows]
    parts = [
        {"id": n, "at": 150, "length": 21, "width": 31.5, "side": side}
        for (n, *_), side in zip(rows, ["top", "bottom"], strict=True)
    ]
    return subject, {
        "spec": {"parts": parts},
        "insets": {n: [7.875] for n, *_ in rows},
        "body": subject[2:4],
        "tuck": {},
        "long_shapes": [name],
        "forecast": 1,
    }


class WholeSheet(unittest.TestCase):
    def test_shared_mouth_is_selected_from_targets_in_both_orientations(self):
        for axis, sides in enumerate(("TB", "LR")):
            body = [305.29, 344.56]
            if axis:
                body.reverse()
            for w in (16.17, 30.03):
                for length in (20.79, 27.72):
                    rows = [
                        ["tip", sides[0], 0.43, 6.93, 27.72],
                        ["pad", sides[1], 0.43, w, length],
                    ]
                    p = next(offers(["study", "strip", *body, rows], []))
                    self.assertEqual(p["forecast"], 2)
                    self.assertEqual(p["body"], body)
                    self.assertEqual(p["long_shapes"], ["tip"])
                    a, b = p["spec"]["parts"]
                    self.assertEqual(a["at"], b["at"])
                    self.assertEqual(a["width"], b["width"])
                    i, at, raw, final = p["rails"][0]
                    self.assertEqual((i, at), (axis, a["at"]))
                    self.assertAlmostEqual(
                        at - (raw - final) / 2, 0.43 * body[i], places=3
                    )
                    self.assertEqual(p["tuck"].get("pad", b["length"]), length)
                    slope = p["spec"]["spokes"].get("pad", [0.75])[0]
                    self.assertAlmostEqual(2 * slope * b["length"] - (raw - final), w)

    def test_opposed_ends_pay_once_and_both_stations_align_after_two_returns(self):
        cross = Bank(Route(12, (12, 12), [], 400, 0, 0), {}, {}, {}, (0, 0), "contour")
        for axis, sides in enumerate(("TB", "LR")):
            rows = [
                [a + s, s, u, 5.25, 21]
                for a, u in (("a", 0.25), ("b", 0.75))
                for s in sides
            ]
            bank, turns = _channels(rows, axis, 21, [rows[:2], rows[2:]], 0.75)
            placed, rails = _locate(bank, axis, cross, turns)
            # Two raw stations use 2*31.5 each; the two through-pleats
            # take 10.5 each. Cross margins reserve 12 at each end.
            self.assertEqual(placed[0], 400 - 4 * 31.5 - 2 * 10.5 - 24)
            self.assertCountEqual(placed[7], [n for n, *_ in rows])
            self.assertEqual(len(rails), 2)
            shift = 0
            last = 0
            for j, (i, center, width, final) in enumerate(rails):
                self.assertEqual((i, width, final), (axis, 15.75, 5.25))
                self.assertGreater(center - width / 2, last)
                last = center + width / 2
                for p in placed[1][2 * j : 2 * j + 2]:
                    self.assertEqual(p["at"], center)
                    self.assertEqual(placed[3][p["id"]], [7.875])
                self.assertAlmostEqual(
                    center - shift - (width - final) / 2, placed[0] * rows[2 * j][2]
                )
                shift += width - final
            self.assertIsNone(
                _locate(bank, axis, cross._replace(clear=(150, 150)), turns)
            )

    def test_off_grid_inverse_is_rejected_before_meshing(self):
        self.assertTrue(_representable(15, 20, 9))
        self.assertFalse(_representable(15, 20, 10))  # first crossing at 20/3
        rows = [["tip", "T", 0.5, 4.5, 18]]
        self.assertIsNone(_channels(rows, 0, 18.1125, [rows], 0.75))

    def test_trim_only_one_edge_and_leave_its_partner_unchanged(self):
        subject, p = paired("stem")
        q = trim(p, subject)
        self.assertEqual(p["tuck"], {})
        self.assertEqual(q["tuck"], {"short": 15.75})
        self.assertEqual(trim(q, subject), q)
        for key in ("body", "spec", "insets", "long_shapes"):
            self.assertEqual(q[key], p[key])
        p["spec"]["spokes"] = {"short": [0.5]}
        self.assertEqual(trim(p, subject), p)

    def test_a_failed_trial_transfers_across_names(self):
        def experience(name):
            s, p = paired(name)
            trial = dict(p, status="unresolved")
            return train([{"subject": s, "requested_groups": [], "trials": [trial]}])

        memory = experience("fern")
        self.assertEqual(memory, experience("whisker"))
        subject, p = paired("pin")
        before = _prepare(p, subject, [], {}, None)["allocation"]
        after = _prepare(p, subject, [], {}, memory)["allocation"]
        self.assertLess(after["expected_gain"], before["expected_gain"])
        self.assertEqual(after["reserved_run"], before["reserved_run"])
        with self.assertRaises(ValueError):
            train([])

    def test_never_merge_achievements_across_candidates(self):
        subject, p = paired("horn")
        groups = [["horn", "short"]]
        row = dict(
            p,
            status="verified",
            max_layers=40,
            intermediate_peak=45,
            layer_budget={"peak": 40, "thin_peak": 15, "concentration": 0.2},
            retained_four=["horn"],
            retained_short=["short"],
            completed_groups=groups,
            spine=[1],
            parts=1,
            iou=1,
            finished_s=1,
        )
        trials = [
            dict(row, **missing)
            for missing in [
                {"retained_four": []},
                {"retained_short": []},
                {"completed_groups": []},
                {"spine": []},
                {"intermediate_peak": 52},
                {"body": [120, 358]},
                {"layer_budget": dict(row["layer_budget"], thin_peak=18)},
                {"status": "unresolved"},
            ]
        ]
        trials.append(dict(row, parts=0.5, iou=0.6, finished_s=2))
        case = {"subject": subject, "requested_groups": groups, "trials": trials}
        self.assertEqual(select(case), len(trials) - 1)
        self.assertIsNone(select(case, seconds=0.5))
        self.assertNotEqual(select(case, seconds=1), len(trials) - 1)
