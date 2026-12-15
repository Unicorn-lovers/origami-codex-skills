"""Protocol fixtures and numerical simulations only. No participant responses."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aesthetic_blind as blind
import preference as app


def box(w):
    return [[0, 0], [w, 0], [w, 1], [0, 1]]


def pair(i):
    return {
        "subject": f"work-{i}",
        **{k: {"front": {"tip": [[0, 0], [1, 1]]}} for k in ("a", "b")},
        "outline": {
            "a": {"front": box(1.2 + i / 100)},
            "b": {"front": box(2.2 + i / 100)},
        },
    }


class Preference(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.out = Path(scratch.name) / "pack"
        self.sha = blind.prepare([pair(1)], self.out, blocks=2, caption=True)["sha256"]
        _, self.slots, _ = blind.verify(self.out, self.sha)

    def responses(self, basis="self_report"):
        paths = []
        for key, slot in self.slots.items():
            choice = "left" if slot["left"] == "a" else "right"
            if slot["condition"] == "named":
                choice = "right" if choice == "left" else "left"
            path = self.out / f"test-{key}.json"
            path.write_text(
                json.dumps(
                    {
                        "format": "origami.blind.vote.1",
                        "ticket": key,
                        "basis": basis,
                        "stamp": slot["stamp"],
                        "answers": {
                            "beauty": choice,
                            "natural": "tie" if slot["block"] else "unknown",
                        },
                    }
                )
            )
            paths.append(path)
        return paths

    def test_empty_abstains(self):
        model = app.fit(self.out, [], self.sha)
        self.assertEqual(model["audit"]["tickets"], {"missing": 8})
        self.assertIsNone(app.score_outline(model, box(2)))
        self.assertIsNone(app.score_outline(None, box(2)))

    def test_audit_before_learning(self):
        paths = self.responses()
        with self.assertRaises(ValueError):
            app.fit(self.out, paths, self.sha)
        with self.assertRaises(ValueError):
            app._observations(self.out, paths + [paths[0]], self.sha)
        with self.assertRaises(ValueError):
            app._observations(self.out, paths, "0" * 64)
        with self.assertRaises(ValueError):
            app._observations(self.out, self.responses("synthetic"), self.sha)

    def test_blocks_and_left_right_decoding(self):
        paths = self.responses()
        report, rows = app._observations(self.out, paths, self.sha)
        self.assertEqual([x[-1] for x in rows["beauty"]], [1, 1])
        self.assertFalse(rows["natural"])
        self.assertEqual(report["answers"]["natural"]["tie"], 2)
        self.assertEqual(report["answers"]["natural"]["unknown"], 2)
        report, rows = app._observations(self.out, paths[1:], self.sha)
        self.assertEqual(len(rows["beauty"]), 1)
        self.assertEqual(report["excluded_blocks"]["incomplete"], 1)

    def test_grouping_transitive_across_titles_and_outlines(self):
        a, b, c = (pair(i) for i in range(3))
        b["subject"] = a["subject"].upper()
        c["outline"]["b"] = deepcopy(b["outline"]["a"])
        groups = app._work_groups([a, b, c, pair(3)])
        self.assertEqual(groups[0], groups[2])
        self.assertNotEqual(groups[0], groups[3])

    def test_numerical_direction_and_abstention(self):
        # Exercise the numerical kernel without declaring any test ballot human.
        rows = [
            (i, app.features(box(1.2 + i / 100)), app.features(box(2.2 + i / 100)), 1)
            for i in range(8)
        ]
        result = app._learn(rows)
        self.assertEqual(result["status"], "usable")
        self.assertGreater(
            app._utility(result, app.features(box(1.21))),
            app._utility(result, app.features(box(2.21))),
        )
        self.assertIsNone(app._utility(result, app.features(box(99))))
        self.assertEqual(app._learn(rows[:3])["status"], "insufficient_groups")
        self.assertEqual(
            app._learn([(i, a, b, 0.5) for i, a, b, _ in rows])["status"],
            "no_transfer_gain",
        )
        self.assertIsNone(
            app.score_outline(
                {
                    "basis": "synthetic",
                    "features": list(app.FEATURES),
                    "dimensions": {"beauty": result},
                },
                box(1.21),
            )
        )
        for x, y in zip(
            app.features(box(2)),
            app.features([[a * 5 + 1, b * 5 + 1] for a, b in box(2)]),
        ):
            self.assertAlmostEqual(x, y)

    def test_public_scorer_uses_only_requested_supported_dimension(self):
        # Schema fixture only. No response data, training call, or persisted model.
        dim = {
            "status": "usable",
            "groups": 5,
            "weights": [1, 0, 0, 0, 0],
            "center": [0.5] * 5,
            "low": [0.3, 0, 0, 0, 0],
            "high": [1] * 5,
        }
        model = {
            "basis": "human_declared",
            "features": list(app.FEATURES),
            "dimensions": {"beauty": dim},
        }
        self.assertGreater(
            app.score_outline(model, box(1)), app.score_outline(model, box(3))
        )
        self.assertIsNone(app.score_outline(model, box(1), "natural"))
        self.assertIsNone(app.score_outline(model, box(80)))
        self.assertIsNone(app.score_outline(model, [[0, 0], [1, 1], [0, 1], [1, 0]]))
