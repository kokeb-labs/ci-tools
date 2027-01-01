#!/usr/bin/env python3
"""Unit tests for release_assets.py: run with `python tools/release_assets/test_release_assets.py`."""

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_assets
import traceability_gate  # noqa: E402


def run(*cmd, cwd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True)


class ReleaseAssets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        env = {"GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
        os.environ.update(env)
        run("git", "init", "-q", "-b", "main", cwd=self.repo)
        run("git", "config", "user.email", "t@example.invalid", cwd=self.repo)
        run("git", "config", "user.name", "t", cwd=self.repo)
        (self.repo / "LICENSE").write_text("MIT License\n\nCopyright\n")
        (self.repo / "driver.yml").write_text("name: demo\nversion: 1.2.0\n")
        (self.repo / "src.cpp").write_text("int x;\n")
        run("git", "add", ".", cwd=self.repo)
        run("git", "commit", "-q", "-m", "init", cwd=self.repo)
        run("git", "tag", "v1.2.0", cwd=self.repo)
        self.fw = Path(self.tmp.name) / "artifacts" / "fw-a"
        self.fw.mkdir(parents=True)
        (self.fw / "demo.bin").write_bytes(b"\x01\x02")
        self.cwd = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def release(self, out):
        return release_assets.main(["--tag", "v1.2.0", "--out", str(out),
                                    "--files", str(self.fw.parent) + "/**/*"])

    def test_writes_archive_sbom_and_sums(self):
        out = Path(self.tmp.name) / "dist"
        self.assertEqual(self.release(out), 0)
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ["SHA256SUMS", "demo-1.2.0.spdx.json", "demo-1.2.0.tar.gz"])
        sums = dict(reversed(line.split("  ")) for line in (out / "SHA256SUMS").read_text().splitlines())
        self.assertEqual(set(sums), {"demo-1.2.0.spdx.json", "demo-1.2.0.tar.gz", "demo.bin"})
        self.assertEqual(sums["demo.bin"], hashlib.sha256(b"\x01\x02").hexdigest())

    def test_sbom_names_the_package_licence_and_files(self):
        out = Path(self.tmp.name) / "dist"
        self.release(out)
        doc = json.loads((out / "demo-1.2.0.spdx.json").read_text())
        self.assertEqual(doc["spdxVersion"], "SPDX-2.3")
        main = doc["packages"][0]
        self.assertEqual((main["name"], main["versionInfo"], main["licenseDeclared"]), ("demo", "1.2.0", "MIT"))
        self.assertEqual(main["checksums"][0]["checksumValue"],
                         hashlib.sha256((out / "demo-1.2.0.tar.gz").read_bytes()).hexdigest())
        algos = {c["algorithm"] for c in doc["files"][0]["checksums"]}
        self.assertEqual(algos, {"SHA1", "SHA256"})

    def test_same_tag_gives_same_bytes(self):
        a, b = Path(self.tmp.name) / "a", Path(self.tmp.name) / "b"
        self.release(a)
        self.release(b)
        self.assertEqual((a / "SHA256SUMS").read_text(), (b / "SHA256SUMS").read_text())

    def test_duplicate_release_file_names_fail(self):
        other = self.fw.parent / "fw-b"
        other.mkdir()
        (other / "demo.bin").write_bytes(b"\x03")
        self.assertEqual(self.release(Path(self.tmp.name) / "dist"), 1)

    def test_firmware_zip_holds_the_flash_set_per_artifact(self):
        import zipfile
        fw = Path(self.tmp.name) / "fw"
        for kind in ("Debug", "Release"):
            b = fw / f"fw-demo-{kind}" / "builds" / "b"
            (b / "bootloader").mkdir(parents=True)
            (b / "bootloader" / "bootloader.bin").write_bytes(kind.encode())
            (b / "app.bin").write_bytes(b"app")
            (b / "app.elf").write_bytes(b"elf")
            (b / "main.o").write_bytes(b"not shipped")
            (b / "flasher_args.json").write_text(json.dumps({
                "flash_files": {"0x0": "bootloader/bootloader.bin", "0x10000": "app.bin"},
                "app": {"file": "app.bin"}}))
        out = Path(self.tmp.name) / "dist"
        self.assertEqual(release_assets.main(["--tag", "v1.2.0", "--out", str(out), "--firmware", str(fw)]), 0)
        for kind in ("Debug", "Release"):
            with zipfile.ZipFile(out / f"fw-demo-{kind}.zip") as z:
                self.assertEqual(sorted(z.namelist()), ["builds/b/app.bin", "builds/b/app.elf",
                                                        "builds/b/bootloader/bootloader.bin",
                                                        "builds/b/flasher_args.json"])
                self.assertEqual(z.read("builds/b/bootloader/bootloader.bin"), kind.encode())
        self.assertIn("fw-demo-Release.zip", (out / "SHA256SUMS").read_text())

    def test_firmware_zip_name_is_the_name_github_stores(self):
        fw = Path(self.tmp.name) / "fw"
        b = fw / "fw-demo-Debug Release" / "builds" / "b"
        b.mkdir(parents=True)
        (b / "app.bin").write_bytes(b"app")
        (b / "flasher_args.json").write_text(json.dumps({"flash_files": {"0x10000": "app.bin"},
                                                         "app": {"file": "app.bin"}}))
        out = Path(self.tmp.name) / "dist"
        self.assertEqual(release_assets.main(["--tag", "v1.2.0", "--out", str(out), "--firmware", str(fw)]), 0)
        self.assertTrue((out / "fw-demo-Debug.Release.zip").is_file())
        self.assertFalse((out / "fw-demo-Debug Release.zip").exists())
        sums = (out / "SHA256SUMS").read_text()
        self.assertIn("  fw-demo-Debug.Release.zip", sums)
        self.assertNotIn(" fw-demo-Debug Release", sums)

    def test_firmware_missing_flash_file_fails(self):
        b = Path(self.tmp.name) / "fw" / "fw-x" / "b"
        b.mkdir(parents=True)
        (b / "flasher_args.json").write_text(json.dumps({"flash_files": {"0x0": "gone.bin"}}))
        with self.assertRaises(SystemExit):
            release_assets.main(["--tag", "v1.2.0", "--out", str(Path(self.tmp.name) / "d"),
                                 "--firmware", str(b.parent.parent)])

    def test_evidence_is_one_zip_per_named_artifact(self):
        evidence = Path(self.tmp.name) / "evidence"
        for name in ("traceability", "misra-report", "not-named"):
            (evidence / name / "sub").mkdir(parents=True)
            (evidence / name / "sub" / "report.json").write_text(name)
        out = Path(self.tmp.name) / "dist"
        args = ["--tag", "v1.2.0", "--out", str(out), "--evidence", str(evidence), "--evidence-names"]
        self.assertEqual(release_assets.main([*args, "traceability misra-report"]), 0)
        zips = ["demo-1.2.0-evidence-misra-report.zip", "demo-1.2.0-evidence-traceability.zip"]
        self.assertEqual(sorted(p.name for p in out.glob("*.zip")), zips)
        with zipfile.ZipFile(out / zips[1]) as zf:
            self.assertEqual(zf.read("sub/report.json"), b"traceability")
        sums, sbom = (out / "SHA256SUMS").read_text(), (out / "demo-1.2.0.spdx.json").read_text()
        for name in zips:
            self.assertIn(name, sums)
            self.assertIn(name, sbom)

    def test_missing_or_empty_evidence_fails(self):
        evidence = Path(self.tmp.name) / "evidence"
        (evidence / "empty").mkdir(parents=True)
        for name in ("empty", "missing"):
            with self.assertRaisesRegex(SystemExit, f"evidence artifact {name}"):
                release_assets.main(["--tag", "v1.2.0", "--out", str(Path(self.tmp.name) / "dist"),
                                     "--evidence", str(evidence), "--evidence-names", name])

    def test_missing_tag_fails(self):
        self.assertEqual(release_assets.main(["--tag", "v9.9.9", "--out", str(Path(self.tmp.name) / "d")]), 1)

    def test_unknown_licence_is_noassertion(self):
        (self.repo / "LICENSE").write_text("Proprietary\n")
        self.assertEqual(release_assets.license_of(self.repo), "NOASSERTION")


class TraceabilityGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "docs/requirements.yml").write_text("schema: kokeb.requirements/1\n")

    def matrix(self, statuses=("approved",), findings=(), commit="abc", name="traceability"):
        folder = self.root / "evidence" / name
        folder.mkdir(parents=True)
        reqs = [{"id": f"REQ-DEMO-{n:03}", "status": s} for n, s in enumerate(statuses, 1)]
        (folder / "verification.json").write_text(json.dumps(
            {"schema": "kokeb.verification/1", "component": "DEMO", "origin": {"Commit": commit},
             "requirements": reqs, "findings": list(findings)}))

    def gate(self, names="traceability"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = traceability_gate.main(["--repo", str(self.root), "--commit", "abc", "--evidence",
                                           str(self.root / "evidence"), "--evidence-names", names,
                                           "--notes", str(self.root / "notes.md")])
        return code, out.getvalue(), (self.root / "notes.md").read_text()

    def test_complete_and_approved_passes_silently(self):
        self.matrix(("approved", "superseded"))
        self.assertEqual(self.gate(), (0, "", ""))

    def test_unapproved_requirements_only_warn_and_are_in_the_notes(self):
        self.matrix(("approved", "proposed"))
        code, log, notes = self.gate()
        self.assertEqual(code, 0, log)
        self.assertIn("::warning::DEMO: 1 of 2 requirements are not approved yet: REQ-DEMO-002", log)
        self.assertIn("## Requirements not yet approved", notes)
        self.assertIn("REQ-DEMO-002", notes)

    def test_any_finding_refuses_the_release(self):
        for rule in ("TRACE-005", "TRACE-007", "TRACE-008", "TRACE-012"):
            with self.subTest(rule):
                self.matrix(findings=[{"rule": rule, "path": "p", "line": 1, "text": "x\n::notice::y"}], name=rule)
                code, log, _ = self.gate(rule)
                self.assertEqual(code, 1)
                self.assertIn(f"::error::{rule}: p:1: x%0A::notice::y", log)

    def test_matrix_of_another_commit_is_refused(self):
        self.matrix(commit="def")
        self.assertEqual(self.gate()[0], 1)

    def test_unreadable_matrix_is_refused(self):
        for name, text in (("a", "not json"), ("b", '{"schema": "kokeb.verification/1"}'), ("c", "[]")):
            with self.subTest(name):
                (self.root / "evidence" / name).mkdir(parents=True)
                (self.root / "evidence" / name / "verification.json").write_text(text)
                self.assertEqual(self.gate(name)[0], 1)

    def test_requirements_without_a_matrix_are_refused(self):
        code, log, _ = self.gate("")
        self.assertEqual(code, 1)
        self.assertIn("no traceability matrix", log)
        self.matrix(name="unnamed")  # only a named artifact counts
        self.assertEqual(self.gate()[0], 1)

    def test_no_requirements_and_no_matrix_passes(self):
        (self.root / "docs/requirements.yml").unlink()
        self.assertEqual(self.gate(""), (0, "", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
