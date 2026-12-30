#!/usr/bin/env python3
"""Unit tests of ru-mutation's listing, operators and report. PyYAML for the equivalents file."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
FIXTURE = os.path.join(REPO, "tests", "fixtures", "mutation")
sys.path.insert(0, HERE)


def jload(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def jdump(obj, path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


def text(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()

import mutate  # noqa: E402


def cli(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, os.path.join(HERE, "mutate.py"), *args], capture_output=True, text=True)


class Operators(unittest.TestCase):
    def test_selftest(self):
        self.assertEqual(cli("selftest").returncode, 0)

    def test_mask_keeps_length_and_lines(self):
        src = '#define A(x) \\\n  ((x) < 1)\nint f() { return 1 /* < */ < 2; }  // a < b\nconst char* s = "a < b";\n'
        m = mutate.mask(src)
        self.assertEqual(len(m), len(src))
        self.assertEqual(m.count("\n"), src.count("\n"))
        ops = [op for line in m.split("\n") for op, *_ in mutate.candidates(line)]
        self.assertEqual(sorted(ops), ["const", "const", "ror-lt"])

    def test_generated_ids_are_stable(self):
        a = mutate.generate(FIXTURE, ["src"])
        b = mutate.generate(FIXTURE, ["src"])
        self.assertEqual([m["id"] for m in a], [m["id"] for m in b])
        self.assertEqual(len({m["id"] for m in a}), len(a))


class Listing(unittest.TestCase):
    def test_catalogue_with_equivalents(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "m.json")
            r = cli("list", "--root", FIXTURE, "--catalogue", "tools/mutants/*.txt", "--paths", "src include",
                    "--equivalents", os.path.join(FIXTURE, "equivalent-mutants.yml"), "--out", out)
            self.assertEqual(r.returncode, 0, r.stdout)
            doc = jload(out)
            self.assertEqual(doc["mode"], "catalogue")
            eq = {m["id"]: m["equivalent"] for m in doc["mutants"] if m["equivalent"]}
            self.assertEqual(list(eq), ["clamp-low-equal"])
            first = next(m for m in doc["mutants"] if m["id"] == "clamp-low")
            self.assertEqual((first["file"], first["line"]), ("src/limits.cpp", 6))

    def test_stale_equivalent_fails(self):
        with tempfile.TemporaryDirectory() as d:
            eq = os.path.join(d, "eq.yml")
            with open(eq, "w") as fh:
                fh.write("gone-mutant: it was removed\n")
            r = cli("list", "--root", FIXTURE, "--paths", "src", "--equivalents", eq, "--out",
                    os.path.join(d, "m.json"))
            self.assertEqual(r.returncode, 1)
            self.assertIn("gone-mutant", r.stdout)

    def test_max_is_a_stable_sample(self):
        with tempfile.TemporaryDirectory() as d:
            ids = []
            for i in range(2):
                out = os.path.join(d, f"m{i}.json")
                cli("list", "--root", FIXTURE, "--mode", "generated", "--paths", "src", "--max", "3", "--out", out)
                ids.append(sorted(m["id"] for m in jload(out)["mutants"]))
            self.assertEqual(len(ids[0]), 3)
            self.assertEqual(ids[0], ids[1])


class Shards(unittest.TestCase):
    def test_every_mutant_runs_once_and_each_file_is_spread(self):
        mutants = [{"id": f"m{i}", "file": f"src/{'ab'[i % 2]}.cpp", "line": i, "equivalent": "x" if i == 7 else ""}
                   for i in range(41)]
        parts = [mutate.shard(mutants, i, 4) for i in range(4)]
        self.assertEqual(sorted(m["id"] for p in parts for m in p), sorted(f"m{i}" for i in range(41) if i != 7))
        for f in ("src/a.cpp", "src/b.cpp"):
            counts = [sum(m["file"] == f for m in p) for p in parts]
            self.assertLessEqual(max(counts) - min(counts), 1, counts)
        self.assertEqual(parts[1], mutate.shard(mutants[::-1], 1, 4))  # the order of the list does not matter


class Report(unittest.TestCase):
    def report(self, statuses: dict[str, str], level: str, threshold: str = "") -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as d:
            mutants = [{"id": k, "file": "src/a.cpp", "line": 1, "column": 1, "operator": "ror-lt", "old": "<",
                        "new": "<=", "what": "w", "equivalent": "", "source": "generated"} for k in statuses]
            jdump({"mode": "generated", "mutants": mutants}, os.path.join(d, "m.json"))
            jdump({"results": [{"id": k, "status": v, "note": ""} for k, v in statuses.items() if v != "missing"]},
                  os.path.join(d, "r.json"))
            gh = os.path.join(d, "out.txt")
            r = cli("report", "--root", d, "--mutants", os.path.join(d, "m.json"), "--results",
                    os.path.join(d, "r.json"), "--level", level, "--threshold", threshold, "--report-dir",
                    os.path.join(d, "rep"), "--github-output", gh)
            mte = jload(os.path.join(d, "rep", "mutation-report.json"))
            self.assertEqual(mte["schemaVersion"], "2")
            return r.returncode, text(gh)

    def test_levels(self):
        four_one = {"a": "killed", "b": "killed", "c": "killed", "d": "killed", "e": "survived"}
        self.assertEqual(self.report(four_one, "standard")[0], 0)  # 80 %
        rc, out = self.report(four_one, "high")
        self.assertEqual(rc, 1)
        self.assertIn("kill_rate=80.0", out)
        self.assertEqual(self.report(four_one, "high", "75")[0], 0)

    def test_compile_errors_are_not_scored_but_missing_fails(self):
        rc, out = self.report({"a": "killed", "b": "compile_error"}, "high")
        self.assertEqual(rc, 0)
        self.assertIn("kill_rate=100.0", out)
        self.assertEqual(self.report({"a": "killed", "b": "missing"}, "standard")[0], 1)
        self.assertEqual(self.report({"a": "killed", "b": "broken"}, "high")[0], 1)


class FirstTests(unittest.TestCase):
    def test_the_longest_prefix_wins(self):
        first = mutate.parse_first_tests("lib/=lib_tests  lib/dma/=dma_tests")
        self.assertEqual(mutate.first_test_of("lib/dma/a.hpp", first), "dma_tests")
        self.assertEqual(mutate.first_test_of("lib/a.hpp", first), "lib_tests")
        self.assertEqual(mutate.first_test_of("src/a.cpp", first), "")
        for bad in ("lib/", "=t", "lib/=", "lib/=a;b"):
            with self.assertRaises(ValueError):
                mutate.parse_first_tests(bad)

    @unittest.skipUnless(shutil.which("cmake") and shutil.which("ninja"), "needs CMake and Ninja")
    def test_the_verdicts_are_those_of_a_full_run(self):
        with tempfile.TemporaryDirectory() as d:
            m = os.path.join(d, "m.json")
            cli("list", "--root", FIXTURE, "--mode", "generated", "--paths", "src", "--out", m)
            doc = jload(m)
            doc["mutants"] = [x for x in doc["mutants"] if x["line"] < 14]  # Clamp() only: Step()'s loop for ever
            jdump(doc, m)
            verdicts = []
            for first in ("", "src/=limits_test"):
                out = os.path.join(d, "r.json")
                r = cli("run", "--root", FIXTURE, "--mutants", m, "--first-tests", first, "--out", out)
                self.assertEqual(r.returncode, 0, r.stdout)
                verdicts.append({x["id"]: x["status"] for x in jload(out)["results"]})
            self.assertEqual(verdicts[0], verdicts[1])
            self.assertIn("survived", verdicts[0].values())
            r = cli("run", "--root", FIXTURE, "--mutants", m, "--first-tests", "src/=limits", "--out", out)
            self.assertEqual(r.returncode, 2, r.stdout)  # a target without a test of its name


class ProcessGroup(unittest.TestCase):
    # A child that would run for a minute, started by a command that prints its pid and then waits or returns.
    CHILD = "import subprocess, sys; print(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])" \
            ".pid, flush=True); "

    def assert_gone(self, pid: int) -> None:
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        self.fail(f"process {pid} is still running")

    def sh(self, code: str, timeout: float) -> tuple[int, str]:
        return mutate.Worker.sh(None, [sys.executable, "-c", self.CHILD + code], timeout=timeout)

    def test_a_timeout_kills_the_children_too(self):
        rc, out = self.sh("import time; time.sleep(60)", 3)
        self.assertEqual(rc, -999)
        self.assert_gone(int(out))

    def test_nothing_outlives_a_command_that_returns(self):
        # The child holds the pipe, so its output is redirected as ctest does for a test.
        code = self.CHILD.replace("time.sleep(60)'])", "time.sleep(60)'], stdout=-3, stderr=-3)")
        rc, out = mutate.Worker.sh(None, [sys.executable, "-c", code], timeout=30)
        self.assertEqual(rc, 0)
        self.assert_gone(int(out))


class ChangedOnly(unittest.TestCase):
    DIFF = (
        "diff --git a/src/limits.cpp b/src/limits.cpp\n--- a/src/limits.cpp\n+++ b/src/limits.cpp\n"
        "@@ -9 +9 @@\n-  if (value > high) {\n+  if (value >= high) {\n"
        "@@ -20,0 +21,2 @@\n+x\n+y\n"
        "diff --git a/old.cpp b/old.cpp\n--- a/old.cpp\n+++ /dev/null\n@@ -1,3 +0,0 @@\n-a\n-b\n-c\n"
        "diff --git a/README.md b/README.md\n--- a/README.md\n+++ b/README.md\n@@ -1,0 +2 @@\n+text\n")

    def list_ids(self, d: str, *extra: str) -> tuple[subprocess.CompletedProcess, dict]:
        out = os.path.join(d, "m.json")
        r = cli("list", "--root", FIXTURE, "--catalogue", "tools/mutants/*.txt", "--paths", "src include", "--mode",
                "both", "--equivalents", os.path.join(FIXTURE, "equivalent-mutants.yml"), *extra, "--out", out)
        return r, (jload(out) if os.path.exists(out) else {})

    def test_parse_diff(self):
        ch = mutate.parse_diff(self.DIFF)
        self.assertEqual(ch["src/limits.cpp"], [(9, 9), (21, 22)])
        self.assertNotIn("old.cpp", ch)  # deleted file
        self.assertEqual(ch["README.md"], [(2, 2)])
        self.assertEqual(mutate.parse_diff("+++ b/a.c\n@@ -3,2 +3,0 @@\n")["a.c"], [])  # a pure deletion adds no line

    def test_lines_scope_keeps_only_touched_mutants(self):
        with tempfile.TemporaryDirectory() as d:
            diff = os.path.join(d, "d.diff")
            with open(diff, "w") as fh:
                fh.write(self.DIFF)
            r, full = self.list_ids(d)
            self.assertEqual(r.returncode, 0, r.stdout)
            r, doc = self.list_ids(d, "--changed-diff", diff)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("changed-only (lines)", r.stdout)
            ids = {m["id"] for m in doc["mutants"]}
            self.assertIn("clamp-high", ids)  # its old text is on line 9
            self.assertNotIn("clamp-low", ids)  # line 6
            self.assertNotIn("max-value", ids)  # another file
            self.assertTrue(all(m["file"] == "src/limits.cpp" and m["line"] in (9, 21, 22) for m in doc["mutants"]
                                if m["source"] == "generated"))
            self.assertLess(len(ids), len(full["mutants"]))
            co = doc["changed_only"]
            self.assertEqual((co["scope"], co["total"], co["kept"]), ("lines", len(full["mutants"]), len(ids)))

    def test_files_scope_keeps_every_mutant_of_a_touched_file(self):
        with tempfile.TemporaryDirectory() as d:
            diff = os.path.join(d, "d.diff")
            with open(diff, "w") as fh:
                fh.write(self.DIFF)
            _, doc = self.list_ids(d, "--changed-diff", diff, "--changed-scope", "files")
            ids = {m["id"] for m in doc["mutants"]}
            self.assertLessEqual({"clamp-low", "clamp-high", "step-limit", "clamp-low-equal"}, ids)
            self.assertNotIn("max-value", ids)

    def test_a_changed_catalogue_entry_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            cat = [f for f in os.listdir(os.path.join(FIXTURE, "tools", "mutants")) if f.endswith(".txt")][0]
            text_ = text(os.path.join(FIXTURE, "tools", "mutants", cat)).splitlines()
            at = next(i for i, ln in enumerate(text_, 1) if ln.startswith("max-value |"))
            diff = os.path.join(d, "d.diff")
            with open(diff, "w") as fh:
                fh.write(f"+++ b/tools/mutants/{cat}\n@@ -{at} +{at + 1} @@\n")
            _, doc = self.list_ids(d, "--changed-diff", diff)
            self.assertEqual([m["id"] for m in doc["mutants"]], ["max-value"])

    def test_stale_equivalent_still_fails_when_cut(self):
        with tempfile.TemporaryDirectory() as d:
            eq = os.path.join(d, "eq.yml")
            with open(eq, "w") as fh:
                fh.write("gone-mutant: it was removed\n")
            diff = os.path.join(d, "d.diff")
            with open(diff, "w") as fh:
                fh.write("+++ b/README.md\n@@ -1 +1 @@\n")
            r = cli("list", "--root", FIXTURE, "--paths", "src", "--equivalents", eq, "--changed-diff", diff, "--out",
                    os.path.join(d, "m.json"))
            self.assertEqual(r.returncode, 1)
            self.assertIn("gone-mutant", r.stdout)

    def test_empty_diff_gives_no_mutant_and_report_passes_with_the_note(self):
        with tempfile.TemporaryDirectory() as d:
            diff = os.path.join(d, "d.diff")
            with open(diff, "w") as fh:
                fh.write("")
            r, doc = self.list_ids(d, "--changed-diff", diff)
            self.assertEqual((r.returncode, doc["mutants"]), (0, []))
            jdump({"results": []}, os.path.join(d, "r.json"))
            rep = cli("report", "--root", d, "--mutants", os.path.join(d, "m.json"), "--results",
                      os.path.join(d, "r.json"), "--report-dir", os.path.join(d, "rep"))
            self.assertEqual(rep.returncode, 0)
            self.assertIn("Changed code only (lines)", rep.stdout)

    def git(self, cwd: str, *args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                        *args], cwd=cwd, check=True, capture_output=True)

    def test_git_diff_against_a_base(self):
        with tempfile.TemporaryDirectory() as d:
            repo = os.path.join(d, "repo")
            shutil.copytree(FIXTURE, repo)
            self.git(repo, "init", "-q", "-b", "main")
            self.git(repo, "add", "-A")
            self.git(repo, "commit", "-q", "-m", "base")
            self.git(repo, "switch", "-q", "-c", "feature")
            path = os.path.join(repo, "src", "limits.cpp")
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src.replace("count = count + 1;", "count = count + 2;"))
            self.git(repo, "commit", "-q", "-am", "change")
            out = os.path.join(d, "m.json")
            r = cli("list", "--root", repo, "--mode", "generated", "--paths", "src include", "--changed-since", "main",
                    "--out", out)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            doc = jload(out)
            self.assertTrue(doc["mutants"])
            self.assertEqual({(m["file"], m["line"]) for m in doc["mutants"]}, {("src/limits.cpp", 19)})
            bad = cli("list", "--root", repo, "--changed-since", "no-such-ref", "--out", os.path.join(d, "x.json"))
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("git diff no-such-ref...HEAD failed", bad.stdout + bad.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
