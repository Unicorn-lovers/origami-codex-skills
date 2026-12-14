"""Independent specimens, conditional transfer, temporal integrity and v11 feedback."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import discovery as d
import touch
from touch_demo import sample, fixtures
import touch_echo
from touch_fit import forecast


def case(uid, **context):
    spec, _, _ = sample()
    spec.update(id=uid, specimen="sheet-" + uid)
    spec["context"].update(turn_deg=60)
    spec["context"].update(context)
    return spec


def result(value=44, **patch):
    return (
        dict(
            status="complete",
            signs=["rebound"],
            effect="unknown",
            observation="synthetic outcome",
            source="unit test",
            next="change support",
            later_deg=value,
        )
        | patch
    )


class Trials(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name) / "trials"

    def add(self, spec, reading=None, paths=(), note=None):
        touch.start(self.root, spec)
        folder = self.root / spec["id"]
        if note:
            touch.pause_at(folder, note, paths)
        return touch.finish(folder, reading or result(), paths)

    def prediction(self, spec=None):
        return touch.predict(self.root, spec or case("new"))["forecasts"]["later_deg"]

    def test_hold_release_and_delay_are_not_interchangeable(self):
        p, n, r = sample()
        a = self.add(p, r, note=n)
        self.assertAlmostEqual(a["increments"]["under_hand"], -7.0449756)
        self.assertEqual(a["increments"]["on_release"], -7)
        self.assertEqual(a["increments"]["over_time"], -4)
        self.assertEqual(a["errors"]["during"]["later_deg"]["baseline_error_deg"], -11)
        self.assertIsNone(a["errors"]["before"]["later_deg"]["learned_error_deg"])
        self.assertEqual(a["basis"], "synthetic")
        self.assertEqual(a["probes"]["status"], "not_run")

    def test_readings_optional_without_imputation(self):
        s = case("one")
        s["context"] = dict(turn_deg=40)
        a = self.add(s, result(None, status="unmeasured"))
        self.assertFalse(a["errors"]["before"])
        self.assertEqual(a["reason"], "unmeasured")
        self.assertTrue(all(v is None for v in a["increments"].values()))
        self.assertIn("missing", touch.predict(self.root, s)["excluded"])

    def test_frozen_snapshot_and_checksum(self):
        target = case("later")
        touch.start(self.root, target)
        folder = self.root / "later"
        for i in range(5):
            self.add(case(str(i)))
        _, note, _ = sample()
        a = touch.pause_at(folder, note)
        self.assertEqual(a["prediction"]["neighbors"], [])
        self.assertEqual(self.prediction()["status"], "conditional")
        with self.assertRaises(ValueError):
            touch.finish(folder, result(held_deg=50))
        touch.finish(folder, result())
        with self.assertRaises(ValueError):
            touch.finish(folder, result())
        with self.assertRaises(FileExistsError):
            touch.start(self.root, target)
        p = folder / "outcome.json"
        p.write_text(p.read_text().replace("unit test", "external"))
        self.assertIn("checksum", touch.audit(self.root)["issues"][0]["reason"])

    def test_no_lookahead_or_promotion_from_visual_to_tactile(self):
        s, n, r = sample()
        s.update(basis="visual")
        touch.start(self.root, s)
        folder = self.root / s["id"]
        with self.assertRaisesRegex(ValueError, "tactile"):
            touch.pause_at(folder, n)
        with self.assertRaisesRegex(ValueError, "release"):
            touch.pause_at(folder, n | {"signs": ["rebound"]})
        with self.assertRaisesRegex(ValueError, "attach"):
            touch.finish(folder, r)
        self.assertFalse((folder / "outcome.json").exists())

    def test_duplicate_proof_blocks_transfer_before_outcome(self):
        _, note, _ = sample()
        for i in range(4):
            f = self.root.parent / f"source{i}"
            f.write_text(f"fixture {i}")
            self.add(case(str(i)) | {"basis": "paper"}, paths=[f], note=note)
        s = case("q") | {"basis": "paper"}
        touch.start(self.root, s)
        pause = touch.pause_at(self.root / "q", note, [f])
        self.assertEqual(pause["prediction"]["forecasts"]["later_deg"]["reason"], "shared_evidence")
        end = touch.finish(self.root / "q", result(), [f])
        self.assertEqual(end["reason"], "shared_evidence")
        self.assertEqual(len(touch.audit(self.root)["skipped"]["shared_evidence"]), 2)
        self.assertEqual(self.prediction()["specimens"], 0)

    def test_separate_sheets_and_offset(self):
        for i in range(5):
            self.add(case(str(i)) | {"specimen": "one"})
        self.assertEqual(self.prediction()["specimens"], 1)
        for i in range(4):
            self.assertEqual(self.add(case("offset" + str(i)), result(offset_mm=2))["reason"], "off_axis")
        self.assertEqual(self.prediction()["specimens"], 1)
        self.assertEqual(self.prediction(case("other") | {"specimen": "one"})["specimens"], 0)

    def test_prior_or_pending_stop_not_counted_as_new_warning(self):
        a = self.add(case("a"), result(status="stopped", signs=["stall"]))
        self.assertEqual(a["probes"]["decision"], "stop")
        self.assertNotIn("unsafe", a["probes"]["signs"])
        self.assertTrue(touch.predict(self.root, case("q") | dict(specimen="sheet-a"))["stop"])
        self.assertNotEqual(
            self.add(case("b", turn_deg=90), result(status="unmeasured"))["reason"], "unsafe"
        )
        self.assertFalse(touch.predict(self.root, case("q", turn_deg=120))["stop"])
        s, n, _ = sample()
        s["context"]["turn_deg"] = 125
        touch.start(self.root, s)
        pause = touch.pause_at(self.root / s["id"], n | dict(signs=["unsafe"]))
        self.assertTrue(pause["prediction"]["stop"])
        self.assertTrue(touch.predict(self.root, case("q", turn_deg=125))["stop"])

    def test_synthetic_transfer_is_conditional_and_contrasts_the_hand(self):
        for spec, note, reading in fixtures():
            self.add(spec, reading, note=note)
        target, note, _ = sample()
        before = self.prediction(target)
        self.assertEqual(before["transfer"], "unseen_stock")
        self.assertEqual(before["check"]["held_out"], "stock")
        self.assertAlmostEqual(before["estimate_deg"], 45.4868, 2)
        rows, _ = touch.history(self.root)
        a = forecast(rows, target, note)["forecasts"]["later_deg"]
        b = forecast(rows, target, note | dict(signs=["lag"]))["forecasts"]["later_deg"]
        self.assertGreater(b["estimate_deg"] - a["estimate_deg"], 4.0)
        other = forecast(rows, target | dict(observer="not-the-same"), note)
        self.assertIsNone(other["forecasts"]["later_deg"]["estimate_deg"])
        self.assertEqual(self.prediction(case("q", thickness_mm=0.15))["reason"], "outside_experience")
        for change in [
            dict(crease="reverse"),
            dict(surface="coated"),
            dict(support="edge"),
            dict(grip="nail"),
            dict(contact="sliding"),
            dict(read_s=60),
        ]:
            self.assertIsNone(self.prediction(case("q", **change))["estimate_deg"])

    def test_joint_extrapolation_and_gap(self):
        for i in range(6):
            self.add(
                case(str(i), turn_deg=60 if i % 2 else 80, hold_s=1 if i % 2 else 3),
                result(44 if i % 2 else 64),
            )
        self.assertEqual(
            self.prediction(case("q", turn_deg=60, hold_s=3))["reason"], "unseen_combination"
        )
        self.assertEqual(self.prediction(case("q", gap_mm=0.06))["reason"], "negative_nominal_gap")
        self.assertNotEqual(
            self.prediction(case("q", layers=3, thickness_mm=0.1, gap_mm=0.3))["reason"],
            "negative_nominal_gap",
        )

    def test_failed_corrections_and_coverage_are_visible(self):
        for i in range(4):
            self.add(case(str(i)))
        self.assertEqual(self.prediction()["estimate_deg"], 44)
        self.add(case("contradiction"), result(60))
        self.assertIsNone(self.prediction()["estimate_deg"])
        a = touch.audit(self.root)
        self.assertEqual(a["coverage"][0]["predicted"], 1)
        self.assertEqual(a["coverage"][0]["measured"], 5)
        self.assertEqual(a["prospective"][0]["outside_band"], 1)
        self.assertGreater(
            a["prospective"][0]["learned_mae_deg"], a["prospective"][0]["baseline_mae_deg"]
        )

    def test_take_a_contrast_across_structures_without_angles(self):
        s, n, r = sample()
        self.add(s, r, note=n)
        t = case("q", structure="three panels") | dict(policy="fixed")
        touch.start(self.root, t)
        p = touch.pause_at(self.root / "q", n)
        self.assertIsNone(p["prediction"]["forecasts"]["later_deg"]["estimate_deg"])
        link = p["analogies"][0]
        self.assertEqual(link["scope"], "side_study")
        self.assertIn("structure", link["conditions"]["different"])
        self.assertTrue(link["links"])

    def test_newer_misses_not_lost_at_cap(self):
        rows = [
            dict(
                spec=case("x" + str(i)),
                usable=True,
                reason="complete",
                at=f"{i:03}",
                values=dict(later_deg=44 if i < 32 else 60),
            )
            for i in range(36)
        ]
        f = forecast(rows, case("q"))["forecasts"]["later_deg"]
        self.assertIn("x35", f["examples"])
        self.assertIsNone(f["estimate_deg"])

    def test_rejected_pause_prevents_resuming_a_later_angle(self):
        r = d.run(
            dict(
                source=dict(square=100),
                policy="free",
                budget=dict(depth=1, moves=12, samples=3),
                bounds=dict(bend=[0, 0.4]),
            )
        )
        k = next(
            k
            for k, n in r["nodes"].items()
            if n.get("action") and abs(n["action"]["degrees"]) == 60 and n["metrics"]["bend"] > 0.3
        )
        s = case("bound")
        touch.start(self.root, s, binding=touch_echo.binding(r, k, s))
        _, n, _ = sample()
        touch.pause_at(self.root / "bound", n | dict(held_deg=180))
        touch.finish(self.root / "bound", result(10))
        e = touch.echo(self.root / "bound", r)
        self.assertTrue(e["blocked"])
        with self.assertRaises(ValueError):
            touch_echo.resume(r, e, "later_deg", "from_reading")

    def test_echo_recomputes_pose_and_keeps_fixed_policy(self):
        report = d.run(
            dict(
                source=dict(square=100),
                policy="fixed",
                brief="keep",
                seek={"elongation": 0.5},
                budget=dict(depth=1, moves=6),
                pins=[dict(point=[0, 0], tolerance=0)],
            )
        )
        k = next(k for k, n in report["nodes"].items() if n.get("action"))
        s = case("one", turn_deg=abs(report["nodes"][k]["action"]["degrees"])) | {"policy": "fixed"}
        touch.start(self.root, s, binding=touch_echo.binding(report, k, s))
        touch.finish(self.root / "one", result(32))
        e = touch.echo(self.root / "one", report)
        branch = touch_echo.resume(report, e, "later_deg", "from_reading")
        self.assertEqual(branch["policy"], "fixed")
        self.assertEqual(branch["guards"], report["guards"])
        self.assertEqual(branch["pin_origins"], report["pin_origins"])
        self.assertEqual(branch["touch_origin"]["basis"], "synthetic")
        self.assertNotEqual(branch["nodes"]["n0"]["key"], report["nodes"][k]["key"])
        with self.assertRaises(ValueError):
            touch.echo(self.root / "one", report | dict(brief="tampered"))

    def test_crossing_from_unknown_to_rehearsal_and_equal_hold_control(self):
        for spec, note, reading in fixtures():
            self.add(spec, reading, note=note)
        s, n, r = sample()
        o = self.add(s, r, note=n)
        self.assertGreater(abs(o["errors"]["without_signs"]["later_deg"]["learned_error_deg"]), 2)
        self.assertLess(abs(o["errors"]["during"]["later_deg"]["learned_error_deg"]), 0.1)
        self.assertEqual(touch.audit(self.root)["cue_comparison"][0]["specimens"], 1)

    def test_page_keeps_notes_as_text_and_trial_basis(self):
        s = case("one")
        self.add(s, result(observation="</script><script>bad()</script>"))
        page = self.root / "page.html"
        response = touch.review_page(self.root / "one", page)
        self.assertEqual(response["basis"], "synthetic")
        self.assertNotIn("<script>bad()", page.read_text())
        self.assertNotIn("__TOUCH_DATA__", page.read_text())
        with self.assertRaises(FileExistsError):
            touch.review_page(self.root / "one", page)

    def test_bad_inputs(self):
        for s in (
            case(".."),
            case("x", turn_deg=0),
            case("x", layers=True),
            case("x", stock="unknown"),
            case("x", passes=-1),
            case("x", hold_s=float("nan")),
            case("x", crease="new", passes=2),
        ):
            with self.assertRaises(ValueError):
                touch.validate(s)


if __name__ == "__main__":
    unittest.main()
