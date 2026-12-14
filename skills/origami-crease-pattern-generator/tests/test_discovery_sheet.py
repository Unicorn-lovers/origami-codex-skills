"""Check the material partition, hinge topology and repeated deformation."""

from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import discovery_sheet as sheet


def laid_out(*faces):
    return {"paper": list(faces), "pose": [[[x, y, 0] for x, y in face] for face in faces]}


def book(degrees):
    source = sheet.square()
    action = next(
        a for a in sheet.actions(source) if a["axis"] == [[50, 0, 0], [50, 100, 0]] and a["side"] == -1
    )
    return sheet.apply(source, dict(action, degrees=degrees))


class SheetTests(unittest.TestCase):
    def test_registration_during_motion_and_return_to_flat(self):
        half = book(90)
        self.assertLess(math.dist(sheet.position(half, [100, 20]), [50, 20, -50]), 1e-9)
        for degrees in [-180, -35, 0, 60, 180]:
            partial = book(degrees)
            self.assertEqual(len(partial["paper"]), 2)
            self.assertLess(math.dist(sheet.position(partial, [50, 80]), [50, 80, 0]), 1e-9)
            self.assertLess(math.dist(sheet.position(partial, [5, 95]), [5, 95, 0]), 1e-9)
        tilted = book(37.5)
        close = next(a for a in sheet.actions(tilted) if a["moving"] == [0] and a["degrees"] == 142.5)
        end = sheet.apply(tilted, close)
        self.assertLess(math.dist(sheet.position(end, [100, 20]), [0, 20, 0]), 1e-9)
        self.assertTrue(any(a.get("scope") == "stack" for a in sheet.actions(end)))

    def test_stack_split_subdivides_both_material_layers(self):
        stack = book(180)
        cross = next(
            a
            for a in sheet.actions(stack)
            if a["kind"] == "crease" and a["side"] == 1 and all(v[1] == 50 for v in a["axis"])
        )
        self.assertEqual(cross["split"], [0, 1])
        self.assertEqual(cross["moving"], [2, 3])
        self.assertEqual(len(cross["material_axes"]), 2)
        folded = sheet.apply(stack, dict(cross, degrees=90))
        self.assertEqual(len(folded["pose"]), 4)
        for u in (10, 90):
            self.assertLess(math.dist(sheet.position(folded, [u, 70]), [10, 50, 20]), 1e-8)
        for segment in cross["material_axes"]:
            for mark in segment:
                self.assertLess(
                    math.dist(sheet.position(folded, mark), sheet.position(stack, mark)), 1e-8
                )

    def test_new_crease_on_a_raised_flap(self):
        partial = book(-60)
        corners = [
            a
            for a in sheet.actions(partial)
            if a.get("scope") == "face" and a["split"] == [0] and a["degrees"] == 60
        ]
        self.assertEqual(len(corners), 2)
        moved = sheet.apply(partial, corners[0])
        self.assertEqual(len(moved["pose"]), 3)
        fixed = ([30, 20], [50, 0], [50, 75], [50, 100])
        for p in fixed:
            self.assertLess(math.dist(sheet.position(moved, p), sheet.position(partial, p)), 1e-8)
        self.assertTrue(
            any(
                math.dist(sheet.position(moved, p), sheet.position(partial, p)) > 1
                for p in ([100, 0], [100, 100])
            )
        )

    def test_t_junctions_and_collinear_hinge_segments(self):
        state = laid_out(
            [[0, 0], [1, 0], [1, 1], [0, 1]],
            [[0, 1], [1, 1], [1, 2], [0, 2]],
            [[1, 0], [2, 0], [2, 2], [1, 2]],
        )
        hinges = [a for a in sheet.actions(state) if a["kind"] == "hinge"]
        self.assertEqual({tuple(a["moving"]) for a in hinges}, {(0, 1), (2,)})
        for a in hinges:
            self.assertEqual(len(a["material_axes"]), 2)
            sheet.validate(sheet.apply(state, a))
        # The short horizontal joint cannot rotate alone because the third face spans it.
        for p in state["pose"][2]:
            p[2] += 0.01
        with self.assertRaisesRegex(ValueError, "discontinuous"):
            sheet.validate(state)

    def test_rotated_square_and_balanced_overlap_gap(self):
        diamond = laid_out([[0, 1], [0.5, 0.5], [1, 0], [2, 1], [1, 2]])
        sheet.validate(diamond)
        tilted = sheet.apply(diamond, sheet.actions(diamond)[0])
        sheet.validate(tilted)
        # Areas add up to exactly four, but a strip is missing and one is doubled.
        broken = laid_out(
            [[0, 0], [1, 0], [1, 2], [0, 2]],
            [[0.9, 0], [1.4, 0], [1.4, 2], [0.9, 2]],
            [[1.5, 0], [2, 0], [2, 2], [1.5, 2]],
        )
        with self.assertRaises(ValueError):
            sheet.validate(broken)

    def test_bad_sheets(self):
        invalid = [
            None,
            {},
            laid_out([[0, 0], [1, 0], [1, 2], [0, 2]]),
            laid_out([[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]),
            laid_out([[0, 0], [1, 0], [1, 1], [0.5, 0.5], [0, 1]]),
            laid_out([[0, 0], [1, 0], [1, 1], [0, 1]], [[0.5, 0], [1, 0], [1, 1], [0.5, 1]]),
        ]
        for bad in (True, float("inf"), None, "0", 1, float("nan")):
            obj = sheet.square()
            obj["pose"][0][0][2] = bad
            invalid.append(obj)
        for obj in invalid:
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                sheet.validate(obj)
        with self.assertRaises(ValueError):
            sheet.position(sheet.square(), [51, 101])

    def test_replay_and_mutation_guards(self):
        source = sheet.square()
        original = deepcopy(source)
        a = sheet.actions(source)
        b = json.loads(json.dumps(a, allow_nan=False))
        self.assertEqual(a, b)
        for move in b:
            sheet.validate(sheet.apply(source, move))
        self.assertEqual(original, source)
        for changes in (
            {"degrees": True},
            {"degrees": 182},
            {"degrees": float("nan")},
            {"moving": []},
            {"split": []},
        ):
            with self.assertRaises(ValueError):
                sheet.apply(source, dict(a[0], **changes))
        a[0]["axis"][0][1] += 1
        self.assertEqual(sheet.actions(source), b)
        with self.assertRaises(ValueError):
            sheet.apply(source, a[0])

    def test_registered_source_and_material_partition_are_distinct(self):
        folder = ROOT / "assets/examples/fox-face/validated/ruff"
        fold = json.loads((folder / "validation/candidate.fold").read_bytes())
        state = sheet.from_oriedita(folder)
        flat = sheet.from_fold(fold)
        self.assertEqual(state["paper"], flat["paper"])
        self.assertNotEqual(state["pose"], flat["pose"])
        self.assertTrue(any(a["kind"] == "hinge" for a in sheet.actions(state)))
        fold["faces_vertices"][0][0] = -1
        with self.assertRaises(ValueError):
            sheet.from_fold(fold)
