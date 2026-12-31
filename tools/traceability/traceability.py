#!/usr/bin/env python3
"""Requirements traceability of a component (handbook docs/evidence.md): docs/requirements.yml, the tags in the code
and the tests, and the results of the CI test run.

    traceability.py check                       the links: format, ids, tags, and that the generated pages are current
    traceability.py write                       generate docs/verification.md and the promises of docs/contract.md
    traceability.py results --junit gcc=a.xml   the links, plus the result of every linked test in the CTest JUnit
                                                files; writes verification.md, verification.json and the inputs to --out

Every finding has a rule id (TRACE-001 to TRACE-015, docs/ru-traceability.md). The exit code is 1 when there is a
finding, or 0 with --report-only. An input that cannot be read is a finding too, never a silent pass.

A host result is only ever read from a JUnit file, and a hardware result only from the serial log of a bench run
(--bench). The committed page holds no result, and a host result never fills the hardware column.

The tags are one comment line directly above a test, or anywhere in a file that is one test:

    // Verifies: REQ-XMPL100-005, REQ-XMPL100-006@2
    TEST_CASE("...") {

`@2` names the version of the requirement the test was written for; without it the version is 1. A file under
compile_fail/ stands for the CTest entry `*_compile_fail_<file>`, a file under fuzz/ for its corpus replay
`*_<file>_corpus`. Any other whole-file test names its entry: `// Verifies: REQ-XMPL100-007 [ctest: name]`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import sys
import textwrap
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import yaml

SCHEMA = "kokeb.requirements/1"
STATUSES = ("proposed", "approved", "superseded")
METHODS = ("test", "analysis", "review")
REQUIRED = {"id", "version", "topic", "text", "source", "safety", "verify", "status"}
OPTIONAL = {"failure", "evidence", "waiver", "superseded_by", "hardware"}
HARDWARE = re.compile(r"bench|target|none: \S.*", re.S)
SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".ipp", ".tpp", ".inl"}

REQ_ID = re.compile(r"REQ-([A-Z0-9]+)-(\d{3,})")
TAG_LINE = re.compile(r"^\s*//\s*(Verifies|Implements):\s*(.*?)\s*$")
TAG_LIKE = re.compile(r"\b(Verifies|Implements)\s*:\s*REQ-", re.I)
TAG_REF = re.compile(r"^(REQ-[A-Z0-9]+-\d{3,})(?:@([1-9]\d*))?$")
CTEST_NAME = re.compile(r"\s*\[ctest:\s*([^\]\s]+)\s*\]$")
COMMENT = re.compile(r"^\s*//")
TEST_CASE = re.compile(r"^[ \t]*(TEST_CASE)\(\s*((?:\"(?:[^\"\\\n]|\\.)*\"\s*)+)\)", re.M)
STRING = re.compile(r"\"((?:[^\"\\\n]|\\.)*)\"")
BENCH_START = re.compile(r"^BENCH START (?=.*\bcommit=(\S+)).*$", re.M)
BENCH_LINE = re.compile(r"^BENCH (REQ-[A-Z0-9]+-\d{3,}) (PASS|FAIL|SKIP) (hw|mcu)\b", re.M)
BENCH_END = re.compile(r"^BENCH END pass=(\d+) fail=(\d+) skip=(\d+)\s*$", re.M)
CASE_LINE = re.compile(r"^\[\s*(RUN|OK|FAIL)\s*\] (.*?)\s*$", re.M)

PAGE = "docs/verification.md"
CONTRACT = "docs/contract.md"
REGION = re.compile(r"(<!-- requirements: promises -->\n).*?(<!-- /requirements -->)", re.S)
STATEMENT = "Requirements traced to host tests; not verified on hardware; not certified."


@dataclass(frozen=True)
class Finding:
    rule: str
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class Tag:
    kind: str        # Verifies or Implements
    req: str
    version: int
    path: str
    line: int
    case: str = ""   # the TEST_CASE name, or
    ctest: str = ""  # the CTest entry: a name, or a suffix that starts with "*"

    @property
    def name(self) -> str:
        return self.case or self.ctest.removeprefix("*_")


@dataclass
class Trace:
    doc: dict = field(default_factory=dict)
    reqs: list[dict] = field(default_factory=list)
    tags: list[Tag] = field(default_factory=list)
    cases: dict[str, list[str]] = field(default_factory=dict)  # test case name -> "path:line" of each definition
    broken: set[str] = field(default_factory=set)              # ids whose entry is wrong, reported once
    findings: list[Finding] = field(default_factory=list)
    bench: dict[str, set[tuple[str, str]]] | None = None  # id -> {(PASS|FAIL|SKIP, hw|mcu)}, None without a usable log

    def add(self, rule: str, path: str, line: int, text: str) -> None:
        self.findings.append(Finding(rule, path, line, text))

    def verifying(self, req: dict) -> list[Tag]:
        return [t for t in self.tags if t.kind == "Verifies" and t.req == req["id"]]

    def implementing(self, req: dict) -> list[Tag]:
        return [t for t in self.tags if t.kind == "Implements" and t.req == req["id"]]


# --- docs/requirements.yml ----------------------------------------------------------------------------------------


class Loader(yaml.SafeLoader):
    """SafeLoader that keeps each mapping's line and refuses a repeated key (YAML would keep the last one)."""


