"""Behavior of the material -> reading -> next material loop, including counterexamples."""

from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import discovery as d
import discovery_sheet as sheet
import intuition_memory as memory

ASSETS = ROOT / "assets/examples"


def minimal(**other):
    spec = dict(source=dict(square=100), policy="free", budget=dict(depth=1, moves=6, samples=2))
    return spec | other


def reading(row):
    return dict(
        node=row["id"],
        state_key=row["key"],
        observation="折り目の左右に面がある",
        interpretations=["稜線を伸ばす", "稜線に隙間を寄せる"],
        focus="深さを残す",
        falsifier="両面が同一平面に戻る",
        seek=dict(relief=0.25),
    )


class Discovery(unittest.TestCase):
    def test_unprompted_reframe_keeps_reference_and_tie(self):
        spec = minimal(pins=[dict(point=[0, 0], tolerance=0.8)], bounds={"relief": [0, 0.87]})
        original = d.run(spec)
        at = next(n for n in original["nodes"].values() if n["parent"])
        again = d.follow(original, reading(at))
        self.assertEqual(again["brief"], "")
        self.assertEqual(again["guards"], original["guards"])
        self.assertEqual(again["pin_origins"], original["pin_origins"])
        self.assertEqual(again["focus"]["comparison"], "unconstrained_tie")
        for node in again["nodes"].values():
            self.assertLessEqual(math.dist(node["points"][0], [0, 0, 0]), 80.0001)
            self.assertLessEqual(node["metrics"]["relief"], 0.870001)

    def test_fixed_does_not_silently_change_subject(self):
        r = d.run(
            minimal(
                policy="fixed",
                brief="二つの角を持つ牛",
                seek={"elongation": 0.5},
                budget=dict(depth=2, moves=6, samples=2),
            )
        )
        self.assertTrue(r["comparisons"])
        self.assertTrue(all(e["scope"] == "side_study" for e in r["comparisons"]))
        self.assertFalse(any(n.get("selection") == "new_direction" for n in r["nodes"].values()))
        with self.assertRaisesRegex(ValueError, "fixed brief"):
            d.follow(r, reading(r["nodes"]["n0"]))

    def test_intermediate_guard_even_if_flat_at_end(self):
        r = d.run(minimal(bounds=dict(bend=[0, 0]), budget=dict(depth=3, moves=18)))
        self.assertEqual(list(r["nodes"]), ["n0"])
        self.assertEqual(r["nodes"]["n0"]["successors"], [])
        self.assertEqual(r["counts"]["bound:bend"], 18)
        self.assertIsNone(r["focus"])

    def test_reading_requires_real_node_and_competing_ideas(self):
        r = d.run(minimal())
        a = reading(r["nodes"]["n1"])
        for change in (
            dict(node="n0"),
            dict(state_key="invented"),
            dict(interpretations=["x", "x"]),
            dict(seek={}),
            dict(pair=[1, 1], ratio=0.4),
            dict(ratio=0.1),
            dict(window=dict(azimuth=0, elevation=0, target=1)),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                d.follow(r, a | change)

    def test_canonical_pose_tolerates_negative_zero_and_not_crease_loss(self):
        start = sheet.square(100)
        sample = deepcopy(start)
        sample["pose"][0][0][2] = -1e-12
        self.assertEqual(d.fingerprint(start, 100), d.fingerprint(sample, 100))
        action = sheet.actions(start)[0]
        divided = sheet.apply(start, dict(action, degrees=0.0))
        self.assertNotEqual(d.fingerprint(start, 100), d.fingerprint(divided, 100))
        near = deepcopy(action)
        near["axis"][0][0] += 1e-13
        self.assertEqual(sheet.apply(start, action), sheet.apply(start, near))
        near["axis"][0][0] += 0.01
        with self.assertRaises(ValueError):
            sheet.apply(start, near)

    def test_pair_solver_closure_and_no_repeated_turns(self):
        state = sheet.square(100)
        motions = [a for a in sheet.actions(state) if all(v[0] == 50 for v in a["axis"])]
        self.assertTrue(motions)
        a, b = [0, 0], [100, 0]
        self.assertFalse(list(d.solve_angles(state, motions, a, b, 0.5)))
        extra = list(d.solve_angles(state, motions, a, b, 0.37))
        self.assertTrue(extra)
        for m in extra:
            s = sheet.apply(state, m)
            self.assertAlmostEqual(math.dist(sheet.position(s, a), sheet.position(s, b)), 37, 6)
            limit = min(sheet.closing_limit(s, h) for h in sheet.actions(s) if h["kind"] == "hinge")
            self.assertAlmostEqual(limit, 180 - abs(m["degrees"]), 5)

    def test_episode_is_context_and_not_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = d.load(ASSETS / "intuition-plan.json")
            memory.plan(tmp, spec)
            folder = Path(tmp) / spec["id"]
            memory.finish(
                folder,
                dict(
                    basis="synthetic",
                    observation="not observed",
                    effect="mixed",
                    source="test",
                    next="try",
                    value=0.03,
                    confound="unknown view",
                ),
            )
            base = d.run(minimal())
            follow = d.follow(base, reading(base["nodes"]["n1"]), trial=folder)
            e = follow["comparison_input"]["episode"]
            self.assertEqual((e["basis"], e["outcome"]), ("synthetic", "inconclusive"))
            self.assertEqual(follow["status"], "geometry_hypotheses_only")
            path = folder / "outcome.json"
            path.write_text(path.read_text().replace("not observed", "observed"))
            with self.assertRaises(ValueError):
                d.experience(folder)

    def test_duplicate_keys_limits_and_hostile_caption(self):
        for spec in (
            minimal(seek=dict(bend=float("nan"))),
            minimal(budget=dict(moves=True)),
            minimal(watch=[[0, 110]]),
            minimal(policy="fixed"),
            minimal(bounds=dict(crossing=[0, 1])),
        ):
            with self.assertRaises(ValueError):
                d.run(spec)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad").write_text('{"a":0,"a":1}')
            with self.assertRaises(ValueError):
                d.load(root / "bad")
            result = d.run(minimal(brief="</script><script>bad()</script>"))
            d.save(result, root / "case")
            self.assertNotIn("<script>bad()", (root / "case/gallery.html").read_text())
            self.assertEqual(d.encode(d.load(root / "case/report.json")), d.encode(result))
            with self.assertRaises(FileExistsError):
                d.save(result, root / "case")

    def test_two_panel_viewpoint_changes_the_reading_without_changing_the_pose(self):
        spec = d.load(ASSETS / "discovery-jaw-start.json")
        spec["budget"]["depth"] = 1
        first = d.run(spec)
        idea = d.load(ASSETS / "discovery-jaw-reading.json")
        result = d.follow(first, idea)
        e = result["focus"]
        new = result["nodes"][e["new_choice"]]
        self.assertTrue(e["changed"] and e["transient_source"])
        self.assertEqual(new["action"]["moving"], [1])
        self.assertAlmostEqual(new["action"]["degrees"], 61.044976, 4)
        self.assertAlmostEqual(new["views"]["paper"]["open_span"], 24.8027, 3)
        self.assertEqual(result["nodes"][e["prior_choice"]]["metrics"]["contact"], 0.5)
        base = result["aim"]["camera_base"]
        points = [new["points"][i] for i in (4, 6)]
        self.assertAlmostEqual(math.dist(*points), 25, 5)
        self.assertAlmostEqual(d.window(new["state"], base, points, -10, 10)["open_span"], 6.4567, 3)
        self.assertAlmostEqual(d.window(new["state"], base, points, -35, 30)["open_span"], 0.0, 4)
        follow_again = d.follow(result, reading(new))
        self.assertEqual(follow_again["comparison_input"]["aim"], result["aim"])
        self.assertAlmostEqual(follow_again["nodes"]["n0"]["original_error"], new["goal_error"])
        with self.assertRaisesRegex(ValueError, "reference face"):
            d.follow(first, idea | dict(window=idea["window"] | dict(face=4)))

    def test_replay_the_worked_discovery_and_isolate_distance(self):
        # Stop the first search after two moves. The seed and budget still produce the same pivot.
        spec = d.load(ASSETS / "discovery.json")
        spec["budget"]["depth"] = 2
        first = d.run(spec)
        idea = d.load(ASSETS / "discovery-reading.json")
        at = first["nodes"][idea["node"]]
        self.assertEqual(d.path_ids(first, at["id"])[0], "n0")
        self.assertTrue(at["trace"]["transient"])
        self.assertNotIn("brief", d.study(first, at["id"]))
        self.assertIn(at["id"], [o["node"] for o in d.study(first)])
        self.assertIn("relief_pair", at["discovery"]["aim"])
        self.assertTrue(any(v["changed"] for v in first["comparisons"]))
        self.assertIsNone(at["successors"])
        result = d.follow(json.loads(d.encode(first)), idea)
        event = result["focus"]
        self.assertTrue(event["transient_source"] and event["changed"])
        self.assertFalse(event["stop_preferred"])
        self.assertGreater(event["prior_cost"], 0)
        group = [result["nodes"][k] for k in event["pool"]]
        old = result["nodes"][event["prior_choice"]]
        new = result["nodes"][event["new_choice"]]
        control = result["nodes"][event["control"]["other"]]
        self.assertEqual(old["original_error"], min(n["original_error"] for n in group))
        self.assertEqual(new["goal_error"], min(n["goal_error"] for n in group))
        self.assertEqual(new["generated_by"], "pair_inverse")
        for n in (new, control):
            self.assertAlmostEqual(math.dist(n["points"][4], n["points"][6]), 54, 5)
        self.assertAlmostEqual(new["views"]["paper"]["open_span"], 49.8015, 3)
        self.assertAlmostEqual(control["views"]["paper"]["open_span"], 0.0, 3)
        for decision in result["prospects"]:
            level = result["levels"][decision["lookahead_at"]]
            for k in decision["continuations"]:
                n = result["nodes"][k]
                self.assertLessEqual(n["goal_error"], level["near_goal_max"])
                self.assertEqual(n["parent"], decision["room"])
        for n in result["nodes"].values():
            if n["parent"]:
                parent = result["nodes"][n["parent"]]
                applied = sheet.apply(parent["state"], n["action"])
                self.assertEqual(d.fingerprint(applied, result["side"]), n["key"])
                self.assertNotIn(
                    n["key"], [result["nodes"][k]["key"] for k in d.path_ids(result, n["parent"])]
                )


if __name__ == "__main__":
    unittest.main()
