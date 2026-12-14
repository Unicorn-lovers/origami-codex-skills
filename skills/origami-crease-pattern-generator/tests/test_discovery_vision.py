"""Regressions for geometry, projection ambiguity and limits of the evidence."""

import json
import math
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from discovery_vision import METRICS, observe


def rect(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def planar(faces):
    return dict(paper=faces, pose=[[[x, y, 0] for x, y in f] for f in faces])


def strip(path, height=1):
    """Extrude a polyline into a strip of rigid faces with common hinge edges."""
    paper, pose = [], []
    u = 0
    for a, b in zip(path, path[1:]):
        length = math.dist(a, b)
        paper.append(rect(u, 0, length, height))
        pose.append([[*a, 0], [*b, 0], [*b, height], [*a, height]])
        u += length
    return dict(paper=paper, pose=pose)


def cue(obs, kind):
    return next(c for c in obs["cues"] if c["kind"] == kind)


class Perception(unittest.TestCase):
    def test_open_square_t_junction_and_json(self):
        p = [rect(0, 0, 1, 2), rect(1, 0, 1, 1), rect(1, 1, 1, 1)]
        state = planar(p)
        before = json.dumps(state)
        obs = observe(state)
        self.assertEqual(obs, observe(state | {"subject": "do not classify me"}))
        self.assertEqual(obs, json.loads(json.dumps(obs, allow_nan=False)))
        self.assertEqual(before, json.dumps(state))
        self.assertEqual(obs["metrics"], {k: float(k == "panel") for k in METRICS})
        self.assertEqual(obs["metrics"], observe(planar([rect(0, 0, 2, 2)]))["metrics"])
        self.assertEqual(cue(obs, "panel")["faces"], [0, 1, 2])
        self.assertIn("shadows", obs["unknown"])
        self.assertIn("occlusion", obs["unknown"])

    def test_intermediate_fold_and_camera_artifact(self):
        obs = observe(strip([(0, 0), (1, 0), (1, 1)], 2))
        self.assertEqual(cue(obs, "hinge")["angle_deg"], 90)
        self.assertEqual(obs["metrics"]["panel"], 0.5)
        self.assertAlmostEqual(obs["metrics"]["bend"], 0.75)
        self.assertGreater(obs["metrics"]["relief"], 0)
        self.assertEqual(obs["metrics"]["crossing"], 0)
        self.assertEqual(obs["metrics"]["contact"], 0)
        self.assertEqual(obs["metrics"]["concavity"], 0)
        self.assertNotIn("front", cue(obs, "gap")["views"])
        self.assertEqual(set(obs["views"]), {"front", "tilt_x", "tilt_y"})
        self.assertTrue(cue(obs, "prongs")["faces"])

    def test_rotation_scale_translation_and_winding(self):
        state = strip([(0, 0), (1, 0), (1.1, 0.9), (0.7, 1.15)], 2)
        base = observe(state)
        rng = np.random.default_rng(7)
        for factor in (0.0001, 5, 10000):
            rotation = np.linalg.qr(rng.normal(size=(3, 3)))[0]
            new = dict(
                paper=[(np.asarray(p[::-1]) * factor).tolist() for p in state["paper"]],
                pose=[((np.asarray(p[::-1]) @ rotation + 4) * factor).tolist() for p in state["pose"]],
            )
            got = observe(new)
            for k, v in got["metrics"].items():
                self.assertAlmostEqual(v, base["metrics"][k], places=5, msg=k)
                self.assertTrue(0 <= v <= 1)
            for view in got["views"].values():
                r = np.array(view["axes"])
                np.testing.assert_allclose(r @ r.T, np.eye(3), atol=1e-8)

    def test_layers_without_crossing(self):
        obs = observe(strip([(0, 0), (1, 0), (0, 0), (1, 0)], 3))
        for k in ("contact", "overlap"):
            self.assertAlmostEqual(obs["metrics"][k], 2 / 3)
        self.assertEqual(obs["metrics"]["crossing"], 0)
        self.assertEqual(obs["metrics"]["bend"], 0)
        self.assertIn("layer_order", obs["unknown"])
        self.assertIn("上下順", cue(obs, "contact")["text"])
        self.assertEqual(len(cue(obs, "return_close")["points"]), 2)

    def test_bridge_reports_opposite_or_same_sides(self):
        for end, word in (((0, 1), "同じ側"), ((2, 1), "逆側")):
            bridge = cue(observe(strip([(0, 0), (1, 0), (1, 1), end], 3)), "bridge")
            self.assertEqual(bridge["faces"], [0, 1, 2])
            self.assertIn(word, bridge["text"])
            np.testing.assert_allclose(bridge["points"], [[1, 0], [1, 3], [2, 0], [2, 3]], atol=1e-7)

    def test_proper_interior_crossing_and_touch(self):
        path = [(0, 0), (1, 1), (0, 1), (1, 0)]
        obs = observe(strip(path, 2 * math.sqrt(2) + 1))
        self.assertEqual(obs["metrics"]["crossing"], 1)
        self.assertEqual(cue(obs, "crossing")["pairs"], [[0, 2]])
        self.assertEqual(observe(strip(path[:-1] + [(0.5, 0.5)]))["metrics"]["crossing"], 0)

    def test_crossing_requires_a_common_interval(self):
        # Two rigid test panels straddle each other's planes in disjoint places.
        test = strip([(0, 0), (1, 1), (0, 1), (1, 0)])
        for k in test:
            del test[k][1]
        for p in test["pose"][1]:
            p[2] += 1.1
        self.assertEqual(observe(test)["metrics"]["crossing"], 0)

    def test_edge_on_fallback_separates_recess_from_hole(self):
        path = [(0, 0), (1, 0), (1, 1), (0, 1)]
        open_strip = observe(strip(path, 0.1))
        closed = observe(strip(path + [(0, 0)], 0.1))
        self.assertTrue(closed["views"]["front"]["adjusted"])
        self.assertEqual(open_strip["metrics"]["aperture"], 0)
        self.assertGreater(open_strip["metrics"]["concavity"], 0.5)
        self.assertGreater(closed["metrics"]["aperture"], 0.5)
        self.assertEqual(cue(closed, "aperture")["faces"], [0, 1, 2, 3])
        self.assertEqual(closed["metrics"]["crossing"], 0)

    def test_malformed_or_stretched_ring(self):
        for item in (
            {},
            dict(paper=[], pose=[]),
            planar([[[0, 0], [1, 0], [2, 0]]]),
            planar([[[0, 0], [1, 0], [1, 1], [0, 0]]]),
            planar([[[0, 0], [1, 0], [math.nan, 1]]]),
        ):
            with self.assertRaises(ValueError):
                observe(item)
        stretched = planar([rect(0, 0, 1, 1)])
        stretched["pose"][0][0][2] = 1.0
        with self.assertRaises(ValueError):
            observe(stretched)


if __name__ == "__main__":
    unittest.main()
