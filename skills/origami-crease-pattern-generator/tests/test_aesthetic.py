"""Geometric contrasts, camera registration, counterevidence and vote provenance."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aesthetic as ae


def example():
    return json.loads((ae.ASSETS / "pair.json").read_text(encoding="utf-8"))


def ballot(pair, token, left):
    return {
        "session": token * 32,
        "pair_sha256": ae.digest(pair),
        "basis": "self_report",
        "rows": [
            {
                "left": left,
                "answers": {
                    "beauty": "left",
                    "natural": "right",
                    "realism": "tie",
                    "recognition": "unknown",
                },
                "first_left": "仮想回答",
                "reason": "入力経路の検査",
            }
            for _ in pair["a"]
        ],
    }


def fork():
    view = {"x": [[0.5, 0], [0.5, 2]], "y": [[2.5, 0], [2.5, 2]]}
    return {
        "a": {"v": view},
        "b": {"v": deepcopy(view)},
        "outline": {
            "a": {"v": [[0, 0], [3, 0], [3, 2], [0, 2]]},
            "b": {
                "v": [[0, 0], [3, 0], [3, 2], [2, 2], [2, 1], [1, 1], [1, 2], [0, 2]]
            },
        },
        "focus": {"exposed_gap": ["y", "x"], "tip_gap": ["x", "y"]},
    }


class Aesthetics(unittest.TestCase):
    def test_naturalness_and_symmetry_are_distinct_conditional_claims(self):
        p = example()
        result = ae.compare(p)
        self.assertEqual(result["human"], "not_run")
        hypotheses = result["hypotheses"]
        bend = hypotheses["peak_turn"]["contrast"]
        self.assertTrue(bend["all_views"])
        self.assertEqual(bend["views"]["front"]["at_a"], 1)
        symmetry = hypotheses["mirror_error"]["contrast"]
        self.assertAlmostEqual(symmetry["views"]["front"]["b"], 0)
        self.assertFalse(symmetry["all_views"])
        self.assertNotIn("oblique", symmetry["views"])

    def test_unchanged_tip_spacing_can_hide_a_change_in_background(self):
        result = ae.compare(fork())
        h = result["hypotheses"]
        self.assertEqual(h["tip_gap"]["contrast"]["views"]["v"]["delta"], 0)
        self.assertEqual(h["exposed_gap"]["contrast"]["views"]["v"]["delta"], 1)
        self.assertEqual(result["stimulus"], "outline")

    def test_hidden_change_does_not_explain_a_vote(self):
        p = fork()
        p["subject"] = "試験"
        p["outline"]["b"] = p["outline"]["a"]
        p["b"]["v"]["x"][-1][0] = 1
        vote = ballot(p, "3", "a")
        summary = ae.summarize(p, [vote])
        self.assertTrue(summary["same_drawing"]["v"])
        self.assertEqual(summary["comparisons"], [])
        self.assertEqual(summary["sessions"], 1)

    def test_projection_can_reverse_sign(self):
        p = example()
        p["b"]["front"]["右翼"][-1] = [3, -1]
        p["b"]["oblique"]["右翼"][-1] = [0.5, -1]
        row = ae.compare(p)["hypotheses"]["tip_gap"]["contrast"]
        self.assertTrue(row["reversal"])
        self.assertFalse(row["all_views"])

    def test_collapse_is_not_smoothness(self):
        p = example()
        p["b"]["front"]["右翼"] = [[0, 1], [0, 1]]
        row = ae.compare(p)["hypotheses"]["peak_turn"]["contrast"]["views"]["front"]
        self.assertIsNone(row["b"])
        self.assertEqual(row["if_applicable"], "unknown")

    def test_resampling_and_reference_registration(self):
        p = example()
        p["b"]["front"]["左翼"] = [[0, 1], [-0.5, 0.5], [-1.5, -0.5], [-2, -1]]
        p["reference"] = {
            view: {
                k: [[3 * y + 1, 2 - 3 * x] for x, y in path]
                for k, path in parts.items()
            }
            for view, parts in p["b"].items()
        }
        h = ae.compare(p)["hypotheses"]
        self.assertAlmostEqual(h["mirror_error"]["contrast"]["views"]["front"]["b"], 0)
        self.assertAlmostEqual(
            h["reference_error"]["contrast"]["views"]["front"]["b"], 0
        )

    def test_fixed_camera_despite_different_principal_axes(self):
        a = {"points": [[0, 0, 0], [1, 2, 3]]}
        b = {"points": [[0, 0, 0], [1, 2, 4]]}
        pair = ae.projected(a, b, {"p": [0, 1]}, {"v": [[1, 0, 0], [0, 0, 1]]})
        self.assertEqual(pair["b"]["v"]["p"][-1], [1, 4])
        self.assertEqual(ae.compare(pair)["hypotheses"], {})
        with self.assertRaises(ValueError):
            ae.projected(a, b, {"p": [0, 1]}, {"v": [[0, 1, 0], [0, 1, 0]]})

    def test_invalid_or_missing_parts_cannot_win(self):
        for bad in (
            {"focus": {"tip_gap": ["左翼", "尾"]}},
            {"axis": [[0, 0], [0, 0]]},
            {"axis": {"back": [[0, 0], [0, 1]]}},
            {"pairs": [["左翼", "左翼"]]},
            {"outline": {"a": {}}},
            {"b": {"front": {}}},
        ):
            with self.assertRaises(ValueError):
                ae.compare(example() | bad)
        p = fork()
        p["a"]["v"]["x"][1] = [0.5, 3]
        with self.assertRaises(ValueError):
            ae.compare(p)

    def test_vote_alignment_across_orders_and_axes(self):
        p = example()
        votes = [ballot(p, "1", "b"), ballot(p, "2", "a")]
        results = ae.summarize(p, votes)
        self.assertEqual(results["sessions"], 2)
        row = results["by_view"]["front"]
        self.assertEqual(row["beauty"], {"a": 1, "b": 1})
        self.assertEqual(row["realism"], {"tie": 2})
        self.assertEqual(row["recognition"], {"unknown": 2})
        item = next(i for i in results["comparisons"] if i["metric"] == "mirror_error")
        self.assertEqual((item["same"], item["opposite"]), (1, 1))
        self.assertEqual(results["raw_reports"][0]["answers"]["natural"], "a")

    def test_distinct_questions_and_cameras_can_reverse_within_one_session(self):
        p = example()
        vote = ballot(p, "d", "b")
        vote["rows"][0]["left"] = "a"
        splits = ae.summarize(p, [vote])["within_session_splits"]
        self.assertEqual(sum("split_views" in x for x in splits), 2)
        self.assertEqual(sum("split_dimensions" in x for x in splits), 2)

    def test_changed_subject_duplicate_session_and_machine_votes_rejected(self):
        p = example()
        x = ballot(p, "c", "a")
        for batch in ([x, x], [x | {"basis": "synthetic"}], [x | {"rows": []}]):
            with self.assertRaises(ValueError):
                ae.summarize(p, batch)
        with self.assertRaises(ValueError):
            ae.summarize(p | {"subject": "飛ぶ鳥"}, [x])

    def test_viewer_hides_labels_and_escapes_subject(self):
        p = example() | {"subject": "</script><script>alert(1)</script>"}
        html = ae.sheet(p, ae.compare(p))
        self.assertNotIn("右翼", html)
        self.assertNotIn(p["subject"], html)
        self.assertNotIn("mirror_error", html)
