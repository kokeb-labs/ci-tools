#!/usr/bin/env python3
"""Known vulnerabilities of the third-party source a repository pins (docs/ru-vulnerabilities.md).

Dependabot reads package manifests (npm, pip, cargo, actions); it does not see C and C++ source that is a submodule or
a copy in the tree. The components are read from two places the repository already has:

* its submodules: the pinned commit of each, except those of the owners in --own;
* vendor.lock (the kb BSP vendor lock), when there is one: every download with a commit, or with a url and a tag.

Each is asked about in OSV (api.osv.dev) by its commit. Only public upstream commits are sent, nothing that names the
repository. A component that cannot be asked about is listed as not scanned, with the reason. OSV holds only a part of
the advisories of Mbed TLS, so for that one the project's own list is read too (--mbedtls-list, kb-core's reader).

Usage: vendored.py [--root DIR] [--own PREFIX]... [--mbedtls-list FILE] --out REPORT.md
Writes `open` (the number of advisories) to GITHUB_OUTPUT. Exit: 0 scanned, 2 the scan itself failed or there is
nothing to scan. Standard library only.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

OSV = "https://api.osv.dev/v1"
SHA = re.compile(r"^[0-9a-f]{40}$")
MBEDTLS = re.compile(r"github\.com[:/]Mbed-TLS/mbedtls(\.git)?/?$", re.I)


class ScanError(Exception):
    """The scan cannot be completed: never reported as "no advisory"."""


def git(root: pathlib.Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if done.returncode:
        raise ScanError(f"git {args[0]}: {done.stderr.strip()}")
    return done.stdout


def submodules(root: pathlib.Path, own: list[str]) -> list[dict]:
    """The submodules of other owners: name, url and pinned commit. A relative url is a repository of ours."""
    if not (root / ".gitmodules").is_file():
        return []
    urls, paths = {}, {}
    for line in git(root, "config", "--file", ".gitmodules", "--list").splitlines():
        m = re.match(r"submodule\.(.+)\.(url|path)=(.*)$", line)
        if m:
            (urls if m.group(2) == "url" else paths)[m.group(1)] = m.group(3)
    out = []
    for key, path in sorted(paths.items(), key=lambda kv: kv[1]):
        url = urls.get(key, "")
        owner = re.sub(r"^(https://|ssh://git@|git@)github\.com[:/]", "", url)
        if url.startswith(".") or any(owner.lower().startswith(o.lower()) for o in own):
            continue
        entry = git(root, "ls-files", "--stage", "--", path).split()
        if len(entry) < 2 or entry[0] != "160000":
            raise ScanError(f".gitmodules names {path}, which is not a submodule in the index")
        out.append({"name": path, "url": url, "version": "", "commit": entry[1]})
    return out


def tag_commit(url: str, tag: str) -> str:
    done = subprocess.run(["git", "ls-remote", "--", url, f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"],
                          capture_output=True, text=True, check=False, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    refs = dict(reversed(line.split("\t")) for line in done.stdout.splitlines())
    found = refs.get(f"refs/tags/{tag}^{{}}") or refs.get(f"refs/tags/{tag}")
    if done.returncode or not found:
        raise ScanError(f"{url} has no tag {tag}, or does not answer")
    return found


def locked(root: pathlib.Path, resolve=tag_commit) -> tuple[list[dict], list[tuple[str, str]]]:
    """(components, not scanned) of vendor.lock."""
    path = root / "vendor.lock"
    if not path.is_file():
        return [], []
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))["downloads"]
        out, skipped = [], []
        for e in entries:
            name, url, commit = f"{e['name']} {e['version']}", e.get("url", ""), e.get("commit", "")
            if not commit and url.startswith("https://github.com/") and e.get("tag"):
                commit = resolve(url, e["tag"])
            if SHA.match(commit):
                out.append({"name": e["name"], "url": url, "version": e["version"], "commit": commit})
            else:
                skipped.append((name, "no commit and no GitHub tag in vendor.lock"))
    except (ValueError, KeyError, TypeError) as exc:
        raise ScanError(f"vendor.lock: {exc!r}") from exc
    return out, skipped


def call(url: str, body: dict | None = None, tries: int = 4) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data, {"Content-Type": "application/json", "User-Agent": "ci-tools-vulns/1"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                return json.load(answer)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            if attempt == tries - 1:
                raise ScanError(f"{url}: {exc}") from exc
            time.sleep(5 * (attempt + 1))
    raise ScanError(url)


def osv(commits: list[str], ask=call) -> dict[str, list[str]]:
    """commit -> advisory ids, every page read."""
    out: dict[str, list[str]] = {c: [] for c in commits}
    queries = [{"commit": c} for c in out]
    while queries:
        batch, queries = queries[:500], queries[500:]
        results = ask(f"{OSV}/querybatch", {"queries": batch}).get("results")
        if not isinstance(results, list) or len(results) != len(batch):
            raise ScanError("OSV answered another number of results than asked")
        for query, result in zip(batch, results):
            out[query["commit"]] += [v["id"] for v in (result or {}).get("vulns", [])]
            if (result or {}).get("next_page_token"):
                queries.append({"commit": query["commit"], "page_token": result["next_page_token"]})
    return out


def advisory(doc: dict) -> dict:
    """What the report says about one OSV record; the CVE is the id when there is one."""
    names = [doc["id"], *doc.get("aliases", [])]
    cve = next((n for n in names if n.startswith("CVE-")), doc["id"])
    severity = str((doc.get("database_specific") or {}).get("severity") or "unrated").lower()
    text = doc.get("summary") or (doc.get("details") or "").strip().split("\n")[0]
    return {"id": cve, "severity": severity, "summary": text, "url": f"https://osv.dev/vulnerability/{doc['id']}"}


def clean(text: str) -> str:
    """Advisory text is other people's: one plain line, no markup, no link, no mention."""
    text = " ".join(re.sub(r"[`<>\[\]|*\\@#]|://", " ", str(text)).split())
    return text if len(text) <= 160 else text[:157].rstrip() + "..."


