"""Files that ``kokeb-docs`` writes into a repository end their lines with LF on every system."""

from __future__ import annotations

import ast
import pathlib
import unittest

import kokeb_mkdocs_theme

PACKAGE = pathlib.Path(kokeb_mkdocs_theme.__file__).resolve().parent


class LineEndsTest(unittest.TestCase):
    def test_every_text_file_is_written_with_lf(self):
        """Linux writes LF anyway, so CI would not notice a call that leaves the choice to the system."""
        calls = missing = 0
        for path in sorted(PACKAGE.rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "write_text":
                    calls += 1
                    lf = [k for k in node.keywords if k.arg == "newline" and ast.unparse(k.value) == r"'\n'"]
                    if not lf:
                        missing += 1
                        print(f"{path.relative_to(PACKAGE)}:{node.lineno}: write_text without newline=\"\\n\"")
        self.assertGreater(calls, 0)
        self.assertEqual(missing, 0)


if __name__ == "__main__":
    unittest.main()
