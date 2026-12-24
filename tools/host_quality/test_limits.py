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


if __name__ == "__main__":
    unittest.main()