def scan(components: list[dict], ask=call, mbedtls=None) -> None:
    """Add `advisories` to each component."""
    known = osv([c["commit"] for c in components], ask)
    details = {i: ask(f"{OSV}/vulns/{i}") for i in sorted({i for ids in known.values() for i in ids})}
    for c in components:
        found = {a["id"]: a for a in (advisory(details[i]) for i in known[c["commit"]] if not details[i].get("withdrawn"))}
        if MBEDTLS.search(c["url"]):
            if mbedtls is None or not c["version"]:
                raise ScanError(f"{c['name']}: Mbed TLS needs --mbedtls-list and a version (an entry in vendor.lock)")
            for a in mbedtls(c["version"]):
                found.setdefault(a["id"], a)
        c["advisories"] = [found[k] for k in sorted(found)]


def report(components: list[dict], skipped: list[tuple[str, str]]) -> str:
    """The issue body. Its first line is a marker that changes only when the advisories change."""
    ids = sorted(f"{c['name']}:{a['id']}" for c in components for a in c["advisories"])
    lines = [f"<!-- vulnerabilities: {' '.join(ids)} -->",
             f"{len(ids)} known advisories for {len(components)} pinned third-party components.", ""]
    for c in components:
        lines.append(f"### {c['name']} {c['version'] or c['commit'][:12]}\n")
        lines += [f"- [{clean(a['id'])}]({a['url']}) ({clean(a['severity'])}): {clean(a['summary'])}"
                  for a in c["advisories"]] or ["No known advisory."]
        lines.append("")
    if skipped:
        lines += ["### Not scanned\n", *(f"- {clean(n)}: {why}" for n, why in skipped), ""]
    lines.append("An advisory can depend on the build configuration, which the scan does not know: read each one "
                 "against the configuration, then update the component or write down why it does not apply.")
    text = "\n".join(lines) + "\n"
    # GitHub takes 65536 characters in an issue; the run's log has the whole report.
    return text if len(text) <= 60000 else text[:60000].rsplit("\n", 1)[0] + "\n\nCut here: see the log of the run.\n"


def mbedtls_reader(path: str):
    spec = importlib.util.spec_from_file_location("mbedtls_list", path)
    if not spec or not spec.loader or not os.path.isfile(path):
        raise ScanError(f"{path}: not found")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def read(version: str) -> list[dict]:
        try:
            return module.advisories(module.fetch()[1], version)
        except (module.ListError, module.Unreachable) as exc:
            raise ScanError(f"Mbed TLS advisories: {exc}") from exc
    return read


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Known vulnerabilities of pinned third-party source")
    parser.add_argument("--root", default=".")
    parser.add_argument("--own", action="append", default=[], help="owner prefix whose submodules are not scanned")
    parser.add_argument("--mbedtls-list", help="kb-core's tools/vuln/mbedtls_list.py")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    root = pathlib.Path(args.root)
    try:
        components, skipped = locked(root)
        components += submodules(root, args.own)
        if not components:
            raise ScanError("no third-party submodule and no vendor.lock entry with a commit: nothing to scan")
        scan(components, mbedtls=mbedtls_reader(args.mbedtls_list) if args.mbedtls_list else None)
    except ScanError as exc:
        print(f"::error::vulnerability scan failed: {exc}")
        return 2
    text = report(components, skipped)
    pathlib.Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    count = sum(len(c["advisories"]) for c in components)
    print("\n".join(f"{c['name']}: {a['id']} ({a['severity']})" for c in components for a in c["advisories"]))
    print(text)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"open={count}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
