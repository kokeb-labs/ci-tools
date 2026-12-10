#!/usr/bin/env python3
"""Tests for the `submodule_paths` step of ru-mutation, ru-cmake-matrix, ru-misra and ru-cross-build.

The step is inlined in each workflow (a reusable workflow cannot share a step), so this test
  1. finds every copy and fails if they differ or the input reaches the script other than through the environment,
  2. runs the script with bash against scratch repositories that have two submodules: a good path initialises only
     that submodule, and '..', absolute paths, shell metacharacters and globs are refused before anything is touched.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ("ru-mutation.yml", "ru-cmake-matrix.yml", "ru-misra.yml", "ru-cross-build.yml")
STEP_NAME = "Initialise the listed submodules"


def copies() -> list[tuple[str, dict]]:
    found = []
    for name in WORKFLOWS:
        doc = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
        for job_id, job in doc["jobs"].items():
            for step in job.get("steps", []):
                if step.get("name") == STEP_NAME:
                    found.append((f"{name}:{job_id}", step))
    return found


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "protocol.file.allow=always", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    *args], cwd=cwd, check=True, capture_output=True)


class StepText(unittest.TestCase):
    def test_every_workflow_has_the_step_and_the_copies_match(self):
        found = copies()
        for name in WORKFLOWS:
            self.assertTrue(any(w.startswith(name) for w, _ in found), f"{name} has no '{STEP_NAME}' step")
        scripts = {step["run"] for _, step in found}
        self.assertEqual(len(scripts), 1, "the inlined scripts differ between the workflows")

    def test_update_line_is_hardened(self):
        # git refuses to create a submodule whose path starts with "-", so "--" cannot be killed by a behaviour test;
        # the exact-path check already refuses such words (see test_refused_values), and this pins the update line.
        for where, step in copies():
            lines = [ln.strip() for ln in step["run"].splitlines() if "submodule update" in ln]
            self.assertEqual(lines, ['git -c protocol.allow=never -c protocol.https.allow=always submodule update '
                                     '--init --depth 1 -- "$p"'], where)

    def test_value_only_through_the_environment(self):
        for where, step in copies():
            self.assertEqual(step["env"], {"PATHS": "${{ inputs.submodule_paths }}"}, where)
            self.assertNotIn("${{", step["run"], f"{where}: expression inside the shell script")
            self.assertNotIn("eval", step["run"].split(), where)
            self.assertEqual(step["if"], "${{ inputs.submodule_paths != '' }}", where)


class Behaviour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.script = next(iter(copies()))[1]["run"]
        for name in ("alpha", "beta"):
            repo = base / "src" / name
            repo.mkdir(parents=True)
            git(repo, "init", "-q", "-b", "main")
            for n in (1, 2):  # two commits, so a --depth 1 clone is visibly shallow
                (repo / "f.txt").write_text(f"{name}{n}")
                git(repo, "add", ".")
                git(repo, "commit", "-q", "-m", f"{name}{n}")
        cls.main = base / "main"
        cls.main.mkdir()
        git(cls.main, "init", "-q", "-b", "main")
        for name, path in (("alpha", "third_party/alpha"), ("beta", "third_party/beta")):
            git(cls.main, "submodule", "add", "-q", f"file://{base / 'src' / name}", path)
        git(cls.main, "commit", "-q", "-m", "subs")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def fresh(self) -> Path:
        type(self).count = getattr(type(self), "count", 0) + 1
        work = Path(self.tmp.name) / f"work-{self.count}"
        subprocess.run(["git", "clone", "-q", str(self.main), str(work)], check=True, capture_output=True)
        return work

    def run_step(self, work: Path, paths: str, shell: str = "bash") -> subprocess.CompletedProcess:
        env = {**os.environ, "PATHS": paths, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "protocol.file.allow",
               "GIT_CONFIG_VALUE_0": "always"}
        return subprocess.run([shell, "-c", self.script], cwd=work, env=env, capture_output=True, text=True)

    def has(self, work: Path, name: str) -> bool:
        return (work / "third_party" / name / "f.txt").exists()

    def test_good_path_initialises_only_that_submodule(self):
        work = self.fresh()
        r = self.run_step(work, "third_party/alpha")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.has(work, "alpha"))
        self.assertFalse(self.has(work, "beta"))
        shallow = subprocess.run(["git", "-C", "third_party/alpha", "rev-parse", "--is-shallow-repository"], cwd=work,
                                 capture_output=True, text=True).stdout.strip()
        self.assertEqual(shallow, "true", "the submodule was not cloned with --depth 1")

    def test_empty_and_whitespace_only_values_do_nothing(self):
        for value in ("", "   ", "\n\t \n"):
            with self.subTest(value=value):
                work = self.fresh()
                r = self.run_step(work, value)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertFalse(self.has(work, "alpha"))

    def test_several_words_split_on_spaces_and_newlines(self):
        work = self.fresh()
        r = self.run_step(work, "third_party/alpha \n  third_party/beta")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.has(work, "alpha") and self.has(work, "beta"))

    def test_works_after_submodules_true(self):
        work = self.fresh()
        git(work, "submodule", "update", "--init", "--", "third_party/beta")
        r = self.run_step(work, "third_party/alpha")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.has(work, "alpha") and self.has(work, "beta"))

    def test_refused_values(self):
        bad = {
            "parent directory": "third_party/../third_party/alpha",
            "leading ..": "../outside",
            "bare ..": "..",
            "absolute": "/etc",
            "semicolon": "third_party/alpha;touch pwned",
            "command substitution": "$(touch pwned)",
            "backticks": "`touch pwned`",
            "ampersand": "third_party/alpha&&touch pwned",
            "pipe": "third_party/alpha|cat",
            "quote": "third_party/'alpha",
            "glob": "third_party/*",
            "space-less dollar": "$HOME",
            "good word then bad word": "third_party/alpha ../x",
            "option": "-x",
            "option --recursive": "--recursive",
            "not in .gitmodules": "third_party/gamma",
            "a directory above a submodule": "third_party",
            "prefix of a submodule path": "third_party/alph",
        }
        for label, value in bad.items():
            with self.subTest(label):
                work = self.fresh()
                r = self.run_step(work, value)
                self.assertNotEqual(r.returncode, 0, f"{value!r} was accepted")
                self.assertIn("::error::submodule_paths", r.stdout)
                self.assertFalse(self.has(work, "alpha"), "a word was used although another was refused")
                self.assertFalse((work / "pwned").exists())
                self.assertFalse((Path(self.tmp.name) / "pwned").exists())

    def test_a_dotted_name_is_not_a_parent_reference(self):
        work = self.fresh()
        r = self.run_step(work, "third_party/a..b")
        # Valid by the rules, but not listed in .gitmodules.
        self.assertNotIn("contains '..'", r.stdout)
        self.assertIn("is not a submodule path", r.stdout)

    def test_old_and_new_bash(self):
        shells = [s for s in ("/bin/bash", "/opt/homebrew/bin/bash", "/usr/local/bin/bash", "/usr/bin/bash")
                  if os.path.exists(s)]
        for shell in shells:
            with self.subTest(shell=shell):
                work = self.fresh()
                self.assertEqual(self.run_step(work, "  ", shell).returncode, 0)
                r = self.run_step(work, "third_party/alpha", shell)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(self.has(work, "alpha"))


if __name__ == "__main__":
    sys.exit(unittest.main(verbosity=1))
