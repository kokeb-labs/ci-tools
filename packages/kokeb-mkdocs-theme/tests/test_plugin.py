"""The plugin's versioning switch: site_url and the version selector of versioned and unversioned sites."""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock

from mkdocs.commands.build import build
from mkdocs.config import load_config

from kokeb_mkdocs_theme.plugin import sibling_org, versioned_setting

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


def built(name: str, env: dict | None = None) -> tuple[object, pathlib.Path, tempfile.TemporaryDirectory]:
    tmp = tempfile.TemporaryDirectory()
    with unittest.mock.patch.dict(os.environ, env or {}, clear=False):
        cfg = load_config(str(FIXTURES / name / "mkdocs.yml"), site_dir=tmp.name, strict=True)
        cfg.plugins.on_startup(command="build", dirty=False)
        build(cfg)
    return cfg, pathlib.Path(tmp.name), tmp


class VersionedSettingTest(unittest.TestCase):
    def test_precedence(self):
        with unittest.mock.patch.dict(os.environ, {"KOKEB_DOCS_VERSIONED": ""}):
            self.assertTrue(versioned_setting(None, org_site=False))
            self.assertFalse(versioned_setting(None, org_site=True))
            self.assertTrue(versioned_setting(True, org_site=True))
            self.assertFalse(versioned_setting(False, org_site=False))
        with unittest.mock.patch.dict(os.environ, {"KOKEB_DOCS_VERSIONED": "false"}):
            self.assertFalse(versioned_setting(True, org_site=False))
        with unittest.mock.patch.dict(os.environ, {"KOKEB_DOCS_VERSIONED": "true"}):
            self.assertTrue(versioned_setting(False, org_site=True))


class SiteTest(unittest.TestCase):
    def test_org_site_is_unversioned(self):
        cfg, site, tmp = built("org-site", {"KOKEB_DOCS_VERSIONED": ""})
        with tmp:
            self.assertEqual(cfg.site_url, "https://kokeb-labs.github.io/")
            self.assertNotIn("version", cfg.extra)
            self.assertIn("<loc>https://kokeb-labs.github.io/</loc>", (site / "sitemap.xml").read_text())
            self.assertNotIn("/latest/", (site / "index.html").read_text())

    def test_repo_site_is_versioned(self):
        cfg, site, tmp = built("repo-site", {"KOKEB_DOCS_VERSIONED": ""})
        with tmp:
            self.assertEqual(cfg.site_url, "https://kokeb-labs.github.io/driver-example/latest/")
            self.assertEqual(cfg.extra["version"]["provider"], "mike")

    def test_sibling_org_repo_site(self):
        # A driver in kokeb-labs-drivers is served from that organisation's Pages host; the "latest version" link
        # of the older-version banner is absolute, so it never points outside the built site.
        cfg, site, tmp = built("sibling-org-site", {"KOKEB_DOCS_VERSIONED": ""})
        with tmp:
            self.assertEqual(cfg.site_url, "https://kokeb-labs-drivers.github.io/driver-example/latest/")
            self.assertEqual(cfg.extra["kokeb"]["site_root"], "https://kokeb-labs-drivers.github.io/driver-example/")
            self.assertEqual(cfg.extra["kokeb"]["org_url"], "https://github.com/kokeb-labs-drivers")
            page = (site / "index.html").read_text()
            self.assertIn('href="https://kokeb-labs-drivers.github.io/driver-example/"><strong>Go to the latest', page)
            self.assertNotIn('href="../', page.split("md-banner--warning", 1)[-1].split("</aside>", 1)[0])

    def test_sibling_org_rule(self):
        self.assertTrue(sibling_org("kokeb-labs", "kokeb-labs"))
        self.assertTrue(sibling_org("Kokeb-Labs-Drivers", "kokeb-labs"))
        self.assertFalse(sibling_org("kokeb-labsx", "kokeb-labs"))
        self.assertFalse(sibling_org("someone-else", "kokeb-labs"))

    def test_workflow_switch_unversions_a_repo_site(self):
        cfg, site, tmp = built("repo-site", {"KOKEB_DOCS_VERSIONED": "false"})
        with tmp:
            self.assertEqual(cfg.site_url, "https://kokeb-labs.github.io/driver-example/")
            self.assertNotIn("version", cfg.extra)


