"""A single fold with two cells sharing a pair of faces."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edge_layers import check_layers


class LayerTest(unittest.TestCase):
    def setUp(self):
        self.state = {
            "fold": {
                "V": [[0, 0], [1, 0], [2, 0], [0, 1], [1, 1], [2, 1]],
                "Vf": [[0, 0], [1, 0], [0, 0], [0, 1], [1, 1], [0, 1]],
                "FV": [[0, 1, 4, 3], [1, 2, 5, 4]],
                "Ff": [False, True],
                "EV": [[0, 1], [1, 2], [2, 5], [5, 4], [4, 3], [3, 0], [1, 4]],
                "EA": ["B"] * 6 + ["M"],
                "EF": [[0], [1], [1], [1], [0], [0], [0, 1]],
            },
            "cell": {
                "P": [[0, 0], [0.5, 0], [1, 0], [0, 1], [0.5, 1], [1, 1]],
                "CP": [[0, 1, 4, 3], [1, 2, 5, 4]],
                "CF": [[1, 0], [0, 1]],
                "FC": [[0, 1], [1, 0]],
            },
            "stacks": [[0, 1], [0, 1]],
            "orders": [[1, 0, -1]],
        }

    def test_valid(self):
        result = check_layers(self.state)
        self.assertEqual(result["ordered_pairs"], 1)
        self.assertEqual(result["max_layers"], 2)
        self.assertEqual(result["coverage_area"], 1)
        self.assertEqual(result["layer_weighted_area"], 2)
        json.dumps(result, allow_nan=False)

    def test_inverted_stack(self):
        self.state["stacks"][1].reverse()
        with self.assertRaisesRegex(ValueError, "inverted"):
            check_layers(self.state)

    def test_changed_order(self):
        for orders in ([], [[0, 1, 1]], [[1, 0, 1]], [[1, 0, -1]] * 2):
            with self.subTest(orders=orders), self.assertRaises(ValueError):
                self.state["orders"] = orders
                check_layers(self.state)

    def test_coordinated_reversal_still_contradicts_crease(self):
        self.state["stacks"] = [[1, 0], [1, 0]]
        self.state["orders"] = [[0, 1, 1]]
        with self.assertRaisesRegex(ValueError, "crease assignment"):
            check_layers(self.state)

    def test_missing_face(self):
        self.state["stacks"][1].pop()
        with self.assertRaisesRegex(ValueError, "membership"):
            check_layers(self.state)

    def test_consistent_tables_wrong_coverage(self):
        self.state["stacks"][1].pop()
        self.state["cell"]["CF"][1].pop()
        self.state["cell"]["FC"][1].remove(1)
        with self.assertRaisesRegex(ValueError, "coverage"):
            check_layers(self.state)

    def test_equal_area_overlapping_cells(self):
        self.state["cell"]["CP"][1] = [0, 1, 4, 3]
        with self.assertRaisesRegex(ValueError, "overlapping cells"):
            check_layers(self.state)

    def test_malformed_indices(self):
        for stack in ([0, True], [1, 1], [-1, 0], [0, 2]):
            with self.subTest(stack=stack), self.assertRaises(ValueError):
                self.state["stacks"][0] = stack
                check_layers(self.state)

    def test_no_silent_truncation(self):
        self.state["stacks"].pop()
        with self.assertRaises(ValueError):
            check_layers(self.state)


if __name__ == "__main__":
    unittest.main()