def _mapping(loader: Loader, node: yaml.MappingNode) -> dict:
    out: dict = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in out:
            raise yaml.constructor.ConstructorError(None, None, f"repeated key '{key}'", key_node.start_mark)
        out[key] = loader.construct_object(value_node, deep=True)
    out["__line__"] = node.start_mark.line + 1
    return out


Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _entry_problems(req: dict, today: dt.date) -> list[str]:
    """What is wrong with the fields of one requirement."""
    out = []
    keys = set(req) - {"__line__"}
    if missing := sorted(REQUIRED - keys):
        out.append(f"missing {', '.join(missing)}")
    if unknown := sorted(keys - REQUIRED - OPTIONAL, key=str):
        out.append(f"unknown field {', '.join(map(str, unknown))}")
    out += [f"{key} must be text" for key in ("topic", "text", "source") if key in req and not _text(req[key])]
    if "version" in req and (type(req["version"]) is not int or req["version"] < 1):
        out.append("version must be a whole number from 1")
    if "status" in req and req["status"] not in STATUSES:
        out.append(f"status must be one of {', '.join(STATUSES)}")
    if "safety" in req and not isinstance(req["safety"], bool):
        out.append("safety must be true or false")
    if req.get("safety") is True and not _text(req.get("failure")):
        out.append("a safety requirement says what goes wrong in 'failure'")
    methods = req.get("verify", ["test"])
    if not isinstance(methods, list) or not methods or any(m not in METHODS for m in methods):
        out.append(f"verify must be a list of {', '.join(METHODS)}")
    elif set(methods) != {"test"} and not _text(req.get("evidence")):
        out.append("verification by analysis or review names its record in 'evidence'")
    if "waiver" in req:
        out += _waiver_problems(req["waiver"], today)
    if "hardware" in req and not (_text(req["hardware"]) and HARDWARE.fullmatch(req["hardware"])):
        out.append("hardware is 'bench', 'target' or 'none: <why hardware cannot show it>'")
    return out


def _waiver_problems(waiver, today: dt.date) -> list[str]:
    if not isinstance(waiver, dict) or not all(_text(waiver.get(k)) for k in ("reason", "approved_by")):
        return ["a waiver has a reason, approved_by and expires"]
    if not isinstance(waiver.get("expires"), dt.date):
        return ["a waiver's expires is a date (YYYY-MM-DD)"]
    return [f"the waiver expired on {waiver['expires']}"] if waiver["expires"] < today else []


