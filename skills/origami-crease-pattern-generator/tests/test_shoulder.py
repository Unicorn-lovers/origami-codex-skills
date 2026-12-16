"""Material branches and signed oblique rotations on a coupled-fan path."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from articulate import _arch, _source, source_cache
from creative_design import load, save
from fan_finish import move
from fan_motion import configure, replay
from finish_path import trace
from reachable_design import make
from shoulder import _carrier, _connections, finish, plan

ROOT = os.environ.get("FLAT_FOLDER_ROOT")


class Shoulder(unittest.TestCase):
    def test_parallel_pleat_retains_the_closed_pose_and_layer_order(self):
        strip = np.array([(x, y) for x in (0, 2, 4, 6) for y in (0, 1)], dtype=float)
        faces = [[i, i + 1, i + 3, i + 2] for i in (0, 2, 4)]
        for axis in (0, 1):
            image = strip[:, [axis, 1 - axis]]
            common = {"i": axis, "sign": 1, "span": [0, 1]}
            old, masks, _, _ = move(
                image,
                faces,
                [
                    dict(common, kind="pleat", d=2),
                    dict(common, kind="return", d=4, crease=0),
                ],
            )
            op = {"kind": "accordion", "i": axis, "hinges": [2, 4]}
            new, pair, frames, steps = move(image, faces, [op])
            np.testing.assert_allclose(old, new, atol=1e-9)
            np.testing.assert_array_equal(pair, masks)
            self.assertEqual(steps[0]["translated_faces"], [2])
            self.assertEqual(len(frames), 4)
            for pose in frames[:-1]:
                self.assertGreater(pose[4, 2], 0)
                np.testing.assert_allclose(pose[6] - pose[4], np.eye(3)[axis] * 2)
                for f in faces:
                    lengths = np.linalg.norm(pose[f] - pose[f[0]], axis=1)
                    np.testing.assert_allclose(lengths, [0, 1, np.sqrt(5), 2])
            with self.assertRaisesRegex(ValueError, "uncreased"):
                move(image, faces, [dict(op, hinges=[2, 3])])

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

    def test_trimmed_corner_keeps_the_real_span(self):
        anchors = [(0, 0), (70, 0), (100, 30), (100, 80), (0, 80)]
        x, y = [_arch(anchors, {}, [axis, -12]) for axis in ("x", "y")]
        self.assertEqual([r[2] for r in x], [24, 76])
        np.testing.assert_allclose([r[2] for r in y], [19.2, 60.8])

    def test_material_path_depends_on_depth(self):
        # Both upper tips lie above either axis. Their only material
        # connection, a fold returning toward the trunk, is farther down.
        f = {
            "Vf": [(0, 0), (2, 0), (4, 0), (6, 0), (1, -1), (5, -1), (2, 3), (4, 3)],
            "FV": [[0, 4, 1, 7, 6], [2, 5, 3, 7, 6]],
            "EV": [[6, 7]],
            "EF": [[0, 1]],
        }
        parts = {
            k: {"side": "top", "roots": [[x - 1, 0], [x + 1, 0]], "end": [[x, -1]] * 2}
            for k, x in [("a", 1), ("b", 5)]
        }
        possible = _connections(f, parts)
        shoulder = {"tips": ["a", "b"], "normal": [0, -1]}
        self.assertFalse(possible(dict(shoulder, offset=-2)))
        self.assertTrue(possible(dict(shoulder, offset=-4)))

        from recover_branch import _threshold

        shallow = dict(shoulder, offset=-2, depth=2, clearance=4)
        self.assertAlmostEqual(_threshold(shallow, possible), 3, places=5)
        self.assertIsNone(_threshold(dict(shallow, clearance=2.9), possible))
        self.assertEqual(shallow["offset"], -2)

    @unittest.skipUnless(ROOT, "requires pinned Flat-Folder")
    def test_overhanging_tip_stays_with_its_root_through_replay(self):
        parts = [
            {"id": side + str(j), "side": side, "at": x, "width": w, "length": w / 2}
            for sides, w, stations in [
                (("top", "bottom"), 20, [45, 140, 164]),
                (("left", "right"), 24, [56, 177]),
            ]
            for side in sides
            for j, x in enumerate(stations)
        ]
        profile = {p["id"]: [[0, 12 + 2 * j]] for j, p in enumerate(parts)}
        g = {"id": "pair", "tips": ["top0", "top1"], "degrees": 15}
        with tempfile.TemporaryDirectory() as tmp, source_cache():
            folder = Path(tmp)
            configure({"parts": parts}, folder, ROOT)
            _, projected, anchors, _ = _source(folder)
            with self.assertRaisesRegex(ValueError, "no straight shoulder"):
                plan(anchors, projected, [g], profile)
            s = finish(
                folder,
                {
                    "profile": profile,
                    "shoulders": [dict(g, root_carrier=True)],
                    "arch": ["y", -12],
                },
                joint=True,
            )
            proof = replay(folder, folder)
            self.assertEqual(proof["motion"], "continuous_model")
            branch = s["branches"][0]
            ops = {op["part"]: op for op in proof["finish"]}
            self.assertEqual(ops["pair"]["root_bounds"], branch["root_bounds"])
            mask = set(ops["pair"]["moving_faces"])
            self.assertTrue(branch["connected_strip"])
            self.assertTrue(set(ops["top1"]["moving_faces"]) < mask)
            self.assertFalse(set(ops["top2"]["moving_faces"]) & mask)
            # The projected tip of the third arm lies across the extended
            # line, yet its actual panels must stay out of the lifted pair.
            self.assertGreater(
                np.dot(projected["top2"]["end"][0], branch["normal"]), branch["offset"]
            )
            cp = folder / "candidate.cp"
            cp.write_bytes(cp.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "CP digest"):
                _source(folder)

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


class CornerReturn(unittest.TestCase):
    def test_corner_ownership_and_frame_survive_reflection(self):
        from joint_plan import competing_ends
        from narrow_flap import body_polygon, corner_frame
        from shapely import Polygon

        refs = [[0, 0], [100, 0], [0, 80], [100, 80]]
        for k in range(4):
            top, side = "TB"[k // 2], "LR"[k % 2]
            rows = [
                [n, edge, j / 4, 5, 8]
                for ids, edge in (("abc", top), ("def", side))
                for j, n in enumerate(ids, 1)
            ]
            req = [
                {"tips": list("bc" if k % 2 else "ab")},
                {"tips": list("ef" if k // 2 else "de")},
            ]
            self.assertEqual(competing_ends(rows, req)[0], k)
            self.assertIsNone(competing_ends(rows, req[:1]))
            meta = {"body": [100, 80], "anchors": refs, "corner_return": [k, 16]}
            corners = Polygon(body_polygon(meta))
            self.assertTrue(corners.is_valid)
            self.assertEqual(corners.area, 8000 - 16 * 16 / 2)
            image = [[130 - x, y - 11] for x, y in refs]
            image[k][0] += 16 if k % 2 else -16
            image[k][1] += -16 if k // 2 else 16
            state = {"V": refs, "Vf": image}
            self.assertEqual(corner_frame(state, meta), (130, -11, -1, 1))
            image[k][0] += 1
            with self.assertRaisesRegex(ValueError, "anchor mismatch"):
                corner_frame(state, meta)

    def test_fold_triangle_not_the_overhanging_tip(self):
        from fan_finish import _corner, move

        part = {"roots": [[20, 0], [30, 0]]}
        report = {"projected": {"a": part}, "material": {"body": [100, 80]}}
        with self.assertRaisesRegex(ValueError, "crosses a root"):
            _corner(report, [0, 20])
        op = _corner(report, [0, 10])
        points = np.array(
            [[0, 0], [10, 0], [0, 10], [20, 0], [30, 0], [25, -40]], float
        )
        end, masks, frames, _ = move(points, [[0, 1, 2], [2, 1, 3, 4], [3, 5, 4]], [op])
        np.testing.assert_allclose(end[0], [10, 10])
        np.testing.assert_allclose(end[1:], points[1:])
        self.assertEqual(masks[0].tolist(), [True, False, False])
        self.assertGreater(frames[1][0, 2], 0)

    @unittest.skipUnless(ROOT, "requires Flat-Folder")
    def test_competing_nested_and_adjacent_groups_on_one_sheet(self):
        from joint_plan import propose
        from limb_plan import requests

        rows = [
            ["a", "R", 0.23, 7, 30],
            ["b", "R", 0.56, 10, 22],
            ["c", "R", 0.8, 19, 18],
            ["d", "T", 0.24, 17, 18],
            ["e", "T", 0.47, 12, 25],
            ["f", "T", 0.73, 21, 18],
            ["g", "L", 0.57, 26, 19],
            ["h", "B", 0.68, 11, 21],
        ]
        subject = ["study", "corner", 209, 164, rows]
        b = {
            "subject": subject,
            "branches": [list("ab"), list("def"), list("ef")],
            "arch": ["x", -16],
            "z_gt": [list(pair) for pair in ("ab", "ef", "ed")],
            "profile": {k: [[0, 22], [0.59, -33]] for k, *_ in rows},
        }
        item = next(propose(subject, groups=requests(b)))
        self.assertEqual(item["corner"][0], 1)
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "fold"
            row = make(item, b, path, Path(ROOT), 30, thin=list("abeh"), joint=True)
            self.assertEqual(row["status"], "verified", row.get("reason"))
            self.assertCountEqual(row["completed_groups"], b["branches"])
            self.assertIn("a", row["retained_four"])
            self.assertTrue(row["retained_short"] and row["spine"])
            self.assertLessEqual(row["intermediate_peak"], 51)
            self.assertLessEqual(row["layer_budget"]["thin_peak"], 17)
            order = load(path / "order.json")
            self.assertEqual(order["packet_turns"][0]["kind"], "corner")
            self.assertLess(order["max_distance_error"], 1e-6)
            self.assertEqual(order["motion"], "continuous_model")
            self.assertEqual(order["physical"], "unknown")
