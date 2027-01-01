#!/usr/bin/env python3
"""Refuse a release whose requirements traceability is incomplete or broken.

    traceability_gate.py --commit <sha> --evidence evidence --evidence-names 'traceability misra-report' \
        --notes notes.md [--repo .]

Reads the matrix (verification.json) that ru-traceability wrote in the CI run of the released commit, from the named
evidence artifacts. The release fails when:

- the repository has a docs/requirements.yml (schema kokeb.requirements/1) and no named artifact holds a matrix;
- a matrix cannot be read, or is of another commit;
- a matrix has a finding (a requirement without a test or code tag, a test that is missing or failed, an unknown id,
  and every other TRACE rule of docs/ru-traceability.md), although CI only reported it.

A requirement that is not approved yet does not fail it: it is a warning in the log and a section of the release notes
(--notes, always written, empty when there is nothing to say). Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCHEMA = "kokeb.verification/1"


def matrices(evidence: Path, names: list[str]) -> list[Path]:
    return [f for name in names for f in sorted((evidence / name).rglob("verification.json"))]


def read(path: Path, commit: str) -> tuple[list[str], str]:
    """The errors of one matrix, and the note on its requirements that are not approved."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["schema"] != SCHEMA:
            return [], ""  # a report of another tool that happens to have this name
        errors = [f"{f['rule']}: {f['path']}:{f['line']}: {f['text']}" for f in data["findings"]]
        if data["origin"].get("Commit") != commit:
            errors.append(f"{path}: the matrix is of commit {data['origin'].get('Commit')}, not of {commit}")
        live = [r for r in data["requirements"] if r["status"] != "superseded"]
        open_ids = [r["id"] for r in live if r["status"] != "approved"]
        if not open_ids:
            return errors, ""
        return errors, (f"{data['component']}: {len(open_ids)} of {len(live)} requirements are not approved yet: "
                        f"{', '.join(open_ids)}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return [f"{path}: cannot read the matrix: {error!r}"], ""


def has_requirements(repo: Path) -> bool:
    path = repo / "docs/requirements.yml"
    return path.is_file() and "kokeb.requirements/1" in path.read_text(encoding="utf-8", errors="replace")


def escape(text: str) -> str:
    """One line of a workflow command: a finding's text cannot start another command."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", type=Path, default=Path("."), help="tree of the released commit")
    ap.add_argument("--commit", required=True, help="the released commit")
    ap.add_argument("--evidence", type=Path, default=Path("evidence"))
    ap.add_argument("--evidence-names", default="")
    ap.add_argument("--notes", required=True, type=Path, help="Markdown file for the release notes")
    args = ap.parse_args(argv)

    errors, notes, found = [], [], False
    for path in matrices(args.evidence, args.evidence_names.split()):
        bad, note = read(path, args.commit)
        errors += bad
        notes += [note] if note else []
        found = True
    if not found and has_requirements(args.repo):
        errors.append("the repository has docs/requirements.yml, but no traceability matrix of this commit: run "
                      "ru-traceability with junit_artifact and name its artifact in evidence_artifacts")

    for error in errors:
        print(f"::error::{escape(error)}")
    for note in notes:
        print(f"::warning::{escape(note)}")
    args.notes.write_text("## Requirements not yet approved\n\n" + "".join(f"- {n}\n" for n in notes) + "\n"
                          if notes else "", encoding="utf-8")
    if errors:
        print("::error::release refused: requirements traceability is incomplete or broken")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
