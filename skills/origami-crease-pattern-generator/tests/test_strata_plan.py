"""Independent shoulders and material clearance across two fan passes."""

import sys
import unittest
from itertools import combinations
from math import dist
from pathlib import Path

from shapely import LineString, polygonize, union_all

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from fan_motion import motion, stages
from field_design import clean
from relief_plan import _pack
from spoke_fold import confirm, pattern
from strata_plan import _edge, _join, _layouts, _pitches
from weave_plan import _representable


def material(cp):
    """Split the actual crease lines at intersections for a small motion test."""
    pts = cp["vertices_coords"]
    edges = cp["edges_vertices"]
    lines = [LineString([pts[i], pts[j]]) for i, j in edges]
    ids = {tuple(p): i for i, p in enumerate(pts)}
    faces = [
        [ids.setdefault(p, len(ids)) for p in cell.exterior.coords[:-1]]
        for cell in polygonize([union_all(lines, grid_size=1e-7)]).geoms
    ]
    return {"V": list(ids), "FV": faces, "EV": edges, "EA": cp["edges_assignment"]}


class StrataPlan(unittest.TestCase):
    def test_opposite_flanks_shift_roots_without_moving_tips(self):
        for axis, (a, b) in enumerate([("top", "bottom"), ("left", "right")]):
            spec = {
                "parts": [
                    {"id": s, "side": s, "at": 100, "length": 18, "width": 36}
                    for s in (a, b)
                ],
                "spokes": {a: [0.25], b: [0.5]},
                "flanks": {a: 0.5, b: 0.25},
            }
            cp, meta = pattern(spec, {})
            f = material(cp)
            close, turn = motion(f, stages(spec, meta))
            mid = turn(0.5)
            self.assertLess(mid[:, 2].min(), 0)
            self.assertGreater(mid[:, 2].max(), 0)
            for frame in (close(0.5), mid, turn(1)):
                for face in f["FV"]:
                    for i, j in combinations(face, 2):
                        self.assertAlmostEqual(
                            dist(frame[i], frame[j]), dist(f["V"][i], f["V"][j])
                        )
            f["Vf"] = turn(1)[:, :2].tolist()
            measured, _, _ = confirm(f, meta, spec, {})
            # Negative material offsets project to the positive shoulder.
            for side, shift in ((a, 2.25), (b, -2.25)):
                p = measured[side]
                self.assertAlmostEqual(p["material_tip"][axis], 100)
                self.assertAlmostEqual(p["at"], 100 + shift)
                self.assertAlmostEqual(p["width"], 13.5)
                self.assertAlmostEqual(p["length"], 18)

    def test_flank_needs_one_paired_ray_within_the_ridge(self):
        parts = [{"id": "p", "side": "top", "at": 100, "length": 18, "width": 36}]
        for slopes, flanks, reason in [
            ([0.25], {"absent": 0.5}, "missing paired slope"),
            ([0.25, 0.5], {"p": 0.6}, "invalid independent flank"),
            ([0.25], {"p": 1}, "invalid independent flank"),
            ([0.25], {"p": 0.01}, "flank leaves the free ridge"),
        ]:
            with (
                self.subTest(flanks=flanks),
                self.assertRaisesRegex(ValueError, reason),
            ):
                pattern({"parts": parts, "spokes": {"p": slopes}, "flanks": flanks}, {})

    def test_alignment_can_skip_a_station_on_either_margin(self):
        a = ("a", "T", 0.10, 8, 12)
        b = ("b", "T", 0.45, 8, 12)
        c = ("c", "B", 0.61, 8, 12)
        d = ("d", "B", 0.90, 8, 12)
        rows = [d, b, c, a]
        # Only b and c have overlapping target intervals, at one endpoint.
        self.assertIn(((a,), (b, c), (d,)), list(_layouts(rows, 0)))
        self.assertEqual(
            list(_layouts(rows, 0, window=0.15)), [((a,), (b,), (c,), (d,))]
        )

    def test_second_pass_overhang_starts_at_first_pass_margin(self):
        shaft = [("tip", "T", 0.5, 6, 24)]
        item = (18, 16, 6, [("tip", 0, 24, 6, 1 / 3)])
        main, turns = _pack([shaft], (24, 0), [item], "test")
        rows = [("a", "L", 0.10, 25, 20), ("b", "L", 0.85, 32, 20)]
        fans = [(w / 2, 0, 0, [(n, 0, d, w, 0)]) for n, _, _, w, d in rows]
        cross, _ = _pack([(r,) for r in rows], (20, 0), fans, "test")
        self.assertEqual(_edge(cross), (7, 0))
        plan = _join(main, turns, cross, 0)
        parts = {p["id"]: p for p in plan["spec"]["parts"]}
        self.assertEqual(plan["body"], [main.route.free - 20, cross.route.free - 24])
        # A 20-deep fan of half-width 12.5 reaches 19.5 beyond its centre.
        # The open ray must clear the first 24 units, including the safety gap.
        self.assertGreaterEqual(parts["a"]["at"] - 19.5, 24.5)

    def test_decimal_inverse_preserves_precision(self):
        self.assertEqual(clean((0, 2.71828185)), [0, 2.71828185])
        for v in (2.718281854, float("nan"), float("inf")):
            with self.assertRaisesRegex(ValueError, "precision"):
                clean((0, v))

    def test_pinch_fits_without_consuming_another_trunk_return(self):
        for low in (20, 27, 32):
            plans = list(_pitches(low, low * 0.455))
            self.assertTrue(plans)
            for d, quarter, clip, b, a in plans:
                self.assertGreaterEqual(d, low)
                self.assertLessEqual(a, low * 0.455)
                self.assertLess(d * d / b - b, 2 * a)
                self.assertGreater(clip, d / 2)
                self.assertLessEqual(0.6 * d - 4 * quarter, d / 4 + 1e-9)
                self.assertGreaterEqual(0.6 * d - 4 * quarter, 0.2 * d - 1e-9)
                # Inverse foldbacks must end on the material grid.
                for x in (
                    d * d / b,
                    a * d / b,
                    b * (b - a) / d,
                    (24 * (d - clip) - 7 * quarter) / 25,
                ):
                    self.assertAlmostEqual(x, round(x, 7), places=9)

    def test_finer_rail_does_not_displace_a_reachable_cascade(self):
        self.assertTrue(_representable(18, 24, 18))
        # A first reflection may lie on the finer grid while the
        # next fold still requires a seven-decimal intersection.
        self.assertFalse(_representable(12.0000006, 16.0000008, 12.0000006))
