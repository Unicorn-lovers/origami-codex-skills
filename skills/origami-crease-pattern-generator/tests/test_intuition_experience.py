"""Behavioral checks for retrieval and evidence-bound, project-local trial records."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import intuition_cards as library
import intuition_memory as memory
import creative_intuition as joint

SAMPLE = ROOT / 'assets/examples'


def data(name):
    return json.loads((SAMPLE / name).read_text(encoding="utf-8"))


class LibraryTests(unittest.TestCase):
    def test_dataset_is_distinct_from_observations(self):
        cards = library.load_cards()
        reports = [c for c in cards.values() if c['basis'] == 'author_report']
        self.assertGreaterEqual(len({c["source"]["author"] for c in reports}), 10)
        self.assertGreaterEqual(len({c["source"]["url"] for c in reports}), 13)
        self.assertGreaterEqual(len(cards), 72)
        self.assertEqual(len({c["probe"] for c in cards.values()}), len(cards))
        self.assertEqual(library.by_id('D028')['basis'], 'hypothesis')
        with self.assertRaises(ValueError):
            library.by_id('X999')

    def test_actual_queries(self):
        for q, ref in [('脚 足の隙間 消える', 'V02'), ('尾を開く 顎が下がる', 'P26'),
                       ('親指 谷口', 'P01'), ('余り 三角 隠れた紙', 'T01'),
                       ('予想外のしわ', 'T04'), ('翼の脇 余り 胸', 'P11'),
                       ('耳 厚い 前足', 'H04'), ('脚 耳 偶然', 'H08')]:
            with self.subTest(q=q):
                rows = library.search(q, 2)
                self.assertIn(ref, [c['id'] for c in rows])
        self.assertEqual(library.search("unmatchedxyz"), [])
        r = joint.retrieve("ウサギ 耳 厚い 前足", 'tree', 2)
        self.assertTrue(r["reports"] and r["practice"] and r["knowledge"]["cards"])
        self.assertTrue(all("account" not in c for c in r["practice"]))
        self.assertTrue(all("source" in c for c in r["reports"]))

    def test_reject_missing_source_or_duplicate(self):
        c = library.by_id('H01')
        with tempfile.TemporaryDirectory() as td, patch.object(library, 'LIBRARY', Path(td)):
            path = Path(td) / "tmp.jsonl"
            path.write_text((json.dumps(c) + '\n') * 2)
            with self.assertRaises(ValueError):
                library.load_cards()
            c.pop('source')
            path.write_text(json.dumps(c))
            with self.assertRaises(ValueError):
                library.load_cards()


class Experience(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name)
        self.spec = data('intuition-plan.json')
        self.context = self.spec["context"]
        self.trial = self.tmp / self.spec['id']
        self.result = data('intuition-result.json')
        self.ref = self.tmp / "local-observation"
        self.ref.write_text("test fixture", encoding="utf-8")

    def test_interval_boundaries_and_ambiguity(self):
        ranges = dict(a=[0, 2], b=[1, 3])
        for value, status in [(0, "supports_a"), (2, "supports_both"), (3, "supports_b"),
                              (4, "supports_neither"), (None, "inconclusive")]:
            self.assertEqual(memory.metric_support(ranges, value), status)
        for value in [True, "2", float('nan')]:
            with self.assertRaises(ValueError):
                memory.metric_support(ranges, value)

    def test_planned_not_done_and_duplicate_prevention(self):
        memory.plan(self.tmp, self.spec)
        recall = memory.recall(self.tmp, '三角', self.context)
        self.assertEqual(recall["completed"], 0)
        self.assertTrue(recall["warnings"])
        with self.assertRaises(FileExistsError):
            memory.plan(self.tmp, self.spec)
        with self.assertRaises(ValueError):
            memory.finish(self.trial, self.result)
        with self.assertRaises(ValueError):
            memory.finish(self.trial, dict(self.result, outcome="supports_b"), [self.ref])
        final = memory.finish(self.trial, self.result, [self.ref])
        self.assertEqual(final['outcome'], 'supports_a')
        self.assertEqual(final['effect'], 'mixed')
        with self.assertRaises(FileExistsError):
            memory.finish(self.trial, self.result, [self.ref])
        res = joint.retrieve("額", memory=self.tmp, context=self.context)
        entry = res['experience']['groups']['matched'][0]
        self.assertEqual((entry["hold"], entry["watch"]), (self.spec["hold"], self.spec["watch"]))

    def test_unknown_conditions_confound_and_synthetic_not_matched(self):
        memory.plan(self.tmp, self.spec)
        actual = memory.finish(self.trial, dict(self.result, confound="changed two factors"), [self.ref])
        self.assertEqual(actual["outcome"], "inconclusive")
        memory.plan(self.tmp, dict(self.spec, id='mock'))
        memory.finish(self.tmp/'mock', dict(self.result, basis='synthetic'))
        shown = memory.recall(self.tmp, "額", dict(self.context, material="和紙"))
        self.assertFalse(shown["groups"]["matched"])
        self.assertEqual(shown["groups"]["synthetic"][0]["id"], "mock")
        self.assertIn("material", shown["groups"]["contrast"][0]["conditions"]["different"])
        partial = memory.recall(self.tmp, "額", dict(self.context, view=None))
        self.assertEqual(partial["groups"]["incomplete"][0]["conditions"]["unknown"], ["view"])

    def test_preserve_contrary_effects_and_warn_reused_evidence(self):
        spec = self.spec.copy()
        spec.pop('metric')
        for name, effect in [('first', 'improved'), ('second', 'improved'), ('third', 'worse')]:
            memory.plan(self.tmp, dict(spec, id=name))
            result = dict(self.result, effect=effect, outcome="supports_a")
            result.pop("value")
            memory.finish(self.tmp/name, result, [self.ref])
        r = memory.recall(self.tmp, '額', self.context, 2)
        self.assertEqual({e['result']['effect'] for e in r['groups']['matched']}, {'improved', 'worse'})
        self.assertTrue(r["warnings"])
        self.assertEqual(memory.recall(self.tmp, "悪化", self.context)['groups']['matched'][0]['id'], 'third')

    def test_tampering_and_cli_use_of_saved_context(self):
        memory.plan(self.tmp, self.spec)
        memory.finish(self.trial, self.result, [self.ref])
        saved = self.trial / 'plan.json'
        cmd = [sys.executable, str(ROOT/'scripts/creative_intuition.py'), 'T01',
               '--only', 'memory', '--memory', str(self.tmp), '--context', str(saved)]
        result = subprocess.run(cmd, check=True, capture_output=True)
        self.assertEqual(json.loads(result.stdout)['groups']['matched'][0]['id'], 'ruff-brow')
        record = json.loads(saved.read_bytes())
        record['record']['expect'].reverse()
        saved.write_text(json.dumps(record))
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        r = memory.recall(self.tmp, 'T01', self.context)
        self.assertEqual(r["completed"], 0)
        self.assertTrue(r["warnings"])

    def test_reject_ambiguous_or_contaminated_plan(self):
        for invalid in [dict(self.spec, id='../unsafe'), dict(self.spec, expect=['same']*2),
                        dict(self.spec, context={}), dict(self.spec, outcome='supports_a'),
                        dict(self.spec, metric=dict(name='m', unit='mm', a=[2,1], b=[1,3]))]:
            with self.assertRaises(ValueError):
                memory.plan(self.tmp, invalid)
