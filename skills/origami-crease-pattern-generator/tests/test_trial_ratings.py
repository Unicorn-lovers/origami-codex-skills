"""Protocol checks with synthetic values confined to temporary test ballots."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from trial_ratings import FIELDS, main, prepare, summarize


class TestRatings(unittest.TestCase):
    def setUp(self):
        self.report = {
            "targets": [{"id": "unit", "outline": [[0, 0], [1, 0], [0, 1]]}],
            "trials": 2,
            "records": [
                {
                    "target_id": "unit",
                    "trial": i,
                    "arm": arm,
                    "status": "scored",
                    "iou": 0.1,
                    "steps": [{"a": [0, 0], "b": [1, 1], "p": [1, 0]}],
                }
                for i in (1, 2)
                for arm in "ABCD"
            ],
        }
        self.report["records"][-1]["status"] = "timeout"
        self.ballot, self.key = prepare(self.report)

    def response(self, alias):
        b = deepcopy(self.ballot)
        b.update(rater=alias, human_confirmed=True)
        return b

    def item(self, b, i, arm):
        code = self.key["blocks"][i]["codes"][arm]
        return next(x for x in b["items"] if x["code"] == code)

    def test_blinding_and_missing_design(self):
        self.assertEqual(len(self.ballot["items"]), 7)
        self.assertEqual(
            set(self.ballot), {"batch", "items", "rater", "human_confirmed"}
        )
        for row in self.ballot["items"]:
            self.assertEqual(set(row), {"code", "steps", "target", "folded", *FIELDS})
            self.assertTrue(all(row[k] is None for k in FIELDS))
        self.assertNotIn("steps", json.dumps(self.key))
        self.assertNotIn("iou", json.dumps(self.ballot))
        self.assertNotEqual(prepare(self.report)[0]["batch"], self.ballot["batch"])
        self.report["records"].pop()
        with self.assertRaises(ValueError):
            prepare(self.report)

    def test_no_cross_rater_or_trial_pairing(self):
        a, b = self.response("a"), self.response("b")
        for i, arm in enumerate("ABCD", 1):
            self.item(a, 0, arm)["beauty"] = i
            self.item(a if i < 4 else b, 0, arm)["likeness"] = i
        self.item(a, 1, "A")["beauty"] = 5
        self.item(b, 0, "C")["folded"] = False
        self.item(a, 0, "C").update(folded=True, ease=3)
        b["items"].remove(self.item(b, 1, "A"))
        result = summarize(self.key, [a, b])
        self.assertEqual(result["blocks"], 4)
        ratings = result["ratings"]
        self.assertEqual(ratings["beauty"]["complete"], 1)
        self.assertEqual(ratings["beauty"]["incomplete"], 3)
        self.assertEqual(ratings["beauty"]["arms"]["A"]["paired_mean"], 1.0)
        self.assertEqual(ratings["beauty"]["arms"]["A"]["mean"], 3.0)
        self.assertEqual(ratings["beauty"]["arms"]["D"]["unavailable"], 2)
        self.assertEqual(ratings["likeness"]["complete"], 0)
        self.assertIsNone(ratings["likeness"]["arms"]["A"]["paired_mean"])
        self.assertEqual(ratings["ease"]["arms"]["C"]["not_folded"], 1)
        self.assertEqual(ratings["ease"]["arms"]["C"]["unanswered"], 2)
        self.assertEqual(ratings["ease"]["arms"]["C"]["mean"], 3.0)
        self.assertIsNone(ratings["originality"]["arms"]["C"]["mean"])

    def test_reject_invalid(self):
        for changes in [
            {"beauty": True},
            {"beauty": 0},
            {"likeness": 5.5},
            {"originality": 6},
            {"ease": 1},
            {"ease": 1, "folded": False},
            {"folded": 1},
            {"steps": []},
            {"code": "unknown"},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                b = self.response("abc")
                b["items"][0].update(changes)
                summarize(self.key, [b])
        b = self.response("abc")
        for rows in (
            [b, self.response(" ABC ")],
            [self.response("")],
            [{**b, "human_confirmed": False}],
            [{**b, "batch": "x"}],
        ):
            with self.assertRaises(ValueError):
                summarize(self.key, rows)
        changed = deepcopy(self.key)
        changed["blocks"][0]["codes"]["A"] = None
        with self.assertRaises(ValueError):
            summarize(changed, [b])
        b["items"].append(b["items"][0])
        with self.assertRaises(ValueError):
            summarize(self.key, [b])

    def test_cli(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report, box, scores = (
                folder / "input.json",
                folder / "survey",
                folder / "scores.json",
            )
            report.write_text(json.dumps(self.report))
            with patch.object(
                sys,
                "argv",
                ["trial_ratings", "prepare", str(report), "--out", str(box)],
            ):
                main()
            path = box / "ballot.json"
            data = json.loads(path.read_text())
            data.update(rater="test", human_confirmed=True)
            path.write_text(json.dumps(data))
            with patch.object(
                sys,
                "argv",
                [
                    "trial_ratings",
                    "summarize",
                    str(box / "key.json"),
                    str(path),
                    "--out",
                    str(scores),
                ],
            ):
                main()
            self.assertEqual(json.loads(scores.read_text())["raters"], 1)