def load(trace: Trace, repo: Path, path: str, today: dt.date) -> None:
    """Read and check the requirements file: TRACE-001 (format), TRACE-002 (ids), TRACE-003 (approval)."""
    try:
        doc = yaml.load((repo / path).read_text(encoding="utf-8"), Loader)  # noqa: S506 (Loader is a SafeLoader)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        mark = getattr(error, "problem_mark", None)
        trace.add("TRACE-001", path, mark.line + 1 if mark else 1, f"cannot read it: {error}".replace("\n", " "))
        return
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("requirements"), list) \
            or not isinstance(doc.get("component"), str) or not doc["requirements"]:
        trace.add("TRACE-001", path, 1, f"needs schema: {SCHEMA}, a component and a list of requirements")
        return
    trace.doc = doc
    seen: set[str] = set()
    for req in doc["requirements"]:
        if not isinstance(req, dict) or not isinstance(req.get("id"), str):
            trace.add("TRACE-001", path, req.get("__line__", 1) if isinstance(req, dict) else 1,
                      "a requirement is a mapping with an id")
            continue
        line, rid = req["__line__"], req["id"]
        match = REQ_ID.fullmatch(rid)
        if not match or match[1] != doc["component"]:
            trace.broken.add(rid)
            trace.add("TRACE-002", path, line, f"{rid}: an id is REQ-{doc['component']}-NNN")
            continue
        if rid in seen:
            trace.add("TRACE-002", path, line, f"{rid} is used twice; an id is never reused")
            continue
        seen.add(rid)
        if problems := _entry_problems(req, today):
            trace.broken.add(rid)
            for problem in problems:
                trace.add("TRACE-001", path, line, f"{rid}: {problem}")
            continue
        trace.reqs.append(req)
        if req["status"] == "approved" and not _approved(doc):
            trace.add("TRACE-003", path, line, f"{rid} is approved, but 'approval' names no person and date")


def _approved(doc: dict) -> bool:
    approval = doc.get("approval")
    return isinstance(approval, dict) and _text(approval.get("by")) and isinstance(approval.get("date"), dt.date)


# --- tags in the sources ------------------------------------------------------------------------------------------


def sources(repo: Path, paths: list[str]) -> list[Path]:
    out = []
    for p in paths:
        base = repo / p
        out += [base] if base.is_file() else [f for f in base.rglob("*") if f.is_file() and f.suffix in SUFFIXES]
    return sorted(set(out))


def _case_name(literals: str) -> str:
    return "".join(re.sub(r"\\(.)", r"\1", s) for s in STRING.findall(literals))


def _file_test(rel: Path) -> str:
    """The CTest entry a whole file stands for, by the folder convention of the driver template."""
    if "compile_fail" in rel.parts:
        return f"*_compile_fail_{rel.stem}"
    if "fuzz" in rel.parts:
        return f"*_{rel.stem}_corpus"
    return ""


def scan(trace: Trace, repo: Path, paths: list[str], kind: str) -> None:
    """Collect the tags of `kind` under `paths`; a tag that is malformed or belongs to no test is TRACE-004."""
    for file in sources(repo, paths):
        rel = file.relative_to(repo)
        text = file.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        starts = {text.count("\n", 0, m.start(1)) + 1: _case_name(m[2]) for m in TEST_CASE.finditer(text)}
        if kind == "Verifies":
            for line, name in starts.items():
                trace.cases.setdefault(name, []).append(f"{rel}:{line}")
        for number, line in enumerate(lines, 1):
            match = TAG_LINE.match(line)
            if not match:
                if TAG_LIKE.search(line):
                    trace.add("TRACE-004", str(rel), number,
                              "a tag is a comment line of its own: // Verifies: REQ-...")
                continue
            if match[1] != kind:
                trace.add("TRACE-004", str(rel), number, f"'{match[1]}:' does not belong in this folder")
                continue
            body, entry, case = match[2], "", ""
            if named := CTEST_NAME.search(body):
                body, entry = body[:named.start()], named[1]
            if kind == "Verifies" and not entry:
                below = number
                while below < len(lines) and COMMENT.match(lines[below]):
                    below += 1
                case = starts.get(below + 1, "")
                entry = "" if case else _file_test(rel)
                if not case and not entry:
                    trace.add("TRACE-004", str(rel), number,
                              "no TEST_CASE follows the tag, and no [ctest: name] is given")
                    continue
            for ref in body.split(","):
                parsed = TAG_REF.match(ref.strip())
                if not parsed:
                    trace.add("TRACE-004", str(rel), number, f"'{ref.strip()}' is not a requirement id")
                    continue
                trace.tags.append(Tag(kind, parsed[1], int(parsed[2] or 1), str(rel), number, case, entry))


