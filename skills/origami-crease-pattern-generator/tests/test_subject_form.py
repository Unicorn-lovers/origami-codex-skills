"""Development examples for title interpretation and silhouette measurement."""

import json
import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from articulate import _arch, _joints
from subject_form import STYLES, brief
from workshop_form import SIDES, check


def by_name(plan):
    return {p[0]: p for p in plan["subject"][4]}


class TestSubject(unittest.TestCase):
    def check_plan(self, plan):
        self.assertEqual(json.loads(json.dumps(plan, allow_nan=False)), plan)
        check(plan["subject"])
        _, _, w, h, rows = plan["subject"]
        names = set(by_name(plan))
        self.assertEqual(names, set(plan["profile"]))
        self.assertTrue(set(plan["intent"]["keep"]) <= names)
        self.assertTrue(plan["intent"]["omit"])
        projected = {}
        for name, side, t, width, length in rows:
            span = w if side in "TB" else h
            base = {"L": 0, "R": w, "T": 0, "B": h}[side]

            def pt(u, d, side=side, base=base):
                v = base + (d if side in "BR" else -d)
                return [u, v] if side in "TB" else [v, u]

            projected[name] = {
                "side": SIDES[side],
                "roots": [pt(t * span + i * width / 2, 0) for i in [-1, 1]],
                "end": [pt(t * span, length)],
                "length": length,
            }
        self.assertTrue(list(_joints(projected, plan["profile"])))
        _arch([[0, 0], [w, 0], [0, h], [w, h]], projected, plan["arch"])
        for left, right in plan["branches"]:
            self.assertEqual(projected[left]["side"], projected[right]["side"])

    def test_titles_and_styles(self):
        for family, name in [
            ("insect", "カマキリ"),
            ("bird", "ツバメ"),
            ("reptile", "カナヘビ"),
            ("human", "走る人"),
            ("mammal", "うさぎ"),
            ("plant", "スミレの花"),
            ("fantasy", "ドラゴン"),
        ]:
            for style in STYLES:
                with self.subTest(name=name, style=style):
                    b = brief(name, style=style)
                    self.assertEqual(b["family"], family)
                    self.check_plan(b)
        self.assertEqual(brief("スズメバチ")["family"], "insect")
        self.assertEqual(brief("ハチドリ")["family"], "bird")
        self.assertEqual(brief("ﾊｸﾁｮｳ")["family"], "bird")

    def test_different_limb_priorities_and_forks(self):
        short = by_name(brief("コオロギ"))
        self.assertGreater(short["左後脚"][4], short["左前脚"][4])
        mantis = by_name(brief("カマキリ"))
        self.assertGreater(mantis["左鎌状前脚"][4], mantis["左後脚"][4])
        self.assertEqual(brief("クワガタ")["branches"], [["左大顎", "右大顎"]])
        self.assertIn(["左尾羽", "右尾羽"], brief("ツバメ")["branches"])
        self.assertEqual(
            len([n for n in by_name(brief("クモ")) if n.endswith("脚")]), 8
        )

    def test_unfamiliar_composition(self):
        base = brief("ホロロン", family="mammal")
        wing = brief("長い耳と翼のあるホロロン", family="哺乳類")
        self.assertIn("左翼", by_name(wing))
        self.assertGreater(by_name(wing)["右耳"][4], by_name(base)["右耳"][4])
        self.assertNotIn("右翼", by_name(brief("翼のないドラゴン")))
        self.assertIn("分類不明", brief("パピプペポ")["intent"]["inference"])
        self.assertIn("右角", by_name(brief("二本角のホロロン")))
        self.assertNotIn("左角", by_name(brief("触角のある猫")))

    def test_counts_on_an_unfamiliar_name(self):
        plan = brief("6本の脚と二本の尾、四枚の翼のホロロン", family="fantasy")
        self.check_plan(plan)
        labels = list(by_name(plan))
        self.assertEqual(sum(n.endswith("脚") for n in labels), 6)
        self.assertEqual(sum(n.endswith("尾") for n in labels), 2)
        self.assertEqual(sum(n.endswith("翼") for n in labels), 4)
        self.assertIn(["左尾", "右尾"], plan["branches"])

    def test_pose_and_style(self):
        person = brief("右手を挙げた人")
        self.assertGreater(
            person["profile"]["右腕"][0][1], person["profile"]["左腕"][0][1]
        )
        goals = [brief("キツネ", style=s) for s in STYLES]
        self.assertEqual(len({str(b["profile"]) for b in goals}), len(STYLES))
        self.assertGreater(by_name(goals[1])["尾"][4], by_name(goals[2])["尾"][4])

    def test_silhouette(self):
        def draw(y, alpha):
            im = Image.new(
                "RGBA" if alpha else "RGB",
                (220, 200),
                (0, 0, 0, 0) if alpha else "white",
            )
            d = ImageDraw.Draw(im)
            d.rectangle((60, 40, 159, 139), fill="black")
            d.polygon([(60, y), (60, y + 26), (18, y + 10)], fill="black")
            d.polygon([(159, 75), (159, 95), (186, 85)], fill="black")
            d.rectangle((4, 4, 6, 6), fill="black")
            return im

        def sides(plan):
            return {p[1]: p for p in plan["subject"][4]}

        upper = brief("パピプペポ", image=draw(55, True))
        lower = brief("パピプペポ", image=draw(90, False))
        self.check_plan(upper)
        self.assertEqual(set(sides(upper)), {"L", "R"})
        self.assertAlmostEqual(sides(upper)["L"][2], 0.28, delta=0.02)
        self.assertAlmostEqual(sides(lower)["L"][2], 0.63, delta=0.02)
        self.assertAlmostEqual(
            sides(upper)["L"][4] / sides(upper)["R"][4], 42 / 27, delta=0.02
        )
        self.assertEqual(sides(upper)["R"], sides(lower)["R"])
        self.assertTrue(upper["intent"]["image"]["contour"])
        bird = brief("ツバメ", image=draw(55, True))
        self.assertEqual(set(by_name(bird)), {"左翼", "右翼"})
        self.assertIn("嘴", bird["intent"]["image"]["unmatched"])
        self.assertFalse(bird["branches"])

    def test_bad_input(self):
        for kwargs in [
            {"style": "bad"},
            {"family": "bad"},
            {"image": Image.new("L", (32, 32))},
        ]:
            with self.assertRaises(ValueError):
                brief("キツネ", **kwargs)
        with self.assertRaises(ValueError):
            brief("  ")


if __name__ == "__main__":
    unittest.main()
