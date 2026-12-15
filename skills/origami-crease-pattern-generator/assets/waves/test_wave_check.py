"""Run with python3 -m unittest discover -v."""

import json
import math
import random
import unittest
from pathlib import Path

if __package__:
    from .wave_check import Sheet, exposed
else:
    from wave_check import Sheet, exposed

REPORT = Path(__file__).with_name("reference.json")


class WaveCheck(unittest.TestCase):
    def test_v11(self):
        report = json.loads(REPORT.read_text(encoding="utf-8"))
        for key, angle in [("n0", 60), ("n23", 176.901872), ("n25", 112.0227724)]:
            with self.subTest(node=key):
                node = report["nodes"][key]
                got = Sheet().measure(angle, 90, node["azimuth"], node["elevation"])
                self.assertAlmostEqual(got.distance, node["distance"], delta=1e-9)
                for attr in ("projected_span", "open_span"):
                    self.assertAlmostEqual(getattr(got, attr), node[attr]/report["side"], delta=2e-9)
                self.assertAlmostEqual(got.longest_span, got.open_span)

    def test_equal_spacing(self):
        s = Sheet()
        left, right = s.solve(.36, upper=90)
        self.assertAlmostEqual(left, 112.022772443)
        self.assertAlmostEqual(right, 176.901871973)
        self.assertAlmostEqual(s.measure(left, 90).open_span, .3320100005)
        self.assertEqual(s.measure(right, 90).open_span, 0)
        self.assertAlmostEqual(s.measure(left, 90).distance, s.measure(right, 90).distance)

    def test_boundary_solutions(self):
        s = Sheet()
        self.assertEqual(s.solve(1, upper=0), (0.,))
        self.assertEqual(s.solve(0, upper=0), ())
        self.assertEqual(s.solve(1e250, lower=120), ())
        theta = sum(s.solve(.36, upper=90))/2
        minimum = s.measure(theta, 90).distance
        root, = s.solve(minimum, upper=90)
        self.assertAlmostEqual(theta, root)
        self.assertEqual(s.solve(minimum-1e-9, upper=90), ())
        self.assertEqual(len(s.solve(minimum+1e-9, upper=90)), 2)
        s = Sheet(a=11/17, c=.25)
        # The folded upper tip lies on the extension of the lower hinge.
        self.assertIsNone(s.solve(s.measure(0, 180).distance, upper=180))
        self.assertEqual(s.solve(0, upper=180), ())

    def test_roundtrip(self):
        rng = random.Random(450)
        for s in (Sheet(), Sheet(.27, .61, .23, .12), Sheet(.35, .95, 0)):
            cases = [(0, 180), (180, 0), (180, 180), (0, 0)]
            cases += [(rng.uniform(0, 180), rng.uniform(0, 180)) for _ in range(50)]
            for l, h in cases:
                d = s.measure(l, h).distance
                lows, highs = s.solve(d, upper=h), s.solve(d, lower=l)
                self.assertTrue(any(abs(t-l) < 1e-8 for t in lows))
                self.assertTrue(any(abs(t-h) < 1e-8 for t in highs))
                for a, b in [(t, h) for t in lows] + [(l, t) for t in highs]:
                    self.assertAlmostEqual(s.measure(a, b).distance, d, delta=1e-12)

    def test_split(self):
        m = Sheet().measure(30, 40, -35, -10)
        self.assertEqual(len(m.intervals), 2)
        self.assertAlmostEqual(m.open_span, .61539909698)
        self.assertAlmostEqual(m.longest_span, .48596524803)
        self.assertLess(m.longest_span, m.open_span)

    def test_clipping(self):
        p, q = (0, 0), (1, 0)
        a = [(0.25, 0), (.5, 0), (.5, 1), (.25, 1)]
        b = [(0.375, -1), (.75, -1), (.75, 1), (.375, 1)]
        self.assertEqual(exposed(p, q, [a, b[::-1], a]), ((0., .25), (.75, 1.)))
        self.assertEqual(exposed(p, p, [a]), ())
        self.assertEqual(exposed(p, q, [[p, (.5, 0), q]]), ((0., 1.),))
        triangle = [(.5, 0), (.8, 1), (.1, 1)]
        self.assertEqual(exposed(p, q, [triangle]), ((0., .5), (.5, 1.)))
        self.assertEqual(Sheet().measure(0, 0).open_span, 0.)
        self.assertEqual(Sheet().measure(0, 0, 90, 0).open_span, 0.)

    def test_invalid(self):
        for invalid in [lambda: Sheet(.8, .8), lambda: Sheet(c=1),
                        lambda: Sheet().measure(181, 0), lambda: Sheet().measure(0, 0, math.inf),
                        lambda: Sheet().solve(.3), lambda: Sheet().solve(.3, lower=0, upper=1),
                        lambda: Sheet().solve(-1, upper=30)]:
            with self.assertRaises(ValueError):
                invalid()


if __name__ == "__main__":
    unittest.main()