def check_links(trace: Trace, path: str) -> None:
    """TRACE-005 to TRACE-009: every tag names a current requirement, every requirement has its tags."""
    by_id = {r["id"]: r for r in trace.reqs}
    for tag in trace.tags:
        req = by_id.get(tag.req)
        if req is None:
            if tag.req not in trace.broken:
                trace.add("TRACE-005", tag.path, tag.line, f"{tag.req} is not in {path}")
        elif req["status"] == "superseded":
            trace.add("TRACE-005", tag.path, tag.line, f"{tag.req} is superseded")
        elif tag.version != req["version"]:
            trace.add("TRACE-006", tag.path, tag.line,
                      f"the tag is for version {tag.version} of {tag.req}, which is now version {req['version']}: "
                      "look at the test or code again, then update the tag")
        if tag.case and len(trace.cases[tag.case]) > 1:
            trace.add("TRACE-009", tag.path, tag.line,
                      f"two tests are named '{tag.case}' ({', '.join(trace.cases[tag.case])}): "
                      "their results cannot be told apart")
    for req in trace.reqs:
        if req["status"] == "superseded":
            continue
        if "test" in req["verify"] and not trace.verifying(req) and "waiver" not in req:
            trace.add("TRACE-007", path, req["__line__"], f"{req['id']} has no test and no waiver")
        if req["safety"] and not trace.implementing(req):
            trace.add("TRACE-008", path, req["__line__"],
                      f"{req['id']} is a safety requirement and no code is tagged with it")


# --- results ------------------------------------------------------------------------------------------------------


@dataclass
class Run:
    """One JUnit file: the state of every CTest entry and of every test case printed by one."""
    label: str
    entries: dict[str, str] = field(default_factory=dict)
    cases: dict[str, str] = field(default_factory=dict)

    def of(self, tag: Tag) -> str:
        """pass, fail or not run."""
        if tag.case:
            return self.cases.get(tag.case, "not run")
        if not tag.ctest.startswith("*"):
            return self.entries.get(tag.ctest, "not run")
        names = [n for n in self.entries if n.endswith(tag.ctest[1:])]
        return self.entries[names[0]] if len(names) == 1 else "not run"


def read_junit(label: str, path: Path) -> Run:
    run = Run(label)
    for entry in ET.parse(path).getroot().iter("testcase"):
        state = {"run": "pass", "fail": "fail"}.get(entry.get("status", ""), "not run")
        if entry.find("failure") is not None or entry.find("error") is not None:
            state = "fail"
        name = entry.get("name", "")
        run.entries[name] = "fail" if run.entries.get(name) == "fail" else state
        printed: dict[str, list[str]] = {}
        for verdict, case in CASE_LINE.findall(entry.findtext("system-out") or ""):
            printed.setdefault(case, []).append(verdict)
        for case, verdicts in printed.items():
            # As many OK as RUN and nothing else: a RUN with no OK is a program that stopped inside the test.
            ok = verdicts.count("OK") == verdicts.count("RUN") == len(verdicts) / 2
            run.cases[case] = "pass" if ok and run.cases.get(case) != "fail" else "fail"
    if not run.entries:
        raise ValueError("no test in it")
    return run


def check_results(trace: Trace, junit: list[tuple[str, Path]]) -> list[Run]:
    """TRACE-011 (no readable results), TRACE-012 (a linked test did not run), TRACE-013 (it failed)."""
    runs = []
    for label, path in junit:
        try:
            runs.append(read_junit(label, path))
        except (OSError, ET.ParseError, ValueError) as error:
            trace.add("TRACE-011", str(path), 1, f"no test results for {label}: {error}")
    if not junit:
        trace.add("TRACE-011", "", 0, "no JUnit file was given: no test result can be shown")
    for run in runs:
        for tag in dict.fromkeys(t for t in trace.tags if t.kind == "Verifies"):
            state = run.of(tag)
            if state != "pass":
                trace.add("TRACE-013" if state == "fail" else "TRACE-012", tag.path, tag.line,
                          f"{tag.req} ({run.label}): '{tag.name}' {'failed' if state == 'fail' else 'did not run'}")
    return runs


