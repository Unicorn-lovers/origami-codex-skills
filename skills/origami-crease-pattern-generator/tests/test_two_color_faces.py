"""Hold the large face of a square front up and turn over its right quarter."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from dotfold import verify_flat
from field_design import solve
from two_color_faces import color_faces


def tab(mark):
    # The uncreased strip x in [0, 2] is a single layer. The strip [2, 3]
    # has two layers and the small tab comes from x in [3, 4].
    return {
        "fold": {
            "V": [[0, 0], [3, 0], [4, 0], [0, 4], [3, 4], [4, 4]],
            "Vf": [[0, 0], [3, 0], [2, 0], [0, 4], [3, 4], [2, 4]],
            "FV": [[0, 1, 4, 3], [1, 2, 5, 4]],
            "Ff": [False, True],
            "EV": [[0, 1], [1, 2], [2, 5], [5, 4], [4, 3], [3, 0], [1, 4]],
            "EA": ["B"] * 6 + [mark],
            "EF": [[0], [1], [1], [1], [0], [0], [0, 1]],
        },
        "cell": {
            "P": [[0, 0], [2, 0], [3, 0], [0, 4], [2, 4], [3, 4]],
            "CP": [[0, 1, 4, 3], [1, 2, 5, 4]],
            "CF": [[0], [0, 1]],
            "FC": [[0, 1], [1]],
        },
        "stacks": [[0], [0, 1] if mark == "M" else [1, 0]],
        "orders": [[1, 0, -1]] if mark == "M" else [[0, 1, 1]],
    }


class ColorFacesTest(unittest.TestCase):
    def assert_tab(self, result, mark):
        # Neither side is the complement of the other on a doubled strip.
        valley = mark == "V"
        plain, folded = sorted(result["cells"], key=lambda c: -c["area"])
        self.assertEqual((plain["front"], plain["back"]), (0, 1))
        self.assertEqual((plain["front_face"], plain["back_face"]), (0, 0))
        self.assertEqual(plain["front_source"], plain["polygon"])
        self.assertEqual(plain["back_source"], plain["polygon"])
        self.assertEqual(
            (folded["front"], folded["back"]), (1, 1) if valley else (0, 0)
        )
        self.assertEqual(
            (folded["front_face"], folded["back_face"]), (1, 0) if valley else (0, 1)
        )
        reflected = [[6 - x, y] for x, y in folded["polygon"]]
        self.assertEqual(
            folded["front_source"], reflected if valley else folded["polygon"]
        )
        self.assertEqual(
            folded["back_source"], folded["polygon"] if valley else reflected
        )
        summary = result["summary"]
        self.assertEqual(summary["area"], 12)
        self.assertEqual(summary["front_areas"], [8, 4] if valley else [12, 0])
        self.assertEqual(summary["back_areas"], [0, 12] if valley else [4, 8])
        self.assertEqual(
            summary["front_fractions"], [2 / 3, 1 / 3] if valley else [1, 0]
        )
        self.assertEqual(
            summary["back_fractions"], [0, 1] if valley else [1 / 3, 2 / 3]
        )
        json.dumps(result, allow_nan=False)

    def test_known_mountain_and_valley(self):
        for mark in "MV":
            with self.subTest(mark=mark):
                self.assert_tab(color_faces(tab(mark)), mark)

    def test_rotated_translated_projection_keeps_paper_coordinates(self):
        state = tab("V")
        expected = color_faces(state)
        for coords in (state["fold"]["Vf"], state["cell"]["P"]):
            for p in coords:
                x, y = p
                p[:] = [10 + 0.8 * x - 0.6 * y, 7 + 0.6 * x + 0.8 * y]
        for c, d in zip(expected["cells"], color_faces(state)["cells"]):
            for view in ("front", "back"):
                self.assertEqual(c[view], d[view])
                for a, b in zip(c[view + "_source"], d[view + "_source"]):
                    self.assertAlmostEqual(a[0], b[0])
                    self.assertAlmostEqual(a[1], b[1])

    def test_inconsistent_order_has_no_colour_map(self):
        state = tab("V")
        state["stacks"][1].reverse()
        with self.assertRaises(ValueError):
            color_faces(state)

    def test_shear_cannot_be_traced_to_paper(self):
        state = tab("M")
        for p in state["fold"]["V"]:
            p[0] += 0.1 * p[1]
        with self.assertRaisesRegex(ValueError, "rigid"):
            color_faces(state)

    @unittest.skipUnless(
        os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder directory"
    )
    def test_real_solver_for_both_crease_marks(self):
        source = verify_flat(Path(os.environ["FLAT_FOLDER_ROOT"]))
        with tempfile.TemporaryDirectory() as tmp:
            for mark in "MV":
                f = tab(mark)["fold"]
                graph = {
                    "vertices_coords": f["V"],
                    "edges_vertices": f["EV"],
                    "edges_assignment": f["EA"],
                }
                state = solve(source, Path(tmp), mark, graph)
                self.assert_tab(color_faces(state), mark)


if __name__ == "__main__":
    unittest.main()