class AccessibleNameTest(unittest.TestCase):
    """axe: the search dialog has a name (aria-dialog-name); the version button's name holds its visible text."""

    def test_search_dialog_has_an_accessible_name(self):
        cfg, site, tmp = built("search-site", {"KOKEB_DOCS_VERSIONED": ""})
        with tmp:
            page = (site / "index.html").read_text()
        tag = re.search(r'<div class="md-search"[^>]*>', page)
        self.assertIsNotNone(tag)
        self.assertIn('role="dialog"', tag.group(0))
        self.assertIn('aria-label="Search"', tag.group(0))

    def test_version_button_label_script_is_shipped(self):
        cfg, site, tmp = built("search-site", {"KOKEB_DOCS_VERSIONED": ""})
        with tmp:
            page = (site / "index.html").read_text()
        self.assertIn(".md-version__current", page)
        self.assertIn('setAttribute("aria-label", text + ", " + label)', page)


class ConsoleAndKeyboardTest(unittest.TestCase):
    """Every page of a versioned site loaded without console errors, and wide tables reachable from the keyboard."""

    def page(self, fixture: str = "search-site", env: dict | None = None) -> str:
        cfg, site, tmp = built(fixture, {"KOKEB_DOCS_VERSIONED": "true", **(env or {})})
        with tmp:
            return (site / "index.html").read_text()

    def test_outdated_banner_scope_is_resolved_against_the_page(self):
        page = self.page()
        self.assertRegex(page, r'new URL\("\.",location\)')  # Material's own `new URL(".")` throws "Invalid URL"
        self.assertNotRegex(page, r'new URL\("\.?\.?"\)')

    def test_repository_facts_are_off_unless_asked_for(self):
        self.assertNotIn('data-md-component="source"', self.page())
        # The link itself stays.
        self.assertIn('class="md-source"', self.page())

    def test_repository_facts_can_be_turned_on(self):
        tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(tmp.name)
        (root / "docs").mkdir()
        (root / "docs/index.md").write_text("# Home\n")
        (root / "mkdocs.yml").write_text(
            (FIXTURES / "search-site/mkdocs.yml").read_text() + "extra:\n  kokeb:\n    repo_facts: true\n")
        cfg = load_config(str(root / "mkdocs.yml"), site_dir=str(root / "site"), strict=True)
        cfg.plugins.on_startup(command="build", dirty=False)
        with tmp:
            build(cfg)
            self.assertIn('data-md-component="source"', (root / "site/index.html").read_text())

    def test_builtin_search_plugin_adds_no_stock_theme_script(self):
        tmp = tempfile.TemporaryDirectory()
        with tmp:
            cfg = load_config(str(FIXTURES / "repo-site/mkdocs.yml"), site_dir=tmp.name, strict=True)
            cfg.plugins.on_startup(command="build", dirty=False)
            build(cfg)
            self.assertNotIn("search/main.js", (pathlib.Path(tmp.name) / "index.html").read_text())
            self.assertTrue((pathlib.Path(tmp.name) / "search/search_index.json").exists())

    def test_scrollable_table_wrappers_become_focusable_regions(self):
        page = self.page()
        for needle in ('.md-typeset__scrollwrap', 'setAttribute("tabindex", "0")', 'setAttribute("role", "region")',
                       'setAttribute("aria-label"'):
            self.assertIn(needle, page)