def req_state(trace: Trace, req: dict, run: Run) -> str:
    """The result of a requirement in one run: its worst linked test."""
    states = {run.of(t) for t in trace.verifying(req)}
    if not states:
        if "waiver" in req:
            return "waived"
        return "no test" if "test" in req["verify"] else " and ".join(req["verify"])
    return next(s for s in ("fail", "not run", "pass") if s in states)


def read_bench(path: Path, commit: str) -> dict[str, set[tuple[str, str]]]:
    """The result lines of one bench run. The log must be whole and of this commit: ValueError says what is wrong."""
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r", "")
    starts, ends, lines = BENCH_START.findall(text), BENCH_END.findall(text), BENCH_LINE.findall(text)
    if len(starts) != 1 or len(ends) != 1:
        raise ValueError(f"it has {len(starts)} BENCH START and {len(ends)} BENCH END lines, not one of each")
    counts = tuple(sum(1 for line in lines if line[1] == verdict) for verdict in ("PASS", "FAIL", "SKIP"))
    if counts != tuple(map(int, ends[0])):
        raise ValueError(f"it holds {counts} PASS, FAIL and SKIP lines, but its last line counts {ends[0]}")
    built = re.search(r"(?:^|-g)([0-9a-f]{7,40})$", starts[0])  # git describe: v1.2.0-3-gabc1234, or abc1234
    if not commit or not built or not commit.startswith(built[1]):
        raise ValueError(f"the firmware was built from '{starts[0]}', not from commit '{commit}'")
    out: dict[str, set[tuple[str, str]]] = {}
    for rid, verdict, kind in lines:
        out.setdefault(rid, set()).add((verdict, kind))
    return out


def check_bench(trace: Trace, path: str, log: Path, commit: str) -> None:
    """TRACE-014 (the bench log cannot be used), TRACE-015 (it does not show what the requirement claims)."""
    try:
        trace.bench = read_bench(log, commit)
    except (OSError, ValueError) as error:
        trace.add("TRACE-014", str(log), 1, f"no hardware result is taken from this log: {error}")
        return
    live = {r["id"]: r for r in trace.reqs if r["status"] != "superseded"}
    for rid in sorted(set(trace.bench) - set(live)):
        trace.add("TRACE-015", str(log), 1, f"the log has a result for {rid}, which is not a current requirement")
    for rid, req in live.items():
        state = hardware_state(trace, req)
        if rid in trace.bench and req.get("hardware", "none").startswith("none"):
            trace.add("TRACE-015", path, req["__line__"], f"{rid} has a bench result but no 'hardware: bench' or 'target'")
        elif req.get("hardware") in ("bench", "target") and not state.endswith("pass"):
            trace.add("TRACE-015", path, req["__line__"], f"{rid}: the bench log says {state}")


def hardware_state(trace: Trace, req: dict) -> str:
    """The hardware column: how the requirement can be shown, and the worst result of the log. A line of the other kind
    never counts: the driver's logic run on the target (mcu) is not a measurement (hw)."""
    kind = req.get("hardware", "").partition(":")[0]
    if kind not in ("bench", "target"):
        return kind or "not run"
    results = (trace.bench or {}).get(req["id"], set())
    if any(verdict == "FAIL" for verdict, _ in results):
        return f"{kind}: fail"
    own = {verdict for verdict, line_kind in results if line_kind == ("hw" if kind == "bench" else "mcu")}
    return f"{kind}: " + ("skipped" if "SKIP" in own else "pass" if own else "not run")


# --- generated pages ----------------------------------------------------------------------------------------------


def _line(value: str) -> str:
    return " ".join(value.split())


def _wrap(text: str, first: str = "", rest: str = "") -> str:
    """Wrapped to the 120 columns markdownlint allows; `first` and `rest` begin the first and the other lines."""
    return textwrap.fill(_line(text), 116, initial_indent=first, subsequent_indent=rest, break_long_words=False,
                         break_on_hyphens=False)


