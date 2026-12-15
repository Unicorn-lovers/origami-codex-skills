"""Exercise the protocol with disposable local programs, never model results."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from controlled_trial import ARMS, compare

TASK = {"id": "sample", "outline": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}
HALF = {"a": [0.5, 0], "b": [0.5, 1], "p": [1, 1]}


@unittest.skipUnless(os.name == "posix", "executable fixtures use a shebang")
class TestControlled(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()

    def fixture(self, name, code):
        exe = self.folder / name
        exe.write_text(f"#!{sys.executable}\nimport sys, json\n" + code + "\n")
        exe.chmod(0o700)
        return exe

    def test_fixed_frame_and_balanced_trials(self):
        p = self.fixture(
            "name with spaces",
            f"""request=json.load(sys.stdin)
assert set(request)=={{'target','trial','seconds'}}
assert request['target']['id']=='sample' and request['seconds']==5
assert 1 <= request['trial'] <= 2
print(json.dumps({{'steps':[{HALF!r}]}}))""",
        )
        opposite = {**HALF, "p": [0, 1]}
        q = self.fixture("other", f"print(json.dumps({{'steps':[{opposite!r}]}}))")
        data = compare([TASK], {"A": p, "B": q, "C": p, "D": p}, trials=2, seconds=5)
        json.dumps(data, allow_nan=False)
        self.assertEqual(data["identical_executables"], [["A", "C", "D"]])
        self.assertEqual(data["complete_blocks"], 2)
        self.assertEqual(data["summary"]["A"]["local_pass_per_attempt"], 1.0)
        self.assertEqual(
            data["mean_iou_paired"], {"A": 1.0, "B": 0.0, "C": 1.0, "D": 1.0}
        )
        self.assertEqual([r["arm"] for r in data["records"]], list("ABCDBCDA"))
        for trial in (1, 2):
            self.assertEqual(
                len(
                    {
                        r["request_sha256"]
                        for r in data["records"]
                        if r["trial"] == trial
                    }
                ),
                1,
            )

    def test_missing_and_invalid(self):
        cases = {
            "timeout": "import time; time.sleep(10)",
            "missing": "pass",
            "malformed": f"print(json.dumps({{'steps':[{HALF!r}],'iou':1}}))",
            "invalid_sequence": "print(json.dumps({'steps':[{}]}))",
        }
        paths = {
            arm: self.fixture(arm, code) for arm, code in zip(ARMS, cases.values())
        }
        data = compare([TASK], paths, trials=1, seconds=1.2)
        self.assertEqual([r["status"] for r in data["records"]], list(cases))
        self.assertEqual(data["complete_blocks"], 0)
        self.assertIsNone(data["mean_iou_paired"]["C"])
        self.assertTrue(
            all(
                s["attempts"] == 1 and s["mean_iou_scored"] is None
                for s in data["summary"].values()
            )
        )

    def test_bad_inputs_never_run(self):
        marker = self.folder / "called"
        agents = dict.fromkeys(
            ARMS, self.fixture("task", f"open({str(marker)!r},'w').close()")
        )
        for targets in (
            [],
            [TASK, TASK],
            [TASK, {"id": "again", "outline": list(reversed(TASK["outline"]))}],
            [{**TASK, "steps": []}],
            [{"id": "x", "outline": [[0, 0], [1, 1], [0, 1], [1, 0]]}],
        ):
            with self.assertRaises(ValueError):
                compare(targets, agents, trials=1, seconds=1)
        for kwargs in (
            {"trials": 0, "seconds": 1},
            {"trials": 1, "seconds": float("inf")},
        ):
            with self.assertRaises(ValueError):
                compare([TASK], agents, **kwargs)
        with self.assertRaises(ValueError):
            compare([TASK], {**agents, "D": "relative"}, trials=1, seconds=1)
        self.assertFalse(marker.exists())

    def test_cli_keep_existing_report(self):
        target = self.folder / "tasks.json"
        out = self.folder / "result.json"
        target.write_text(json.dumps([TASK]))
        exe = self.fixture("bad", "sys.exit(2)")
        cmd = [
            sys.executable,
            str(ROOT / "scripts/controlled_trial.py"),
            str(target),
            "--out",
            str(out),
            "--seconds",
            "5",
            "--trials",
            "1",
        ]
        for arm in ARMS:
            cmd.extend(["--" + arm, str(exe)])
        subprocess.run(cmd, check=True)
        original = out.read_bytes()
        self.assertTrue(
            all(r["status"] == "process_error" for r in json.loads(original)["records"])
        )
        self.assertNotEqual(
            subprocess.run(cmd, capture_output=True, check=False).returncode, 0
        )
        self.assertEqual(out.read_bytes(), original)
