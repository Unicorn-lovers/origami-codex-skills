"""Check shared stems and independent metric studies."""

import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from branch_fold import articulation, build, plan
from creative_design import load
from subject_form import brief
from tree_form import candidate, pack


class TestTreeForm(unittest.TestCase):
    def test_fork_with_companion(self):
        b = brief("ツバメ")
        spec = candidate(b)
        _, _, tips, _, info = plan(spec)
        self.assertEqual({t["id"] for t in tips}, {p[0] for p in b["subject"][4]})
        self.assertEqual(info["stems"]["下幹"]["tips"], b["branches"][0])
        self.assertEqual(info["stems"]["上幹"]["tips"], ["嘴"])
        spec["forks"][0]["bottom"]["tips"].pop()
        with self.assertRaisesRegex(ValueError, "must fork"):
            plan(spec)
        self.assertIsNone(candidate(brief("チューリップ")))

    def test_free_tree(self):
        b = brief("ツバメ")
        study = json.loads(json.dumps(pack(b), allow_nan=False))
        self.assertEqual(study["cp_status"], "not_generated")
        self.assertEqual(study["status"], "metric_feasible")
        edges = study["tree"]["edges"]
        self.assertEqual(len(edges) + 1, len(study["tree"]["nodes"]))
        self.assertEqual(len({e["a"] for e in edges if e["b"] in b["branches"][0]}), 1)
        b["branches"] *= 2
        with self.assertRaisesRegex(ValueError, "branch group"):
            pack(b)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_nested(self):
        b = brief("ツバメ")
        spec = candidate(b, compact=True)
        with TemporaryDirectory() as folder:
            out = Path(folder) / "branch"
            report = build(spec, out, Path(os.environ["FLAT_FOLDER_ROOT"]))
            self.assertEqual(report["silhouette_error_area"], 0)
            _, parts, _ = articulation(spec, load(out / "state.json")["fold"])
            for t in b["branches"][0]:
                self.assertEqual(parts[t]["parent"], "下幹")
            self.assertEqual(parts["嘴"]["parent"], "上幹")