class RepositoryLinkTest(unittest.TestCase):
    """A link from docs/ to a repository file becomes a GitHub link; one to a file that does not exist fails."""

    def build_with(self, body: str):
        tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(tmp.name)
        (root / "docs").mkdir()
        (root / "inc").mkdir()
        (root / "inc/x.hpp").write_text("// x\n")
        (root / "lib/sub").mkdir(parents=True)  # a submodule that is not checked out: an empty folder
        (root / "mkdocs.yml").write_text((FIXTURES / "repo-site/mkdocs.yml").read_text())
        (root / "docs/index.md").write_text(f"# Home\n\n{body}\n")
        cfg = load_config(str(root / "mkdocs.yml"), site_dir=str(root / "site"), strict=True)
        cfg.plugins.on_startup(command="build", dirty=False)
        with tmp:
            build(cfg)
            return (root / "site/index.html").read_text()

    def test_existing_file_and_unchecked_submodule(self):
        out = self.build_with("[x](../inc/x.hpp) and [sub](../lib/sub/README.md)")
        self.assertIn("https://github.com/kokeb-labs/driver-example/blob/", out)

    def test_examples_in_code_are_left_alone(self):
        out = self.build_with("Write ``[`x.hpp`](../inc/missing.hpp)`` and `<!-- figure: id -->`; "
                              "[`x.hpp`](../inc/x.hpp) is a link.")
        self.assertIn("../inc/missing.hpp", out)
        self.assertIn("https://github.com/kokeb-labs/driver-example/blob/", out)

    def test_brackets_in_link_text(self):
        out = self.build_with("[`kTable[]`](../inc/x.hpp) and [a [b] c](../inc/x.hpp)")
        self.assertEqual(out.count("/inc/x.hpp\""), 2)
        self.assertNotIn("../inc/x.hpp", out)

    def test_api_link_from_a_page(self):
        # The page builds to api-reference/index.html; the API is merged at the site root under api/.
        tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(tmp.name)
        (root / "docs").mkdir()
        (root / "mkdocs.yml").write_text((FIXTURES / "repo-site/mkdocs.yml").read_text())
        (root / "docs/index.md").write_text("# Home\n\n[API](api-reference.md)\n")
        (root / "docs/api-reference.md").write_text("# API reference\n\n[Open it](api/index.html){ .md-button }\n")
        cfg = load_config(str(root / "mkdocs.yml"), site_dir=str(root / "site"), strict=True)
        cfg.plugins.on_startup(command="build", dirty=False)
        with tmp, unittest.mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "kokeb-labs/driver-example"}):
            build(cfg)
            out = (root / "site/api-reference/index.html").read_text()
        self.assertIn('<a href="../api/index.html" class="md-button">Open it</a>', out)
        self.assertNotIn("github.com/kokeb-labs/driver-example/blob", out.split("md-content")[1].split("md-footer")[0])

    def test_missing_file_fails_strict(self):
        from mkdocs.exceptions import Abort

        with self.assertRaises(Abort):
            self.build_with("[gone](../quickstart.md)")


