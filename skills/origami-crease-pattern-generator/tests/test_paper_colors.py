"""Contrasting areas must come from exposed paper on a real material face."""

import json
import sys
import unittest
from pathlib import Path

from shapely import Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from creative_design import load
from paper_colors import (
    ASSETS,
    EXAMPLES,
    assess,
    masks,
    packet,
    render,
    search,
    variations,
)


class ColorTest(unittest.TestCase):
    def test_four_designs(self):
        for name in EXAMPLES:
            spec = load(ASSETS / (name + ".json"))
            m = packet(spec)
            self.assertEqual(len(m["frames"]), len(spec["steps"]) + 1)
            score = assess(m["frames"][-1], masks(spec["targets"]))
            self.assertAlmostEqual(score["fraction"], 1)
            self.assertEqual({c["front"] for c in m["frames"][-1]["cells"]}, {0, 1})
            for f in m["frames"]:
                self.assertAlmostEqual(
                    sum(c["layers"] * c["area"] for c in f["cells"]), 1, places=8
                )
                for c in f["cells"]:
                    for side in ["front", "back"]:
                        pts = c[side + "_source"]
                        self.assertTrue(
                            all(-1e-8 <= v <= 1 + 1e-8 for p in pts for v in p)
                        )
                        self.assertAlmostEqual(Polygon(pts).area, c["area"], places=9)

    def test_change_direction_and_recover(self):
        spec = load(ASSETS / "boat.json")
        spec["steps"][0]["under"] = True
        spec["free"] = [1]
        before = packet(spec)
        out = search(spec)
        self.assertEqual(len(out["trials"]), 2)
        self.assertFalse(out["best"]["under"][0])
        after = packet(spec, out)
        self.assertTrue(all(not note for note in after["notes"]))
        self.assertAlmostEqual(out["best"]["fraction"], 1)
        self.assertLess(
            assess(before["frames"][-1], masks(spec["targets"]))["fraction"], 1
        )
        self.assertEqual(after["cp"], variations(before)[0]["cp"])

    def test_missing_area_and_invalid_targets(self):
        frame = {
            "cells": [{"polygon": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]], "front": 0}]
        }
        target = {"polygon": [[0, 0], [1, 0], [1, 1], [0, 1]], "side": 0}
        r = assess(frame, masks([target]))
        self.assertEqual(r["fraction"], 0.5)
        self.assertEqual(r["regions"][0]["absent"], 0.5)
        for bad in [
            [],
            [target, target],
            [dict(target, side=True)],
            [dict(target, polygon=[[0, 0], [0, 1], [0, 2]])],
        ]:
            with self.assertRaises(ValueError):
                masks(bad)
        spec = load(ASSETS / "mountain.json")
        for ids in ([0], [1, 1], [8], [True]):
            with self.assertRaises(ValueError):
                search(dict(spec, free=ids))

    def test_viewer_escapes_model_text(self):
        s = load(ASSETS / "mountain.json")
        s["title"] = "</script><b>"
        html = render([packet(s)])
        self.assertNotIn(s["title"], html)
        self.assertNotIn("/*INPUT*/null", html)
        with self.assertRaises(ValueError):
            packet(dict(s, palette=['"', "#cccccc"]))
        json.dumps(packet(s), allow_nan=False)
