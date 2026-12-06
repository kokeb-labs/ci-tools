#!/usr/bin/env python3
"""Fail if an expression uses `cond && X || Y` with an X that is falsy in GitHub Actions.

`${{ cond && 0 || 1 }}` is always 1: the number 0 (also false, null and '') is falsy, so the `||` branch wins even
when `cond` is true. A step that needs `fetch-depth: 0` then silently gets 1. Write the value as a string
(`cond && '0' || '1'`): a non-empty string is truthy. actionlint does not report this.

Usage: check_falsy_ternary.py FILE...   (workflow files or composite action.yml)
"""

from __future__ import annotations

import re
import sys

EXPR = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
FALSY = re.compile(r"&&\s*(?:0|0\.0|-0|false|null|''|\"\")\s*\|\|")


def findings(text: str) -> list[tuple[int, str]]:
    out = []
    for m in EXPR.finditer(text):
        if FALSY.search(m.group(1)):
            line = text.count("\n", 0, m.start()) + 1
            out.append((line, " ".join(m.group(0).split())))
    return out


def main(paths: list[str]) -> int:
    failures = 0
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for line, expr in findings(text):
            print(f"::error file={path},line={line}::`{expr}` is always the `||` value: a falsy value after `&&` "
                  "(0, false, null, '') never wins; write it as a string such as '0'")
            failures += 1
    if failures:
        print(f"{failures} expression(s) with a falsy `&&` value")
        return 1
    print(f"checked {len(paths)} file(s): no `&& <falsy> ||` expression")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
