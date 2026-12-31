"""publish-root and publish-version: the site that was built and checked is what reaches the deployment branch."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

from kokeb_mkdocs_theme.publish import publish_root


def git(cwd, *args) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class PublishRootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = pathlib.Path(self.tmp.name)
        self.origin, self.clone, self.site = t / "origin.git", t / "clone", t / "site"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.clone)], check=True, capture_output=True)
        for k, v in (("user.name", "test"), ("user.email", "test@example.invalid"), ("commit.gpgsign", "false")):
            git(self.clone, "config", k, v)
        (self.clone / "mkdocs.yml").write_text("site_name: x\n")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-q", "-m", "source")
        git(self.clone, "push", "-q", "origin", "main")
        self.site.mkdir()
        (self.site / "index.html").write_text("<h1>v1</h1>")
        (self.site / "sub").mkdir()
        (self.site / "sub/index.html").write_text("sub")

    def tearDown(self):
        self.tmp.cleanup()

    def files(self) -> set[str]:
        return set(git(self.clone, "ls-tree", "-r", "--name-only", "gh-pages").splitlines())

    def push(self):
        git(self.clone, "push", "-q", "origin", "gh-pages")

    def test_creates_orphan_branch(self):
        self.assertTrue(publish_root(self.site, self.clone, "gh-pages", "Publish"))
        self.assertEqual(self.files(), {".nojekyll", "index.html", "sub/index.html"})
        # An orphan: no history shared with main.
        self.assertEqual(git(self.clone, "rev-list", "--count", "gh-pages"), "1")

    def test_replaces_old_site_and_is_idempotent(self):
        publish_root(self.site, self.clone, "gh-pages", "Publish")
        # A stale custom domain and an old file sit on the branch.
        git(self.clone, "worktree", "add", "-q", str(pathlib.Path(self.tmp.name) / "wt"), "gh-pages")
        wt = pathlib.Path(self.tmp.name) / "wt"
        (wt / "CNAME").write_text("docs.example.org\n")
        (wt / "old.html").write_text("old")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "manual")
        git(self.clone, "worktree", "remove", str(wt))
        self.push()
        git(self.clone, "branch", "-D", "gh-pages")  # the remote branch is the truth
        (self.site / "index.html").write_text("<h1>v2</h1>")
        (self.site / "sub/index.html").unlink()
        (self.site / "sub").rmdir()
        self.assertTrue(publish_root(self.site, self.clone, "gh-pages", "Publish 2"))
        self.assertEqual(self.files(), {".nojekyll", "index.html"})
        self.assertEqual(git(self.clone, "show", "gh-pages:index.html"), "<h1>v2</h1>")
        # A fast-forward of the remote branch: never needs a force push.
        git(self.clone, "merge-base", "--is-ancestor", "origin/gh-pages", "gh-pages")
        self.push()
        self.assertFalse(publish_root(self.site, self.clone, "gh-pages", "Publish 3"))

    def test_custom_domain_comes_from_the_site(self):
        (self.site / "CNAME").write_text("docs.example.org\n")
        publish_root(self.site, self.clone, "gh-pages", "Publish")
        self.assertEqual(git(self.clone, "show", "gh-pages:CNAME"), "docs.example.org")

    def test_refuses_a_folder_that_is_not_a_site(self):
        (self.site / "index.html").unlink()
        with self.assertRaises(SystemExit):
            publish_root(self.site, self.clone, "gh-pages", "Publish")


WORKFLOW = pathlib.Path(__file__).resolve().parents[3] / ".github/workflows/ru-mkdocs-publish.yml"
CONFIG = """site_name: Test
repo_url: https://github.com/kokeb-labs/test
docs_dir: docs
theme: {name: kokeb}
plugins:
  - kokeb
