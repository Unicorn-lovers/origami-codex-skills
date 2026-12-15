"""Numerical controls, partition boundaries and actual solver round trips."""

import os
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import workshop as w
from creative_design import load, save
from practice_diagnosis import concordance
from practice_policy import calibrate, evaluate, key, route, select
from practice_search import digest
from workshop_form import classify, proposals, signals, variations

S = load(ROOT / "assets/practice/subjects.json")


class Workshop(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.out = Path(t.name)

    def test_duplicate_even_if_names_change(self):
        w.split(S)
        dupe = deepcopy(S["development"][0])
        dupe[1] = "別名"
        dupe[4].reverse()
        dupe[4][0][0] = "別の役割"
        dupe[2] = float(dupe[2])
        with self.assertRaises(ValueError):
            w.split({"development": S["development"], "evaluation": [dupe]})
        with self.assertRaises(ValueError):
            w.compare(
                [dupe],
                {"seen": [w.signature(S["development"][0])], "names": []},
                self.out / "out",
                None,
            )

    def test_no_unverified_measurement(self):
        r = {
            "trials": [{"status": "unresolved", "stage": "layers"}],
            "first_witness": None,
            "best": None,
            "preflight": [],
        }
        s = w.metrics([r])
        self.assertEqual(s["solved"], 0)
        self.assertIsNone(s["parts"])
        self.assertEqual(s["confirmed_yield"], 0)
        self.assertIsNone(s["first_witness"])
        self.assertEqual(w.diagnose([r])["no_witness"]["rate"], 1)
        self.assertEqual(classify(subprocess.TimeoutExpired("job", 1))[0], "search")
        self.assertEqual(classify(ValueError("numeric precision"))[0], "precision")

    def test_proposals_recoverable(self):
        choices, excluded = proposals(S["development"][0])
        self.assertEqual(len(choices) + len(excluded), 108)
        self.assertEqual(len({c["key"] for c in choices}), len(choices))
        row = choices[0]
        self.assertEqual(len(row["features"]), len(w.FEATURES))
        self.assertIn("closure", signals(row["spec"]))
        self.assertEqual(row["key"], digest(row["spec"]))
        with self.assertRaises(ValueError):
            proposals(["x", "a", 10, 10, [["leg", "T", 1.5, 20, 3]]])

    def test_evidence_retracts_warning(self):
        def fake(k):
            return {"span": float(k != "a")}

        def case(name, items):
            return {
                "subject": [name],
                "trials": [{"spec": k, "key": k, "status": s} for k, s in items],
            }

        cases = [
            case("m", [("a", "verified"), ("b", "unresolved")]),
            case("n", [("c", "unresolved"), ("d", "unresolved")]),
        ]
        with patch("workshop_form.signals", side_effect=fake):
            old = w.failure_rules(cases)
            self.assertEqual(len(old["active"]), 1)
            cases.append(case("m", [("d", "verified")]))
            new = w.failure_rules(cases, old["active"])
            self.assertFalse(new["active"])
            self.assertEqual(new["withdrawn"], old["active"])
            self.assertFalse(w.failure_rules(list(reversed(cases)))["active"])

    def test_generated_lessons_and_lateral_repair(self):
        subject = S["development"][0]
        c = proposals(subject)[0][0]
        detail = {
            "errors": {"length": 0.55, "position": 0, "width": 0},
            "slender": True,
            "side": "T",
        }
        verified = {
            **c,
            "status": "verified",
            "parts": 0.25,
            "iou": 0.9,
            "part_details": [detail],
        }
        case = {"subject": subject, "trials": [verified]}
        weak, ex = w.lesson([case], 1, 54)
        self.assertEqual(weak["thin_length"]["rate"], 1)
        self.assertEqual(ex[0]["focus"], "thin_length")
        self.assertNotEqual(w.signature(ex[0]["subject"]), w.signature(subject))
        edits = list(variations(subject, verified, {"thin_length": 1}))
        self.assertTrue(edits)
        self.assertEqual({e["side"] for _, e in edits}, {"top"})
        self.assertFalse(list(variations(subject, verified, {"thin_length": 0})))

    def test_archives_reject_held_out_and_changed_entries(self):
        save(self.out / "case.json", {"partition": "evaluation"})
        with self.assertRaisesRegex(ValueError, "locked"):
            w.import_case(self.out)
        save(self.out / "history.json", {"cases": [{"partition": "practice"}]})
        save(self.out / "memory.json", {"history_digest": "bad"})
        with self.assertRaisesRegex(ValueError, "changed"):
            w.train([], self.out / "fresh", None, resume=self.out)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "uses pinned solver")
    def test_real_projection_replay_and_missing_attempt(self):
        source = Path(os.environ["FLAT_FOLDER_ROOT"])
        out = self.out / "trial"
        row = w.trial(
            {"subject": S["development"][2], "partition": "practice"},
            out,
            source,
            None,
            1,
            20,
        )
        self.assertEqual(row["status"], "verified")
        case = w.import_case(out)
        self.assertEqual(case["trials"][0]["cp_sha256"], row["trials"][0]["cp_sha256"])
        (out / "trial-0/candidate.cp").write_text("bad")
        with self.assertRaises(ValueError):
            w.import_case(out)

    def test_select_knowledge_and_abstain(self):
        scores = [{"free": 0.5, "spatial": 0.3, "all": 0.299} for _ in range(7)]
        self.assertEqual(select(scores)["choice"], "spatial")
        self.assertEqual(select(scores[:5])["choice"], "free")
        mem = {"rules": {"area": [], "width": []}, "support": {"0/1": {}}}
        spec = {"targets": {"area": 0.4}}
        policy = {"model": digest(mem), "scores": {"metrics/area": scores}, "goals": []}
        self.assertEqual(route(mem, spec, policy)[1], "spatial")
        self.assertEqual(set(route(mem, spec)[0]["rules"]), {"area"})
        self.assertEqual(
            set(route(mem, {"outline": [[0, 0], [1, 0], [1, 1]]})[0]), {"support"}
        )
        with self.assertRaises(ValueError):
            route({}, spec, policy)
        poly = [[0, 0], [1, 0], [1, 1]]
        self.assertEqual(key({"outline": poly}), key({"outline": list(reversed(poly))}))
        policy["goals"].append(key(spec))
        with self.assertRaises(ValueError):
            route(mem, {**spec, "id": "renamed"}, policy)
        with self.assertRaises(ValueError):
            calibrate(mem, [spec, spec], self.out / "out")
        self.assertEqual(
            concordance([(1, 2), (2, 1), (1, 1)], 0, 1), {"n": 1, "agree": 0}
        )

    def test_policy_comparison_preserves_pairs(self):
        held = [{"outline": [[0, 0], [1, 0], [1, 1]], "id": "new"}]
        policy = {"model": digest({}), "scores": {}, "goals": []}
        stats = evaluate({}, policy, held, self.out / "pair", 2, 1)
        self.assertEqual(stats["before"]["paired"], 1)
        self.assertEqual(stats["selected"]["iou"], stats["before"]["iou"])
        with self.assertRaises(ValueError):
            evaluate({}, policy, held, self.out / "repeat", 2, 1, held)
