"""Test saved solver evidence, protection and counterfactual silhouettes."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import intuition_reserve as reserve

FOX = ROOT / "assets/examples/fox-face/validated"
EARS = ("left_ear", "right_ear")
PROTECT = ["nose", *EARS]


class HiddenMaterialTests(unittest.TestCase):
    def test_same_hidden_fraction_different_use(self):
        one = reserve.analyze(FOX/'ruff', True, PROTECT)
        two = reserve.analyze(FOX/'balanced', False, PROTECT)
        a, b = one['trials'][0], two['trials'][0]
        for r in [one, two]:
            self.assertEqual(r['status'], 'projection_hypotheses_only')
            self.assertAlmostEqual(sum(v['paper_fraction'] for v in r['inventory']), 1)
            self.assertEqual(r['trials'][0]['covered_footprint'], 1)
        self.assertEqual((a['packet'], a['fold_edge']), ([1], 19))
        self.assertAlmostEqual(a['gain'], 0.052882169)
        self.assertAlmostEqual(a['overlaps_fixed']+a['gain'], .5*.38**2)
        self.assertEqual(b['gain'], 0)
        self.assertEqual(b['loss'], 0)
        self.assertAlmostEqual(b['overlaps_fixed'], .5*.17**2)
        self.assertIn('nose', b['projected_contacts'])
        example = json.loads((ROOT/'assets/examples/intuition-result.json').read_bytes())
        self.assertAlmostEqual(a['gain'], example['value'])

    def test_gap_is_not_guaranteed_by_fixed_tips(self):
        a = reserve.analyze(FOX/'ruff', True, ['nose'], gap=EARS)
        g = a['trials'][0]['gap']
        self.assertEqual(g["runs_after"], 2)
        self.assertAlmostEqual(g['before'], 352.5315, places=3)
        self.assertAlmostEqual(g['after'], 307.8878, places=3)
        self.assertAlmostEqual(g['longest_after'], 153.9439, places=3)
        self.assertEqual(reserve.analyze(FOX/'ruff', True, ['nose'], gap=EARS, min_gap=200)['count'], 0)
        with self.assertRaises(ValueError):
            reserve.analyze(FOX/'ruff', min_gap=1)

    def test_view_and_axis_membership(self):
        for view, hidden in [(True, [1]), (False, [6])]:
            r = reserve.analyze(FOX/'ruff', view, PROTECT)
            self.assertEqual(r['trials'][0]['packet'], hidden)
        # Forehead lies on the projected hinge even for an opposite material edge.
        r = reserve.analyze(FOX/'ruff', protect=["forehead"])
        self.assertEqual(r['count'], 4)
        with self.assertRaises(ValueError):
            reserve.analyze(FOX/'balanced', protect=["unmapped"])

    def test_hashed_artifacts_and_cell_integrity(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)/'test'
            shutil.copytree(FOX/'ruff', dest)
            fold, model, _ = reserve.load(dest)
            model['visibleRegions'][0]['stackTopToBottom'].append(1)
            with self.assertRaises(ValueError):
                reserve.register(fold, model, False)
            for relative in ('candidate.cp', 'validation/folded-model.json', 'validation/candidate.fold'):
                file = dest/relative
                content = file.read_bytes()
                file.write_bytes(content + b' ')
                with self.assertRaises(ValueError):
                    reserve.analyze(dest)
                file.write_bytes(content)

    def test_svg_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            svg = Path(td)/'sample.svg'
            reserve.analyze(FOX/'ruff', True, PROTECT, svg=svg)
            ET.parse(svg)
            with self.assertRaises(FileExistsError):
                reserve.analyze(FOX/'ruff', True, PROTECT, svg=svg)

    def test_all_bundled_faces_map_in_both_views(self):
        for folder in ('balanced', 'ruff', 'wide-set', 'close-set'):
            for view in [False, True]:
                report = reserve.analyze(FOX/folder, view, PROTECT)
                self.assertTrue(report['count'])
                self.assertTrue(report['excluded'])
