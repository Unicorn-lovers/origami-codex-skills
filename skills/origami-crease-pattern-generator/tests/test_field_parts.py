import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from dotfold import verify_flat
from field_design import build
from field_parts import assess, assess_parts, verify


class TestParts(unittest.TestCase):
    def setUp(self):
        self.layout = {
            "left": ["lf", "lr"],
            "right": ["rf", "rr"],
            "top": [],
            "bottom": [],
        }
        self.brief = {"nodes": []}
        self.report = {
            "parts": {},
            "outline": [],
            "body": [380, 100],
            "gaps": [40, 40],
            "body_covered_area": 38000,
        }
        for s, x in (("l", -200), ("r", 200)):
            for q, y in (("f", -30), ("r", 30)):
                k = s + q
                self.brief["nodes"].append(
                    {"id": k, "priority": "essential", "width": 20}
                )
                base = x * 0.95
                fan = {"tip": [x, y], "roots": [[base, y - 10], [base, y + 10]]}
                self.report["parts"][k] = {
                    "material": copy.deepcopy(fan),
                    "folded": {**copy.deepcopy(fan), "foot": [base, y]},
                    "width": 20,
                    "depth": 10,
                    "convex": True,
                    "distinct": True,
                    "sources": [1, len(self.brief["nodes"]) + 1],
                }
        self.report["outline"] = [
            [-190, -50],
            [190, -50],
            [190, -40],
            [200, -30],
            [190, -20],
            [190, 20],
            [200, 30],
            [190, 40],
            [190, 50],
            [-190, 50],
            [-190, 40],
            [-200, 30],
            [-190, 20],
            [-190, -20],
            [-200, -30],
            [-190, -40],
            [-190, -50],
        ]
        self.parts = self.report["parts"]

    def assess(self, **kwargs):
        return assess_parts(self.brief, self.report, layout=self.layout, **kwargs)

    def test_report_only(self):
        self.assertEqual(self.assess()["correspondence"], "pass")

    def test_alignment_tie(self):
        fan = self.parts["lf"]["material"]
        for p in (fan["tip"], *fan["roots"]):
            p[1] += 20
        self.assertEqual(self.assess()["correspondence"], "ambiguous")

    def test_array_truncation(self):
        for key in ("body", "gaps"):
            with self.subTest(key=key):
                current = self.report[key]
                self.report[key] = current[:1]
                self.assertEqual(self.assess()["correspondence"], "fail")
                self.report[key] = current

    def test_wrong_material_vertex(self):
        self.parts["lf"]["material"]["tip"][1] += 2
        self.assertIn("fan_distances/lf", self.assess()["issues"]["fail"])

    def test_order_both_sides(self):
        for s in ("l", "r"):
            a, b = s + "f", s + "r"
            self.parts[a], self.parts[b] = self.parts[b], self.parts[a]
            self.assertEqual(self.assess()["correspondence"], "fail")

    def test_swapped_side(self):
        self.parts["lf"], self.parts["rf"] = self.parts["rf"], self.parts["lf"]
        self.assertEqual(self.assess()["correspondence"], "fail")

    def test_folded_only(self):
        a, b = self.parts["lf"], self.parts["lr"]
        a["folded"], b["folded"] = b["folded"], a["folded"]
        self.assertIn("folded/tip_order/lf/lr", self.assess()["issues"]["fail"])

    def test_missing_ignores_summary(self):
        self.report["summary"] = {"parts": 4}
        del self.parts["lf"]
        result = self.assess()
        self.assertEqual(
            (result["required"], result["present"], result["missing"]), (4, 3, ["lf"])
        )
        self.assertEqual(result["correspondence"], "incomplete")
        self.assertEqual(result["width"], "incomplete")

    def test_no_evidence(self):
        self.parts["lf"]["sources"] = []
        self.assertEqual(self.assess()["correspondence"], "incomplete")

    def test_reused_tip(self):
        self.parts["lf"] = copy.deepcopy(self.parts["lr"])
        self.assertIn("material/duplicate_tip/lf/lr", self.assess()["issues"]["fail"])

    def test_bad_outline_despite_flags(self):
        self.report["outline"][3] = [191, -30]
        self.assertEqual(self.assess()["correspondence"], "fail")

    def test_width_independent(self):
        self.brief["nodes"][0]["width"] = 21
        result = self.assess()
        self.assertEqual((result["correspondence"], result["width"]), ("pass", "fail"))
        self.assertEqual(result["width_delta"]["lf"], -1)
        self.parts["lf"]["width"] = 21
        self.assertEqual(self.assess()["correspondence"], "fail")

    def test_duplicate_role(self):
        self.brief["nodes"].append(self.brief["nodes"][0])
        with self.assertRaises(ValueError):
            self.assess()

    def test_shared_source_set(self):
        self.parts["lf"]["sources"] = self.parts["lr"]["sources"]
        self.assertEqual(self.assess()["correspondence"], "fail")

    def test_repeated_json_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text('{"parts": {"lf": {}, "lf": {}}}')
            with self.assertRaises(ValueError):
                assess_parts(self.brief, bad, layout=self.layout)

    def test_duplicate_layout_role(self):
        self.layout["left"] = ["lf", "lf"]
        with self.assertRaises(ValueError):
            self.assess()