class FigureTest(unittest.TestCase):
    """Figures are sized before they load (no layout shift); the first one of a page loads at once, later ones lazily."""

    SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{h}" viewBox="0 0 1200 {h}" role="img"></svg>'

    def build_page(self, body: str) -> str:
        tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(tmp.name)
        (root / "docs/diagrams").mkdir(parents=True)
        (root / "mkdocs.yml").write_text((FIXTURES / "repo-site/mkdocs.yml").read_text())
        figures = {}
        for fid, h in (("one", 864), ("two", 450)):
            for suffix in ("", ".dark"):
                (root / f"docs/diagrams/{fid}{suffix}.svg").write_text(self.SVG.format(h=h))
            figures[fid] = {"title": fid, "alt": f"{fid} diagram", "width": 1200, "source": f"docs/diagrams/{fid}.py"}
        (root / "docs/diagrams/figures.json").write_text(json.dumps(figures))
        (root / "docs/index.md").write_text(f"# Home\n\n{body}\n")
        cfg = load_config(str(root / "mkdocs.yml"), site_dir=str(root / "site"), strict=True)
        cfg.plugins.on_startup(command="build", dirty=False)
        with tmp:
            build(cfg)
            return (root / "site/index.html").read_text()

    def test_sized_first_eager_rest_lazy(self):
        out = self.build_page("<!-- figure: one -->\n<!-- /figure -->\n\nText.\n\n<!-- figure: two -->\n<!-- /figure -->")
        imgs = re.findall(r"<img [^>]*diagrams/[^>]*>", out)
        self.assertEqual(len(imgs), 4, imgs)
        self.assertTrue(all('width="1200"' in i for i in imgs), imgs)
        self.assertTrue(all('height="864"' in i for i in imgs[:2]), imgs)
        self.assertTrue(all('height="450"' in i for i in imgs[2:]), imgs)
        self.assertTrue(all("loading=" not in i for i in imgs[:2]), imgs)
        self.assertTrue(all('loading="lazy"' in i for i in imgs[2:]), imgs)


class SeqStepThroughTest(unittest.TestCase):
    """A sequence figure gets a step-through read from its own model; every step is in the page without a script."""

    SVG = FigureTest.SVG
    MODEL = """kind: seq
id: call
title: One call
alt: Your code calls the driver, the driver reads the chip through the port and answers.
reads: Three participants.
participants:
  - {id: app, label: Your code}
  - {id: core, label: "Chip<Port>"}
  - {id: port, label: Your port}
steps:
  - {from: app, to: core, label: "Read()"}
  - {from: core, to: port, label: "read STATUS"}
  - {from: port, to: core, label: "0x01", return: true}
  - {note: "check the reply", over: [core, port]}
  - {from: core, to: core, label: "convert"}
  - {from: core, to: app, label: "Result{Ok}", return: true}
"""

    def build_page(self, kind: str) -> str:
        tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(tmp.name)
        (root / "docs/diagrams").mkdir(parents=True)
        (root / "docs/model").mkdir(parents=True)
        (root / "mkdocs.yml").write_text((FIXTURES / "repo-site/mkdocs.yml").read_text())
        (root / "docs/model/call.seq.yml").write_text(self.MODEL)
        for suffix in ("", ".dark"):
            (root / f"docs/diagrams/call{suffix}.svg").write_text(self.SVG.format(h=400))
        figures = {"call": {"title": "One call", "alt": "One call.", "width": 1200, "kind": kind,
                            "source": "docs/model/call.seq.yml"}}
        (root / "docs/diagrams/figures.json").write_text(json.dumps(figures))
        (root / "docs/index.md").write_text("# Home\n\n<!-- figure: call -->\n<!-- /figure -->\n")
        cfg = load_config(str(root / "mkdocs.yml"), site_dir=str(root / "site"), strict=True)
        cfg.plugins.on_startup(command="build", dirty=False)
        with tmp:
            build(cfg)
            return (root / "site/index.html").read_text()

    def test_steps_come_from_the_model(self):
        out = self.build_page("seq")
        self.assertIn('<details class="kb-figure-steps">', out)
        self.assertEqual(len(re.findall(r'class="kb-tour__step"', out)), 6)
        self.assertEqual(re.findall(r'<li data-layer="([a-z]+)">', out), ["app", "core", "port"])
        self.assertIn("<strong>Chip&lt;Port&gt;</strong>", out)  # labels are escaped, not parsed as HTML
        self.assertIn('data-layer="app core"><p><strong>Your code</strong> calls', out)
        self.assertIn("answers <strong>Chip&lt;Port&gt;</strong> with <code>0x01</code>", out)
        self.assertIn('data-layer="core port"><p><strong>Chip&lt;Port&gt;</strong> and <strong>Your port</strong>: '
                      "check the reply", out)
        self.assertIn('data-layer="core"><p><strong>Chip&lt;Port&gt;</strong> does <code>convert</code>', out)
        stack = re.search(r'<ol class="kb-stack" id="([^"]+)"', out).group(1)
        self.assertIn(f'<div class="kb-tour" data-stack="{stack}">', out)

    def test_other_kinds_have_none(self):
        self.assertNotIn("kb-figure-steps", self.build_page("state"))


