"""Check allocation, material correspondence and complete, fixed projections."""

import copy
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from compose_parts import compose, layout, variable_fan, verify_shape
from creative_design import load
from creative_exact import audit_exact, parse_exact
from edge_layers import check_layers
from field_measure import outline
from shapely import box


def recipe():
    return load(ROOT / "assets" / "composition" / "parts.json")


class TestComposition(unittest.TestCase):
    def test_orthogonal_rays_and_width_shared_only_once(self):
        tip, left, right = variable_fan(0, 48, 18, 6)
        self.assertEqual(tip, 18)
        self.assertAlmostEqual(left * tip + 18**2, 0)
        self.assertAlmostEqual((right - 48) * (tip - 48) + 18**2, 0)
        graph, plan = layout(recipe())
        self.assertEqual(plan["body"], [170, 164])
        self.assertEqual(sum(m == "B" for m in graph["edges_assignment"]), 4)
        self.assertEqual(len(plan["foldbacks"]), 5)
        self.assertEqual(len(plan["parts"]), 9)

    def test_unequal_opposing_roots_and_unpaired_part(self):
        parts = [
            {"id": "a", "side": "left", "at": 50, "width": 24, "length": 12},
            {"id": "b", "side": "right", "at": 50, "width": 32, "length": 20},
        ]
        _, plan = layout({"parts": parts})
        self.assertEqual(plan["body"], [368, 400 - 2 * (24 + 32)])
        _, plan = layout({"parts": parts[:1]})
        self.assertEqual(plan["body"], [388, 352])

    def test_reject_incompatible_requests(self):
        for modification in (
            {"id": "右角"},
            {"width": 0},
            {"length": False},
            {"side": "diagonal"},
            {"at": 76},
            {"sweep": 16},
            {"width": 24},
            {"length": 24},
            {"extra": 0},
        ):
            with self.subTest(modification=modification):
                spec = recipe()
                spec["parts"][0].update(modification)
                with self.assertRaises(ValueError):
                    layout(spec)
        for modification in (
            {"min_gap": 19},
            {"body": [171, 164]},
            {"body": [40, 164]},
            {"cuts": True},
        ):
            with self.subTest(modification=modification), self.assertRaises(ValueError):
                layout({**recipe(), **modification})

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_nine_projections_and_counterexamples(self):
        spec = recipe()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "compose"
            report = compose(spec, folder, Path(os.environ["FLAT_FOLDER_ROOT"]))
            cp = folder / "candidate.cp"
            self.assertEqual(
                report["cp_sha256"], hashlib.sha256(cp.read_bytes()).hexdigest()
            )
            self.assertEqual(
                audit_exact(parse_exact(cp))["interior_vertex_status"], "pass"
            )
            state = load(folder / "state.json")
            self.assertAlmostEqual(check_layers(state)["layer_weighted_area"], 400**2)
            self.assertEqual(report["silhouette_error_area"], 0)
            for p in spec["parts"]:
                part = report["projected"][p["id"]]
                self.assertEqual(
                    (part["width"], part["length"]), (p["width"], p["length"])
                )
            short = report["projected"]["右角"]
            self.assertEqual(short["end_width"], 8)
            self.assertNotIn(short["material_tip"], short["end"])
            self.assertEqual(report["projected"]["左角"]["end_width"], 0)
            # The silhouette alone cannot detect a part-name swap.
            meta = copy.deepcopy(report["material"])
            fan = meta["parts"]
            fan["左前脚"], fan["右前脚"] = fan["右前脚"], fan["左前脚"]
            with self.assertRaisesRegex(ValueError, "identity"):
                verify_shape(state["fold"], meta, spec["parts"])
            # Even a small extraneous bump away from all named tips must fail.
            poly = outline(state["fold"])
            x, y = report["projected"]["左前脚"]["roots"][1]
            bump = box(x - 1, y - 6, x + 1, y - 5)
            self.assertGreater(poly.union(bump).area, poly.area)
            with (
                patch("compose_parts.outline", return_value=poly.union(bump)),
                self.assertRaisesRegex(ValueError, "silhouette"),
            ):
                verify_shape(state["fold"], report["material"], spec["parts"])
            with self.assertRaises(FileExistsError):
                compose(spec, folder, Path(os.environ["FLAT_FOLDER_ROOT"]))

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_unpaired_and_empty_axis_with_body_budget(self):
        spec = {
            "body": [160, 200],
            "parts": [{"id": "a", "side": "left", "at": 50, "width": 24, "length": 12}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            report = compose(
                spec, Path(tmp) / "single", Path(os.environ["FLAT_FOLDER_ROOT"])
            )
            self.assertEqual(report["material"]["body"], spec["body"])
            self.assertEqual(report["layers"]["status"], "pass")


if __name__ == "__main__":
    unittest.main()