"""
# What a caller passes as check_commands: a page of the repository written anew, and a page that is not in git at all.
CHECKS = """printf '# Scan\\n\\nchecked 2026-12-31\\n' > docs/scan.md
printf '# New\\n\\nnot in the repository\\n' > docs/new.md
"""


@unittest.skipUnless(shutil.which("bash") and WORKFLOW.is_file(), "needs bash and the workflow of this repository")
class PublishVersionTest(PublishRootTest):
    """The scripts of the workflow itself, step by step: check_commands and the build in one clone, the publish in a
    fresh one, as the two jobs of the workflow do."""

    test_creates_orphan_branch = test_replaces_old_site_and_is_idempotent = None
    test_custom_domain_comes_from_the_site = test_refuses_a_folder_that_is_not_a_site = None

    def setUp(self):
        super().setUp()
        self.jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
        (self.clone / "docs").mkdir()
        (self.clone / "mkdocs.yml").write_text(CONFIG)
        (self.clone / "docs/index.md").write_text("# Home\n\nText.\n")
        (self.clone / "docs/scan.md").write_text("# Scan\n\nchecked 2026-12-20\n")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-q", "-m", "docs")
        git(self.clone, "push", "-q", "origin", "main")
        self.n = 0

    def step(self, job: str, name: str, cwd: pathlib.Path, temp: pathlib.Path, **env):
        script = next(s["run"] for s in self.jobs[job]["steps"] if s.get("name", "").startswith(name))
        path = os.pathsep.join([str(pathlib.Path(sys.executable).parent), os.environ["PATH"]])
        env = {**os.environ, "PATH": path, "PYTHONUTF8": "1", "RUNNER_TEMP": temp.as_posix(), "CONFIG": "mkdocs.yml",
               "GITHUB_STEP_SUMMARY": (temp / "summary").as_posix(), "GITHUB_REPOSITORY": "kokeb-labs/test",
               "GITHUB_SHA": git(cwd, "rev-parse", "HEAD"), **env}
        run = subprocess.run([shutil.which("bash"), "-c", script], cwd=cwd, env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def publish(self, version: str, checks: str = CHECKS):
        self.n += 1
        built, fresh, temp = (pathlib.Path(self.tmp.name) / f"{k}{self.n}" for k in ("build", "deploy", "temp"))
        temp.mkdir()
        for clone in (built, fresh):
            subprocess.run(["git", "clone", "-q", str(self.origin), str(clone)], check=True, capture_output=True)
        self.step("build", "Drift checks", built, temp, CHECKS=checks)
        self.step("build", "Build the site", built, temp)
        (temp / "site/api").mkdir()
        (temp / "site/api/index.html").write_text(f"api {version}")
        (temp / "site").rename(temp / "built")  # the artifact between the two jobs
        self.step("deploy", "Publish with mike", fresh, temp, BRANCH="gh-pages", VERSION=version, DEV="dev",
                  LATEST="latest", PRUNE="true")

    def show(self, path: str) -> str:
        return git(self.origin, "show", f"gh-pages:{path}")

    def held(self) -> dict[str, list[str]]:
        return {v["version"]: v["aliases"] for v in json.loads(self.show("versions.json"))}

    def test_generated_content_arrives_in_every_kind_of_version(self):
        self.publish("dev")
        self.assertIn("checked 2026-12-31", self.show("dev/scan/index.html"))
        self.assertIn("not in the repository", self.show("dev/new/index.html"))
        self.assertEqual(self.show("dev/api/index.html"), "api dev")
        self.assertEqual(self.held(), {"dev": ["latest"]})
        self.assertEqual(self.show("latest"), "dev")  # the symbolic link
        self.assertTrue('href="https://kokeb-labs.github.io/test/latest/scan/"' in self.show("dev/scan/index.html"),
                        "the canonical address is the one of the latest version")
        self.assertIn("latest/", self.show("index.html"))
        self.assertIn("versions.json", self.show("404.html"))

        self.publish("v1.0.0-rc.1", "true")
        self.assertIn("checked 2026-12-20", self.show("v1.0.0-rc.1/scan/index.html"))
        self.assertIn("checked 2026-12-31", self.show("dev/scan/index.html"))  # other versions stay as they are
        self.assertEqual(self.held(), {"dev": ["latest"], "v1.0.0-rc.1": []})

        self.publish("v1.0.0")
        self.assertIn("checked 2026-12-31", self.show("v1.0.0/scan/index.html"))
        self.assertEqual(self.held(), {"dev": [], "v1.0.0-rc.1": [], "v1.0.0": ["latest"]})
        self.assertEqual(self.show("latest"), "v1.0.0")

        self.publish("dev", "true")  # a page that is no longer generated leaves the version
        files = git(self.origin, "ls-tree", "-r", "--name-only", "gh-pages").splitlines()
        self.assertNotIn("dev/new/index.html", files)
        self.assertIn("v1.0.0/new/index.html", files)
        self.publish("dev", "true")  # the same commit again (a re-run) is no error

    def test_the_publish_job_builds_nothing_and_runs_on_no_pull_request(self):
        deploy = self.jobs["deploy"]
        scripts = "\n".join(s.get("run", "") for s in deploy["steps"])
        self.assertNotIn("mike deploy", scripts)
        self.assertNotIn("mkdocs build", scripts)
        self.assertIn("github.event_name != 'pull_request'", deploy["if"])
        self.assertEqual(deploy["permissions"], {"contents": "write"})
        self.assertEqual(self.jobs["build"]["permissions"], {"contents": "read"})


if __name__ == "__main__":
    unittest.main()