def _anchor(rid: str) -> str:
    return rid.lower()


def _test_label(tag: Tag) -> str:
    """The test as one list item: its name and file (no line number: it would change with every edit above it)."""
    return re.sub(r"([\\*_<\[\]`])", r"\\\1", tag.name) + f" (`{tag.path}`)"


def page(trace: Trace, path: str, runs: list[Run], origin: dict[str, str]) -> str:
    """docs/verification.md: without runs the committed page, with them the copy that carries the results."""
    live = [r for r in trace.reqs if r["status"] != "superseded"]
    approved = sum(1 for r in live if r["status"] == "approved")
    out = ["# Verification", "", f"**{STATEMENT}**", ""]
    if runs:
        rows = [f"- {k}: {v}" for k, v in origin.items() if v]
        out += ["The results below were read from the test run of this commit by `traceability.py` (kokeb-labs/ci-tools).",
                "",
                *rows, *([""] if rows else [])]
    else:
        out += ["Each requirement of this component, and the host tests that verify it. This page shows the links",
                "only. The results are in the `traceability` artifact of each CI run, read from that run.", ""]
    shown = sum(1 for r in live if hardware_state(trace, r) == "bench: pass")
    out += [f"This page is generated from `{path}` and the tags in the tests; do not edit it.", "",
            "| Count | |", "| --- | --- |",
            f"| Requirements | {len(live)} |",
            f"| Approved by a person | {approved} of {len(live)} |",
            f"| Safety requirements | {sum(1 for r in live if r['safety'])} |",
            f"| With at least one linked test | {sum(1 for r in live if trace.verifying(r))} |",
            f"| Verified on hardware | {shown} of {len(live)}{'' if trace.bench else ' (not run)'} |", ""]
    if any("hardware" in r for r in live):
        out += ["The hardware column says how a requirement can be shown there: `bench` by a measurement, `target` by the",
                "driver's calls on the microcontroller (no statement about the chip), `none` not at all.", ""]
    out += ["A link is a claim that the test proves the requirement; a reviewer decides whether it does. The host",
            "tests run against a model written from the datasheet, so a pass says nothing about a real chip.", ""]
    heads = [f"Host tests, {r.label}" for r in runs] or ["Linked tests"]
    out += ["## Matrix", "", f"| Requirement | {' | '.join(heads)} | Hardware |",
            f"| --- |{' --- |' * (len(heads) + 1)}"]
    for req in live:
        cells = [req_state(trace, req, r) for r in runs] or [str(len(set(map(_test_label, trace.verifying(req)))))]
        out.append(f"| [{req['id']}](#{_anchor(req['id'])}) | {' | '.join(cells)} | {hardware_state(trace, req)} |")
    topic = None
    for req in live:
        if req["topic"] != topic:
            topic = req["topic"]
            out += ["", f"## {topic}"]
        out += ["", f"### {req['id']}", "", _wrap(req["text"]), "",
                f"- **Status:** {req['status']}, version {req['version']}",
                _wrap(f"**Source:** {req['source']}", "- ", "  ")]
        if req["safety"]:
            out.append(_wrap(f"**Safety requirement.** If it fails: {req['failure']}", "- ", "  "))
            code = sorted({f"`{t.path}`" for t in trace.implementing(req)})
            out.append(f"- **Code:** {', '.join(code) or 'none tagged'}")
        if req.get("evidence"):
            out.append(_wrap(f"**Verified by {' and '.join(req['verify'])}:** {req['evidence']}", "- ", "  "))
        if req.get("hardware", "").startswith("none: "):
            out.append(_wrap(f"**Not shown on hardware:** {req['hardware'][6:]}", "- ", "  "))
        if "waiver" in req:
            w = req["waiver"]
            out.append(_wrap(f"**Waived until {w['expires']}** by {w['approved_by']}: {w['reason']}", "- ", "  "))
        tests = trace.verifying(req)
        out += ["", "Tests:", ""] if tests else ["- **Tests:** none"]
        for tag in sorted({_test_label(t): t for t in tests}.values(), key=_test_label):
            states = ", ".join(f"{r.label} {r.of(tag)}" for r in runs)
            out.append(_wrap(_test_label(tag) + (f": {states}" if states else ""), "- ", "  "))
    gone = [r for r in trace.reqs if r["status"] == "superseded"]
    if gone:
        out += ["", "## Superseded", ""]
        for req in gone:
            out.append(f"- {req['id']}" + (f", replaced by {req['superseded_by']}" if req.get("superseded_by") else ""))
    return "\n".join(out) + "\n"


