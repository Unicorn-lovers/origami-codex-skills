"""Synthetic serializations test the form protocol. No participant records."""

import json
import sys
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aesthetic_blind as app


class BalancedComparison(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.out = Path(scratch.name) / "pack"
        self.pair = app.read(app.ASSETS / "pair.json")
        self.pair["subject"] = "題名</p><script>alert(1)</script>固有名"
        self.sha = app.prepare([self.pair], self.out, blocks=2, caption=True)["sha256"]
        _, self.slots, _ = app.verify(self.out, self.sha)

    def vote(self, key, **updates):
        row = {
            "format": "origami.blind.vote.1",
            "ticket": key,
            "basis": "self_report",
            "stamp": self.slots[key]["stamp"],
            "answers": {"beauty": "left", "natural": "unknown"},
        } | updates
        p = self.out / f"fake-{key}.json"
        p.write_text(json.dumps(row), encoding="utf-8")
        return p

    def test_crossed_sides_every_view_and_every_block(self):
        self.assertEqual(len(self.slots), 16)
        cells = Counter()
        for row in self.slots.values():
            cells[row["block"], row["view"], row["condition"], row["left"]] += 1
        self.assertEqual(len(cells), 16)
        self.assertEqual(set(cells.values()), {1})
        order = app.read(self.out / "private.json")["manifest"]["order"]
        self.assertEqual([self.slots[k]["block"] for k in order], [0] * 8 + [1] * 8)

    def test_html_hides_metadata_and_other_views_even_in_source(self):
        art = app.figures(self.pair, "front")
        for ticket, slot in self.slots.items():
            raw = (self.out / "forms" / (ticket + ".html")).read_text(encoding="utf-8")
            self.assertEqual("固有名" in raw, slot["condition"] == "named")
            self.assertNotIn("<script>alert(1)", raw)
            self.assertNotIn("左翼", raw)
            self.assertNotIn("front", raw)
            self.assertNotIn("mirror_error", raw)
            self.assertNotIn(app.digest(self.pair), raw)
            self.assertNotIn("<textarea", raw)
            self.assertIn(slot["stamp"], raw)
            self.assertEqual(raw.count("<svg "), 2)
            if slot["view"] == "front":
                self.assertEqual(
                    raw.index(art["a"]) < raw.index(art["b"]), slot["left"] == "a"
                )
            else:
                self.assertNotIn(art["a"], raw)
            for other in self.slots:
                if other != ticket:
                    self.assertNotIn(other, raw)

    def test_audit_no_files_is_not_a_tie_or_a_completed_measurement(self):
        out = app.audit(self.out, [], self.sha)
        self.assertTrue(out["external_match"])
        self.assertEqual(out["tickets"], {"missing": 16})
        self.assertFalse(out["complete"])
        self.assertIsNone(out["by_pair_view"][0]["conditions"][0]["balanced"])

    def test_always_choosing_left_is_not_a_shape_preference(self):
        out = app.audit(self.out, [self.vote(k) for k in self.slots])
        self.assertTrue(out["complete"])
        for view in out["by_pair_view"]:
            for cell in view["conditions"]:
                self.assertEqual(
                    cell["balanced"]["beauty"], {"a": 2, "b": 2, "tie": 0, "unknown": 0}
                )
                self.assertEqual(cell["balanced"]["natural"]["unknown"], 4)
                for side in ("a", "b"):
                    self.assertEqual(
                        cell["by_left"][side]["choices"]["beauty"][side], 2
                    )

    def test_one_missing_side_excludes_its_condition_pair_from_matched_counts(self):
        ids = list(self.slots)
        row = self.slots[ids[0]]
        out = app.audit(self.out, [self.vote(k) for k in ids[1:]])
        self.assertFalse(out["complete"])
        for panel in out["by_pair_view"]:
            target = panel["view"] == row["view"]
            self.assertEqual(panel["complete_blocks"], 1 if target else 2)
            for cell in panel["conditions"]:
                self.assertEqual(
                    cell["usable"],
                    3 if target and cell["condition"] == row["condition"] else 4,
                )
                self.assertEqual(
                    sum(cell["balanced"]["beauty"].values()), 2 if target else 4
                )

    def test_reject_foreign_malformed_and_duplicate_without_picking_a_winner(self):
        ids = list(self.slots)
        duplicate = self.vote(ids[0])
        bad = self.out / "bad.json"
        bad.write_text('{"ticket":"1","ticket":"2"}', encoding="utf-8")
        files = [
            duplicate,
            duplicate,
            bad,
            self.vote(ids[1], answers={"beauty": "left"}),
            self.vote(ids[2], ticket="foreign"),
            self.vote(ids[3], basis="synthetic"),
            self.vote(ids[4], stamp=self.slots[ids[6]]["stamp"]),
            self.vote(ids[5], email="private"),
            self.vote(ids[7]),
        ]
        out = app.audit(self.out, files)
        self.assertEqual(
            out["rejected_files"],
            {"duplicate": 2, "unknown_ticket": 1, "unreadable": 1, "invalid": 4},
        )
        self.assertEqual(
            out["tickets"], {"usable": 1, "duplicate": 1, "invalid": 4, "missing": 10}
        )
        self.assertEqual(
            sum(out["rejected_files"].values()) + out["tickets"]["usable"], len(files)
        )
        self.assertNotIn("private", json.dumps(out))
        self.assertNotIn(ids[7], json.dumps(out))
        self.assertEqual(out, app.audit(self.out, list(reversed(files))))

    def test_modified_form_and_resealed_changed_order_rejected(self):
        p = next((self.out / "forms").glob("*.html"))
        data = p.read_bytes()
        p.write_bytes(data + b" ")
        with self.assertRaises(ValueError):
            app.audit(self.out, [])
        p.write_bytes(data)
        priv = self.out / "private.json"
        envelope = app.read(priv)
        envelope["manifest"]["order"].reverse()
        envelope["sha256"] = app.digest(envelope["manifest"])
        priv.write_text(json.dumps(envelope), encoding="utf-8")
        with self.assertRaises(ValueError):
            app.audit(self.out, [])
        with self.assertRaises(ValueError):
            app.audit(self.out, [], self.sha)

    def test_missing_and_extra_files_prevent_audit(self):
        extra = self.out / "forms" / "extra.html"
        extra.write_bytes(b"")
        with self.assertRaises(ValueError):
            app.verify(self.out)
        extra.unlink()
        next((self.out / "forms").glob("*.html")).unlink()
        with self.assertRaises(ValueError):
            app.verify(self.out)

    def test_no_overwrite_or_identical_comparison(self):
        with self.assertRaises(FileExistsError):
            app.prepare([self.pair], self.out)
        with self.assertRaises(ValueError):
            app.prepare([self.pair], self.out / "invalid", blocks=0)
        ident = deepcopy(self.pair)
        ident["b"] = ident["a"]
        with self.assertRaises(ValueError):
            app.prepare([ident], self.out / "invalid")
        self.assertFalse((self.out / "invalid").exists())

    def test_anonymous_only_needs_no_title(self):
        del self.pair["subject"]
        plain = self.out / "plain"
        self.assertEqual(app.prepare([self.pair], plain)["forms"], 4)
        with self.assertRaises(ValueError):
            app.prepare([self.pair], self.out / "named", caption=True)
        with self.assertRaises(ValueError):
            app.audit(plain, [], self.sha)
