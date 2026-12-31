"""The latest alias: full releases before the development version, never a release candidate for longer than needed."""

import contextlib
import io
import json
import unittest
import unittest.mock

from kokeb_mkdocs_theme.latest import main, takes_latest


def site(*versions, latest=None):
    return [{"version": v, "title": v, "aliases": ["latest"] if v == latest else []} for v in versions]


class LatestTests(unittest.TestCase):
    def test_no_release(self):
        self.assertTrue(takes_latest("dev", []))
        self.assertTrue(takes_latest("dev", site("dev", latest="dev")))

    def test_only_candidates(self):
        held = site("dev", "v0.1.0-rc.3", "v0.1.0-rc.2", "v0.1.0-rc.1", latest="v0.1.0-rc.1")
        self.assertTrue(takes_latest("dev", held), "the development version takes it back from a candidate")
        self.assertFalse(takes_latest("v0.1.0-rc.4", held))
        self.assertFalse(takes_latest("v0.1.0-rc.4", site("dev", latest="dev")))

    def test_candidate_is_the_first_version(self):
        self.assertTrue(takes_latest("v0.1.0-rc.1", []))
        self.assertTrue(takes_latest("dev", site("v0.1.0-rc.1", latest="v0.1.0-rc.1")))

    def test_first_full_release(self):
        self.assertTrue(takes_latest("v0.1.0", site("dev", "v0.1.0-rc.1", latest="dev")))
        self.assertTrue(takes_latest("v0.1.0", site("dev", "v0.1.0-rc.1", latest="v0.1.0-rc.1")))

    def test_after_a_full_release(self):
        held = site("dev", "v1.0.0", latest="v1.0.0")
        self.assertFalse(takes_latest("v1.1.0-rc.1", held))
        self.assertFalse(takes_latest("dev", held))
        self.assertTrue(takes_latest("v1.1.0", held))

    def test_older_full_release_built_again(self):
        held = site("dev", "v1.10.0", "v1.9.0", latest="v1.10.0")
        self.assertFalse(takes_latest("v1.9.0", held))
        self.assertFalse(takes_latest("v1.9.1", held))
        self.assertTrue(takes_latest("v1.10.0", held))

    def test_minor_versions_and_other_names(self):
        held = site("dev", "1.16", "1.0", latest="1.16")
        self.assertTrue(takes_latest("1.37", held))
        self.assertFalse(takes_latest("1.9", held))
        self.assertTrue(takes_latest("main", site("main"), dev="main"))

    def test_no_holder(self):
        self.assertTrue(takes_latest("dev", site("dev", "v1.0.0")), "the site root must resolve")

    def test_command(self):
        for stdin, version, want in (("", "dev", "latest\n"), (json.dumps(site("v1.0.0", latest="v1.0.0")), "dev", "")):
            out = io.StringIO()
            with unittest.mock.patch("sys.stdin", io.StringIO(stdin)), contextlib.redirect_stdout(out):
                self.assertEqual(main([version]), 0)
            self.assertEqual(out.getvalue(), want)


if __name__ == "__main__":
    unittest.main()
