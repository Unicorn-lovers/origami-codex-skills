"""Material branches and signed oblique rotations on a coupled-fan path."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from creative_design import load, save
from fan_motion import configure, replay
from finish_path import trace
from reachable_design import make
from shoulder import _carrier, finish, plan

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


class Shoulder(unittest.TestCase):
    def test_rejects_trapped_and_dependent_groups(self):
        body = [[0, 0], [0, 100], [150, 0], [150, 100]]
        parts = {
            k: {"roots": [[x - 6, 0], [x + 6, 0]], "end": [[x, -6]] * 2}
            for k, x in zip("abcd", [20, 55, 90, 125])
        }
        profile = {k: [[0, 20]] for k in parts}

        def group(name, tips):
            return {"id": name, "tips": list(tips), "degrees": 20}

        with self.assertRaisesRegex(ValueError, "no straight shoulder"):
            plan(body, parts, [group("arm", "bc")], profile)
        with self.assertRaisesRegex(ValueError, "crossing"):
            plan(body, parts, [group("arm", "ab"), group("hand", "bc")], profile)
        with self.assertRaisesRegex(ValueError, "independent root"):
            plan(body, parts, [group("arm", "ab")], {**profile, "a": [[0.5, 20]]})
        with self.assertRaisesRegex(ValueError, "depth"):
            plan(body, parts, [{**group("arm", "ab"), "depth": 60}], profile)

    def test_nested_hinges_reserve_real_clearance(self):
        anchors = [(0, 0), (140, 0), (0, 100), (140, 100)]
        parts = {
            k: {"roots": [[x - 5, 0], [x + 5, 0]], "end": [[x, -11]] * 2}
            for k, x in zip("abc", [24, 65, 110], strict=True)
        }
        groups = [
            {
                "id": "all",
                "tips": list("abc"),
                "degrees": 22,
                "clearance_fraction": 0.95,
            },
            {
                "id": "pair",
                "tips": list("ab"),
                "degrees": -18,
                "clearance_fraction": 0.8,
            },
        ]
        profile = {k: [[0, 10]] for k in parts}
        child, parent = plan(anchors, parts, groups, profile)
        self.assertEqual(child["parent"], parent["id"])
        self.assertAlmostEqual(parent["depth"], 0.95 * parent["clearance"])
        self.assertAlmostEqual(child["depth"], 0.8 * child["clearance"])
        self.assertLess(child["depth"], parent["depth"])
        groups[1]["clearance_fraction"] = 1
        with self.assertRaisesRegex(ValueError, "depth"):
            plan(anchors, parts, groups, profile)

    def test_stacked_but_disconnected_stems_are_insufficient(self):
        adjacency = {1: {0, 3}, 2: {0, 4}}
        with self.assertRaisesRegex(ValueError, "continuous strip"):
            _carrier([1, 2], {1, 2, 3, 4}, [{3}, {4}], adjacency)

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_orthogonal_arch_keeps_both_branches_and_records_actual_pose(self):
        rows = [
            [side + str(i), side, x / 320, 20, 10]
            for side in "TB"
            for i, x in enumerate([60, 240])
        ]
        parts = [
            {
                "id": name,
                "side": "top" if side == "T" else "bottom",
                "at": u * 320,
                "width": w,
                "length": length,
            }
            for name, side, u, w, length in rows
        ]
        b = {
            "subject": ["study", "pairs", 320, 380, rows],
            "profile": {name: [[0, 12]] for name, *_ in rows},
            "arch": ["x", -12],
            "branches": [["T0", "T1"], ["B0", "B1"]],
        }
        item = {"spec": {"parts": parts}, "first": 0, "tuck": {}, "rails": []}
        with tempfile.TemporaryDirectory() as tmp:
            for lock, expected in [(False, ["y", -12]), (True, None)]:
                path = Path(tmp) / str(lock)
                r = make(item, dict(b, lock_axis=lock), path, Path(ROOT), joint=True)
                self.assertEqual(r["status"], "verified", r.get("reason"))
                self.assertCountEqual(r["completed_groups"], b["branches"])
                self.assertEqual(r["retained_short"], list(b["profile"]))
                self.assertEqual(r["arch"], expected)
                self.assertEqual(len(r["spine"]), 0 if lock else 2)
                pose = load(path / "pose.fold")["articulate:pose"]
                self.assertEqual(r["spine"], pose["body_turns"])
                self.assertEqual(
                    load(path / "finish.json")["attempts"][0]["arch"], b["arch"]
                )

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_oblique_binary_branch_inside_opposed_triples(self):
        parts = [
            {"id": side + str(j), "side": side, "at": x, "width": w, "length": w / 2}
            for sides, w, stations in [
                (("top", "bottom"), 20, [42, 92, 224]),
                (("left", "right"), 24, [98, 177]),
            ]
            for side in sides
            for j, x in enumerate(stations)
        ]
        profile = {p["id"]: [[0, 12 + 4 * i]] for i, p in enumerate(parts)}
        groups = [
            {
                "id": side + "root" + str(k),
                "tips": [side + str(j) for j in range(k)],
                "degrees": 10 + k if side == "top" else -10 - k,
            }
            for side in ("top", "bottom")
            for k in (2, 3)
        ]
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw)
            configure({"parts": parts}, folder, ROOT)
            result = finish(folder, {"profile": profile, "shoulders": groups})
            proof = replay(folder, folder)
            self.assertEqual(proof["motion"], "continuous_model")
            self.assertEqual(proof["physical"], "unknown")
            self.assertLess(proof["max_distance_error"], 1e-6)
            self.assertEqual(len(proof["finish"]), 14)
            frames = load(folder / "pose.path.fold")["file_frames"]
            branches = {b["id"]: b for b in result["branches"]}
            masks = {op["part"]: set(op["moving_faces"]) for op in proof["finish"]}
            for side in ("top", "bottom"):
                name, root = side + "root2", side + "root3"
                self.assertEqual(branches[name]["parent"], root)
                self.assertTrue(all(abs(x) > 0.1 for x in branches[name]["normal"]))
                self.assertTrue(branches[root]["connected_strip"])
                self.assertLess(masks[name], masks[root])
                self.assertFalse(masks[name] & masks[side + "2"])
                self.assertFalse(masks[side + "0"] & masks[side + "1"])
            self.assertFalse(masks["toproot3"] & masks["bottomroot3"])
            model = load(folder / "pose.fold")
            np.testing.assert_allclose(
                frames[-1]["vertices_coords"], model["vertices_coords"], atol=1e-6
            )
            model["articulate:pose"]["branches"][0]["offset"] += 1
            save(folder / "pose.fold", model)
            with self.assertRaisesRegex(ValueError, "correspondence changed"):
                trace(folder)