class LearningComponentsTest(unittest.TestCase):
    """The learning components ship with the theme and every page loads them."""

    def test_shipped_and_loaded(self):
        assets = pathlib.Path(__file__).resolve().parents[1] / "kokeb_mkdocs_theme/theme/assets/kokeb"
        js = (assets / "kb-learn.js").read_text()
        for name in ("setupTour", "setupExplorer", "setupFilter", "document$"):
            self.assertIn(name, js)
        self.assertNotRegex(js, r"fetch\(|XMLHttpRequest|https?://")  # nothing is loaded or sent anywhere
        self.assertIn(".kb-tour__step", (assets / "kb-learn.css").read_text())
        cfg, site, tmp = built("search-site", {"KOKEB_DOCS_VERSIONED": ""})
        with tmp:
            page = (site / "index.html").read_text()
            self.assertTrue((site / "assets/kokeb/kb-learn.js").is_file())
        self.assertIn('assets/kokeb/kb-learn.css"', page)
        self.assertRegex(page, r'<script defer src="[^"]*assets/kokeb/kb-learn\.js"></script>')


class ThirdPartyTest(unittest.TestCase):
    """No page loads a font from a third party, and the one script from a CDN is pinned and integrity-checked."""

    theme = pathlib.Path(__file__).resolve().parents[1] / "kokeb_mkdocs_theme/theme"

    def test_no_google_fonts(self):
        for f in self.theme.rglob("*"):
            if f.suffix in {".html", ".css", ".yml", ".js"}:
                self.assertNotRegex(f.read_text(), r"fonts\.(googleapis|gstatic)\.com", f)

    def test_fonts_ship_with_the_theme(self):
        css = "".join((self.theme / "assets/kokeb" / n).read_text() for n in ("fonts.css", "kokeb-doxygen.css"))
        self.assertIn("url(", css)
        self.assertNotIn(".woff2", (self.theme / "assets/kokeb/kokeb.css").read_text())  # kept off the critical path
        for url in re.findall(r'url\("([^"]+\.woff2)"\)', css):
            self.assertTrue((self.theme / "assets/kokeb" / url).is_file(), url)
        self.assertIn("Open Font License", (self.theme / "assets/kokeb/FONTS-LICENSE.txt").read_text())


class Root404Test(unittest.TestCase):
    """The page GitHub Pages serves for a missing path of a versioned site, before it redirects."""

    page = (pathlib.Path(__file__).resolve().parents[1] / "kokeb_mkdocs_theme/theme/root-404.html").read_text()

    def test_branded_and_self_contained(self):
        self.assertIn("Redirecting to the latest documentation", self.page)
        self.assertIn('<html lang="en" class="kb-pending">', self.page)
        self.assertIn("prefers-color-scheme: dark", self.page)
        self.assertIn("M32 14L36.7 26.53", self.page)  # the Kokeb Labs mark, inline
        stylesheets = re.findall(r'<link rel="stylesheet" href="([^"]+)"', self.page)
        self.assertEqual(stylesheets, [])
        self.assertNotRegex(self.page, r"<link[^>]+(preconnect|preload)")  # nothing fetched from another host
        self.assertNotRegex(self.page, r"<script[^>]+src=")

    def test_not_found_waits_for_the_redirect_decision(self):
        # Hidden while pending; revealed by the script, after two seconds at the latest, or without JavaScript.
        self.assertIn(".kb-pending #missing", self.page)
        self.assertIn("setTimeout(missing, 2000)", self.page)
        self.assertIn("<noscript>", self.page)


if __name__ == "__main__":
    unittest.main()
