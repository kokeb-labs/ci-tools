#!/usr/bin/env python3
"""Tests for ru-host-quality's limit handling: runs the workflow's own "Resolve the limits" step and the floor
comparison of its "Measure" step with bash. A limit the checks cannot read must fail the job, never be skipped.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ru-host-quality.yml"
STEPS = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["gates"]["steps"]
RESOLVE = next(s["run"] for s in STEPS if s.get("id") == "l")
MEASURE = next(s["run"] for s in STEPS if s.get("id") == "gcovr")
# From the helper that compares with a floor to the end of the step.
FLOORS = MEASURE[MEASURE.index("fail=0\n"):]
INPUTS = ("CCN", "LENGTH", "PARAMS", "LINE", "BRANCH", "CONDITION", "FUZZ_SECONDS")


def bash(script: str, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", script], env={"PATH": os.environ["PATH"], **env},
                          capture_output=True, text=True)


def resolve(level: str = "high", **overrides: str) -> subprocess.CompletedProcess:
    with tempfile.NamedTemporaryFile() as out:
        env = {"LEVEL": level, "GITHUB_OUTPUT": out.name, **dict.fromkeys(INPUTS, ""), **overrides}
        return bash(RESOLVE, env)


def floors(measured: str, floor: str) -> int:
    env = {"line": "100.0", "branch": "100.0", "condition": measured, "LINE": "0", "BRANCH": "0",
           "CONDITION": floor, "ENFORCE": "true"}
    return bash(FLOORS, env).returncode


class Limits(unittest.TestCase):
    def test_level_defaults(self):
        for level in ("standard", "high", "safety"):
            self.assertEqual(resolve(level).returncode, 0, level)

    def test_accepted_overrides(self):
        for name, value in (("CONDITION", "96"), ("CONDITION", "96.1"), ("CONDITION", "off"),
                            ("CONDITION", "report"), ("LINE", "85.5"), ("BRANCH", "100"), ("CCN", "12")):
            r = resolve(**{name: value})
            self.assertEqual(r.returncode, 0, (name, value, r.stdout))
            self.assertIn(f"={value}\n", r.stdout)

    def test_unreadable_overrides_fail(self):
        for name, value in (("CONDITION", "96%"), ("CONDITION", "96,1"), ("CONDITION", "100.1"),
                            ("LINE", "85%"), ("LINE", "off"), ("BRANCH", " 75"), ("BRANCH", "75\n1"),
                            ("CCN", "15.5"), ("LENGTH", "sixty"), ("PARAMS", "-1"), ("FUZZ_SECONDS", "0")):
            r = resolve(**{name: value})
            self.assertEqual(r.returncode, 1, (name, value, r.stdout))
            self.assertIn("::error::", r.stdout)

    def test_decimal_condition_floor_is_enforced(self):
        self.assertEqual(floors("96.0", "96.1"), 1)
        self.assertEqual(floors("96.1", "96.1"), 0)

    def test_condition_off_and_report_do_not_gate(self):
        self.assertEqual(floors("10.0", "off"), 0)
        self.assertEqual(floors("10.0", "report"), 0)


FUZZ_STEP = next(s["run"] for s in yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["fuzz"]["steps"]
                 if s.get("name") == "Fuzz").replace("${{ inputs.level }}", "high")


class FuzzStep(unittest.TestCase):
    def test_every_target_runs_and_a_failure_names_its_own_log(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            targets = []
            for name, code in (("fuzz_a", 0), ("fuzz_b", 77), ("fuzz_c", 0)):
                target = root / name
                # Each target waits for all three to have started, which only happens when they run side by side.
                target.write_text(f"#!/bin/sh\ntouch started-{name}\n"
                                  "for _ in $(seq 100); do [ $(ls started-* | wc -l) -eq 3 ] && break; sleep 0.1; done\n"
                                  "[ $(ls started-* | wc -l) -eq 3 ] || { echo alone; exit 1; }\n"
                                  f"echo 'output of {name}'\n"
                                  f"echo 'stat::number_of_executed_units: 5'\nexit {code}\n", encoding="utf-8")
                target.chmod(0o755)
                targets.append(f"./{name}\n")
            (root / "fuzz-targets.txt").write_text("".join(targets), encoding="utf-8")
            summary = root / "summary.md"
            (root / "nproc").write_text("#!/bin/sh\necho 3\n", encoding="utf-8")  # a runner with three cores
            (root / "nproc").chmod(0o755)
            r = subprocess.run(["bash", "-c", FUZZ_STEP], cwd=d, capture_output=True, text=True,
                               env={"PATH": f"{d}:{os.environ['PATH']}", "SOURCE_DIR": ".", "SECONDS_PER_TARGET": "1",
                                    "GITHUB_STEP_SUMMARY": str(summary)})
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("::error::fuzz_b found a failing input", r.stdout)
            self.assertIn("output of fuzz_b", r.stdout)
            self.assertNotIn("output of fuzz_a", r.stdout)
            rows = [line for line in summary.read_text(encoding="utf-8").splitlines() if line.startswith("| `")]
            self.assertEqual([(row.split("`")[1], "fail" in row) for row in rows],
                             [("fuzz_a", False), ("fuzz_b", True), ("fuzz_c", False)])
            self.assertIn("output of fuzz_c", (root / "fuzz-crashes" / "fuzz_c.log").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
