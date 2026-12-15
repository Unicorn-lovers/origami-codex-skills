"""Projection, material and layer checks for an all-layer parallel pleat."""

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from compose_parts import compose
from creative_design import load, save
from creative_exact import audit_exact, parse_exact
from edge_layers import check_layers
from narrow_flap import measure, narrow, plan
from shapely import Polygon


def flap(name, side, at, width, length):
    return {"id": name, "side": side, "at": at, "width": width, "length": length}


class NarrowFlap(unittest.TestCase):
    def test_reversing_strip_and_ambiguous_overlap(self):
        horn = flap("horn", "top", 100, 48, 36)
        self.assertEqual(plan([horn], "horn", 36), (0, 97, 103))
        self.assertEqual(plan([dict(horn, side="left")], "horn", 16), (1, 92, 108))
        for invalid in (False, -2, 0, 15.99, 48, 50, float("nan")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                plan([horn], "horn", invalid)
        with self.assertRaisesRegex(ValueError, "unknown part"):
            plan([horn], "other", 24)
        # An exactly opposite root shares the narrowing. A shifted partial
        # root would lose an identifiable end, so the operation is declined.
        other = flap("other", "bottom", 100, 48, 18)
        self.assertEqual(plan([horn, other], "horn", 24), (0, 94, 106))
        with self.assertRaisesRegex(ValueError, "ambiguous overlap"):
            plan([horn, dict(other, at=122)], "horn", 24)

    def test_reject_disconnected_support_or_false_root(self):
        poly = Polygon(
            [
                (0, 0),
                (3, 0),
                (4, -2),
                (5, -1),
                (6, -2),
                (7, 0),
                (10, 0),
                (10, 10),
                (0, 10),
            ]
        )
        parts = [flap("tip", "top", 5, 4, 2)]
        material = {"tip": {"roots": [[3, 0], [7, 0]], "tip": [5, -1]}}
        points = {(3, 0): [3, 0], (7, 0): [7, 0], (5, -1): [5, -1]}
        with self.assertRaisesRegex(ValueError, "ambiguous support"):
            measure(poly, [10, 10], parts, material, points)
        points[7, 0] = [6, 0]
        with self.assertRaisesRegex(ValueError, "ambiguous root"):
            measure(poly, [10, 10], parts, material, points)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_bill_and_distant_effects(self):
        spec = {
            "parts": [
                flap("bill", "right", 84, 54, 40.5),
                flap("crest", "top", 170, 32, 16),
                flap("tail", "left", 172, 24, 12),
                flap("feet", "bottom", 74, 24, 12),
            ]
        }
        source = Path(os.environ["FLAT_FOLDER_ROOT"])
        with tempfile.TemporaryDirectory() as tmp:
            folder, out = Path(tmp) / "base", Path(tmp) / "pleat"
            initial = compose(spec, folder, source)
            report = narrow(folder, "bill", 18, out, source)
            cp = out / "candidate.cp"
            self.assertEqual(
                audit_exact(parse_exact(cp))["interior_vertex_status"], "pass"
            )
            self.assertEqual(
                report["cp_sha256"], hashlib.sha256(cp.read_bytes()).hexdigest()
            )
            self.assertEqual(
                initial["cp_sha256"],
                hashlib.sha256((folder / "candidate.cp").read_bytes()).hexdigest(),
            )
            self.assertEqual(check_layers(load(out / "state.json"))["status"], "pass")
            self.assertEqual(report["silhouette_error_area"], 0)
            self.assertEqual(report["intersection_tolerance_cap"], 1e-7)
            bill = report["projected"]["bill"]
            self.assertEqual(
                (bill["width"], bill["length"], bill["end_width"]), (18, 40.5, 0)
            )
            self.assertEqual(bill["end"], [[276, 66], [276, 66]])
            self.assertEqual(report["body"], [235.5, 180])
            self.assertEqual(report["changes"]["tail"]["at"], -36)
            self.assertEqual(report["changes"]["feet"]["root_shift"], [0, -36])
            self.assertEqual(report["changes"]["crest"]["root_shift"], [0, 0])
            self.assertTrue(all(d["length"] == 0 for d in report["changes"].values()))
            with self.assertRaises(FileExistsError):
                narrow(folder, "bill", 18, out, source)
            # Source correspondence must be verified even if a caller updates
            # the CP digest after substituting a different flat state.
            initial["cp_sha256"] = report["cp_sha256"]
            (folder / "candidate.cp").write_bytes(cp.read_bytes())
            save(folder / "report.json", initial)
            with self.assertRaisesRegex(ValueError, "CP and state differ"):
                narrow(folder, "bill", 18, Path(tmp) / "bad", source)

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_returned_end_has_a_distinct_material_tip(self):
        spec = {
            "parts": [
                flap("stub", "bottom", 62, 32, 12),
                flap("tooth", "bottom", 135, 32, 16),
            ]
        }
        source = Path(os.environ["FLAT_FOLDER_ROOT"])
        with tempfile.TemporaryDirectory() as tmp:
            folder, out = Path(tmp) / "base", Path(tmp) / "pleat"
            compose(spec, folder, source)
            report = narrow(folder, "stub", 24, out, source)
            stub = report["projected"]["stub"]
            self.assertEqual(stub["material_tip"], [58, 392])
            self.assertEqual(stub["end"], [[56, 396], [60, 396]])
            self.assertEqual(stub["length"], 12)
            self.assertEqual(report["changes"]["stub"]["end_width"], -4)
            self.assertEqual(report["changes"]["tooth"]["root_shift"], [-8, 0])


if __name__ == "__main__":
    unittest.main()
