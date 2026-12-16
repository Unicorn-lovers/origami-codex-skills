"""Body sizing must preserve the original material under every moving root."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from creative_design import load
from fan_finish import turns
from reachable_design import make
from waist import shape

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


def example():
    pieces = [
        {"id": s + str(x), "side": s, "at": x, "width": 40, "length": 20}
        for s in ("top", "bottom")
        for x in [80, 160]
    ]
    plan = {
        "body": [240, 360],
        "spec": {"parts": pieces},
        "first": 0,
        "tuck": {},
        "insets": {},
        "rails": [],
    }
    subject = [
        "test",
        "fan",
        240,
        230,
        [[q["id"], q["side"][0].upper(), q["at"] / 240, 40, 20] for q in pieces],
    ]
    return plan, subject


class Trunk(unittest.TestCase):
    def test_only_unused_intervals(self):
        plan, subject = example()
        subject[2] = 155
        compact = next(shape(plan, subject))
        self.assertEqual(plan["body"], [240, 360])
        self.assertEqual(plan["rails"], [])
        self.assertLess(compact["body"][0], 170)
        base = {"design": compact["spec"], "material": {"body": plan["body"]}}
        ops, dims = turns(base, {}, compact["rails"])
        self.assertEqual(dims, compact["body"])
        self.assertTrue(all(not op["name"] for op in ops))
        # A passive rail may not cut through an existing tip.
        with self.assertRaisesRegex(ValueError, "band missing"):
            turns(
                {"design": plan["spec"], "material": {"body": plan["body"]}},
                {},
                [[0, 80, 30, 10]],
            )
        plan["spec"]["parts"][-1]["side"] = "left"
        self.assertIsNone(next(shape(plan, subject), None))

    def test_thinner_choice_checks_both_ends(self):
        plan, subject = example()
        plan["insets"] = {q["id"]: [4, 12] for q in plan["spec"]["parts"]}
        for row in subject[4]:
            row[3] = 8
        thin = next(shape(plan, subject))
        self.assertEqual({p["length"] for p in thin["spec"]["parts"]}, {18.75})
        self.assertTrue(all(rails == [5] for rails in thin["insets"].values()))
        subject[4][-1][4] = 26
        retained = next(shape(plan, subject))
        self.assertEqual(retained["insets"], plan["insets"])

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_transverse_packet_and_attached_branches(self):
        plan, subject = example()
        item = next(shape(plan, subject))
        brief = {
            "subject": subject,
            "branches": [["top80", "top160"], ["bottom80", "bottom160"]],
            "profile": {r[0]: [[0, 23]] for r in subject[4]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "trunk"
            r = make(item, brief, folder, Path(ROOT))
            self.assertEqual(r["status"], "verified", r.get("reason"))
            self.assertEqual(r["parts"], 1)
            self.assertAlmostEqual(r["iou"], 1)
            self.assertEqual(len(r["completed_groups"]), 2)
            proof = load(folder / "order.json")
            self.assertEqual(
                [op["kind"] for op in proof["packet_turns"]], ["pleat", "return"]
            )
            self.assertEqual(load(folder / "report.json")["body"], subject[2:4])
            self.assertLess(proof["max_distance_error"], 1e-6)
