#!/usr/bin/env python3
"""Tests for clang_tidy.py and for the steps of ru-host-ci and ru-cpp-lint that use it, with the real clang-tidy 20
and clang-format on the PATH. A file that was not analysed must fail the job; it must never pass as "0 findings".
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

import clang_tidy

ROOT = Path(__file__).resolve().parents[2]
CLEAN = "int Twice(int value) {\n  return 2 * value;\n}\n"
NO_BRACES = "int Sign(int value) {\n  if (value < 0)\n    return -1;\n  return 1;\n}\n"
GOOD = "Checks: '-*,readability-braces-around-statements'\n"
UNKNOWN_KEY = GOOD + "NoSuchKey: 'x'\n"


def step(workflow: str, step_id: str) -> str:
    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8"))["jobs"]
    return next(s["run"] for job in jobs.values() for s in job["steps"] if s.get("id") == step_id)


class Project(unittest.TestCase):
    """A scratch repository with one source file, its compile database and a clang-tidy configuration."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name).resolve()
        for tools in (".ru-host-ci", ".ru-cpp-lint"):
            (self.dir / tools / "ci-tools" / "tools").mkdir(parents=True)
            shutil.copytree(ROOT / "tools" / "cpp_lint", self.dir / tools / "ci-tools" / "tools" / "cpp_lint")
        (self.dir / "build").mkdir()
        self.write("a.cpp", CLEAN)
        self.write("tidy.yml", GOOD)
        self.compile_flags()

    def write(self, name: str, text: str):
        (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
        (self.dir / name).write_text(text, encoding="utf-8")

    def compile_flags(self, *flags: str):
        entry = {"directory": str(self.dir), "file": "a.cpp", "arguments": ["c++", "-std=c++20", *flags, "-c", "a.cpp"]}
        self.write("build/compile_commands.json", json.dumps([entry]))

    def bash(self, script: str, **env: str) -> subprocess.CompletedProcess:
        self.write("output.txt", "")
        env = {"PATH": os.environ["PATH"], "RUNNER_TEMP": str(self.dir), "GITHUB_OUTPUT": str(self.dir / "output.txt"),
               **env}
        return subprocess.run(["bash", "-c", script], cwd=self.dir, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)

    def findings(self) -> str:
        lines = (self.dir / "output.txt").read_text(encoding="utf-8").splitlines()
        return next((line.split("=")[1] for line in lines if line.startswith("findings=")), "")


class HostCi(Project):
    """ru-host-ci's clang-tidy step."""

    def tidy(self, config: str = "tidy.yml", exclude: str = "") -> subprocess.CompletedProcess:
        self.write("report/analysed-files.txt", "a.cpp\n")
        return self.bash(step("ru-host-ci.yml", "tidy"), BUILD_DIR="build", REPORT_DIR="report", TIDY_CONFIG=config,
                         EXCLUDE_PATHS=exclude)

    def assert_not_analysed(self, done: subprocess.CompletedProcess, reason: str):
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn("title=clang-tidy did not analyse this file::" + reason, done.stdout)

    def test_clean_file_passes(self):
        done = self.tidy()
        self.assertEqual((done.returncode, self.findings()), (0, "0"), done.stdout)

    def test_finding_is_counted(self):
        self.write("a.cpp", NO_BRACES)
        done = self.tidy()
        self.assertEqual((done.returncode, self.findings()), (0, "1"), done.stdout)
        self.assertIn("::warning file=a.cpp,line=2,", done.stdout)

    def test_finding_promoted_to_an_error_is_a_finding(self):
        self.write("tidy.yml", GOOD + "WarningsAsErrors: '*'\n")
        self.write("a.cpp", NO_BRACES)
        done = self.tidy()
        self.assertEqual((done.returncode, self.findings()), (0, "1"), done.stdout)

    def test_unknown_key_in_the_given_configuration_fails(self):
        self.write("tidy.yml", UNKNOWN_KEY)
        self.assert_not_analysed(self.tidy(), "clang-tidy rejected its configuration: tidy.yml:2:1: error: unknown key")

    def test_unknown_key_in_a_looked_up_configuration_fails(self):
        self.write(".clang-tidy", UNKNOWN_KEY)  # clang-tidy itself exits 0 here
        self.assert_not_analysed(self.tidy(config=""), "clang-tidy rejected its configuration:")

    def test_configuration_without_checks_fails(self):
        self.write("tidy.yml", "Checks: '-*,no-such-check'\n")
        self.assert_not_analysed(self.tidy(), "clang-tidy failed: Error: no checks enabled")

    def test_compile_error_is_a_finding(self):
        self.write("a.cpp", '#include "missing.hpp"\n')
        done = self.tidy()
        self.assertEqual((done.returncode, self.findings()), (0, "1"), done.stdout)
        self.assertIn("[clang-diagnostic-error]", (self.dir / "report/clang-tidy-report.txt").read_text())

    def test_compile_error_in_an_excluded_header_fails(self):
        self.write("a.cpp", '#include "third_party/broken.hpp"\n')
        self.write("third_party/broken.hpp", "int broken(\n")
        self.assert_not_analysed(self.tidy(exclude="^third_party/"), "it does not compile: third_party/broken.hpp:")

    def test_gcc_options_and_werror_of_the_build_do_not_matter(self):
        self.compile_flags("-Wduplicated-cond", "-Wall", "-Wunused-variable", "-Werror")
        self.write("a.cpp", "void Nothing() {\n  int unused = 0;\n}\n")
        done = self.tidy()
        self.assertEqual((done.returncode, self.findings()), (0, "0"), done.stdout)


class CppLint(Project):
    """ru-cpp-lint's clang-format and clang-tidy step: the same rules, whatever fail_on_findings says."""

    def lint(self, tidy: str = GOOD, fmt: str = "BasedOnStyle: Google\n", file: str = "a.cpp",
             database: str = "build") -> subprocess.CompletedProcess:
        self.write(".clang-tidy", tidy)
        self.write(".clang-format", fmt)
        self.write("lint-files.txt", file + "\n")
        return self.bash(step("ru-cpp-lint.yml", "lint"), TIDY_CHECKS="", DATABASE=database, ANNOTATE="true",
                         SUMMARY="false")

    def test_clean_file_passes(self):
        self.write("a.cpp", "int Twice(int value) { return 2 * value; }\n")
        done = self.lint()
        self.assertEqual((done.returncode, self.findings()), (0, "0"), done.stdout)

    def test_finding_is_counted(self):
        self.write("a.cpp", NO_BRACES)
        done = self.lint(fmt="DisableFormat: true\n")
        self.assertEqual((done.returncode, self.findings()), (0, "1"), done.stdout)

    def test_header_and_c_file_are_analysed_without_a_database(self):
        for file, text in (("a.h", "template <class T>\n" + NO_BRACES), ("a.c", NO_BRACES)):
            with self.subTest(file):
                self.write(file, text)
                done = self.lint(fmt="DisableFormat: true\n", file=file, database="")
                self.assertEqual((done.returncode, self.findings()), (0, "1"), done.stdout)

    def test_rejected_tidy_configuration_fails(self):
        done = self.lint(tidy=UNKNOWN_KEY)
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn("clang-tidy did not analyse 1 of 1 file(s)", done.stdout)

    def test_rejected_format_configuration_fails(self):
        done = self.lint(fmt="NoSuchKey: 1\n")
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn("title=clang-format did not check this file::", done.stdout)


class Judge(unittest.TestCase):
    """What cannot be provoked with a real clang-tidy."""

    def test_crash_fails_even_after_a_finding(self):
        result = clang_tidy.judge(-11, "a.cpp:1:1: warning: text [some-check]\n")
        self.assertEqual(result.not_analysed, "clang-tidy stopped with exit status -11")


if __name__ == "__main__":
    unittest.main()
