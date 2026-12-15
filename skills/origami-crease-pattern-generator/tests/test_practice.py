"""Recompute numerical designs, including null and contradictory cases."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from creative_design import load, save
from packet_fold import simulate
from practice_geometry import lookahead, pose, program, replay
from practice_learning import (
    envelope,
    forecast,
    learn,
    learn_support,
    mine,
    predict_support,
    project,
    rates,
    rotate,
    transitions,
)
from practice_search import Goal, design, explore, rank_pool, restore
from studio import comparison, practice, update


class Practice(unittest.TestCase):
    def test_relative_turns_and_10_step_replay(self):
        report, cp = lookahead(load(ROOT / "assets/practice/sequence.json"))
        first = report["original"]
        roll = simulate(first["steps"])
        self.assertEqual(roll["cp"], cp)
        self.assertEqual(len(first["states"]), 11)
        self.assertEqual(
            first["states"][-1]["layers"], roll["frames"][-1]["max_layers"]
        )
        self.assertEqual(len(report["variants"]), 4)
        self.assertTrue(
            any(
                t["difference"][-1]["width"]
                for t in report["variants"]
                if t["status"] == "pass"
            )
        )
        for v in report["variants"]:
            self.assertEqual(first["plan"][1:], v["plan"][1:])

    def test_width_and_reverse_are_distinct(self):
        a, b = [replay(((0, 2, i),))[0]["states"][-1] for i in (0, 1)]
        self.assertEqual(a["width"], b["width"])
        self.assertGreater(a["reverse"], b["reverse"])
        for bad in ([[1, 2, True]], [[8, 2, 0]], [[1, 0, 0]], [[1, 1, 0]] * 13):
            with self.assertRaises(ValueError):
                program(bad)

    def test_support_geometry_is_rotationally_equivariant(self):
        plan = ((7, 2, 0), (2, 1, 0))
        result = []
        for shift in (0, 2, 4, 6):
            p = rotate(plan, shift)
            a, b = (envelope(pose(q)[3]) for q in (p[:-1], p))
            profile = rates(a, b, p[-1][0] // 2 * 2)
            result.append([round(v, 7) for v in profile])
            for x, y in zip(project(a, profile, p[-1][0] // 2 * 2), b):
                self.assertAlmostEqual(x, y)
        self.assertEqual(len({tuple(v) for v in result}), 1)
        self.assertIsNone(predict_support({}, a, p[-1]))

    def test_partition_and_rules(self):
        rows, _ = explore(52, 42)
        fit, check = transitions(rows)
        self.assertTrue(fit and check)
        self.assertFalse({p[0] for _, _, p in fit} & {p[0] for _, _, p in check})
        active = [r for v in learn(rows)["rules"].values() for r in v if r["active"]]
        self.assertTrue(active)
        for rule in active:
            self.assertLess(rule["mae"], rule["baseline_mae"])
            self.assertGreaterEqual(rule["checks"], 5)
        profiles = learn_support(rows)
        self.assertTrue(any(item["active"] for item in profiles.values()))
        self.assertFalse(forecast(learn(rows[:1]), rows[0]["states"][0], (1, 4, 0)))
        items = mine(rows, limit=1)
        self.assertTrue(items)
        for item in items:
            self.assertNotEqual(item["source"][0][1], 4)
            for t in item["checks"]:
                self.assertEqual(t["prefix"][0][1], 4)
                if "gain" in t:
                    self.assertEqual(len(t["controls"]), 4)
                    sign = item["sign"]
                    self.assertAlmostEqual(
                        t["gain"],
                        t["observed"] * sign - max(x * sign for x in t["controls"]),
                    )

    def test_replay_resume_and_corruption(self):
        with TemporaryDirectory() as d:
            out = Path(d) / "trial"
            practice(out, 6, 8)
            (out / "memory.json").write_text("{}", encoding="utf-8")
            rows, memory = restore(out)
            self.assertTrue(memory["rules"])
            log = load(out / "practice.json")
            self.assertEqual(len(rows), 6)
            more, _ = explore(2, 9, rows)
            self.assertEqual(len({r["cp_sha256"] for r in more}), 8)
            log["records"][0]["states"][0]["width"] = 3
            save(out / "practice.json", log)
            with self.assertRaisesRegex(ValueError, "trajectory"):
                restore(out)
            with self.assertRaises(FileExistsError):
                practice(out, 1, 9)

    def test_same_seed_and_no_experience(self):
        a = explore(7, 41)
        self.assertEqual(a, explore(7, 41))
        spec = {"targets": {"width": 0.7}, "prefix": [[1, 1, 1]]}
        report = design(spec, 6, 22)
        self.assertTrue(report["completed"])
        self.assertTrue(all(t["plan"][0] == (1, 1, 1) for t in report["trials"]))
        self.assertFalse(report["preference_used"])
        self.assertIsNone(report["best"]["failure_risk"])
        self.assertIsNone(report["alternative"])
        self.assertEqual(report["trials"], design(spec, 6, 22)["trials"])

    def test_unmeasured_is_not_a_vote_or_safe_material(self):
        spec = {
            "targets": {"area": 0.7},
            "paper": {"thickness_mm": 0.12},
            "max_stack_mm": 0.18,
        }
        self.assertIsNone(design(spec, 5, 22)["best"])
        r, s = [
            {"loss": 0.2, "preference": p, "failure_risk": q}
            for p, q in ((0.9, 0.1), (None, None))
        ]
        self.assertFalse(rank_pool([r, s])["preference_used"])
        self.assertEqual(r["rank"], s["rank"])
        s.update(preference=0.2, failure_risk=0.9)
        self.assertTrue(rank_pool([r, s])["failure_risk_used"])
        self.assertLess(r["rank"], s["rank"])
        with self.assertRaises(ValueError):
            Goal({"targets": {"width": True}})
        with self.assertRaises(ValueError):
            Goal({"targets": {"area": 0.2}, "max_stack_mm": 0.5})

    def test_adaptation_and_reimport(self):
        spec = {
            "targets": {"height": 0.4, "compactness": 0.5},
            "paper": {"stock": "paper", "thickness_mm": 0.1},
        }
        with (
            patch("preference.score_outline", return_value=0.8),
            patch("material_experience.risk", return_value=0.3),
        ):
            result = design(spec, 3, 14, material={"test": 1}, taste={"test": 1})
        self.assertTrue(result["preference_used"] and result["failure_risk_used"])
        with TemporaryDirectory() as d:
            save(Path(d) / "design.json", result)
            rows, log = explore(0, 2, imports=[d])
            self.assertEqual(len(log), 3)
            self.assertTrue(rows)
            self.assertEqual(log[0]["edit"], "import")
            folder = Path(d) / "next"
            update(folder, 0, 2, [], [d], {})
            self.assertEqual(restore(folder)[0], rows)
            self.assertTrue((folder / "suggestions.md").is_file())

    def test_comparison_balanced_and_reject_leak(self):
        targets = load(ROOT / "assets/practice/holdout.json")[:2]
        memory = {"rules": {}, "techniques": []}
        c = comparison(targets, [], memory, 3, 12, 10)
        self.assertEqual(c["summary"]["tied"], 2)
        for p in c["pairs"]:
            self.assertEqual(p["after"]["trials"], p["before"]["trials"])
        row, _ = replay(((0, 2, 0),))
        with self.assertRaises(ValueError):
            comparison(
                [{"id": "leak", "outline": row["outline"]}], [row], memory, 2, 31, 10
            )
        late = comparison(targets, [], memory, 3, 12, 1e-12)
        self.assertEqual(late["summary"]["unpaired"], 2)
        self.assertIsNone(late["summary"]["gain"])
