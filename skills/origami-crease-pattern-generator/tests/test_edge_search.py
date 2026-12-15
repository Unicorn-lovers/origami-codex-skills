"""Test matched trial budgets, anonymized briefs and independently checked output."""

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import edge_search as search
from dotfold import verify_flat
from field_design import geometry
from field_parts import assess, verify


def brief(name):
    return json.loads((ROOT / "assets/examples" / f"field-{name}.json").read_text())


def anonymized(spec):
    result = copy.deepcopy(spec)
    mapping = {n["id"]: f"x{i}" for i, n in enumerate(reversed(result["nodes"]))}
    result["subject"] = "?"
    for k in ("pose", "signature", "alternatives"):
        result.pop(k, None)
    for n in result["nodes"]:
        n["id"] = mapping[n["id"]]
    for e in result["edges"]:
        e["a"], e["b"] = mapping[e["b"]], mapping[e["a"]]
    result["edges"].reverse()
    result["nodes"].reverse()
    for s in result["surfaces"]:
        s["root"] = mapping[s["root"]]
        s["id"] = "area"
    for side, row in result["edge_order"].items():
        result["edge_order"][side] = [mapping[k] for k in row]
    return result, mapping


class SearchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "study"

    def test_budget_is_per_method_and_prefix_stable(self):
        for name in ("newt", "spider", "stag", "turtle"):
            spec = brief(name)
            expected = search.schedule(spec, 6)
            self.assertEqual(len({row["id"] for row in expected}), 12)
            for limit in range(1, 7):
                subset = search.schedule(spec, limit)
                self.assertEqual(subset, expected[: 2 * limit])
                for method in ("centres", "clearance"):
                    params = [
                        (r["tilt"], r["trim"]) for r in subset if r["method"] == method
                    ]
                    self.assertEqual(params, list(search.TRIALS[:limit]))
            self.assertEqual(spec, brief(name))
        for bad in (0, 7, -1, True, 1.0, "1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                search.schedule(spec, bad)

    def test_no_recipe_name_or_input_order_dependency(self):
        for name in ("newt", "spider", "stag", "turtle"):
            spec = brief(name)
            hidden, mapping = anonymized(spec)
            expected = search.schedule(spec, 6)
            with (
                patch.object(
                    Path, "read_text", side_effect=AssertionError("unexpected read")
                ),
                patch.object(
                    Path, "read_bytes", side_effect=AssertionError("unexpected read")
                ),
            ):
                actual = search.schedule(hidden, 6)
            for a, b in zip(expected, actual, strict=True):
                with self.subTest(name=name, trial=a["id"]):
                    self.assertNotIn("rejected", a)
                    graph, meta = geometry(a["design"])
                    other, reference = geometry(b["design"])
                    self.assertEqual(graph, other)
                    self.assertEqual(reference["body"], spec["body"])
                    self.assertEqual(
                        reference["parts"],
                        {mapping[k]: v for k, v in meta["parts"].items()},
                    )

    def test_spacing_and_order_from_brief(self):
        spec = brief("newt")
        centres = search.allocation(spec, "centres")
        self.assertEqual([r[0] for r in centres["y"]], [41, 123])
        clear = search.allocation(spec, "clearance")
        self.assertEqual([r[0] for r in clear["y"]], [46.5, 117.5])
        spec["edge_order"]["left"].reverse()
        changed = search.allocation(spec, "centres")
        self.assertEqual(
            [row[1] for row in changed["y"]], [row[1] for row in reversed(centres["y"])]
        )
        self.assertEqual(
            [row[2] for row in changed["y"]], [row[2] for row in centres["y"]]
        )

    def test_paper_requires_exact_json_types(self):
        for key, value in (
            ("sheets", True),
            ("sheets", 1.0),
            ("sheets", 2),
            ("cuts", 0),
            ("glue", 0),
        ):
            spec = brief("turtle")
            spec["paper"][key] = value
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                search.schedule(spec, 1)

    def test_invalid_constraints(self):
        for case in (
            "repeated",
            "missing",
            "nonessential",
            "width",
            "body",
            "threshold",
            "depth",
        ):
            spec = brief("newt")
            left = spec["edge_order"]["left"]
            if case == "repeated":
                left[0] = left[1]
            elif case == "missing":
                left.pop()
            elif case == "nonessential":
                spec["nodes"][2]["priority"] = "optional"
            elif case == "width":
                spec["nodes"][2]["width"] += 1
            elif case == "body":
                spec["body"][0] = float("nan")
            elif case == "threshold":
                spec["gates"]["min_valley"] = -1
            else:
                spec["nodes"][2]["width"] += 2
                spec["edges"][1]["length"] += 1
            with self.subTest(case=case), self.assertRaises(ValueError):
                search.schedule(spec, 1)

    def test_infeasible_trials_count_without_solver(self):
        spec = brief("newt")
        spec["body"][1] += 1
        with patch.object(search, "build") as solver:
            result = search.run(spec, self.out, None, 6)
            solver.assert_not_called()
        self.assertEqual(len(result["trials"]), 12)
        for m in result["methods"].values():
            self.assertEqual(m["statuses"], {"rejected": 6})
            self.assertEqual(m["distinct_cp"], 0)
        with self.assertRaises(FileExistsError):
            search.run(spec, self.out, None)

    def test_solver_errors_never_trigger_replacement_trials(self):
        spec = brief("turtle")
        errors = [
            subprocess.TimeoutExpired("node", 10),
            subprocess.CalledProcessError(1, "node"),
            ValueError("geometry"),
        ] * 2
        with patch.object(search, "build", side_effect=errors) as solver:
            result = search.run(spec, self.out, None, 3)
            self.assertEqual(solver.call_count, 6)
        for key, filename in (
            ("input_sha256", "brief.json"),
            ("schedule_sha256", "schedule.json"),
        ):
            self.assertEqual(
                result[key],
                hashlib.sha256((self.out / filename).read_bytes()).hexdigest(),
            )
        self.assertEqual(json.loads((self.out / "summary.json").read_text()), result)
        self.assertEqual(
            [r["id"] for r in result["trials"]],
            [a["id"] for a in search.schedule(spec, 3)],
        )
        self.assertEqual({r["status"] for r in result["trials"]}, {"unresolved"})
        self.assertEqual(
            {r["reason"] for r in result["trials"]},
            {"solver_timeout", "solver_error", "geometry"},
        )

    @unittest.skipUnless(os.getenv("FLAT_FOLDER_ROOT"), "requires pinned Flat-Folder")
    def test_anonymous_real_run_and_swapped_labels(self):
        spec, _ = anonymized(brief("newt"))
        src = verify_flat(Path(os.environ["FLAT_FOLDER_ROOT"]))
        result = search.run(spec, self.out, src, 1)
        self.assertEqual(len(result["trials"]), 2)
        for row in result["trials"]:
            folder = self.out / row["id"]
            path = folder / "report.json"
            self.assertEqual(row["status"], "pass", row)
            self.assertEqual(verify(spec, path)["projection_with_width"], "pass")
            self.assertEqual(row["recognition"]["exposed_pair"]["matched"], 6)
            report = json.loads(path.read_text())
            a, b = spec["edge_order"]["left"]
            parts = report["parts"]
            parts[a], parts[b] = parts[b], parts[a]
            self.assertEqual(assess(spec, report)["projection_with_width"], "fail")