def promises(trace: Trace) -> str:
    """The promise list of docs/contract.md: each requirement's text with a link to its evidence."""
    out, topic = [], None
    for req in (r for r in trace.reqs if r["status"] != "superseded"):
        if req["topic"] != topic:
            topic = req["topic"]
            out += ["", f"**{topic}**", ""]
        out.append(_wrap(f"{req['text']} ([{req['id']}](verification.md#{_anchor(req['id'])}))", "- ", "  "))
    return "\n".join(out).lstrip("\n") + "\n"


def generated(trace: Trace, repo: Path, path: str) -> dict[str, str]:
    """Each generated file with the content it must have."""
    files = {PAGE: page(trace, path, [], {})}
    contract = repo / CONTRACT
    if contract.is_file() and REGION.search(text := contract.read_text(encoding="utf-8")):
        files[CONTRACT] = REGION.sub(lambda m: f"{m[1]}\n{promises(trace)}\n{m[2]}", text)
    return files


def check_pages(trace: Trace, repo: Path, path: str) -> None:
    for name, content in generated(trace, repo, path).items():
        file = repo / name
        if not file.is_file() or file.read_text(encoding="utf-8") != content:
            trace.add("TRACE-010", name, 1, "is not what the requirements and tags give: run traceability.py write")


def document(trace: Trace, runs: list[Run], origin: dict[str, str]) -> dict:
    """verification.json: the matrix for other tools."""
    return {
        "schema": "kokeb.verification/1",
        "component": trace.doc.get("component"),
        "statement": STATEMENT,
        "origin": origin,
        "requirements": [{
            "id": r["id"], "version": r["version"], "status": r["status"], "text": _line(r["text"]),
            "source": _line(r["source"]), "safety": r["safety"], "verify": r["verify"],
            "implemented_in": sorted({t.path for t in trace.implementing(r)}),
            "tests": [{"name": t.name, "file": t.path, "results": {x.label: x.of(t) for x in runs}}
                      for t in trace.verifying(r)],
            "host": {x.label: req_state(trace, r, x) for x in runs},
            "hardware": hardware_state(trace, r),
        } for r in trace.reqs],
        "findings": [vars(f) for f in trace.findings],
    }


# --- command line -------------------------------------------------------------------------------------------------


def report(trace: Trace, report_only: bool, summary: str, runs: list[Run], results: bool) -> None:
    level = "warning" if report_only else "error"
    for f in trace.findings:
        where = f" file={f.path},line={f.line}" if f.path else ""
        print(f"::{level}{where}::{f.rule}: {f.text}")
    live = [r for r in trace.reqs if r["status"] != "superseded"]
    linked = sum(1 for r in live if trace.verifying(r))
    tagged = len({t.case for t in trace.tags if t.case})
    lines = [f"{len(live)} requirements, {linked} with a linked test; "
             f"{tagged} of {len(trace.cases)} host test cases carry a tag.",
             f"{len(trace.findings)} finding(s){' (report only: they do not fail the job)' if report_only else ''}."]
    for run in runs:
        states = [req_state(trace, r, run) for r in live]
        lines.append(f"{run.label}: " + ", ".join(f"{states.count(s)} {s}" for s in dict.fromkeys(states)) + ".")
    if not results:
        lines.append("Links only: no test result was read.")
    print("\n".join(lines))
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write(f"### Requirements traceability\n\n{STATEMENT}\n\n")
            out.writelines(f"- {x}\n" for x in lines)
            if trace.findings:
                out.write("\n| Rule | Where | Finding |\n| --- | --- | --- |\n")
                for f in trace.findings:
                    out.write(f"| {f.rule} | `{f.path}:{f.line}` | {f.text.replace('|', chr(92) + '|')} |\n")


