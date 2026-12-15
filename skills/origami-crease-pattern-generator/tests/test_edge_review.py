"""Re-reading the stored comparison, including rejected and altered trials."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from creative_design import load, save
from dotfold import verify_flat
from edge_review import assemble, checked, fingerprint
from edge_search import run


class Comparison(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.folder = self.root / "case-01"
        self.spec = load(ROOT / "assets/examples/field-newt.json")

    def rejected(self):
        self.spec["body"][1] += 1
        self.spec["subject"] = "</script><script>bad()</script>"
        run(self.spec, self.folder, None, 2)

    def test_no_solutions_is_not_success(self):
        self.rejected()
        data = checked(self.folder)
        self.assertEqual([t["status"] for t in data["trials"]], ["rejected"] * 4)
        assemble([self.folder], self.root / "review")
        page = (self.root / "review/index.html").read_text()
        self.assertNotIn(self.spec["subject"], page)
        self.assertNotIn("/*PAYLOAD*/null", page)
        self.assertIn(r"\u003c/script>", page)
        self.assertFalse((self.root / "review/pairs").exists())
        with self.assertRaises(FileExistsError):
            assemble([self.folder], self.root / "review")

    def test_changed_counts_or_missing_trial(self):
        self.rejected()
        file = self.folder / "summary.json"
        for mode in ("missing", "method", "total", "order"):
            summary = load(file)
            before = file.read_bytes()
            if mode == "missing":
                summary["trials"].pop()
            elif mode == "total":
                summary["methods"]["centres"]["attempts"] = 19
            elif mode == "order":
                summary["trials"].reverse()
            else:
                summary["trials"][0]["method"] = "unknown"
            save(file, summary)
            with self.assertRaises(ValueError):
                checked(self.folder)
            file.write_bytes(before)

    def test_manifest_pin(self):
        self.rejected()
        save(
            self.root / "manifest.json",
            {"subjects": 1, "files": fingerprint(self.root)},
        )
        cmd = [
            sys.executable,
            str(ROOT / "scripts/edge_review.py"),
            "verify",
            str(self.root),
        ]
        output = subprocess.check_output(cmd, text=True).split()[-1]
        self.assertEqual(len(output), 64)
        for key in ["0" * 64, output]:
            if key == output:
                (self.root / "other.txt").write_text("extra")
            proc = subprocess.run(
                [*cmd, "--sha256", key], capture_output=True, check=False
            )
            self.assertNotEqual(proc.returncode, 0)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "pinned Flat-Folder required")
    def test_remeasure_and_reject_changed_evidence(self):
        run(
            self.spec, self.folder, verify_flat(Path(os.environ["FLAT_FOLDER_ROOT"])), 1
        )
        self.assertEqual(checked(self.folder)["trials"][0]["status"], "pass")
        path = self.folder / "centres-01"
        for f, key in [
            ("structure", "candidates"),
            ("checks", "geometry_check"),
            ("report", "outline"),
        ]:
            filename = path / (f + ".json")
            old = filename.read_bytes()
            obj = json.loads(old)
            obj[key] = []
            save(filename, obj)
            with self.assertRaises(ValueError):
                checked(self.folder)
            filename.write_bytes(old)
        target = path / "candidate.cp"
        target.write_bytes(target.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            checked(self.folder)
