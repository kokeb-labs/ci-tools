#!/usr/bin/env python3
"""Run clang-tidy on a list of files and tell findings apart from files it did not analyse. Standard library only.

  clang_tidy.py --files LIST --report FILE -p BUILD_DIR [--config-file FILE] [--exclude REGEX]

Used by ru-host-ci (this command) and ru-cpp-lint (it imports run()). Run it from the repository root. It prints each
finding as an annotation, writes clang-tidy's full output to --report and the count to $GITHUB_OUTPUT (findings=N).

clang-tidy's exit status alone cannot be trusted: it is 0 after rejecting a .clang-tidy it looked up itself (it then
runs with its default checks), and 1 both for a file it could not read and for a warning promoted to an error. A file
counts as not analysed when

  - clang-tidy rejected a configuration file, or
  - it exited non-zero and no reported finding explains why: no checks enabled, a crash, or a compile error in a file
    whose findings are not reported.

A compile error in the project's own code stays a finding (clang-diagnostic-error).
Exit status: 0 when every file was analysed, whatever the findings; 1 when one was not.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import re
import subprocess
import sys
from typing import NamedTuple

DIAGNOSTIC = re.compile(r"^(?P<file>[^:\s][^:]*):(?P<line>\d+):(?P<col>\d+): (?P<sev>warning|error): (?P<msg>.*) "
                        r"\[(?P<check>[A-Za-z0-9_.,-]+)\]$")
REJECTED = re.compile(r"^(Error parsing .*|Error: invalid configuration specified\.)$", re.M)
COMPILE_ERROR = "clang-diagnostic-error"
# The compile database may come from GCC with -Werror: its GCC-only warning options and the compiler's own warnings
# are the build's business and must not turn into clang errors.
BUILD_WARNINGS_OFF = ["--extra-arg=-Wno-unknown-warning-option", "--extra-arg=-Wno-error"]


class Finding(NamedTuple):
    path: str
    line: int
    col: int
    severity: str
    message: str
    check: str


class Result(NamedTuple):
    findings: list[Finding]
    not_analysed: str  # why, empty when the file was analysed
    output: str


def relative(path: str) -> str | None:
    """path relative to the current directory with forward slashes, or None when it is outside."""
    rel = os.path.relpath(path)
    return None if rel.startswith("..") else rel.replace(os.sep, "/")


def judge(returncode: int, output: str, exclude: re.Pattern | None = None) -> Result:
    """The findings in one file's clang-tidy output, and whether clang-tidy analysed the file."""
    findings, dropped = [], []
    for match in filter(None, map(DIAGNOSTIC.match, output.splitlines())):
        path, check = relative(match["file"]), match["check"]
        item = Finding(path or match["file"], int(match["line"]), int(match["col"]), match["sev"], match["msg"], check)
        # Compiler warnings that clang-tidy echoes are not its findings; compile errors are.
        echoed = check.startswith("clang-diagnostic-") and check != COMPILE_ERROR
        ours = path is not None and not (exclude and exclude.search(path))
        (findings if ours and not echoed else dropped).append(item)

    rejected = REJECTED.search(output)
    errors = [f for f in findings + dropped if f.severity == "error"]
    unseen = next((f for f in dropped if f.check == COMPILE_ERROR), None)
    reason = ""
    if rejected:
        detail = next((line for line in output.splitlines() if ": error: " in line), rejected[0])
        reason = f"clang-tidy rejected its configuration: {detail}"
    elif returncode not in (0, 1):
        reason = f"clang-tidy stopped with exit status {returncode}"
    elif unseen:
        reason = f"it does not compile: {unseen.path}:{unseen.line}: {unseen.message}"
    elif returncode != 0 and not errors:
        detail = next((line for line in output.splitlines() if "error:" in line.lower()), "no message")
        reason = f"clang-tidy failed: {detail}"
    return Result(sorted(set(findings)), reason, output)


def compiler_options(file: str, build_dir: str) -> list[str]:
    """How clang-tidy compiles file: from the compile database, or as C++20 (C for a .c file) without one."""
    if build_dir:
        return ["-p", build_dir, file]
    return [file, "--"] + ([] if file.endswith(".c") else ["-xc++", "-std=c++20"])


def run(files: list[str], options: list[str], build_dir: str, exclude: re.Pattern | None = None) -> dict[str, Result]:
    """Run clang-tidy on each file, in parallel. An empty build_dir: there is no compile database."""
    def one(file: str) -> Result:
        done = subprocess.run(["clang-tidy", "--quiet", *BUILD_WARNINGS_OFF, *options,
                               *compiler_options(file, build_dir)],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        return judge(done.returncode, done.stdout, exclude)

    with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        return dict(zip(files, pool.map(one, files)))


def report_not_analysed(results: dict[str, Result]) -> int:
    """One annotation per file that was not analysed; their number."""
    missed = {file: r.not_analysed for file, r in results.items() if r.not_analysed}
    for file, reason in missed.items():
        print(f"::error file={file},title=clang-tidy did not analyse this file::{reason}")
    if missed:
        print(f"::error::clang-tidy did not analyse {len(missed)} of {len(results)} file(s): the result says nothing "
              "about them")
    return len(missed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--files", required=True, help="text file with one path per line")
    parser.add_argument("--report", required=True, help="where clang-tidy's full output goes")
    parser.add_argument("-p", dest="build_dir", required=True, help="directory with compile_commands.json")
    parser.add_argument("--config-file", help="the .clang-tidy to use; default: clang-tidy's own lookup")
    parser.add_argument("--exclude", help="drop findings in paths that match this regular expression")
    args = parser.parse_args()

    with open(args.files, encoding="utf-8") as handle:
        files = handle.read().split("\n")
    files = [f for f in files if f]
    options = [f"--config-file={args.config_file}"] if args.config_file else []
    print(f"clang-tidy on {len(files)} file(s)")
    results = run(files, options, args.build_dir, re.compile(args.exclude) if args.exclude else None)

    with open(args.report, "w", encoding="utf-8") as handle:
        handle.write("".join(r.output for r in results.values()))
    findings = sorted({f for r in results.values() for f in r.findings})
    for f in findings:
        print(f"::{f.severity} file={f.path},line={f.line},col={f.col},title=clang-tidy {f.check}::{f.message}")
    print(f"[clang-tidy] {len(findings)} finding(s), full output in the report artifact")
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as handle:
            handle.write(f"findings={len(findings)}\n")
    return 1 if report_not_analysed(results) else 0


if __name__ == "__main__":
    sys.exit(main())