@unittest.skipUnless(
    os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder directory"
)
class SavedFieldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        src = verify_flat(Path(os.environ["FLAT_FOLDER_ROOT"]))
        cls.root = Path(cls.temp.name)
        cls.spec = {}
        for name in ("stag", "turtle"):
            recipes = json.loads(
                (ROOT / "assets" / "field" / (name + ".json")).read_text()
            )
            cls.spec[name] = json.loads(
                (ROOT / "assets" / "examples" / ("field-" + name + ".json")).read_text()
            )
            build(recipes["width"], cls.root / name, src)

    def test_front_rear_both_sides_and_left_right(self):
        for name, spec in self.spec.items():
            path = self.root / name / "report.json"
            check = verify(spec, path)
            self.assertEqual(check["projection_with_width"], "pass", check)
            self.assertLess(check["geometry_check"]["max_vertex_error"], 1e-6)
            order = spec["edge_order"]
            left, right = order["left"], order["right"]
            swaps = [
                [(left[0], left[-1])],
                [(right[0], right[-1])],
                [(left[0], left[-1]), (right[0], right[-1])],
                [(left[0], right[0])],
                list(zip(left, right)),
            ]
            ends = order["top"] + order["bottom"]
            swaps.append([(ends[0], ends[-1])])
            for pairs in swaps:
                with self.subTest(subject=name, pairs=pairs):
                    r = json.loads(path.read_text())
                    parts = r["parts"]
                    for a, b in pairs:
                        parts[a], parts[b] = parts[b], parts[a]
                    self.assertEqual(assess(spec, r)["projection"], "fail")

    def test_stale_summary_sources_and_material(self):
        folder = self.root / "turtle"
        spec = self.spec["turtle"]
        alternate = folder / "alternate.json"
        for field in ("summary", "sources", "design"):
            with self.subTest(field=field):
                r = json.loads((folder / "report.json").read_text())
                if field == "summary":
                    r["summary"]["parts"] += 1
                elif field == "design":
                    r["design"]["y"][0][1][1] = 1.5
                else:
                    r["parts"][spec["edge_order"]["left"][0]]["sources"][0] = 99999
                alternate.write_text(json.dumps(r))
                self.assertNotEqual(verify(spec, alternate)["projection"], "pass")

    def test_damaged_state(self):
        folder = self.root / "stag"
        spec = self.spec["stag"]
        alternate = folder / "damaged.json"
        for key in ("Vf", "FV", "EA", "EV"):
            with self.subTest(key=key):
                state = json.loads((folder / "state.json").read_text())
                f = state["fold"]
                if key == "Vf":
                    f["Vf"][0][0] += 0.1
                elif key == "FV":
                    f["FV"][0] = f["FV"][1]
                elif key == "EA":
                    f["EA"][0] = "V" if f["EA"][0] != "V" else "M"
                else:
                    f["EV"][0][0] = -1
                alternate.write_text(json.dumps(state))
                check = verify(spec, folder / "report.json", state=alternate)
                self.assertNotEqual(check["projection"], "pass")
                self.assertNotEqual(check["projection_with_width"], "pass")

    def test_isometric_but_unfolded_state(self):
        folder = self.root / "stag"
        alternate = folder / "unfolded.json"
        state = json.loads((folder / "state.json").read_text())
        state["fold"]["Vf"] = state["fold"]["V"]
        alternate.write_text(json.dumps(state))
        result = verify(self.spec["stag"], folder / "report.json", state=alternate)
        self.assertEqual(result["projection"], "fail")
        self.assertIn("independent CP reflection", result["geometry_check"]["reason"])

    def test_wrong_cp_and_missing_state(self):
        folder = self.root / "stag"
        result = verify(
            self.spec["stag"],
            folder / "report.json",
            cp=self.root / "turtle" / "candidate.cp",
        )
        self.assertEqual(result["projection"], "fail")
        result = verify(
            self.spec["stag"], folder / "report.json", state=folder / "absent.json"
        )
        self.assertEqual(result["projection"], "incomplete")

    def test_legacy_brief(self):
        folder = self.root / "stag"
        spec = copy.deepcopy(self.spec["stag"])
        del spec["edge_order"]
        self.assertEqual(assess(spec, folder / "report.json")["projection"], "pass")

    def test_cli_includes_width(self):
        folder = self.root / "stag"
        brief = folder / "changed-target.json"
        spec = copy.deepcopy(self.spec["stag"])
        next(n for n in spec["nodes"] if n["kind"] == "flap")["width"] += 1
        brief.write_text(json.dumps(spec))
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "field_parts.py"),
                str(brief),
                str(folder / "report.json"),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        verdict = json.loads(proc.stdout)
        self.assertEqual(verdict["projection"], "pass")
        self.assertEqual(verdict["projection_with_width"], "fail")
        self.assertFalse(verdict["width_matched"])


if __name__ == "__main__":
    unittest.main()
