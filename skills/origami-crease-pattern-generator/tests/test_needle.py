"""Half of a corner fan must keep the original sheet edge throughout motion."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from creative_design import load
from needle import boundary_roots, edge_offsets, edge_pattern, practice
from reachable_design import make

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


class Corner(unittest.TestCase):
    def test_projected_root_and_material_budget(self):
        for ratio in (2, 4, 8, 16):
            item, b = practice(ratio)
            cp, meta = edge_pattern(item["spec"], item["insets"])
            a = 32 / ratio
            self.assertEqual(meta["body"], [400 - 64 + a, 368])
            self.assertEqual(meta["parts"]["先端"]["tip"], [-200, -200])
            self.assertEqual(item["insets"]["先端"], [a * k for k in range(1, ratio)])
            self.assertEqual(b["subject"][4][0][3:], [a, 32])
            self.assertTrue(
                all(abs(v) <= 200 for p in cp["vertices_coords"] for v in p)
            )

    def test_malformed_edge(self):
        with self.assertRaises(ValueError):
            edge_offsets(32, 1)
        item, _ = practice(2, "cross")
        item["spec"]["edge_fans"][0][0][0] = 200
        with self.assertRaisesRegex(ValueError, "corner needed by other axis"):
            edge_pattern(item["spec"], item["insets"])

    def test_end_of_hinge_on_sloping_face(self):
        from articulate import _hinge_pieces
        from shapely import LineString, Polygon

        panel = Polygon(
            [(107.64, -21.24), (122.445, -21.24), (139.14, 36), (107.64, 12.375)]
        )
        faces = _hinge_pieces(panel, LineString([(107.64, 0), (128.64, 0)]))
        self.assertEqual(len(faces), 2)
        self.assertAlmostEqual(sum(face.area for face in faces), panel.area)
        self.assertEqual(
            len(_hinge_pieces(panel, LineString([(107.64, 0), (128.63, 0)]))), 1
        )

    def test_merged_collinear_vertex(self):
        f = {"EV": [[0, 1]], "V": [[-200, 0], [-200, 20]], "EA": ["B"]}
        v = {(-200, 0): [10, 20], (-200, 20): [10, 0]}
        boundary_roots(f, {"edge_roots": [[-200, 7]]}, v)
        self.assertEqual(v[-200, 7], [10, 13])
        with self.assertRaisesRegex(ValueError, "boundary support"):
            boundary_roots(f, {"edge_roots": [[-190, 7]]}, v)

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_crossed_directions(self):
        item, b = practice(2, "cross")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "example"
            result = make(item, b, path, Path(ROOT))
            self.assertEqual(result["status"], "verified", result.get("reason"))
            self.assertEqual(result["parts"], 1)
            self.assertEqual(result["max_layers"], 16)
            self.assertEqual(result["physical"], "unknown")
            self.assertLess(result["max_distance_error"], 1e-6)
            order = load(path / "order.json")
            self.assertEqual([f["axis"] for f in order["fan_passes"]], list("xxyy"))
            self.assertEqual(
                [len(f["insets"]) for f in order["fan_passes"] if "insets" in f], [1, 1]
            )


class Allocation(unittest.TestCase):
    def test_plan_from_targets_without_paper_coordinates(self):
        from sheet_plan import combined

        _, b = practice(2, "cross")
        result = next(combined(b["subject"]))
        self.assertTrue(result["crossed_shape"])
        self.assertEqual(len(result["corners"]), 2)
        self.assertEqual(result["body"], b["subject"][2:4])
        self.assertEqual(result["corridor_peak"], 16)

    def test_competing_for_the_same_corner(self):
        from sheet_plan import routes

        s = [
            "practice",
            "competing",
            180,
            180,
            [["a", "L", 0.15, 10, 25], ["b", "T", 0.15, 10, 25]],
        ]
        for i in (0, 1):
            bank = routes(s, i)
            self.assertTrue(bank)
            self.assertFalse(any(w.edge == -1 for r in bank for w in r.wings))

    def test_verified_joint_vs_planning_estimate(self):
        from needle import drills
        from sheet_plan import select

        _, b = practice(2, "cross")
        names = [n for n, *_ in b["subject"][4]]
        trial = {
            "status": "verified",
            "body": b["subject"][2:4],
            "finished_s": 4,
            "completed_groups": [],
            "layer_budget": {"peak": 16, "concentration": 0.1},
            "intermediate_peak": 16,
            "parts": 1,
            "iou": 0.95,
            "part_details": [{"name": n, "within": True, "errors": {}} for n in names],
            "retained_long": [names[0]],
        }
        case = {
            "subject": b["subject"],
            "best": 0,
            "trials": [trial, dict(trial, status="unresolved", retained_long=names)],
        }
        self.assertIsNone(select(case, seconds=3))
        self.assertIsNone(select(dict(case, peak_limit=15)))
        self.assertEqual(select(case), 0)
        self.assertEqual(drills(case)[0]["cause"], ["aspect"])
        self.assertEqual(drills(case)[0]["tip"], names[1])

    def test_learn_peak_from_verified_paper_trajectory(self):
        import hashlib

        from creative_design import save
        from sheet_plan import rehearse

        deep, _ = practice(4, "interior")
        corner, _ = practice(4, "corner")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            cp = p / "candidate.cp"
            cp.write_bytes(b"test")
            f = p / "trial.json"
            save(
                f,
                dict(
                    deep,
                    status="verified",
                    cp_sha256=hashlib.sha256(cp.read_bytes()).hexdigest(),
                    max_layers=34,
                    intermediate_peak=34,
                ),
            )
            plans = list(rehearse([deep, corner], [f], 20))
            self.assertEqual(
                [p["practice_load"]["initial_rank"] for p in plans], [1, 0]
            )
            self.assertEqual(plans[1]["practice_load"]["peak"], 34)
            cp.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "CP mismatch"):
                list(rehearse([corner], [f], 20))
