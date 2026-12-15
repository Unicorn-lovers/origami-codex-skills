"""Independent material landmarks and projection counterexamples."""

import cmath
import hashlib
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from structure_graph import read
from structure_outline import detect, evaluate, score

# Coordinates read from the bundled CP boundaries. No generator or recipe.
LANDMARKS = {
    "stag": [(x, y) for x in (-200, 200) for y in (-106, 7, 120)]
    + [(-137.5, -200), (137.5, -200)],
    "turtle": [(x, y) for x in (-200, 200) for y in (-66.5, 91)]
    + [(-73, -200), (97, 200)],
}
BOX = """1 0 0 1 0
1 1 0 1 1
1 0 1 1 1
1 0 1 0 0
"""
DOUBLE = (
    BOX
    + """2 0 .1 .3 .1
2 .3 .1 .3 .9
3 .3 .1 .1 0
2 .3 .1 .35 0
3 .5 .1 .35 0
3 .5 .1 .5 .9
3 .5 .1 1 .1
2 .5 .1 .566666666666667 0
2 0 .9 .3 .9
3 .3 .9 .1 1
2 .3 .9 .35 1
3 .5 .9 .35 1
3 .5 .9 1 .9
2 .5 .9 .566666666666667 1
"""
)


def labels(points):
    return {f"p{i}": {"material": {"tip": v}} for i, v in enumerate(points)}


class OutlineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "anonymous.cp"

    def test_landmarks_survive_reencoding_and_mirroring(self):
        for name, points in LANDMARKS.items():
            source = ROOT / "assets/field" / (name + ".cp")
            original = detect(source)
            for factor, reflect, split in (
                (1, False, False),
                (0.0001, True, True),
                (17, False, True),
            ):
                with self.subTest(name=name, factor=factor):
                    rotation = cmath.rect(factor, 0.7264 if split else 0)

                    def move(z, reflect=reflect, rotation=rotation):
                        if reflect:
                            z = z.conjugate()
                        return z * rotation + (5 - 3j)

                    lines = []
                    for _, kind, a, b in read(source.read_bytes(), False):
                        u, v = move(a), move(b)
                        h = (u + v) / 2
                        for p, q in [(v, h), (h, u)] if split else [(v, u)]:
                            lines.append(
                                f"{'_BMVF'.index(kind)} {p.real} {p.imag} {q.real} {q.imag}\n"
                            )
                    random.Random(17).shuffle(lines)
                    self.path.write_text("".join(lines))
                    result = detect(self.path)
                    self.assertEqual(
                        result["sha256"],
                        hashlib.sha256(self.path.read_bytes()).hexdigest(),
                    )
                    self.assertEqual(result["projection"], "consistent")
                    self.assertEqual(
                        result["exterior_convex_vertices"],
                        original["exterior_convex_vertices"],
                    )
                    transformed = [move(complex(*p)) for p in points]
                    parts = labels([(v.real, v.imag) for v in transformed])
                    scores = score(result, parts)
                    for key in ("paired", "exposed_pair"):
                        self.assertEqual(
                            scores[key],
                            {
                                "matched": len(points),
                                "extra": 0,
                                "missed": 0,
                                "missing_ids": [],
                            },
                        )
                    self.assertEqual(scores["wedge"]["matched"], 0)
                    for c in result["candidates"]:
                        if c["exposed_pair"]:
                            self.assertTrue(c["source_ids"])
                            self.assertTrue(
                                all(1 <= i <= len(lines) for i in c["source_ids"])
                            )
                            self.assertAlmostEqual(
                                math.dist(*c["roots"]),
                                math.dist(*c["folded_roots"]),
                                places=5,
                            )
                    json.dumps(result, allow_nan=False)

    def test_detection_is_blind_to_supplied_correspondence(self):
        file = ROOT / "assets/field/stag.cp"
        self.path.write_bytes(file.read_bytes())
        self.assertEqual(detect(self.path), detect(file))
        parts = labels(LANDMARKS["stag"])
        original = evaluate(self.path, parts)
        self.assertGreater(original["scores"]["convex"]["extra"], 0)
        parts["p0"], parts["p1"] = parts["p1"], parts["p0"]
        self.assertEqual(evaluate(self.path, parts), original)
        # Coordinates alone cannot recover semantic labels. An incorrect
        # material position, however, leaves a miss and an unmatched detection.
        parts["p0"] = {"material": {"tip": [0, 0]}}
        alt = evaluate(self.path, parts)
        self.assertEqual(alt["candidates"], original["candidates"])
        self.assertEqual(
            alt["scores"]["exposed_pair"],
            {"matched": 7, "extra": 1, "missed": 1, "missing_ids": ["p0"]},
        )

    def test_same_projection_does_not_identify_two_unique_tips(self):
        self.path.write_text(DOUBLE)
        parts = labels([[0.35, 0], [0.35, 1]])
        self.assertEqual(
            evaluate(self.path, parts)["scores"]["exposed_pair"]["matched"], 2
        )
        self.path.write_text(DOUBLE + "2 0 .5 .3 .5\n3 .3 .5 .5 .5\n2 .5 .5 1 .5\n")
        result = evaluate(self.path, parts)
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["scores"]["paired"]["matched"], 2)
        self.assertEqual(result["scores"]["exposed_pair"]["matched"], 0)
        for p in result["candidates"]:
            if p["paired"]:
                self.assertTrue(p["convex"])
                self.assertEqual(len(p["coincident"]), 1)

    def test_convex_and_wedge_false_positives(self):
        self.path.write_text(BOX)
        for path in (self.path, ROOT / "assets/bases/frog-base.cp"):
            r = evaluate(path, {})
            self.assertGreater(r["scores"]["convex"]["extra"], 0)
            self.assertEqual(r["scores"]["exposed_pair"]["extra"], 0)
        self.assertGreater(r["scores"]["wedge"]["extra"], 0)

    def test_inconsistent_is_unscored(self):
        self.path.write_text(BOX + "3 0 0 .5 .5\n2 .5 .5 1 1\n3 .5 .5 0 1\n")
        result = evaluate(self.path, labels([[0, 0]]))
        self.assertEqual(result["projection"], "inconsistent")
        self.assertIsNone(result["scores"])
        self.assertFalse(result["candidates"])
