"""Structure recognition on known paper, changed segment encodings and false friends."""

from __future__ import annotations

import cmath
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from creative_cp_engine import grid_cp
from structure import analyze
from structure_graph import read

FROG = ROOT / "assets/bases/frog-base.cp"
CRANE = ROOT / "assets/examples/validated-crane-base.cp"
DIAMOND = ROOT / "assets/examples/pixel-art/diamond-16.cp"
BOX = """1 0 0 1 0
1 1 0 1 1
1 0 1 1 1
1 0 1 0 0
"""


def transform(path, factor):
    """Reflect, rotate, scale, translate, split all rows, reverse order."""
    out = []
    for _, k, a, b in read(path.read_bytes(), False):
        u, v = (factor * z.conjugate() + (5 - 3j) for z in (a, b))
        h = (u + v) / 2
        c = "_BMVF".index(k)
        out.extend(
            f"{c} {p.real} {p.imag} {q.real} {q.imag}\n" for p, q in ((h, u), (v, h))
        )
    return "".join(reversed(out))


class Structure(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.path = self.directory / "input.cp"

    def cp(self, text):
        self.path.write_text(text)
        return analyze(self.path)

    def test_crane_complex(self):
        r = analyze(CRANE)
        self.assertEqual((len(r["runs"]), len(r["faces"])), (60, 59))
        self.assertEqual(len(r["boundary_tips"]), 4)
        self.assertEqual(r["warnings"], [])
        self.assertEqual(r["projection"]["status"], "consistent")
        self.assertEqual(
            {i for f in r["faces"] for i in f["source_ids"]}, set(range(1, 115))
        )
        for f in r["faces"]:
            for i, j in enumerate(f["across"]):
                if j is None:
                    continue
                g = r["faces"][j]
                self.assertIn(f["id"], g["across"])
                self.assertIn(f["edge_sources"][i], g["edge_sources"])

    def test_multiscale_encodings(self):
        for file in (FROG, CRANE, DIAMOND):
            expected = analyze(file)
            for scale in (0.007, 17):
                with self.subTest(path=file, scale=scale):
                    r = self.cp(transform(file, cmath.rect(scale, 0.7264)))
                    self.assertEqual(r["counts"], expected["counts"])
                    self.assertEqual(r["projection"]["status"], "consistent")
                    self.assertEqual(
                        sorted(b["kind"] for b in r["bands"]),
                        sorted(b["kind"] for b in expected["bands"]),
                    )
                    self.assertEqual(
                        sorted(len(g["members"]) for g in r["repeated_groups"]),
                        sorted(len(g["members"]) for g in expected["repeated_groups"]),
                    )
                    self.assertEqual(
                        sorted(round(t["span_deg"], 3) for t in r["boundary_tips"]),
                        sorted(
                            round(t["span_deg"], 3) for t in expected["boundary_tips"]
                        ),
                    )

    def test_overlapping_tips(self):
        r = analyze(FROG)
        tips = r["boundary_tips"]
        self.assertEqual(len(tips), 8)
        self.assertEqual(
            len({tuple(sorted([t["id"], *t["coincident"]])) for t in tips}), 2
        )
        self.assertTrue(all(len(t["coincident"]) == 3 for t in tips))
        self.assertEqual(max(f["degree"] for f in r["fans"]), 14)
        self.assertTrue(any(f["mirror_local"] for f in r["fans"]))

    def test_missing_mv_switch(self):
        cp = (
            BOX
            + "2 .3 0 .3 1\n3 .5 0 .5 1\n2 .8 0 .8 1\n2 0 .4 1 .4\n3 0 .6 1 .6\n2 0 .7 1 .7\n"
        )
        r = self.cp(cp)
        self.assertEqual(r["virtual_splits"], 30)
        self.assertIsNone(r["crossings"][0]["switching_band"])
        self.assertEqual(len(r["warnings"]), 9)
        self.assertTrue(all("mv_difference" in w["reasons"] for w in r["warnings"]))
        self.assertEqual(r["projection"]["status"], "consistent")
        self.assertEqual(len(r["faces"]), 16)

    def test_polarity_switch(self):
        rows = grid_cp([0.3, 0.5, 0.8], [0.4, 0.6, 0.7])
        cp = "".join(" ".join(map(str, row)) + "\n" for row in rows)
        r = self.cp(cp)
        self.assertEqual(len(r["crossings"]), 1)
        pair = r["crossings"][0]
        self.assertTrue(pair["complete"])
        self.assertEqual(len(pair["intersections"]), 9)
        self.assertEqual(len(r["runs"]), 6)
        for i in r["bands"][pair["switching_band"]]["runs"]:
            self.assertEqual(len(r["runs"][i]["switches"]), 3)
        self.assertTrue(all(b["kind"] == "alternating" for b in r["bands"]))
        self.assertFalse(r["fans"] or r["boundary_tips"] or r["warnings"])

    def test_subfamilies(self):
        r = analyze(DIAMOND)
        self.assertEqual(sum(b["kind"] == "alternating" for b in r["bands"]), 4)
        self.assertFalse(r["crossings"])
        r = self.cp(BOX + "2 .2 0 .2 1\n2 .4 0 .4 1\n2 .6 0 .6 1\n")
        self.assertEqual([b["kind"] for b in r["bands"]], ["parallel"])

    def test_paired_fans_with_oblique_rays(self):
        # Two paper-edge triangles flank a broad tip. The outer rays
        # are perpendicular to their partners at each radial vertex.
        cp = (
            BOX
            + """2 0 .1 .3 .1
2 .3 .1 .3 1
3 .3 .1 .1 0
2 .3 .1 .35 0
3 .5 .1 .35 0
3 .5 .1 .5 1
3 .5 .1 1 .1
2 .5 .1 .566666666666667 0
"""
        )
        r = self.cp(cp)
        self.assertEqual(r["projection"]["status"], "consistent")
        self.assertEqual(len(r["paired_fans"]), 1)
        pair = r["paired_fans"][0]
        self.assertAlmostEqual(pair["depth"], 0.1)
        self.assertAlmostEqual(pair["base"], 0.2)
        self.assertAlmostEqual(pair["span_deg"], 82.87498365, places=6)
        self.assertFalse(any(t["point"] == pair["point"] for t in r["boundary_tips"]))
        self.assertEqual(len(pair["fans"]), 2)
        r = self.cp(cp.replace(".35 0\n3 .5 .1", ".34 0\n3 .5 .1", 1))
        self.assertFalse(r["paired_fans"])

    def test_open_cycle_with_tip(self):
        # One interior odd-degree vertex prevents consistent reflection.
        r = self.cp(BOX + "3 0 0 .5 .5\n2 .5 .5 1 1\n3 .5 .5 0 1\n")
        self.assertEqual(r["projection"]["status"], "inconsistent")
        self.assertTrue(r["boundary_tips"])
        self.assertTrue(
            all(
                t["projected"] is None and t["coincident"] is None
                for t in r["boundary_tips"]
            )
        )
        self.assertIn("odd_degree", r["warnings"][0]["reasons"])

    def test_cp_source_ids(self):
        r = self.cp(
            "\ufeff# source\n" + BOX + "\n2 0 .4 .6 .4\n2 1 .4 .6 .4\n4 0 0 1 1\n"
        )
        self.assertEqual(r["ignored_flat"], [9])
        self.assertEqual(r["runs"][0]["source_ids"], [7, 8])
        self.assertEqual(r["runs"][0]["assignments"], "M")
        self.assertEqual(r["merged_joints"], 1)

    def test_fold_unassigned(self):
        path = self.path.with_suffix(".fold")
        frame = {
            "vertices_coords": [
                [0, 0],
                [1, 0],
                [1, 1],
                [0, 1],
                [0.2, 0],
                [0.2, 1],
                [0.4, 0],
                [0.4, 1],
                [0.6, 0],
                [0.6, 1],
            ],
            "edges_vertices": [
                [0, 1],
                [1, 2],
                [2, 3],
                [3, 0],
                [4, 5],
                [6, 7],
                [8, 9],
                [0, 2],
            ],
            "edges_assignment": list("BBBBMUVF"),
        }
        path.write_text(json.dumps(frame))
        r = analyze(path)
        self.assertEqual(r["ignored_flat"], [7])
        self.assertEqual(r["bands"][0]["source_ids"], [4, 5, 6])
        self.assertEqual(r["bands"][0]["kind"], "unresolved")
        frame["frame_classes"] = ["foldedForm"]
        path.write_text(json.dumps(frame))
        with self.assertRaises(ValueError):
            analyze(path)

    def test_invalid(self):
        for bad in (
            "2 0 0 1 0",
            "2 0 0 0 0",
            "1 0 0 nan 0",
            "3 .5 0 .5 .8",
            "2 0 .7 1 .7\n3 .3 .7 .6 .7",
            "3 2 0 2 1",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.cp(BOX + bad + "\n")

    def test_map_and_no_overwrite(self):
        self.path.write_text(BOX + "3 0 0 1 1\n")
        html = self.directory / "map.html"
        out = self.directory / "record.json"
        args = [
            sys.executable,
            str(ROOT / "scripts/structure.py"),
            str(self.path),
            "--html",
            str(html),
            "--out",
            str(out),
        ]
        subprocess.run(args, check=True, capture_output=True)
        record = json.loads(out.read_text())
        embedded = json.loads(
            html.read_text().split('id="report">')[1].split("</script>")[0]
        )
        self.assertEqual(record, embedded)
        html.write_text("retain")
        self.assertNotEqual(
            subprocess.run(args, capture_output=True, check=False).returncode, 0
        )
        self.assertEqual(html.read_text(), "retain")
