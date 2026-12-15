"""Reproducible checks of the bundled decision codes and exclusion rules."""

import copy
import itertools
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import precedent as p

CASES = p.load()
BY_ID = {c["id"]: c for c in CASES}
METHODS = (*p.FREQUENCY, *p.MODELS)


class CheckStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = {by: p.check(CASES, by) for by in p.SPLITS}

    def test_cli_and_record_order(self):
        result = subprocess.check_output(
            [sys.executable, p.__file__, "check", "--by", "all"], cwd=ROOT
        )
        self.assertEqual(self.runs, json.loads(result))
        for by, report in self.runs.items():
            self.assertEqual(report, p.check(reversed(CASES), by))
        for records in ([], [CASES[0], CASES[0]]):
            with self.assertRaises(ValueError):
                p.check(records, "author")

    def test_each_decision_tested_once_and_support_disjoint(self):
        for by, report in self.runs.items():
            tested = []
            for group in report["groups"]:
                tested.extend(group["test"])
                test = [BY_ID[i] for i in group["test"]]
                train = [BY_ID[i] for i in group["train"]]
                self.assertTrue(train)
                for c, d in itertools.product(test, train):
                    self.assertNotEqual(c["source"], d["source"])
                    for field in {
                        "work": ["url"],
                        "author": ["url", "author"],
                        "family": ["url", "family"],
                        "family_author": ["url", "family", "author"],
                    }[by]:
                        self.assertNotEqual(
                            c["publication"][field], d["publication"][field]
                        )
                for row in report["rows"]:
                    if row["id"] in group["test"]:
                        self.assertEqual(row["held_out"], group["held_out"])
                        for match in row["matches"].values():
                            self.assertLessEqual(set(match["ids"]), set(group["train"]))
            self.assertEqual(sorted(tested), sorted(BY_ID))
        # P09 and P02 share an author across families. Leave out all of this
        # author's work even for another author's test case in the same family.
        for by, allowed in [("family", True), ("family_author", False)]:
            fold = next(g for g in self.runs[by]["groups"] if "P07" in g["test"])
            self.assertIn("P09", fold["test"])
            self.assertEqual("P02" in fold["train"], allowed)

    def test_repeated_article_and_normalized_author(self):
        a, b, other = copy.deepcopy([CASES[0], CASES[1], CASES[9]])
        a["publication"]["url"] = b["publication"]["url"] + "/?ref=1#section"
        b["publication"]["author"] = "ＡbＣ"
        other["publication"]["author"] = "abc "
        folds = p.check([a, b, other], "author")["groups"]
        self.assertEqual(len(folds), 2)
        self.assertFalse(next(g["train"] for g in folds if b["id"] in g["test"]))
        self.assertEqual(
            next(g["train"] for g in folds if a["id"] in g["test"]), [other["id"]]
        )

    def test_outcome_and_names_cannot_drive_holdout_predictions(self):
        for by, report in self.runs.items():
            fold = max(report["groups"], key=lambda g: len(g["test"]))
            changed = copy.deepcopy(CASES)
            for case in changed:
                if case["id"] in fold["test"]:
                    case["reading"].update(
                        move="masked", focus="?", other="?", failed=None
                    )
                    case["account"] = {}
            rerun = p.check(changed, by)
            for a, b in zip(report["rows"], rerun["rows"]):
                if a["id"] in fold["test"]:
                    for method in (*METHODS, "matches"):
                        self.assertEqual(a[method], b[method])

    def test_ties_between_codes_only_and_no_reference(self):
        # P13 and P18 have the same need and code.
        t, u = [copy.deepcopy(BY_ID[k]) for k in ("P13", "P18")]
        self.assertEqual(p.predict(t["reading"], [t, u])["link_needs"], ["budget"])
        u["reading"]["move"] = "remap"
        result = p.predict(t["reading"], [t, u])
        for method in ("link_needs", "link_only", "most_frequent"):
            self.assertEqual(result[method], ["budget", "remap"])
            metrics = p.counts([dict(result, observed_code="budget")], method)
            self.assertEqual(metrics["ties"], 1)
            self.assertEqual(metrics["correct_unique"], 0)
            self.assertIsNone(metrics["correct_when_unique"])
        report = p.check([t], "work")
        for method in METHODS:
            self.assertEqual(report[method]["no_match"], 1)
            self.assertEqual(report[method]["coverage"], 0)
            self.assertIsNone(report[method]["correct_when_unique"])

    def test_ablation_switches_act_independently(self):
        self.assertEqual(
            {tuple(v)[:3] for v in p.MODELS.values() if v.signs},
            set(itertools.product([False, True], repeat=3)),
        )
        # Controlled perturbations of the P02 descriptors, outside the study.
        case = BY_ID["P02"]

        def scores(**changes):
            return p.predict(dict(case["reading"], **changes), [case])["matches"]

        reversed_roles = scores(focus_has=[], other_has=["thin"])
        self.assertEqual(reversed_roles["roles"]["score"], 2)
        self.assertEqual(reversed_roles["pooled_signs"]["score"], 3)
        changed_relation = scores(link="joins")
        self.assertIsNone(changed_relation["roles"]["score"])
        self.assertEqual(changed_relation["no_link"]["score"], 3)
        opposite = scores(focus_has=["bulk"])
        self.assertIsNone(opposite["roles"]["score"])
        self.assertEqual(opposite["allow_conflicts"]["score"], 2)

    def test_published_counts_and_denominators(self):
        # Each cell is (correct unique, unique, tied, no match).
        expected = {
            "work": (7, 14, 4, 0),
            "author": (7, 14, 4, 0),
            "family": (5, 13, 4, 1),
            "family_author": (5, 14, 3, 1),
        }
        for by, report in self.runs.items():
            self.assertEqual(report["absent_code_ids"], ["P08", "P17"])
            self.assertEqual(
                tuple(
                    report["roles"][k]
                    for k in ("correct_unique", "unique", "ties", "no_match")
                ),
                expected[by],
            )
            for method in METHODS:
                m = report[method]
                self.assertEqual(m["total"], 18)
                self.assertEqual(m["unique"] + m["ties"] + m["no_match"], 18)
                self.assertAlmostEqual(
                    m["correct_per_decision"], m["correct_unique"] / 18
                )
                by_group = [
                    sum(
                        r[method] == [r["observed_code"]]
                        for r in report["rows"]
                        if r["id"] in g["test"]
                    )
                    / len(g["test"])
                    for g in report["groups"]
                ]
                self.assertAlmostEqual(
                    m["group_mean_correct"], sum(by_group) / len(by_group)
                )
            for row in report["rows"]:
                self.assertEqual(row["roles"], row["link_pooled"])
        a = self.runs["author"]
        self.assertAlmostEqual(a["roles"]["group_mean_correct"], 5 / 12)
        self.assertEqual(a["link_only"]["correct_unique"], 7)
        strict = self.runs["family_author"]
        self.assertEqual(strict["link_needs"]["correct_unique"], 6)
        self.assertEqual(strict["most_frequent"]["correct_unique"], 6)

    def test_reference_table_replays_from_bundled_records(self):
        reference = (ROOT / "references/precedent.md").read_text(encoding="utf-8")
        ratio = re.compile(r"\|\s*(\d+)\s*/\s*(\d+)\s*(?=\|)")
        rows = [
            ratio.findall(line) for line in reference.splitlines() if ratio.search(line)
        ]
        methods = (
            "roles",
            "no_link",
            "link_pooled",
            "without_roles",
            "link_needs",
            "needs_only",
            "link_only",
            "most_frequent",
        )
        expected = [
            [
                (
                    str(self.runs[by][k]["correct_unique"]),
                    str(self.runs[by][k]["unique"]),
                )
                for by in ("work", "author", "family", "family_author")
            ]
            for k in methods
        ]
        self.assertEqual(rows, expected)


if __name__ == "__main__":
    unittest.main()
