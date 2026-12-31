"""The brand of a site: 1 by default, 2 only when the site asks for it."""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

from mkdocs.commands.build import build
from mkdocs.config import load_config

from kokeb_mkdocs_theme import paths
from kokeb_mkdocs_theme.figkit import theme as T

SITE = (pathlib.Path(__file__).resolve().parent / "fixtures/repo-site/mkdocs.yml").read_text()


def luminance(color: str) -> float:
    parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class BrandTest(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("KOKEB_DOCS_")}
        p = unittest.mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(paths._BRAND_OF.clear)
        paths._BRAND_OF.clear()

    def of(self, text: str) -> int:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = pathlib.Path(tmp).resolve() / "mkdocs.yml"
            cfg.write_text(text)
            paths._BRAND_OF.clear()
            with unittest.mock.patch.dict(os.environ, KOKEB_DOCS_CONFIG=str(cfg)):
                return paths.brand()

    def test_read_from_the_configuration(self):
        self.assertEqual(self.of("plugins:\n  - kokeb\n  - search\n"), 1)
        self.assertEqual(self.of("plugins:\n  - kokeb: {brand: 2}\n"), 2)
        self.assertEqual(self.of("plugins:\n  - kokeb: {versioned: false, brand: 2}\n"), 2)
        self.assertEqual(self.of("plugins:\n  - kokeb:\n      versioned: false\n      brand: 2  # new look\n  - search\n"), 2)
        self.assertEqual(self.of("plugins:\n  - kokeb:\n      brand: 1\n"), 1)
        self.assertEqual(self.of("plugins:\n  - kokeb\n  - other:\n      brand: 2\n"), 1)
        self.assertEqual(self.of("plugins:\n  - kokeb:\n      versioned: false\n  - other:\n      brand: 2\n"), 1)
        self.assertEqual(self.of("plugins:\n  - kokeb\nextra:\n  brand: 2\n"), 1)

    def test_read_beside_tags_and_from_a_mapping(self):
        tags = "site_url: !ENV [URL, '']\nx:\n  - y: !!python/name:os.system\n"
        self.assertEqual(self.of(tags + "plugins:\n  - kokeb: {brand: 2}\n"), 2)
        self.assertEqual(self.of("plugins:\n  kokeb:\n    brand: 2\n"), 2)
        self.assertEqual(self.of("# - kokeb: {brand: 2}\nplugins: [kokeb]\n"), 1)
        self.assertEqual(self.of("plugins: [\n"), 1)
        self.assertEqual(self.of(""), 1)

    def test_long_input_takes_no_long_time(self):
        """In a process of its own: a pattern with nested repetition would never return."""
        code = ("import sys\nfrom kokeb_mkdocs_theme.paths import _brand_in\n"
                "for blank in ('\\t\\t\\n', '  \\n', '    a\\n'):\n"
                "    for head in ('-kokeb:\\n', 'plugins:\\n  - kokeb:\\n'):\n"
                "        assert _brand_in(head + blank * 20000) == 1\n")
        subprocess.run([sys.executable, "-c", code], check=True, timeout=60)

    def test_environment_wins_and_is_checked(self):
        with unittest.mock.patch.dict(os.environ, KOKEB_DOCS_BRAND="2"):
            self.assertEqual(paths.brand(), 2)
        with unittest.mock.patch.dict(os.environ, KOKEB_DOCS_BRAND="3"), self.assertRaises(SystemExit):
            paths.brand()

    def site(self, plugin: str) -> tuple[set[str], str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp).resolve()
            (root / "docs").mkdir()
            (root / "docs/index.md").write_text("# Home\n\nText.\n")
            self.assertIn("  - kokeb\n", SITE)
            (root / "mkdocs.yml").write_text(SITE.replace("  - kokeb\n", plugin))
            build(load_config(str(root / "mkdocs.yml")))
            out = root / "site"
            return ({p.name for p in (out / "assets/kokeb").iterdir()}, (out / "index.html").read_text(encoding="utf-8"))

    def test_a_site_carries_the_files_of_its_brand_only(self):
        one, page = self.site("  - kokeb\n")
        self.assertFalse([n for n in one if "-2." in n or n.startswith(("kb-sans", "kb-mono"))])
        self.assertNotIn("brand-2.css", page)
        two, page = self.site("  - kokeb: {brand: 2}\n")
        self.assertIn("brand-2.css", two)
        self.assertEqual({n for n in two if n.endswith(".woff2")},
                         {"kb-sans-400.woff2", "kb-sans-600.woff2", "kb-mono-400.woff2", "kb-mono-600.woff2"})
        self.assertIn("FONTS-LICENSE-2.txt", two)
        self.assertIn("kb-sans-400.woff2", page)
        self.assertFalse([n for n in two if n.startswith(("inter", "jetbrains"))])
        self.assertIn("brand-2.css", page)
        self.assertIn("favicon-2.svg", page)
        self.assertNotIn("inter-latin", page)

    def test_figure_colors_are_readable(self):
        for i, theme in enumerate(T.THEMES):
            for ground in ("canvas", "card", "paper"):
                for ink in ("ink", "ink2", "muted"):
                    self.assertGreaterEqual(ratio(T.BRAND2_BASE[ink][i], T.BRAND2_BASE[ground][i]), 4.5, (theme, ink, ground))
            for name, tone in T.BRAND2_TONES.items():
                line, text, soft, _ = tone[theme]
                self.assertGreaterEqual(ratio(text, soft), 4.5, (theme, name))
                self.assertGreaterEqual(ratio(line, T.BRAND2_BASE["canvas"][i]), 3, (theme, name))

    def test_brand_files_exist(self):
        for value in ("1", "2"):
            with unittest.mock.patch.dict(os.environ, KOKEB_DOCS_BRAND=value):
                for kind in ("doxygen", "404", "licence"):
                    self.assertTrue(paths.brand_file(kind).is_file(), (value, kind))


if __name__ == "__main__":
    unittest.main()
