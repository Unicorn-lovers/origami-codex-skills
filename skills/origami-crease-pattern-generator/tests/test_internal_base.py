"""Interior apices, sheet identity, normalized units and articulated seams."""

import hashlib
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from creative_design import load
from creative_exact import audit_exact, parse_exact
from edge_layers import check_square
from internal_base import _centre, _diamond, _register, build, recipes
from shapely import Polygon, box, union_all


class InternalBaseTest(unittest.TestCase):
    def test_material_frame_and_parity(self):
        for p in ([100, 50], [-170, 200], [90, -200], [-200, 0]):
            self.assertEqual(_diamond(_centre(p)), p)
        for x in (-200, 200):
            for y in (-200, 200):
                self.assertEqual(_diamond([x, y]), [0, 0])
        original = [[-200, -200], [200, -200], [200, 200], [-200, 200]]
        model = {"V": original, "Vf": original, "FV": [[0, 1, 2, 3]]}
        v = [_centre(p) for p in original]
        sample = dict(model, V=v, Vf=[[y + 3, x - 1] for x, y in v])
        self.assertEqual(_register(sample, model)[1], 0)
        sample["Vf"][2][0] += 0.1
        with self.assertRaisesRegex(ValueError, "material mapping"):
            _register(sample, model)

    def test_styles_are_fresh(self):
        compact = recipes("bird", "geometric")
        self.assertNotIn("narrow", compact)
        compact["profile"]["頭"].clear()
        self.assertTrue(recipes("bird", "geometric")["profile"]["頭"])
        self.assertIn("narrow", recipes("bird"))
        with self.assertRaises(ValueError):
            recipes("unknown")

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_pleat_on_an_internal_ridge(self):
        spec = {
            "parts": [
                {"id": "stem", "side": "top", "width": 60, "length": 30, "at": 116}
            ],
            "returns": {"stem": [6, 18]},
            "profile": {"stem": [[0, 20], [0.5, -30]]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "study"
            source = Path(os.environ["FLAT_FOLDER_ROOT"])
            r = build(spec, out, source)
            cp = out / "candidate.cp"
            self.assertEqual(
                audit_exact(parse_exact(cp))["interior_vertex_status"], "pass"
            )
            self.assertEqual(r["layers"], check_square(load(out / "state.json")))
            self.assertEqual(
                r["layers"]["max_layers"], 2 * r["template_layers"]["max_layers"]
            )
            self.assertAlmostEqual(
                r["layers"]["coverage_area"] * 2, r["template_layers"]["coverage_area"]
            )
            origin = r["material"]["parts"]["stem"]
            self.assertEqual(origin["tip"], [-112, -88])
            self.assertEqual(origin["end_preimages"][0], [origin["tip"]])
            self.assertAlmostEqual(origin["boundary_distance"], 88)
            m = r["projected"]["stem"]
            self.assertAlmostEqual(m["length"], 30 / math.sqrt(2))
            self.assertAlmostEqual(m["width"], 12 / math.sqrt(2))
            pose = load(out / "pose.fold")
            summary = pose["articulate:pose"]
            self.assertEqual(
                summary["cp_sha256"], hashlib.sha256(cp.read_bytes()).hexdigest()
            )
            self.assertGreater(summary["z_range"][1], 1)
            self.assertLess(summary["max_distance_error"], 1e-6)
            original = pose["file_frames"][0]
            vertices = original["vertices_coords"]
            panels = [
                Polygon([vertices[i] for i in face])
                for face in original["faces_vertices"]
            ]
            self.assertAlmostEqual(
                union_all(panels).symmetric_difference(box(-200, -200, 200, 200)).area,
                0,
            )
            self.assertEqual(r["motion"], "unknown")
            self.assertEqual(r["physical"], "unknown")
            with self.assertRaisesRegex(ValueError, "choose returns"):
                build(dict(spec, narrow={"stem": 20}), Path(tmp) / "bad", source)
