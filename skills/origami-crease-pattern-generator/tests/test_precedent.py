"""Cross-work analogies must respect part roles and evidence boundaries."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import precedent as p

RECORDS = p.load()


def propose(facts, **kw):
    return p.transfer({"allow": ["layout", "folds"], "facts": facts, **kw}, RECORDS)


def moves(trial):
    return {h["move"] for h in trial["hypotheses"]}


class TestPrecedent(unittest.TestCase):
    def test_source_mapping(self):
        self.assertEqual(len(RECORDS), len({r["id"] for r in RECORDS}))
        for r in RECORDS:
            self.assertTrue(r["publication"]["url"].startswith("https://"))
            self.assertTrue(r["publication"]["author"] and r["locator"])
            self.assertEqual(set(r["account"]), {"before", "choice", "after"})
            coding = r["reading"]
            self.assertTrue(coding["alternative"])
            self.assertIn(coding["move"], p.MOVES)
            self.assertIn(coding["link"], p.LINKS)
            self.assertTrue(set(coding["needs"]) <= p.NEEDS)
            self.assertTrue(set(coding["focus_has"] + coding["other_has"]) <= p.HAS)
            if coding["failed"]:
                self.assertIn(coding["failed"], p.REJECTIONS)

    def test_external_examples_are_not_treated_as_evidence_for_themselves(self):
        urls = {r["publication"]["url"] for r in RECORDS}
        for sample in p.replay(RECORDS)["rows"]:
            self.assertNotIn(sample["url"], urls)
            self.assertTrue(sample["current"])
            self.assertTrue(sample["limitation"])
            self.assertIn(
                sample["comparison"], {"unreported", "different_reported_action"}
            )

    def test_work_title_invariance(self):
        spec = json.loads(
            (p.ACCOUNTS.parent / "example.json").read_text(encoding="utf-8")
        )
        result = p.transfer(spec, RECORDS)
        unrelated = propose(
            [
                ["舌", "has", "surplus"],
                ["舌", "shares", "高台"],
                ["高台", "needs", "length"],
            ],
            allow=["layout"],
        )
        self.assertEqual(result["reports"], unrelated["reports"])
        self.assertIn("高台", unrelated["comparisons"][0]["hypotheses"][0]["idea"])
        self.assertEqual(result["test"], "not_run")
        self.assertEqual(result["protect"], spec["protect"])
        self.assertTrue(result["reports"])
        self.assertNotIn("reading", result["reports"][0])

    def test_surplus_must_belong_to_the_right_neighbour(self):
        facts = [
            ["目", "needs", "detail"],
            ["目", "shares", "胴"],
            ["目", "shares", "胸"],
            ["胸", "has", "surplus"],
        ]
        results = {t["pair"]["other"]: t for t in propose(facts)["comparisons"]}
        self.assertIn("reserve", moves(results["胸"]))
        self.assertNotIn("reserve", moves(results["胴"]))
        hypothetical = next(
            q for q in results["胴"]["questions"] if "reserve" in q["new_options"]
        )
        self.assertEqual(hypothetical["if_observed"], ["胴", "has", "surplus"])
        after = propose([*facts, hypothetical["if_observed"]])
        actual = next(t for t in after["comparisons"] if t["pair"]["other"] == "胴")
        self.assertEqual(hypothetical["would_lead"], actual["tied_best"])

    def test_one_resource_cannot_be_spent_twice(self):
        facts = [
            ["目", "needs", "detail"],
            ["目", "shares", "胸"],
            ["胸", "has", "surplus"],
            ["前脚", "needs", "width"],
            ["前脚", "shares", "胸"],
        ]
        result = propose(facts)
        self.assertEqual(set(result["conflicts"][0]["claimants"]), {"目", "前脚"})
        locked = propose(facts, locked=["胸"])
        self.assertFalse(locked["conflicts"])
        self.assertEqual(locked["status"], "withhold")
        self.assertTrue(all(not t["questions"] for t in locked["comparisons"]))

    def test_omission_requires_both_permission_and_optional_part(self):
        facts = [["頭", "needs", "clearance"], ["頭", "joins", "色境界"]]
        self.assertEqual(propose(facts, allow=["omit"])["status"], "withhold")
        self.assertEqual(
            propose(facts, allow=[], optional=["色境界"])["status"], "withhold"
        )
        t = propose(facts, allow=["omit"], optional=["色境界"])["comparisons"][0]
        self.assertEqual(moves(t), {"omit"})
        self.assertTrue(t["cautions"])

    def test_ambiguous_and_unsupported_input(self):
        t = propose([["A", "needs", "clearance"], ["A", "joins", "B"]])["comparisons"][
            0
        ]
        self.assertGreater(len(t["tied_best"]), 1)
        self.assertEqual(propose([["A", "needs", "detail"]])["unlinked"], ["A"])
        self.assertEqual(
            propose([["A", "needs", "length"], ["A", "joins", "B"]])["status"],
            "withhold",
        )
        for f in [
            [["A", "joins", "A"]],
            [["A", "has", "unknown"]],
            [["A", "has", "bulk"], ["A", "has", "thin"]],
            ["abc"],
        ]:
            with self.assertRaises(ValueError):
                propose(f)
        with self.assertRaises(ValueError):
            propose([["A", "needs", "width"]], locked=["typo"])

    def test_check_holds_out_groups_and_does_not_score_ties_as_unique(self):
        original = {r["id"]: r for r in RECORDS}
        for by in ("author", "family"):
            report = p.check(RECORDS, by)
            for row in report["rows"]:
                for neighbour in row["neighbours"]:
                    self.assertNotEqual(
                        original[neighbour]["publication"][by], row["held_out"]
                    )
            correct = sum(r["roles"] == [r["observed_code"]] for r in report["rows"])
            self.assertEqual(report["roles"]["correct_unique"], correct)
            modified = copy.deepcopy(RECORDS)
            for r in modified:
                if r["publication"][by] == report["rows"][0]["held_out"]:
                    r["reading"]["move"] = "concealed"
                    r["account"] = {}
            other = p.check(modified, by)
            for key in ("roles", "without_roles", "most_frequent", "neighbours"):
                self.assertEqual(report["rows"][0][key], other["rows"][0][key])


if __name__ == "__main__":
    unittest.main()
