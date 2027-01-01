#!/usr/bin/env python3
"""Unit tests of ru-vulnerabilities' scanner: scratch repositories and a fake OSV, no network."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import vendored  # noqa: E402

A, B, C = "a" * 40, "b" * 40, "c" * 40


def fake(found: dict, docs: dict | None = None):
    """An OSV that knows `found` (commit -> ids); the first answer of a commit holds one id and a page token."""
    def ask(url: str, body: dict | None = None) -> dict:
        if body is None:
            name = url.rsplit("/", 1)[-1]
            return {"id": name, **(docs or {}).get(name, {})}
        results = []
        for q in body["queries"]:
            ids, page = found.get(q["commit"], []), int(q.get("page_token", 0))
            r = {"vulns": [{"id": i} for i in ids[page:page + 1]]} if ids else {}
            if page + 1 < len(ids):
                r["next_page_token"] = str(page + 1)
            results.append(r)
        return {"results": results}
    return ask


class Components(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def module(self, path: str, url: str, commit: str | None):
        with open(self.root / ".gitmodules", "a", encoding="utf-8") as fh:
            fh.write(f'[submodule "{path}"]\n\tpath = {path}\n\turl = {url}\n')
        if commit:
            vendored.git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{commit},{path}")

    def test_submodules_of_others_only(self):
        self.module("third_party/tinyusb", "https://github.com/hathach/tinyusb.git", A)
        self.module("third_party/kb-core", "https://github.com/kokeb-labs-platform/kb-core.git", B)
        self.module("platform", "../board-platform", C)
        got = vendored.submodules(self.root, ["kokeb-labs"])
        self.assertEqual([(c["name"], c["commit"]) for c in got], [("third_party/tinyusb", A)])

    def test_gitmodules_entry_without_a_pin_fails(self):
        self.module("third_party/x", "https://github.com/x/x", None)
        with self.assertRaises(vendored.ScanError):
            vendored.submodules(self.root, [])

    def lock(self, *downloads: dict):
        (self.root / "vendor.lock").write_text(json.dumps({"schema": 1, "downloads": downloads}), encoding="utf-8")

    def test_vendor_lock_commit_tag_and_neither(self):
        self.lock({"name": "a", "version": "1", "url": "https://github.com/a/a", "commit": A},
                  {"name": "b", "version": "2", "url": "https://github.com/b/b", "tag": "v2"},
                  {"name": "cubemx", "version": "6", "sha256": "0" * 64})
        got, skipped = vendored.locked(self.root, resolve=lambda url, tag: B)
        self.assertEqual([c["commit"] for c in got], [A, B])
        self.assertEqual([n for n, _ in skipped], ["cubemx 6"])

    def test_broken_lock_fails(self):
        (self.root / "vendor.lock").write_text("{}", encoding="utf-8")
        with self.assertRaises(vendored.ScanError):
            vendored.locked(self.root)

    def test_nothing_to_scan_is_a_failure(self):
        self.assertEqual(vendored.main(["--root", str(self.root), "--out", str(self.root / "r.md")]), 2)


class Scan(unittest.TestCase):
    def comp(self, **more) -> dict:
        return {"name": "x", "url": "https://github.com/x/x", "version": "1.0", "commit": A, **more}

    def test_pages_aliases_and_withdrawn(self):
        c = self.comp()
        vendored.scan([c], fake({A: ["GHSA-1", "OSV-2", "OSV-3"]},
                                {"GHSA-1": {"aliases": ["CVE-2026-1"], "database_specific": {"severity": "HIGH"}},
                                 "OSV-3": {"withdrawn": "2026-01-01T00:00:00Z"}}))
        self.assertEqual([(a["id"], a["severity"]) for a in c["advisories"]], [("CVE-2026-1", "high"), ("OSV-2", "unrated")])

    def test_short_answer_fails(self):
        with self.assertRaises(vendored.ScanError):
            vendored.scan([self.comp()], lambda url, body=None: {"results": []})

    def test_mbedtls_reads_the_projects_list(self):
        c = self.comp(url="https://github.com/Mbed-TLS/mbedtls", version="3.6.8")
        own = [{"id": "CVE-2026-9", "severity": "low", "summary": "s", "url": "u"}]
        vendored.scan([c], fake({}), mbedtls=lambda v: own if v == "3.6.8" else [])
        self.assertEqual([a["id"] for a in c["advisories"]], ["CVE-2026-9"])

    def test_mbedtls_without_its_list_fails(self):
        with self.assertRaises(vendored.ScanError):
            vendored.scan([self.comp(url="https://github.com/Mbed-TLS/mbedtls.git")], fake({}))

    def test_report_marker_and_foreign_text(self):
        c = self.comp(advisories=[{"id": "CVE-2026-1", "severity": "high", "url": "https://osv.dev/x",
                                   "summary": "a <b> [link](http://e) @someone\n# title"}])
        text = vendored.report([c], [("tool 1", "no commit")])
        self.assertEqual(text.splitlines()[0], "<!-- vulnerabilities: x:CVE-2026-1 -->")
        self.assertIn("a b link (http e) someone title", text)
        self.assertIn("- tool 1: no commit", text)


if __name__ == "__main__":
    unittest.main()
