"""Check the two-sided layout independently in material and display coordinates."""

import copy
import json
import math
import sys
import tempfile
import unittest
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from creative_exact import audit_exact, parse_exact
from packet_fold import MAX_STEPS, simulate
from shapely import Point, Polygon, box, union_all
from shapely.affinity import affine_transform
from structure import analyze


def vertical(x):
    return {"a": [x, 0], "b": [x, 1], "p": [1, 0]}


def horizontal(y):
    return {"a": [0, y], "b": [1, y], "p": [0, 1]}


MIXED = [
    vertical(0.75),
    {**horizontal(0.65), "under": True},
    {"a": [0, 0.5], "b": [0.5, 0], "p": [0, 0]},
    {"a": [0.25, 0.25], "b": [0.4, 0.65], "p": [0, 0.65], "under": True},
]


def layer_at(frame, x, y):
    return next(
        cell
        for cell in frame["cells"]
        if Polygon(cell["polygon"]).contains(Point(x, y))
    )


def assignments(report):
    return {
        tuple(map(float, values)): int(mark)
        for mark, *values in (line.split() for line in report["cp"].splitlines())
        if mark != "1"
    }


class TestPacketFold(unittest.TestCase):
    def test_empty_sheet(self):
        r = simulate([])
        self.assertEqual(len(r["frames"]), 1)
        f = r["frames"][0]
        self.assertEqual(f["area"], 1)
        self.assertEqual(f["bounds"], [0, 0, 1, 1])
        c = layer_at(f, 0.2, 0.3)
        self.assertEqual((c["front"], c["back"], c["layers"]), (0, 1, [0]))
        self.assertEqual(len(r["cp"].splitlines()), 4)
        self.assertFalse(assignments(r))

    def test_partial_turn_and_reverse_color(self):
        for under, expected, code in ((False, 1, 3), (True, 0, 2)):
            r = simulate([{**vertical(0.75), "under": under}])
            f = r["frames"][-1]
            self.assertAlmostEqual(f["area"], 0.75)
            self.assertEqual(f["max_layers"], 2)
            plain = layer_at(f, 0.25, 0.5)
            bent = layer_at(f, 0.625, 0.5)
            self.assertEqual((plain["front"], plain["back"]), (0, 1))
            self.assertEqual((bent["front"], bent["back"]), (expected, expected))
            self.assertEqual(assignments(r), {(100, -200, 100, 200): code})

    def test_stack_reverses_and_crease_assignment_switches(self):
        r = simulate([vertical(0.5), horizontal(0.5)])
        f = r["frames"][-1]
        self.assertEqual(len(f["cells"]), 1)
        c = f["cells"][0]
        self.assertEqual(c["layers"], [0, 1, 2, 3])
        self.assertEqual(
            [Polygon(f["faces"][i]["paper"]).centroid.coords[0] for i in c["layers"]],
            [(0.25, 0.25), (0.75, 0.25), (0.75, 0.75), (0.25, 0.75)],
        )
        self.assertEqual(
            assignments(r),
            {
                (0, -200, 0, 0): 3,
                (0, 0, 0, 200): 3,
                (-200, 0, 0, 0): 3,
                (0, 0, 200, 0): 2,
            },
        )
        self.assertEqual(r["audit"]["interior_vertex_status"], "pass")

    def test_order_reversal_symmetry_and_line_direction(self):
        initial = copy.deepcopy(MIXED)
        r = simulate(MIXED)
        self.assertEqual(initial, MIXED)
        self.assertEqual(simulate([{**s, "a": s["b"], "b": s["a"]} for s in MIXED]), r)
        inverted = simulate([{**s, "under": not s.get("under", False)} for s in MIXED])
        self.assertEqual(
            assignments(inverted), {k: 5 - v for k, v in assignments(r).items()}
        )
        for top, bottom in zip(r["frames"], inverted["frames"], strict=True):
            self.assertEqual(top["faces"], bottom["faces"][::-1])
            for c in top["cells"]:
                point = Polygon(c["polygon"]).representative_point()
                other = layer_at(bottom, point.x, point.y)
                self.assertEqual(c["front"], 1 - other["back"])
                self.assertEqual(c["back"], 1 - other["front"])
                self.assertEqual(
                    [len(top["faces"]) - 1 - i for i in reversed(c["layers"])],
                    other["layers"],
                )

    def test_material_partition_and_per_face_coverage(self):
        r = simulate(MIXED)
        json.dumps(r, allow_nan=False)
        self.assertEqual(len(r["frames"]), len(MIXED) + 1)
        for frame in r["frames"]:
            paper = [Polygon(f["paper"]) for f in frame["faces"]]
            self.assertAlmostEqual(
                union_all(paper).symmetric_difference(box(0, 0, 1, 1)).area, 0
            )
            self.assertAlmostEqual(sum(p.area for p in paper), 1)
            regions = [Polygon(c["polygon"]) for c in frame["cells"]]
            self.assertAlmostEqual(union_all(regions).area, frame["area"])
            self.assertAlmostEqual(sum(p.area for p in regions), frame["area"])
            self.assertAlmostEqual(
                sum(p.area * len(c["layers"]) for p, c in zip(regions, frame["cells"])),
                1,
            )
            for i, f in enumerate(frame["faces"]):
                shape = Polygon(f["polygon"])
                occupied = union_all(
                    [p for p, c in zip(regions, frame["cells"]) if i in c["layers"]]
                )
                self.assertAlmostEqual(occupied.symmetric_difference(shape).area, 0)
                mapped = affine_transform(paper[i], f["matrix"])
                self.assertAlmostEqual(mapped.symmetric_difference(shape).area, 0)
                for j, k in combinations(range(len(f["paper"])), 2):
                    self.assertAlmostEqual(
                        math.dist(f["paper"][j], f["paper"][k]),
                        math.dist(f["polygon"][j], f["polygon"][k]),
                    )

    def test_written_cp_has_same_faces_and_projected_geometry(self):
        result = simulate(MIXED)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidate.cp"
            path.write_text(result["cp"])
            self.assertEqual(result["audit"], audit_exact(parse_exact(path)))
            check = analyze(path)
        self.assertEqual(check["projection"]["status"], "consistent")
        self.assertEqual(check["warnings"], [])
        faces = result["frames"][-1]["faces"]
        self.assertEqual(len(check["faces"]), len(faces))
        projected = {
            tuple(k): v
            for face in check["faces"]
            for k, v in zip(face["polygon"], face["projected"])
        }
        material = {
            tuple(round(400 * x - 200, 8) for x in pair): q
            for face in faces
            for pair, q in zip(face["paper"], face["polygon"])
        }
        self.assertEqual(set(projected), set(material))
        for a, b in combinations(projected, 2):
            self.assertAlmostEqual(
                math.dist(projected[a], projected[b]),
                400 * math.dist(material[a], material[b]),
            )

    def test_rounding_is_not_an_exact_certificate(self):
        steps = [
            vertical(0.5),
            {"a": [0.2, 0], "b": [0.3, 0.6], "p": [0, 1]},
            {"a": [0.2, 0.6], "b": [0.8, 0.1], "p": [0, 0]},
        ]
        r = simulate(steps)
        self.assertEqual(r["audit"]["interior_vertex_status"], "unknown")
        self.assertIsNone(simulate(steps, audit=False)["audit"])

    def test_bad_input_and_degenerate_turns(self):
        v = vertical(0.5)
        bad = [
            None,
            [v] * (MAX_STEPS + 1),
            [v, v],
            [vertical(0)],
            [vertical(1)],
            [vertical(-1)],
            [{"a": [0, 0], "b": [1, 1], "p": [0.5, 0.5]}],
            [{**v, "b": v["a"]}],
            [{**v, "under": 1}],
            [{**v, "unknown": True}],
            [{}],
        ]
        bad.extend(
            [
                [{**v, "p": p}]
                for p in (
                    [None, 0],
                    [True, 0],
                    [1],
                    ["1", 0],
                    [float("nan"), 1],
                    [float("inf"), 0],
                    [11, 0],
                )
            ]
        )
        for steps in bad:
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                simulate(steps)

    def test_doubling_layer_count_has_a_limit(self):
        turns = [vertical(2**-i) for i in range(1, 9)]
        with self.assertRaisesRegex(ValueError, "too many faces"):
            simulate(turns, audit=False)
