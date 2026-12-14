"""Synthetic decision paths only. No example represents a measured paper trial."""

import json
import subprocess
import sys
import unittest
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import touch_probe as tp


class TouchProbe(unittest.TestCase):
    def test_observation_prerequisites(self):
        for signs, blocked, probe in [
            (["slip", "stall"], ["mouth", "sequence"], "unpin"),
            (["old_line"], ["pad"], "ridge"),
        ]:
            answer = tp.suggest(signs, blocked=blocked)
            self.assertNotIn(probe, [r["id"] for r in answer["ranked"]])

    def test_felt_is_never_derived_from_seen(self):
        seen = tp.suggest(["stall", "unknown"])
        self.assertEqual(seen["evidence"]["felt"], [])
        self.assertEqual(seen["evidence"]["seen"], ["stall"])
        self.assertEqual(seen["evidence"]["unknown"], ["unknown"])
        self.assertEqual(seen["status"], "not_run")
        for signs in ([], ["unknown"]):
            r = tp.suggest(signs)
            self.assertEqual(r["decision"], "clarify")
            self.assertIsNone(r["next"])
            self.assertFalse(r["ideas"])

    def test_two_interfaces_and_support_have_distinct_predictions(self):
        r = tp.suggest(["slip", "stall"])
        p = r["next"]
        self.assertEqual(p["id"], "interfaces")
        self.assertEqual(p["counts"]["shared_signs"], 2)
        self.assertEqual(p["counts"]["pairs"], 3)
        self.assertEqual(
            {k: v["compatible"] for k, v in p["predictions"].items()},
            {"skin": ["finger_slip"], "paper": ["layer_slip"], "pivot": ["axis"]},
        )
        self.assertEqual(r, tp.suggest(["stall", "slip", "slip"]))
        self.assertEqual(r, json.loads(json.dumps(r)))
        self.assertTrue(all(i["basis"] == "if_seen" for i in r["ideas"]))

    def test_same_signs_diverge_after_observation(self):
        def follow(code):
            return tp.suggest(["slip", "stall"], history=["interfaces=" + code])

        skin, paper = follow("skin"), follow("paper")
        self.assertEqual(skin["next"]["id"], "unpin")
        self.assertEqual(paper["next"]["id"], "onset")
        self.assertEqual(skin["ideas"][0]["mechanism"], "finger_slip")
        self.assertEqual(paper["ideas"][0]["mechanism"], "layer_slip")
        self.assertEqual(paper["status"], "not_run")
        mixed = follow("skin+paper")
        self.assertEqual(mixed["reported"]["interfaces"]["weaker_as_sole_cause"], ["axis"])
        self.assertIn(["finger_slip", "layer_slip"], mixed["next"]["separates"])
        self.assertEqual(len(mixed["ideas"]), 2)
        self.assertTrue(all(i["basis"] == "reported" for i in mixed["ideas"]))
        # A probe with no prediction for a trap cannot rule it out.
        trap = next(m for m in mixed["mechanisms"] if m["id"] == "trap")
        self.assertFalse(trap["compatible"] or trap["weaker_as_sole_cause"])

    def test_same_visible_crease_does_not_resolve_history(self):
        p = tp.suggest(["old_line"])["next"]
        self.assertEqual(p["id"], "ridge")
        self.assertNotIn(["memory", "neighbor"], p["separates"])
        after = tp.suggest(["old_line"], history=["ridge=line"])
        self.assertEqual(after["next"]["id"], "history")
        self.assertEqual(after["next"]["separates"], [["memory", "neighbor"]])
        comparison = tp.suggest(["old_line"], history=["ridge=line", "history=trained"])
        self.assertEqual([i["mechanism"] for i in comparison["ideas"]], ["memory"])
        no_copy = tp.suggest(["old_line"], history=["ridge=line"], blocked=["twins"])
        self.assertIsNone(no_copy["next"])
        self.assertEqual(no_copy["excluded"]["history"], ["twins"])

    def test_probe_selection_changes_with_available_controls(self):
        signs = ["resistance", "stall"]
        p = tp.suggest(signs)["next"]
        self.assertEqual(p["id"], "mouth")
        self.assertEqual(set(p["predictions"]), {"step", "hook", "early", "taut"})
        touch = tp.suggest(signs, blocked=["sequence"])
        self.assertEqual(touch["next"]["id"], "unpin")
        self.assertTrue(all(row["mode"] != "observe" for row in touch["ranked"]))
        still = tp.suggest(signs, blocked=["touch", "sequence"])
        self.assertEqual(still["decision"], "review")
        self.assertIsNone(still["next"])
        self.assertFalse(still["ideas"])
        self.assertTrue(
            all(row["mode"] == "observe" for row in tp.suggest(signs, blocked=["touch"])["ranked"])
        )

    def test_unsafe_or_changed_stops_even_with_suggestive_evidence(self):
        cases = [tp.suggest(["slip", "unsafe"])]
        for exit_code in ("unsafe", "changed"):
            cases.append(tp.suggest(["slip", "stall"], history=["interfaces=skin", "unpin=" + exit_code]))
        for r in cases:
            self.assertEqual(r["decision"], "stop")
            self.assertIsNone(r["next"])
            self.assertFalse(r["ideas"] or r["ranked"])

    def test_timing_prediction_can_be_challenged_by_the_hand(self):
        signs = ["resistance", "stall"]
        after = tp.suggest(signs, history=["mouth=early"])
        self.assertEqual(after["next"]["id"], "order")
        self.assertIn(["pinch", "timing"], after["next"]["separates"])
        replay = tp.suggest(signs, history=["mouth=early", "order=pin"])
        ideas = {idea["mechanism"]: idea for idea in replay["ideas"]}
        self.assertTrue(ideas["timing"]["contested"])
        self.assertFalse(ideas["pinch"]["contested"])
        self.assertEqual(replay["next"]["id"], "unpin")

    def test_unseen_and_unpredicted_are_different(self):
        unknown = tp.suggest(["slip"], history=["interfaces=unknown"])
        self.assertEqual(unknown["decision"], "probe")
        self.assertNotIn("interfaces", [p["id"] for p in unknown["ranked"]])
        for m in unknown["mechanisms"]:
            self.assertFalse(m["compatible"] or m["weaker_as_sole_cause"])
        other = tp.suggest(["slip"], history=["interfaces=other"])
        self.assertEqual(other["decision"], "review")
        self.assertFalse(other["ideas"])

    def test_every_claimed_pair_has_a_shared_sign_and_distinct_predictions(self):
        cues = [k for k, (kind, _) in tp.SIGNS.items() if kind in {"seen", "felt"}]
        for signs in [(c,) for c in cues] + list(combinations(cues, 2)):
            with self.subTest(signs=signs):
                r = tp.suggest(list(signs), policy="fixed")
                p = r["next"]
                self.assertTrue(p["hold"] and p["action"] and p["watch"] and p["stop"])
                self.assertTrue(r["ideas"])
                for idea in r["ideas"]:
                    self.assertEqual(idea["scope"], "side_study")
                    self.assertTrue(idea["use"] and idea["cost"] and idea["check"])
                labels = {m: k for k, v in p["predictions"].items() for m in v["compatible"]}
                clues = {m["id"]: set(m["explains"]) for m in r["mechanisms"]}
                for a, b in p["separates"]:
                    self.assertTrue(clues[a] & clues[b])
                    self.assertNotEqual(labels[a], labels[b])

    def test_cli_and_fixed_brief(self):
        cmd = [
            sys.executable,
            "-B",
            str(ROOT / "scripts/touch_probe.py"),
            "slip",
            "--policy",
            "fixed",
            "--brief",
            "翼の幅を守る",
            "--observed",
            "interfaces=paper",
        ]
        r = json.loads(subprocess.check_output(cmd))
        self.assertEqual(r["brief"], "翼の幅を守る")
        self.assertEqual(r["ideas"][0]["scope"], "side_study")
        self.assertEqual(r["decision"], "review")

    def test_invalid_inputs_do_not_create_observations(self):
        for signs in ("slip", ["force"], [{}]):
            with self.assertRaises(ValueError):
                tp.suggest(signs)
        for kw in (
            {"policy": "drift"},
            {"blocked": ["magic"]},
            {"history": ["unknown=skin"]},
            {"history": ["interfaces=bad"]},
            {"history": ["interfaces=unknown+skin"]},
            {"history": ["interfaces=skin+skin"]},
            {"history": ["mouth=early"]},
            {"history": ["interfaces=skin", "interfaces=paper"]},
            {"history": ["interfaces=changed", "unpin=slide"]},
        ):
            with self.assertRaises(ValueError):
                tp.suggest(["slip"], **kw)


if __name__ == "__main__":
    unittest.main()
