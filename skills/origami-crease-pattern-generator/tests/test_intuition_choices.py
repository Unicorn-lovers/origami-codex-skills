"""Regression tests for design alternatives. No external solvers or trial outcomes."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import intuition_choices as choices

EXAMPLE = ROOT / "assets/examples/intuition-choices.json"
SCRIPT = ROOT / "scripts/intuition_choices.py"


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


class ChoiceTests(unittest.TestCase):
    def test_tradeoffs_without_weighted_scores(self):
        spec = example()
        original = copy.deepcopy(spec)
        out = choices.compare(spec)
        self.assertEqual(original, spec)
        self.assertEqual((out["examined"], out["eligible"]), (64, 7))
        self.assertEqual([(r["chosen"], r["complexity"]) for r in out["frontier"]], [
            (["merge", "ridge"], 3), (["merge", "ridge", "threads"], 5),
            (["merge", "tilt"], 5), (["split", "tilt"], 7)])
        self.assertIsNone(out["diagnostic"])
        spec["options"] = dict(reversed(list(spec["options"].items())))
        self.assertEqual(choices.compare(spec), out)
        spec["prefer"] = []
        self.assertEqual(len(choices.compare(spec)["frontier"]), 1)

    def test_hidden_cue_is_different_from_removing_a_whole_option(self):
        first, _, tilted, split = choices.compare(example())["details"]
        self.assertEqual(first["lost_contrasts_if_hidden"]["window"], ["grasshopper", "strike"])
        self.assertEqual(tilted["lost_contrasts_if_hidden"]["window"], [])
        self.assertEqual(len(tilted["witnesses"]["strike"]), 2)
        self.assertEqual(tilted["remove_option"]["tilt"]["missing_protected"], ["axis"])
        self.assertEqual(split["remove_option"]["split"]["freed"], {"front": 5, "tips": 2})
        self.assertEqual(first["blocked_additions"]["split"]["conflicts"], [["merge", "split"]])
        self.assertEqual(first["available_additions"]["serrate"]["gained"], ["teeth"])
        self.assertIn("teeth", first["omitted_cues"])
        self.assertEqual(tilted["blocked_additions"]["threads"]["over"], {"tips": 1})
        self.assertEqual(split["blocked_additions"]["threads"]["over"], {"front": 2, "tips": 2})

    def test_evidence_ids_do_not_prove_anything(self):
        spec = example()
        spec["options"]["ridge"]["evidence"] = {"axis": "mock-view-A"}
        result = choices.compare(spec)
        self.assertEqual(result["status"], "hypotheses_only")
        self.assertEqual((result["recognition"], result["foldability"]), ("unknown", "unknown"))
        self.assertEqual(result["details"][0]["missing_evidence"], ["held", "hook", "window"])
        self.assertIn("axis", result["details"][2]["missing_evidence"])

    def test_protection_and_all_contrasts_are_hard(self):
        spec = example()
        spec["protect"].append("pair")
        spec["prefer"].remove("pair")
        out = choices.compare(spec)
        self.assertEqual(out["eligible"], 1)
        self.assertEqual(out["frontier"][0]["chosen"], ["split", "tilt"])
        spec["budgets"]["tips"] = 2
        out = choices.compare(spec)
        self.assertFalse(out["frontier"])
        self.assertEqual(out["diagnostic"]["chosen"], ["ridge", "split"])
        self.assertEqual(out["diagnostic"]["missing_contrasts"]["strike"], [["window"], ["gaze"]])
        self.assertEqual(out["diagnostic_details"]["blocked_additions"]["tilt"]["over"]["tips"], 1)
        self.assertFalse(any(out["diagnostic_details"]["lost_contrasts_if_hidden"].values()))
        spec["budgets"]["front"] = 0
        self.assertEqual(choices.compare(spec)["diagnostic"]["chosen"], [])

    def test_equal_objectives_keep_different_allocations_and_bound_details(self):
        spec = example()
        spec["options"] = {f"x{i}": dict(plan="仮案", gives=["axis", "hook", "held", "window"],
                                        uses={"front": 0, "tips": 0}, complexity=0)
                           for i in range(choices.MAX_OPTIONS)}
        out = choices.compare(spec)
        self.assertEqual(out["examined"], 2**choices.MAX_OPTIONS)
        self.assertEqual(len(out["frontier"]), out["examined"] - 1)
        self.assertEqual(len(out["details"]), choices.DETAIL_LIMIT)
        self.assertEqual(out["details_omitted"], len(out["frontier"]) - choices.DETAIL_LIMIT)
        self.assertEqual(out["details"][1]["remove_option"]["x0"]["lost"], [])

    def test_invalid_input_rejected(self):
        mutations = [
            ("budgets.tips", True), ("budgets.tips", -1), ("budgets.front", 1.0),
            ("options.merge.uses", {"front": 1}), ("options.merge.uses.tips", -1),
            ("options.merge.complexity", float("inf")), ("options.merge.conflicts", ["merge"]),
            ("options.merge.conflicts", ["unknown"]), ("options.merge.gives", [["hook"]]),
            ("options.merge.evidence", {"axis": "other"}), ("options.merge.plam", "typo"),
            ("protect", []), ("protect", ["axis", "axis"]), ("prefer", ["axis"]),
            ("contrasts.strike", [[]]), ("contrasts.no", [["oops"]]),
            ("options", {f"n{i}": {} for i in range(choices.MAX_OPTIONS + 1)}),
            ("subject", "bad\nname"), ("cues.hook", "\ud800")
        ]
        for path, value in mutations:
            spec = example()
            node = spec
            *keys, target = path.split(".")
            for key in keys:
                node = node[key]
            node[target] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                choices.compare(spec)

    def test_cli(self):
        command = [sys.executable, str(SCRIPT)]
        result = subprocess.run([*command, str(EXAMPLE), "--brief"], capture_output=True, check=True)
        self.assertIn("非劣解 4", result.stdout.decode("utf-8"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            for data in (b'{"k":1,"k":2}', b' ' * (choices.MAX_BYTES + 1),
                         b'[' * 3000, b'\xff'):
                path.write_bytes(data)
                run = subprocess.run([*command, str(path)], capture_output=True)
                self.assertEqual(run.returncode, 2)
                self.assertFalse(run.stdout)
                self.assertNotIn(b"Traceback", run.stderr)


if __name__ == "__main__":
    unittest.main()