def write_outputs(path: str, trace: Trace, runs: list[Run]) -> None:
    live = [r for r in trace.reqs if r["status"] != "superseded"]
    states = {req_state(trace, r, x) for x in runs for r in live}
    result = next((s for s in ("fail", "not run", "no test") if s in states), "pass") if states else "not run"
    with open(path, "a", encoding="utf-8") as out:
        out.write(f"requirements={len(live)}\nlinked={sum(1 for r in live if trace.verifying(r))}\n"
                  f"findings={len(trace.findings)}\nrules={' '.join(sorted({f.rule for f in trace.findings}))}\n"
                  f"result={result}\n")


def parse_junit(value: str) -> tuple[str, Path]:
    label, sep, path = value.partition("=")
    if not sep or not re.fullmatch(r"[A-Za-z0-9._-]+", label) or not path:
        raise argparse.ArgumentTypeError("give LABEL=FILE, e.g. gcc=junit/gcc.xml")
    return label, Path(path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("command", choices=("check", "write", "results"))
    ap.add_argument("--repo", type=Path, default=Path("."), help="repository root")
    ap.add_argument("--requirements", default="docs/requirements.yml")
    ap.add_argument("--code", default="inc src", help="space-separated folders with the Implements: tags")
    ap.add_argument("--tests", default="tests", help="space-separated folders with the Verifies: tags")
    ap.add_argument("--junit", action="append", default=[], type=parse_junit, metavar="LABEL=FILE",
                    help="CTest --output-junit file of one compiler; repeatable")
    ap.add_argument("--bench", type=Path, help="serial log of a bench run of --commit (command results)")
    ap.add_argument("--out", type=Path, help="folder for the results (command results)")
    ap.add_argument("--commit", default="", help="commit the results belong to")
    ap.add_argument("--run-url", default="", help="address of the CI run")
    ap.add_argument("--report-only", action="store_true", help="findings are warnings and the exit code is 0")
    ap.add_argument("--summary", default="", help="Markdown summary file to append to")
    ap.add_argument("--github-output", default="", help="file to append the outputs to")
    args = ap.parse_args(argv)

    repo, trace = args.repo.resolve(), Trace()
    load(trace, repo, args.requirements, dt.date.today())
    scan(trace, repo, args.code.split(), "Implements")
    scan(trace, repo, args.tests.split(), "Verifies")
    check_links(trace, args.requirements)
    if args.command == "write":
        for name, content in generated(trace, repo, args.requirements).items():
            (repo / name).write_text(content, encoding="utf-8")
            print(f"wrote {name}")
    else:
        check_pages(trace, repo, args.requirements)
    runs: list[Run] = []
    if args.command == "results":
        runs = check_results(trace, args.junit)
        if args.bench:
            check_bench(trace, args.requirements, args.bench, args.commit)
        if args.out:
            write_results(args, trace, runs, repo)
    report(trace, args.report_only, args.summary, runs, args.command == "results")
    if args.github_output:
        write_outputs(args.github_output, trace, runs)
    return 1 if trace.findings and not args.report_only else 0


def write_results(args: argparse.Namespace, trace: Trace, runs: list[Run], repo: Path) -> None:
    """The evidence folder: the page and the JSON with results, and the exact inputs they were made from."""
    args.out.mkdir(parents=True, exist_ok=True)
    inputs = [(repo / args.requirements, "requirements.yml"), *((p, f"junit-{label}.xml") for label, p in args.junit)]
    inputs += [(args.bench, "bench.log")] if args.bench else []
    digests = []
    for source, name in inputs:
        if source.is_file():
            shutil.copyfile(source, args.out / name)
            digests.append(f"{name} {hashlib.sha256(source.read_bytes()).hexdigest()}")
    origin = {"Commit": args.commit, "CI run": args.run_url, "Inputs (SHA-256)": "; ".join(digests)}
    data = json.dumps(document(trace, runs, origin), indent=2) + "\n"
    (args.out / "verification.md").write_text(page(trace, args.requirements, runs, origin), encoding="utf-8")
    (args.out / "verification.json").write_text(data, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
