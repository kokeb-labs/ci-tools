#!/usr/bin/env python3
"""Unit tests for traceability.py: run with `python tools/traceability/test_traceability.py`.

The fixture (tests/fixtures/traceability) has no finding. Every rule then has at least one test that breaks the
fixture in one way and expects exactly that rule, because the checker's output is evidence.
"""

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import traceability  # noqa: E402

FIXTURE = Path(__file__).resolve().parents[2] / "tests/fixtures/traceability"
YML, CODE, TESTS = "docs/requirements.yml", "src/demo.cpp", "tests/test_demo.cpp"


class TraceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        shutil.copytree(FIXTURE, self.repo)

    def edit(self, name, old, new):
        file = self.repo / name
        text = file.read_text()
        self.assertIn(old, text)
        file.write_text(text.replace(old, new, 1))

    def run_tool(self, command="check", *args):
        """The exit code, the rule of each finding, and everything printed."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = traceability.main([command, "--repo", str(self.repo), "--code", "src", *args])
        return code, re.findall(r"^::(?:error|warning)[^:]*::(TRACE-\d+):", out.getvalue(), re.M), out.getvalue()

    def rules(self, command="check", *args):
        """The distinct rules found after an edit; the pages are written first, so TRACE-010 stays out of the way."""
        self.run_tool("write")
        code, rules, _ = self.run_tool(command, *args)
        self.assertEqual(code, 1 if rules else 0)
        return sorted(set(rules))

    def junit(self, name="gcc", label="gcc"):
        return "--junit", f"{label}={self.repo / 'junit' / (name + '.xml')}"

    def results(self, *junit):
        out = self.repo / "out"
        self.run_tool("write")
        code, rules, _ = self.run_tool("results", *junit, "--out", str(out), "--commit", "abc123")
        self.assertEqual(code, 1 if rules else 0)
        data = json.loads((out / "verification.json").read_text())
        return sorted(set(rules)), data, (out / "verification.md").read_text()

    # --- the good case ---------------------------------------------------------------------------------------------

    def test_the_fixture_has_no_finding_and_its_pages_are_current(self):
        self.assertEqual(self.run_tool("check")[:2], (0, []))

    def test_write_is_stable(self):
        before = (self.repo / "docs/verification.md").read_text()
        self.run_tool("write")
        self.assertEqual((self.repo / "docs/verification.md").read_text(), before)

    # --- TRACE-001: format -----------------------------------------------------------------------------------------

    def test_001_format(self):
        cases = {
            "invalid YAML": ("schema:", "schema: ["),
            "wrong schema": ("kokeb.requirements/1", "kokeb.requirements/9"),
            "repeated key": ("    topic: Port\n", "    topic: Port\n    topic: Other\n"),
            "missing field": ("    topic: Port\n", ""),
            "unknown field": ("    topic: Port\n", "    topic: Port\n    result: pass\n"),
            "version 0": ("version: 2", "version: 0"),
            "version true": ("version: 2", "version: true"),
            "unknown status": ("status: proposed", "status: verified"),
            "safety not a boolean": ("safety: true", "safety: high"),
            "safety without a failure": ("    failure: A wrong value is taken as valid.\n", ""),
            "unknown method": ("verify: [test]", "verify: [bench]"),
            "no method": ("verify: [test]", "verify: []"),
            "analysis without a record": ("verify: [test]", "verify: [test, analysis]"),
            "hardware of an unknown kind": ("    topic: Port\n", "    topic: Port\n    hardware: maybe\n"),
            "hardware none without a reason": ("    topic: Port\n", "    topic: Port\n    hardware: none\n"),
            "empty text": ("text: A failed reading returns the value zero.", "text: ''"),
        }
        for name, (old, new) in cases.items():
            with self.subTest(name):
                shutil.copyfile(FIXTURE / YML, self.repo / YML)
                self.edit(YML, old, new)
                self.assertIn("TRACE-001", self.rules())

    def test_001_missing_file(self):
        (self.repo / YML).unlink()
        self.assertIn("TRACE-001", self.rules())

    def test_001_entry_is_reported_once(self):
        self.edit(YML, "version: 2", "version: 0")
        self.assertEqual(self.rules(), ["TRACE-001"])

    # --- TRACE-002: ids; TRACE-003: approval -----------------------------------------------------------------------

    def test_002_repeated_id(self):
        self.edit(YML, "id: REQ-DEMO-003", "id: REQ-DEMO-002")
        self.assertIn("TRACE-002", self.rules())

    def test_002_id_of_another_component_or_form(self):
        for bad in ("REQ-OTHER-003", "REQ-DEMO-3", "DEMO-003"):
            with self.subTest(bad):
                shutil.copyfile(FIXTURE / YML, self.repo / YML)
                self.edit(YML, "id: REQ-DEMO-003", f"id: {bad}")
                self.assertIn("TRACE-002", self.rules())

    def test_003_approved_needs_a_person_and_a_date(self):
        self.edit(YML, "status: proposed", "status: approved")
        self.assertEqual(self.rules(), ["TRACE-003"])
        self.edit(YML, "by: null", "by: A. Reviewer")
        self.assertEqual(self.rules(), ["TRACE-003"])
        self.edit(YML, "date: null", "date: 2026-01-02")
        self.assertEqual(self.rules(), [])
        self.assertIn("| Approved by a person | 1 of 3 |", (self.repo / "docs/verification.md").read_text())

    # --- TRACE-004 to TRACE-006, TRACE-009: tags -------------------------------------------------------------------

    def test_004_a_tag_must_be_well_formed_and_sit_on_a_test(self):
        cases = {
            "bad id": ("REQ-DEMO-002@2", "REQ-DEMO-2"),
            "version 0": ("REQ-DEMO-002@2", "REQ-DEMO-002@0"),
            "not a comment of its own": ("// Verifies: REQ-DEMO-001\n", "int x;  // Verifies: REQ-DEMO-001\n"),
            "no test below": ("// Verifies: REQ-DEMO-001\n", "// Verifies: REQ-DEMO-001\n\n"),
            "wrong kind": ("// Verifies: REQ-DEMO-001\n", "// Implements: REQ-DEMO-001\n"),
        }
        for name, (old, new) in cases.items():
            with self.subTest(name):
                shutil.copyfile(FIXTURE / TESTS, self.repo / TESTS)
                self.edit(TESTS, old, new)
                self.assertIn("TRACE-004", self.rules())

    def test_a_comment_may_stand_between_the_tag_and_the_test(self):
        self.edit(TESTS, "// Verifies: REQ-DEMO-001\n", "// Verifies: REQ-DEMO-001\n// The edge.\n")
        self.assertEqual(self.rules(), [])

    def test_005_unknown_and_superseded_ids(self):
        self.edit(TESTS, "REQ-DEMO-001,", "REQ-DEMO-009,")
        self.assertEqual(self.rules(), ["TRACE-005"])
        shutil.copyfile(FIXTURE / TESTS, self.repo / TESTS)
        text = (self.repo / YML).read_text()
        (self.repo / YML).write_text(text[::-1].replace("proposed"[::-1], "superseded"[::-1], 1)[::-1])
        self.assertEqual(self.rules(), ["TRACE-005"])

    def test_005_unknown_id_in_the_code(self):
        self.edit(CODE, "REQ-DEMO-001", "REQ-DEMO-001, REQ-DEMO-009")
        self.assertEqual(self.rules(), ["TRACE-005"])

    def test_006_a_new_version_makes_old_tags_fail(self):
        self.edit(YML, "version: 2", "version: 3")
        self.assertEqual(self.rules(), ["TRACE-006"])
        self.edit(TESTS, "REQ-DEMO-002@2", "REQ-DEMO-002@3")
        self.assertEqual(self.rules(), [])

    def test_009_two_tests_with_the_name_of_a_linked_one(self):
        self.edit(TESTS, "No requirement names this one", "A failed reading is zero")
        self.assertEqual(self.rules(), ["TRACE-009"])

    # --- TRACE-007, TRACE-008: every requirement has its tags ------------------------------------------------------

    def test_007_a_requirement_without_a_test(self):
        (self.repo / "tests/compile_fail/no_delay.cpp").write_text("int main() {}\n")
        self.assertEqual(self.rules(), ["TRACE-007"])

    def test_007_a_waiver_lets_it_pass_until_it_expires(self):
        (self.repo / "tests/compile_fail/no_delay.cpp").write_text("int main() {}\n")
        text = (self.repo / YML).read_text()
        waiver = "    waiver: {{reason: No compiler, approved_by: A. Reviewer, expires: {}}}\n"
        (self.repo / YML).write_text(text + waiver.format("2999-01-01"))
        self.assertEqual(self.rules(), [])
        (self.repo / YML).write_text(text + waiver.format("2020-01-01"))
        self.assertEqual(self.rules(), ["TRACE-001"])
        (self.repo / YML).write_text(text + "    waiver: later\n")
        self.assertEqual(self.rules(), ["TRACE-001"])

    def test_007_review_needs_no_test_but_names_its_record(self):
        (self.repo / "tests/compile_fail/no_delay.cpp").write_text("int main() {}\n")
        text = (self.repo / YML).read_text()
        head, _, tail = text.rpartition("verify: [test]")
        (self.repo / YML).write_text(f"{head}verify: [review]\n    evidence: The review of the port{tail}")
        self.assertEqual(self.rules(), [])
        _, data, _ = self.results(*self.junit())
        self.assertEqual(data["requirements"][2]["host"], {"gcc": "review"})  # never "pass"

    def test_008_a_safety_requirement_without_code(self):
        self.edit(CODE, "// Implements: REQ-DEMO-001\n", "")
        self.assertEqual(self.rules(), ["TRACE-008"])

    # --- TRACE-010: generated pages --------------------------------------------------------------------------------

    def test_010_a_hand_edited_page(self):
        for name in ("docs/verification.md", "docs/contract.md"):
            with self.subTest(name):
                self.run_tool("write")
                self.edit(name, "Reading", "Reading: pass")
                self.assertEqual(self.run_tool("check")[:2], (1, ["TRACE-010"]))

    def test_the_contract_is_left_alone_without_the_region(self):
        (self.repo / "docs/contract.md").write_text("# Contract\n")
        self.assertEqual(self.rules(), [])
        self.assertEqual((self.repo / "docs/contract.md").read_text(), "# Contract\n")

    # --- TRACE-011 to TRACE-013: results ---------------------------------------------------------------------------

    def test_results_of_two_compilers(self):
        rules, data, page = self.results(*self.junit(), *self.junit(label="clang"))
        self.assertEqual(rules, [])
        self.assertEqual([r["host"] for r in data["requirements"]], [{"gcc": "pass", "clang": "pass"}] * 3)
        self.assertEqual({r["hardware"] for r in data["requirements"]}, {"not run"})
        self.assertIn("| [REQ-DEMO-001](#req-demo-001) | pass | pass | not run |", page)
        self.assertIn("abc123", page)
        self.assertIn(traceability.STATEMENT, page)

    def test_the_committed_page_holds_no_result(self):
        self.assertNotRegex((self.repo / "docs/verification.md").read_text(), r"\|\s*(pass|fail)\s*\|")

    def test_011_no_results(self):
        self.assertEqual(self.results()[0], ["TRACE-011"])
        self.assertEqual(self.results(*self.junit("missing"))[0], ["TRACE-011"])
        for content in ("not XML", "<testsuite/>"):
            (self.repo / "junit/empty.xml").write_text(content)
            self.assertEqual(self.results(*self.junit("empty"))[0], ["TRACE-011"])

    def test_012_a_linked_test_that_did_not_run(self):
        junit = "junit/gcc.xml"
        cases = {
            "case not printed": ("[ RUN  ] A failed reading is zero\n[  OK  ] A failed reading is zero\n", ""),
            "entry missing": ('name="demo_compile_fail_no_delay"', 'name="demo_other"'),
            "entry not run": ('status="run">\n\t\t<system-out>error', 'status="notrun">\n\t\t<system-out>error'),
        }
        for name, (old, new) in cases.items():
            with self.subTest(name):
                shutil.copyfile(FIXTURE / junit, self.repo / junit)
                self.edit(junit, old, new)
                self.assertEqual(self.results(*self.junit())[0], ["TRACE-012"])

    def test_013_a_linked_test_that_failed(self):
        rules, data, page = self.results(*self.junit("failing"))
        self.assertEqual(rules, ["TRACE-013"])
        self.assertEqual([r["host"]["gcc"] for r in data["requirements"]], ["fail", "fail", "pass"])
        self.assertIn("| [REQ-DEMO-002](#req-demo-002) | fail | not run |", page)

    def test_013_a_program_that_stops_inside_a_test(self):
        self.edit("junit/gcc.xml", "[  OK  ] A failed reading is zero\n", "Segmentation fault\n")
        self.assertEqual(self.results(*self.junit())[0], ["TRACE-013"])

    def test_013_a_failed_entry(self):
        self.edit("junit/gcc.xml", "<system-out>error", '<failure message=""/><system-out>error')
        self.assertEqual(self.results(*self.junit())[0], ["TRACE-013"])

    def test_013_a_case_that_fails_in_one_program_of_two(self):
        self.edit("junit/gcc.xml", "error: missing",
                  "[ RUN  ] A failed reading is zero\n[ FAIL ] A failed reading is zero")
        self.assertEqual(self.results(*self.junit())[0], ["TRACE-013"])

    def test_a_named_ctest_entry(self):
        (self.repo / "tests/version.cpp").write_text("// Verifies: REQ-DEMO-003 [ctest: demo_version]\nint main() {}\n")
        self.assertEqual(self.results(*self.junit())[0], ["TRACE-012"])
        self.edit("junit/gcc.xml", "</testsuite>", '<testcase name="demo_version" status="run"/></testsuite>')
        self.assertEqual(self.results(*self.junit())[0], [])

    # --- report only -----------------------------------------------------------------------------------------------

    def test_report_only_warns_and_passes(self):
        self.edit(CODE, "// Implements: REQ-DEMO-001\n", "")
        self.run_tool("write")
        code, rules, out = self.run_tool("check", "--report-only")
        self.assertEqual((code, rules), (0, ["TRACE-008"]))
        self.assertIn("::warning", out)
        self.assertNotIn("::error", out)

    def test_outputs(self):
        for junit, result in ((self.junit(), "pass"), (self.junit("failing"), "fail"), ((), "not run")):
            file = self.repo / "outputs"
            file.write_text("")
            self.run_tool("results", *junit, "--github-output", str(file))
            values = dict(line.split("=", 1) for line in file.read_text().splitlines())
            self.assertEqual((values["requirements"], values["linked"], values["result"]), ("3", "3", result))

    # --- TRACE-014 and TRACE-015: the bench log --------------------------------------------------------------------

    COMMIT = "abc1234def"
    LOG = ("I (12) boot: noise\r\nBENCH START driver=0.1.0 commit=v0.1.0-3-gabc1234 part=DEMO\r\n"
           "BENCH REQ-DEMO-001 PASS hw 750 mV (within 40)\r\nBENCH REQ-DEMO-002 PASS mcu 0 port calls (0)\r\n"
           "BENCH END pass=2 fail=0 skip=0\r\n")

    def bench(self, log, commit=COMMIT, kinds=("bench", "target")):
        """The rules found, and the hardware column of requirements 001 and 002."""
        shutil.copyfile(FIXTURE / YML, self.repo / YML)
        for number, kind in enumerate(kinds, 1):
            self.edit(YML, f"  - id: REQ-DEMO-00{number}\n", f"  - id: REQ-DEMO-00{number}\n    hardware: '{kind}'\n")
        (self.repo / "bench.log").write_text(log, newline="")
        out = self.repo / "out"
        self.run_tool("write")
        _, rules, _ = self.run_tool("results", *self.junit(), "--bench", str(self.repo / "bench.log"),
                                    "--out", str(out), "--commit", commit)
        data = json.loads((out / "verification.json").read_text())
        return sorted(set(rules)), [r["hardware"] for r in data["requirements"][:2]], (out / "verification.md").read_text()

    def test_a_bench_log_fills_the_hardware_column_and_only_a_measurement_counts(self):
        rules, states, page = self.bench(self.LOG)
        self.assertEqual((rules, states), ([], ["bench: pass", "target: pass"]))
        self.assertRegex(page, r"\| Verified on hardware \| 1 of \d+ \|")
        self.assertTrue((self.repo / "out/bench.log").is_file())

    def test_the_committed_page_shows_the_kind_and_no_result(self):
        self.bench(self.LOG, kinds=("bench", "none: needs a climate chamber"))
        page = (self.repo / "docs/verification.md").read_text()
        self.assertIn("| bench: not run |", page)
        self.assertIn("**Not shown on hardware:** needs a climate chamber", page)
        self.assertRegex(page, r"\| Verified on hardware \| 0 of \d+ \(not run\) \|")

    def test_014_a_log_that_cannot_be_used_gives_no_result(self):
        cases = {
            "another commit": (self.LOG, "fff1234def"),
            "no commit given": (self.LOG, ""),
            "uncommitted changes": (self.LOG.replace("gabc1234", "gabc1234-dirty"), self.COMMIT),
            "cut off": (self.LOG[:self.LOG.index("BENCH END")], self.COMMIT),
            "two runs": (self.LOG * 2, self.COMMIT),
            "a missing line": (self.LOG.replace("BENCH REQ-DEMO-002 PASS mcu 0 port calls (0)\r\n", ""), self.COMMIT),
            "empty": ("", self.COMMIT),
        }
        for name, (log, commit) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.bench(log, commit)[:2], (["TRACE-014"], ["bench: not run", "target: not run"]))

    def test_015_the_log_does_not_show_the_requirement(self):
        fail = self.LOG.replace("001 PASS", "001 FAIL").replace("pass=2 fail=0", "pass=1 fail=1")
        self.assertEqual(self.bench(fail)[:2], (["TRACE-015"], ["bench: fail", "target: pass"]))
        skip = self.LOG.replace("001 PASS", "001 SKIP").replace("pass=2 fail=0 skip=0", "pass=1 fail=0 skip=1")
        self.assertEqual(self.bench(skip)[:2], (["TRACE-015"], ["bench: skipped", "target: pass"]))
        on_target = self.LOG.replace("PASS hw", "PASS mcu")
        self.assertEqual(self.bench(on_target)[:2], (["TRACE-015"], ["bench: not run", "target: pass"]))
        unknown = self.LOG.replace("REQ-DEMO-002", "REQ-DEMO-999")
        self.assertEqual(self.bench(unknown)[:2], (["TRACE-015"], ["bench: pass", "target: not run"]))
        self.assertEqual(self.bench(self.LOG, kinds=("bench", "none: a pure function"))[0], ["TRACE-015"])


if __name__ == "__main__":
    unittest.main()
