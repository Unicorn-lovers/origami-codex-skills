"""Check material correspondence and conditions that can invalidate a tempting reading."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from shapely import Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from creative_exact import audit_exact, parse_exact
from dotfold import verify_flat
from field_compare import assess
from field_design import build, check_isometry, geometry
from field_measure import convex, outline, visible_gap
from oriedita_loop_gate import signature
from structure import analyze


def recipe(name="stag", variant="corners"):
    return json.loads((ROOT / "assets" / "field" / (name + ".json")).read_text())[
        variant
    ]


def target(name):
    return json.loads(
        (ROOT / "assets" / "examples" / ("field-" + name + ".json")).read_text()
    )


class FieldTest(unittest.TestCase):
    def test_distinct_targets_and_exact_files(self):
        for key, n in [("stag", 8), ("turtle", 6)]:
            cp = ROOT / "assets" / "field" / (key + ".cp")
            s = analyze(cp)
            self.assertEqual(
                audit_exact(parse_exact(cp))["interior_vertex_status"], "pass"
            )
            detected = {
                tuple(round(x, 5) for x in fan["point"]) for fan in s["paired_fans"]
            }
            _, meta = geometry(recipe(key))
            self.assertEqual(len(detected), n)
            self.assertEqual(
                detected, {tuple(r["tip"]) for r in meta["parts"].values()}
            )
            self.assertTrue(all(f["source_ids"] for f in s["paired_fans"]))

    def test_allocation_has_a_cost(self):
        design = recipe()
        graph, a = geometry(design)
        self.assertEqual(a["body"], [84, 169])
        self.assertNotIn("M", graph["edges_assignment"])
        design["margins"][0] = 20
        with self.assertRaises(ValueError):
            geometry(design)

    def test_extreme_tilt_rejected(self):
        d = recipe()
        d["x"][0][1][1] = 0.01
        with self.assertRaises(ValueError):
            geometry(d)

    def test_bad_recipe(self):
        for val in [False, 0, 2, 4, float("nan")]:
            d = recipe()
            d["y"][1][1][1] = val
            with self.assertRaises(ValueError):
                geometry(d)
        d = recipe()
        d["y"][1][1][0] = d["y"][2][1][0]
        with self.assertRaises(ValueError):
            geometry(d)

    def test_projection_check_includes_diagonals(self):
        f = {
            "V": [[0, 0], [1, 0], [1, 1], [0, 1]],
            "FV": [[0, 1, 2, 3]],
            "Vf": [[0, 0], [1, 0], [1.6, 0.8], [0.6, 0.8]],
        }
        with self.assertRaises(ValueError):
            check_isometry(f)
        f["Vf"] = f["V"]
        check_isometry(f)
        self.assertAlmostEqual(outline(f).area, 1)

    def test_partial_coverage_leaves_a_shorter_visible_gap(self):
        p = Polygon([(0, 0), (3, 0), (4, -2), (6, 0), (10, 0), (10, 4), (0, 4)])
        self.assertAlmostEqual(visible_gap([0, 0], [10, 0], p.boundary), 4)
        self.assertEqual(visible_gap([3, 0], [6, 0], p.boundary), 0)

    def test_inside_and_valley_are_not_tips(self):
        poly = Polygon([(0, 0), (2, 0), (2, 2), (1, 1), (0, 2)])
        self.assertFalse(convex(poly, (1, 1)))
        self.assertFalse(convex(poly, (1, 0.5)))
        self.assertTrue(convex(poly, (0, 2)))
        self.assertEqual(
            assess(target("stag"), {"parts": {}})["projection"], "incomplete"
        )

    @unittest.skipUnless(
        os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder directory"
    )
    def test_fixed_layer_replay_and_counterfactual(self):
        src = verify_flat(Path(os.environ["FLAT_FOLDER_ROOT"]))
        with tempfile.TemporaryDirectory() as temp:
            for name in ["stag", "turtle"]:
                path = Path(temp) / name
                result = build(recipe(name), path, src)
                self.assertEqual(
                    signature(path / "candidate.cp"),
                    signature(ROOT / "assets" / "field" / (name + ".cp")),
                )
                alt = build(recipe(name, "sweep"), Path(temp) / (name + "-sweep"), src)
                self.assertGreater(
                    alt["body_covered_area"], result["body_covered_area"]
                )
                spec = target(name)
                self.assertEqual(assess(spec, result)["projection"], "pass")
                self.assertFalse(assess(spec, result)["width_matched"])
                for k, item in result["parts"].items():
                    self.assertTrue(item["sources"])
                    for old, new in zip(
                        item["folded"]["tip"], alt["parts"][k]["folded"]["tip"]
                    ):
                        self.assertAlmostEqual(old, new)
                self.assertEqual(result["body"], alt["body"])
                result["gaps"][0] = 0
                self.assertEqual(assess(spec, result)["projection"], "fail")
                with self.assertRaises(FileExistsError):
                    build(recipe(name), path, src)


if __name__ == "__main__":
    unittest.main()
