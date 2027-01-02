#!/usr/bin/env python3
"""Tests for the self-CI check scripts. Run: python .github/scripts/test_checks.py"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def run(script: str, *args: str, cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, os.path.join(HERE, script), *args],
                          cwd=cwd, capture_output=True, text=True)


README = textwrap.dedent("""\
    <!-- permissions-table:start -->
    | Workflow | Caller must grant |
    |---|---|
    | `ru-x.yml` | {row} |
    <!-- permissions-table:end -->
    """)

WORKFLOW = textwrap.dedent("""\
    on: {{ workflow_call: {{}} }}
    {top}jobs:
      a:
        runs-on: ubuntu-latest
        {perms}
        steps: [{{ run: "true" }}]
    """)


class PermissionsContract(unittest.TestCase):
    def check(self, row: str, perms: str, top: str = "permissions: {}\n", caller: str | None = None) -> subprocess.CompletedProcess:
        d = tempfile.mkdtemp()
        wf = os.path.join(d, "wf")
        os.makedirs(wf)
        with open(os.path.join(d, "README.md"), "w") as fh:
            fh.write(README.format(row=row))
        with open(os.path.join(wf, "ru-x.yml"), "w") as fh:
            fh.write(WORKFLOW.format(top=top, perms=perms))
        if caller is not None:
            with open(os.path.join(wf, "ci-x.yml"), "w") as fh:
                fh.write(caller)
        return run("check_permissions.py", "--readme", os.path.join(d, "README.md"), "--workflows", wf)

    def test_match_passes(self):
        r = self.check("`contents: read`", "permissions: { contents: read }")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_job_asks_more_than_documented_fails(self):
        r = self.check("`contents: read`", "permissions: { contents: read, pull-requests: write }")
        self.assertEqual(r.returncode, 1)
        self.assertIn("startup_failure", r.stdout)

    def test_documented_more_than_needed_fails(self):
        r = self.check("`contents: write`", "permissions: { contents: read }")
        self.assertEqual(r.returncode, 1)
        self.assertIn("shrink the row", r.stdout)

    def test_missing_job_permissions_fails(self):
        r = self.check("`contents: read`", "")
        self.assertEqual(r.returncode, 1)

    def test_top_level_permissions_fails(self):
        r = self.check("`contents: read`", "permissions: { contents: read }", top="permissions: { contents: read }\n")
        self.assertEqual(r.returncode, 1)

    def test_missing_top_level_permissions_fails(self):
        r = self.check("`contents: read`", "permissions: { contents: read }", top="")
        self.assertEqual(r.returncode, 1)
        self.assertIn("must be `{}`", r.stdout)

    def test_any_workflow_call_file_is_checked(self):
        d = tempfile.mkdtemp()
        wf = os.path.join(d, "wf")
        os.makedirs(wf)
        with open(os.path.join(d, "README.md"), "w") as fh:
            fh.write(README.format(row="`contents: read`").replace("ru-x.yml", "dco.yml"))
        with open(os.path.join(wf, "dco.yml"), "w") as fh:
            fh.write(WORKFLOW.format(top="permissions: {}\n", perms="permissions: { contents: write }"))
        r = run("check_permissions.py", "--readme", os.path.join(d, "README.md"), "--workflows", wf)
        self.assertEqual(r.returncode, 1)
        self.assertIn("dco.yml", r.stdout)

    def test_empty_permissions_is_none(self):
        r = self.check("none", "permissions: {}")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_local_caller_granting_too_little_fails(self):
        caller = "on: push\npermissions: { contents: read }\njobs:\n  c:\n    uses: ./.github/workflows/ru-x.yml\n"
        r = self.check("`contents: write`", "permissions: { contents: write }", caller=caller)
        self.assertEqual(r.returncode, 1)
        self.assertIn("grants", r.stdout)


class RunTails(unittest.TestCase):
    def check(self, script: str) -> subprocess.CompletedProcess:
        d = tempfile.mkdtemp()
        p = os.path.join(d, "w.yml")
        with open(p, "w") as fh:
            fh.write("jobs:\n  a:\n    steps:\n      - run: |\n" + textwrap.indent(script, " " * 10))
        return run("check_run_tails.py", p)

    def test_bare_and_list_at_end_fails(self):
        self.assertEqual(self.check('echo a\n[ -n "$X" ] && echo set\n').returncode, 1)

    def test_and_list_with_or_passes(self):
        self.assertEqual(self.check('[ -n "$X" ] && echo set || true\n').returncode, 0)

    def test_and_list_not_last_passes(self):
        self.assertEqual(self.check('[ -n "$X" ] && echo set\necho done\n').returncode, 0)

    def test_if_block_passes(self):
        self.assertEqual(self.check('if [ -n "$X" ]; then\n  echo set\nfi\n').returncode, 0)


class FalsyTernary(unittest.TestCase):
    def check(self, expr: str) -> subprocess.CompletedProcess:
        d = tempfile.mkdtemp()
        p = os.path.join(d, "w.yml")
        with open(p, "w") as fh:
            fh.write("jobs:\n  a:\n    steps:\n      - with:\n          x: " + expr + "\n")
        return run("check_falsy_ternary.py", p)

    def test_zero_fails(self):
        r = self.check("${{ inputs.changed_only && 0 || 1 }}")
        self.assertEqual(r.returncode, 1)
        self.assertIn("always the `||` value", r.stdout)

    def test_false_null_and_empty_string_fail(self):
        for falsy in ("false", "null", "''", '""'):
            self.assertEqual(self.check("${{ a && %s || b }}" % falsy).returncode, 1, falsy)

    def test_string_zero_passes(self):
        self.assertEqual(self.check("${{ inputs.changed_only && '0' || '1' }}").returncode, 0)

    def test_truthy_numbers_pass(self):
        self.assertEqual(self.check("${{ a && 1 || 0 }}").returncode, 0)

    def test_shipped_workflows_pass(self):
        wf = pathlib.Path(HERE).parent / "workflows"
        files = sorted(str(f) for f in wf.glob("*.yml"))
        self.assertEqual(run("check_falsy_ternary.py", *files).returncode, 0)


def gate_script() -> str:
    import yaml
    path = os.path.join(HERE, "..", "workflows", "ru-ci-gate.yml")
    with open(path, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    for step in doc["jobs"]["gate"]["steps"]:
        if step.get("name") == "Evaluate needed jobs":
            return step["run"]
    raise AssertionError("gate step not found")


CALLER = textwrap.dedent("""\
    on: pull_request
    jobs:
      build: {runs-on: ubuntu-latest, steps: [{run: "true"}]}
      docs: {runs-on: ubuntu-latest, steps: [{run: "true"}]}
      ci-gate:
        needs: [build, docs]
        if: always()
        uses: kokeb-labs/ci-tools/.github/workflows/ru-ci-gate.yml@v1
    """)


class CiGate(unittest.TestCase):
    def gate(self, needs: dict, allow: str = "", caller: str | None = None) -> subprocess.CompletedProcess:
        import json
        d = tempfile.mkdtemp()
        env = {**os.environ, "NEEDS_JSON": json.dumps(needs), "ALLOW_SKIPPED": allow,
               "VERIFY_NEEDS": "true" if caller is not None else "false",
               "WORKFLOW_REF": "o/r/.github/workflows/ci.yml@refs/pull/1/merge",
               "GITHUB_REPOSITORY": "o/r", "GITHUB_STEP_SUMMARY": os.path.join(d, "summary.md")}
        if caller is not None:
            bindir = os.path.join(d, "bin")
            os.makedirs(bindir)
            with open(os.path.join(d, "caller.yml"), "w") as fh:
                fh.write(caller)
            with open(os.path.join(bindir, "gh"), "w") as fh:
                fh.write(f"#!/bin/sh\ncat '{os.path.join(d, 'caller.yml')}'\n")
            os.chmod(os.path.join(bindir, "gh"), 0o700)  # owner only: a test stub run by this user
            env["PATH"] = bindir + os.pathsep + env["PATH"]
        return subprocess.run(["bash", "-e", "-c", gate_script()], env=env, capture_output=True, text=True)

    def test_all_success_passes(self):
        r = self.gate({"build": {"result": "success"}, "docs": {"result": "success"}})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_failure_fails(self):
        r = self.gate({"build": {"result": "failure"}, "docs": {"result": "success"}})
        self.assertEqual(r.returncode, 1)
        self.assertIn("'build' finished with 'failure'", r.stdout)

    def test_cancelled_fails(self):
        self.assertEqual(self.gate({"build": {"result": "cancelled"}}).returncode, 1)

    def test_skip_not_allowed_fails(self):
        r = self.gate({"build": {"result": "success"}, "docs": {"result": "skipped"}})
        self.assertEqual(r.returncode, 1)

    def test_allowed_skip_passes(self):
        r = self.gate({"build": {"result": "success"}, "docs": {"result": "skipped"}}, allow="docs")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_unknown_allowed_job_fails(self):
        r = self.gate({"build": {"result": "success"}}, allow="dcos")
        self.assertEqual(r.returncode, 1)

    def test_empty_needs_fails(self):
        self.assertEqual(self.gate({}).returncode, 1)

    def test_caller_complete_passes(self):
        r = self.gate({"build": {"result": "success"}, "docs": {"result": "success"}}, caller=CALLER)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_caller_missing_need_fails(self):
        caller = CALLER.replace("needs: [build, docs]", "needs: [build]")
        r = self.gate({"build": {"result": "success"}}, caller=caller)
        self.assertEqual(r.returncode, 1)
        self.assertIn("does not list these jobs in needs: docs", r.stdout)

    def test_caller_without_always_fails(self):
        caller = CALLER.replace("    if: always()\n", "")
        r = self.gate({"build": {"result": "success"}, "docs": {"result": "success"}}, caller=caller)
        self.assertEqual(r.returncode, 1)
        self.assertIn("always()", r.stdout)



def _workflow(name: str) -> dict:
    import yaml
    with open(os.path.join(HERE, "..", "workflows", name), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


DCO_HARNESS = r"""
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const out = { failed: null, errors: [], notices: [], info: [] };
const summary = { addHeading() { return this; }, addRaw() { return this; }, async write() { return this; } };
const core = {
  warning: (m) => out.notices.push(m),
  setFailed: (m) => { out.failed = m; }, error: (m) => out.errors.push(m),
  notice: (m) => out.notices.push(m), info: (m) => out.info.push(m), summary,
};
const getContent = async (q) => {
  out.list_request = q;
  if (input.bot_list === null) throw new Error("Not Found");
  return { data: { content: Buffer.from(input.bot_list).toString("base64") } };
};
const github = { rest: { pulls: { listCommits: "listCommits" }, repos: { getContent } },
                 paginate: async () => input.commits };
const context = { payload: input.payload, eventName: input.event, repo: { owner: "o", repo: "r" } };
Object.assign(process.env, input.env);
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
new AsyncFunction("require", "github", "context", "core", input.script)(require, github, context, core)
  .then(() => console.log(JSON.stringify(out)))
  .catch((e) => { console.error(e); process.exit(2); });
"""


BOT_LIST = pathlib.Path(HERE, "..", "..", "tools", "trusted_bots", "bots.json")
DEPENDABOT = {"login": "dependabot[bot]", "id": 49699333, "type": "Bot"}
WEB_FLOW = {"login": "web-flow", "id": 19864447, "type": "User"}


def _bot_commit(sha: str = "a", author: dict | None = None, committer: dict | None = None,
                verified: bool = True) -> dict:
    """A commit as Dependabot makes them; each argument spoils one part of it."""
    author = DEPENDABOT if author is None else author
    c = _commit(sha, "Bump x\n\nSigned-off-by: dependabot[bot] <support@github.com>\n", name="dependabot[bot]",
                email="49699333+dependabot[bot]@users.noreply.github.com")
    c["author"] = author
    c["committer"] = WEB_FLOW if committer is None else committer
    c["commit"]["verification"] = {"verified": verified, "reason": "valid" if verified else "unsigned"}
    return c


def _commit(sha: str, message: str, name: str = "Ada Lovelace", email: str = "ada@example.org",
            login: str = "ada", user_type: str = "User", parents: int = 1) -> dict:
    return {"sha": sha * 40, "parents": [{}] * parents, "author": {"login": login, "type": user_type},
            "commit": {"message": message, "author": {"name": name, "email": email}}}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Dco(unittest.TestCase):
    def run_dco(self, commits, event="pull_request", allow_bots="true", skip_merges="true", count=None,
                pr_login="ada", association="CONTRIBUTOR", exempt_associations="OWNER,MEMBER", exempt_logins="N3b3x",
                pr_user=None, bot_list=""):
        import json
        step = _workflow("dco.yml")["jobs"]["dco"]["steps"][0]
        payload = {"pull_request": {"number": 1, "commits": len(commits) if count is None else count,
                                    "user": pr_user or {"login": pr_login}, "author_association": association}}
        data = {"script": step["with"]["script"], "commits": commits, "event": event,
                "bot_list": None if bot_list is None else bot_list or BOT_LIST.read_text(encoding="utf-8"),
                "payload": payload if event.startswith("pull_request") else {},
                "env": {"ALLOW_BOTS": allow_bots, "SKIP_MERGE_COMMITS": skip_merges,
                        "EXEMPT_ASSOCIATIONS": exempt_associations, "EXEMPT_LOGINS": exempt_logins,
                        "TOOLS_REPOSITORY": "kokeb-labs/ci-tools", "TOOLS_REF": "abc123"}}
        r = subprocess.run(["node", "-e", DCO_HARNESS], input=json.dumps(data), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    SIGNED = "Fix it\n\nSigned-off-by: Ada Lovelace <ada@example.org>\n"

    def test_signed_off_by_author_passes(self):
        self.assertIsNone(self.run_dco([_commit("a", self.SIGNED)])["failed"])

    def test_case_and_spacing_do_not_matter(self):
        msg = "Fix\n\nsigned-off-by:   ada  lovelace <ADA@Example.org>\n"
        self.assertIsNone(self.run_dco([_commit("a", msg)])["failed"])

    def test_missing_sign_off_fails(self):
        out = self.run_dco([_commit("a", self.SIGNED), _commit("b", "Fix it\n")])
        self.assertIn("1 of 2", out["failed"])
        self.assertIn("no Signed-off-by line", out["errors"][0])

    def test_sign_off_by_someone_else_fails(self):
        msg = "Fix\n\nSigned-off-by: Bob <bob@example.org>\n"
        out = self.run_dco([_commit("a", msg)])
        self.assertIsNotNone(out["failed"])
        self.assertIn("author is ada lovelace <ada@example.org>", out["errors"][0])

    def test_other_email_fails(self):
        msg = "Fix\n\nSigned-off-by: Ada Lovelace <ada@other.example>\n"
        self.assertIsNotNone(self.run_dco([_commit("a", msg)])["failed"])

    def test_sign_off_in_the_body_text_does_not_count(self):
        msg = "Fix\n\nPlease add Signed-off-by: Ada Lovelace <ada@example.org> next time\n"
        self.assertIsNotNone(self.run_dco([_commit("a", msg)])["failed"])

    def on_bot_pr(self, commits, **kw):
        return self.run_dco(commits, pr_user=DEPENDABOT, association="NONE", **kw)

    def test_genuine_bot_commit_skipped_unless_disabled(self):
        out = self.on_bot_pr([_bot_commit()])
        self.assertIsNone(out["failed"])
        self.assertEqual(out["list_request"], {"owner": "kokeb-labs", "repo": "ci-tools", "ref": "abc123",
                                               "path": "tools/trusted_bots/bots.json"})
        self.assertIsNotNone(self.on_bot_pr([_bot_commit()], allow_bots="false")["failed"])

    def test_spoofed_bot_commits_are_checked(self):
        human = {"login": "mallory", "id": 7, "type": "User"}
        no_signature = _bot_commit()
        del no_signature["commit"]["verification"]
        by_name_only = _bot_commit(author=human)
        spoofs = {
            "the bot's email on an unsigned commit": _bot_commit(committer=human, verified=False),
            "signed with the committer's own key": _bot_commit(committer=human),
            "web-flow named but not verified": _bot_commit(verified=False),
            "no verification at all": no_signature,
            "another account behind web-flow's login": _bot_commit(committer=dict(WEB_FLOW, id=7)),
            "no committer account": _bot_commit(committer={}),
            "another account with the bot's login": _bot_commit(author=dict(DEPENDABOT, id=7)),
            "a person who only wrote the bot's name": by_name_only,
            "a bot that is not listed": _bot_commit(author={"login": "evil[bot]", "id": 8, "type": "Bot"}),
        }
        for why, commit in spoofs.items():
            with self.subTest(why):
                self.assertIsNotNone(self.on_bot_pr([commit])["failed"])

    def test_genuine_bot_commit_on_another_authors_pull_request_is_checked(self):
        self.assertIsNotNone(self.run_dco([_bot_commit()])["failed"])
        other = {"login": "evil[bot]", "id": 8, "type": "Bot"}
        self.assertIsNotNone(self.run_dco([_bot_commit()], pr_user=other)["failed"])

    def test_human_commit_on_a_bot_pull_request_is_checked(self):
        out = self.on_bot_pr([_bot_commit(), _commit("b", "Fix the bump\n")])
        self.assertIn("1 of 1", out["failed"])
        self.assertIsNone(self.on_bot_pr([_bot_commit(), _commit("b", self.SIGNED)])["failed"])

    def test_unreadable_or_broken_bot_list_exempts_nobody(self):
        for bot_list in (None, "not json"):
            with self.subTest(bot_list):
                out = self.on_bot_pr([_bot_commit()], bot_list=bot_list)
                self.assertIsNotNone(out["failed"])
                self.assertIn("no bot is exempt", out["notices"][0])

    def test_listed_bots_are_named_with_their_account_id(self):
        import json
        bots = json.loads(BOT_LIST.read_text(encoding="utf-8"))["bots"]
        self.assertEqual([(b["login"], b["id"]) for b in bots], [("dependabot[bot]", 49699333)])
        for bot in bots:
            self.assertTrue(bot["reason"])

    def test_merge_commit_skipped_unless_disabled(self):
        merge = _commit("a", "Merge main\n", parents=2)
        self.assertIsNone(self.run_dco([merge])["failed"])
        self.assertIsNotNone(self.run_dco([merge], skip_merges="false")["failed"])

    def test_no_pull_request_passes_with_notice(self):
        out = self.run_dco([], event="push")
        self.assertIsNone(out["failed"])
        self.assertTrue(out["notices"])

    def test_truncated_commit_list_fails(self):
        self.assertIn("250", self.run_dco([_commit("a", self.SIGNED)], count=300)["failed"])

    def test_member_own_commits_need_no_sign_off(self):
        self.assertIsNone(self.run_dco([_commit("a", "Fix it\n")], association="MEMBER")["failed"])
        self.assertIsNone(self.run_dco([_commit("a", "Fix it\n")], association="OWNER")["failed"])

    def test_outside_contributor_still_signs_off(self):
        for association in ("CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "NONE", "COLLABORATOR"):
            self.assertIsNotNone(self.run_dco([_commit("a", "Fix it\n")], association=association)["failed"])

    def test_someone_elses_commit_in_a_member_pull_request_still_signs_off(self):
        other = _commit("b", "Their fix\n", name="Bob", email="bob@example.org", login="bob")
        out = self.run_dco([_commit("a", "Fix it\n"), other], association="MEMBER")
        self.assertIn("1 of 1", out["failed"])
        self.assertIn("Their fix", out["errors"][0])

    def test_empty_exempt_associations_means_everyone_signs_off(self):
        out = self.run_dco([_commit("a", "Fix it\n")], association="MEMBER", exempt_associations="")
        self.assertIsNotNone(out["failed"])

    def test_default_maintainer_login_is_exempt_even_as_contributor(self):
        commit = _commit("a", "Fix it\n", login="N3b3x")
        self.assertIsNone(self.run_dco([commit], pr_login="N3b3x", association="CONTRIBUTOR")["failed"])

    def test_exempt_login_needs_no_membership(self):
        commit = _commit("a", "Fix it\n", login="Kokeb-Machine")
        self.assertIsNone(self.run_dco([commit], pr_login="kokeb-machine", exempt_logins="kokeb-machine")["failed"])
        self.assertIsNotNone(self.run_dco([commit], pr_login="kokeb-machine")["failed"])


MIT = """MIT License

Copyright (c) 2026 The Kokeb Labs Authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


class OrgStandard(unittest.TestCase):
    def check(self, files: dict[str, str], extra: str = "") -> subprocess.CompletedProcess:
        step = _workflow("org-standard-check.yml")["jobs"]["check"]["steps"][1]
        d = tempfile.mkdtemp()
        for name, body in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, name)) or d, exist_ok=True)
            with open(os.path.join(d, name), "w") as fh:
                fh.write(body)
        env = {**os.environ, "EXTRA_FILES": extra, "GITHUB_STEP_SUMMARY": os.path.join(d, "summary.md")}
        return subprocess.run(["bash", "-e", "-c", step["run"]], cwd=d, env=env, capture_output=True, text=True)

    def standard(self, **override) -> dict[str, str]:
        files = {"README.md": "# x\n", "LICENSE": MIT, "CHANGELOG.md": "# Changelog\n", ".github/CODEOWNERS": "* @o\n"}
        files.update(override)
        return {k: v for k, v in files.items() if v is not None}

    def test_complete_repository_passes(self):
        r = self.check(self.standard())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_rewrapped_mit_passes(self):
        r = self.check(self.standard(LICENSE=" ".join(MIT.split())))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_missing_codeowners_fails(self):
        r = self.check(self.standard(**{".github/CODEOWNERS": None}))
        self.assertEqual(r.returncode, 1)
        self.assertIn(".github/CODEOWNERS is missing", r.stdout)

    def test_empty_changelog_fails(self):
        self.assertEqual(self.check(self.standard(**{"CHANGELOG.md": ""})).returncode, 1)

    def test_other_licence_fails(self):
        other = "Apache License\nVersion 2.0, January 2004\nCopyright (c) 2026 Someone\n"
        r = self.check(self.standard(LICENSE=other))
        self.assertEqual(r.returncode, 1)
        self.assertIn("not the MIT licence", r.stdout)

    def test_mit_without_copyright_line_fails(self):
        r = self.check(self.standard(LICENSE=MIT.replace("Copyright (c) 2026 The Kokeb Labs Authors\n", "")))
        self.assertEqual(r.returncode, 1)
        self.assertIn("no 'Copyright", r.stdout)

    def test_extra_files_are_required(self):
        self.assertEqual(self.check(self.standard(), extra="SECURITY.md").returncode, 1)
        self.assertEqual(self.check(self.standard(**{"SECURITY.md": "x\n"}), extra="SECURITY.md").returncode, 0)


class ContractDiff(unittest.TestCase):
    BASE = textwrap.dedent("""\
        on:
          workflow_call:
            inputs:
              keep: {type: string, required: false, default: ""}
              gone: {type: boolean, required: false, default: false}
        jobs:
          a: {runs-on: ubuntu-latest, permissions: {contents: read}, steps: [{run: "true"}]}
        """)

    def check(self, new: str, changelog: str = "", base_changelog: str = "") -> subprocess.CompletedProcess:
        d = tempfile.mkdtemp()
        wf = os.path.join(d, ".github", "workflows")
        os.makedirs(wf)
        git = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
        git("init", "-q")
        with open(os.path.join(wf, "ru-x.yml"), "w") as fh:
            fh.write(self.BASE)
        with open(os.path.join(d, "CHANGELOG.md"), "w") as fh:
            fh.write(base_changelog)
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
        with open(os.path.join(wf, "ru-x.yml"), "w") as fh:
            fh.write(new)
        with open(os.path.join(d, "CHANGELOG.md"), "w") as fh:
            fh.write(changelog)
        return run("check_contract.py", "--base-ref", "HEAD", cwd=d)

    def test_unchanged_passes(self):
        self.assertEqual(self.check(self.BASE).returncode, 0)

    def test_new_optional_input_passes(self):
        new = self.BASE.replace("      gone:", "      extra: {type: string, required: false, default: x}\n      gone:")
        self.assertEqual(self.check(new).returncode, 0)

    def test_removed_input_fails(self):
        new = "\n".join(l for l in self.BASE.splitlines() if "gone" not in l) + "\n"
        r = self.check(new)
        self.assertEqual(r.returncode, 1)
        self.assertIn("input `gone` removed", r.stdout)

    def test_widened_permissions_fail(self):
        r = self.check(self.BASE.replace("{contents: read}", "{contents: write}"))
        self.assertEqual(r.returncode, 1)

    def test_breaking_recorded_in_changelog_passes(self):
        log = "# Changelog\n\n## [Unreleased]\n\n### Breaking\n\n- removed gone\n\n## [1.0.0]\n"
        new = "\n".join(l for l in self.BASE.splitlines() if "gone" not in l) + "\n"
        self.assertEqual(self.check(new, log).returncode, 0)

    def test_breaking_in_the_new_major_section_passes(self):
        log = "# Changelog\n\n## [Unreleased]\n\n## [2.0.0] - 2026-11-06\n\n### Breaking\n\n- removed gone\n\n## [1.0.0]\n"
        new = "\n".join(l for l in self.BASE.splitlines() if "gone" not in l) + "\n"
        self.assertEqual(self.check(new, log, "# Changelog\n\n## [Unreleased]\n\n## [1.0.0]\n").returncode, 0)

    def test_breaking_under_released_section_does_not_count(self):
        log = "# Changelog\n\n## [Unreleased]\n\n### Added\n\n## [1.0.0]\n\n### Breaking\n"
        new = "\n".join(l for l in self.BASE.splitlines() if "gone" not in l) + "\n"
        self.assertEqual(self.check(new, log, log).returncode, 1)


class ChangelogTest(unittest.TestCase):
    """changelog.py: the release a pull request asks for, and the bump helper."""

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import changelog as cl  # noqa: E402

    BASE = "# Changelog\n\n## [Unreleased]\n\n## [1.2.3] - 2026-01-01\n\n### Fixed\n\n- old\n"

    def chk(self, text, base):
        return self.cl.check(text, base, is_tagged=lambda v: False)

    def test_already_tagged_version_is_not_a_new_release(self):
        text = self.log("## [1.2.9] - 2026-11-06\n\n- x\n\n", "- pending\n\n")
        self.assertEqual(self.cl.check(text, self.BASE, is_tagged=lambda v: v == "1.2.9"), [])

    def log(self, new_section: str, unreleased: str = "") -> str:
        return f"# Changelog\n\n## [Unreleased]\n\n{unreleased}{new_section}## [1.2.3] - 2026-01-01\n\n### Fixed\n\n- old\n"

    def test_no_new_section_is_fine(self):
        self.assertEqual(self.chk(self.log("", "### Added\n\n- pending\n\n"), self.BASE), [])

    def test_next_patch_minor_major_pass(self):
        for v in ("1.2.4", "1.3.0", "2.0.0"):
            self.assertEqual(self.chk(self.log(f"## [{v}] - 2026-11-06\n\n### Fixed\n\n- x\n\n"), self.BASE), [], v)

    def test_skipped_version_fails(self):
        errs = self.chk(self.log("## [1.2.5] - 2026-11-06\n\n- x\n\n"), self.BASE)
        self.assertTrue(any("one step" in e for e in errs), errs)

    def test_breaking_needs_major(self):
        errs = self.chk(self.log("## [1.3.0] - 2026-11-06\n\n### Breaking\n\n- x\n\n"), self.BASE)
        self.assertTrue(any("major" in e for e in errs), errs)

    def test_needs_date_entries_and_empty_unreleased(self):
        errs = self.chk(self.log("## [1.2.4]\n\n### Fixed\n\n", "- left behind\n\n"), self.BASE)
        self.assertEqual(len(errs), 3, errs)

    def test_bump_moves_unreleased(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "CHANGELOG.md"
            p.write_text(self.log("", "### Fixed\n\n- new fix\n\n"))
            self.assertEqual(self.cl.cmd_bump(str(p), "patch", "2026-11-06"), 0)
            text = p.read_text()
            self.assertIn("## [Unreleased]\n\n## [1.2.4] - 2026-11-06\n\n### Fixed\n\n- new fix\n\n## [1.2.3]", text)
            self.assertEqual(self.chk(text, self.BASE), [])

    def test_release_notes_are_the_top_section(self):
        top = self.cl.top_version(self.log("## [1.2.4] - 2026-11-06\n\n### Fixed\n\n- x\n\n"))
        self.assertEqual(top[0], "1.2.4")
        self.assertIn("- x", top[2])


class Triggers(unittest.TestCase):
    CALLER = textwrap.dedent("""\
        name: Weekly floor compilers
        on:
          schedule:
            - cron: "17 4 * * 1"
          workflow_dispatch:
        permissions: {}
        jobs:
          floor:
            uses: kokeb-labs/ci-tools/.github/workflows/ru-floor-compilers.yml@v1
            permissions:
              contents: read
        """)

    def check(self, name: str, text: str, beside: str = "") -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / name
            path.write_text(text)
            if beside:
                (pathlib.Path(tmp) / beside).write_text("")
            return run("check_triggers.py", str(path))

    def test_the_floor_caller_may_be_scheduled(self):
        self.assertEqual(self.check("weekly-floor-compilers.yml", self.CALLER).returncode, 0)

    def test_any_other_scheduled_workflow_fails(self):
        self.assertEqual(self.check("nightly.yml", self.CALLER).returncode, 1)
        self.assertEqual(self.check("ci-floor-compilers.yml", self.CALLER).returncode, 1)

    def test_the_floor_caller_must_stay_narrow(self):
        for label, text in (
                ("steps", self.CALLER + "            steps: []\n"),
                ("secrets", self.CALLER + "            secrets: inherit\n"),
                ("write", self.CALLER.replace("contents: read", "contents: write")),
                ("other reusable", self.CALLER.replace("ru-floor-compilers", "ru-host-quality")),
                ("pull_request_target", self.CALLER.replace("workflow_dispatch:", "pull_request_target:"))):
            self.assertEqual(self.check("weekly-floor-compilers.yml", text).returncode, 1, label)

    def test_the_floor_reusable_has_no_cache_ref_secret_or_unpinned_action(self):
        sha = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        ok = ("on:\n  workflow_call:\npermissions: {}\njobs:\n  floor:\n    runs-on: x\n    steps:\n"
              f"      - uses: actions/checkout@{sha}\n")
        self.assertEqual(self.check("ru-floor-compilers.yml", ok).returncode, 0)
        for label, text in (
                ("tag pin", ok.replace(sha, "v4")),
                ("cache", ok + f"      - uses: actions/cache@{sha}\n"),
                ("ref", ok + "        with:\n          ref: ${{ github.event.inputs.x }}\n"),
                ("secrets", ok + "      - run: echo ${{ secrets.TOKEN }}\n")):
            self.assertEqual(self.check("ru-floor-compilers.yml", text).returncode, 1, label)

    VULN_CALLER = textwrap.dedent("""\
        name: Weekly vulnerability scan
        on:
          schedule:
            - cron: "17 5 * * 1"
          workflow_dispatch:
        permissions: {}
        jobs:
          scan:
            uses: ./.github/workflows/ci-vulnerabilities.yml
            permissions:
              contents: write
              issues: write
        """)
    SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"
    VULN_REUSABLE = textwrap.dedent("""\
        on:
          push:
            branches: [main]
          workflow_call:
        permissions: {}
        jobs:
          scan:
            runs-on: ubuntu-24.04
            permissions:
              contents: read
              issues: write
            steps:
              - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
          publish:
            needs: scan
            if: ${{ github.ref == format('refs/heads/{0}', github.event.repository.default_branch) }}
            permissions:
              contents: write
            uses: ./.github/workflows/ci-docs.yml
            with:
              refresh_vulnerabilities: true
              cache: false
        """)

    def test_the_vulnerability_caller_may_be_scheduled(self):
        self.assertEqual(self.check("weekly-vulnerabilities.yml", self.VULN_CALLER).returncode, 0)
        pinned = self.VULN_CALLER.replace(
            "./.github/workflows/ci-vulnerabilities.yml",
            f"kokeb-labs/kb-core/.github/workflows/ci-vulnerabilities.yml@{self.SHA}")
        self.assertEqual(self.check("weekly-vulnerabilities.yml", pinned).returncode, 0)

    def test_the_vulnerability_exception_is_only_for_its_file_name(self):
        for name in ("nightly.yml", "ci-vulnerabilities.yml", "weekly-floor-compilers.yml", "weekly-vulnerability.yml"):
            self.assertEqual(self.check(name, self.VULN_CALLER).returncode, 1, name)
        # and the floor caller keeps its own rules: it may not call the vulnerability scan with write permissions
        self.assertEqual(self.check("weekly-floor-compilers.yml", self.CALLER.replace(
            "contents: read", "contents: write\n      issues: write")).returncode, 1)

    def test_the_vulnerability_caller_must_stay_narrow(self):
        for label, text in (
                ("steps", self.VULN_CALLER + "    steps: []\n"),
                ("secrets", self.VULN_CALLER + "    secrets: inherit\n"),
                ("ref input", self.VULN_CALLER + "    with:\n      ref: ${{ github.event.inputs.x }}\n"),
                ("no job permissions", self.VULN_CALLER.replace(
                    "    permissions:\n      contents: write\n      issues: write\n", "")),
                ("read only", self.VULN_CALLER.replace("contents: write", "contents: read")),
                ("more than needed", self.VULN_CALLER + "      pull-requests: write\n"),
                ("no issues", self.VULN_CALLER.replace("      issues: write\n", "")),
                ("top-level write", self.VULN_CALLER.replace("permissions: {}", "permissions:\n  contents: write")),
                ("other reusable", self.VULN_CALLER.replace("ci-vulnerabilities", "ci-docs")),
                ("tag-pinned remote", self.VULN_CALLER.replace(
                    "./.github/workflows/ci-vulnerabilities.yml",
                    "kokeb-labs/kb-core/.github/workflows/ci-vulnerabilities.yml@v1")),
                ("branch-pinned remote", self.VULN_CALLER.replace(
                    "./.github/workflows/ci-vulnerabilities.yml",
                    "kokeb-labs/kb-core/.github/workflows/ci-vulnerabilities.yml@main")),
                ("pull_request_target too", self.VULN_CALLER.replace(
                    "  workflow_dispatch:", "  workflow_dispatch:\n  pull_request_target:"))):
            self.assertEqual(self.check("weekly-vulnerabilities.yml", text).returncode, 1, label)

    def test_the_vulnerability_reusable_accepts_the_guarded_pinned_cache_free_scan(self):
        self.assertEqual(self.check("ci-vulnerabilities.yml", self.VULN_REUSABLE).returncode, 0)

    def test_the_vulnerability_reusable_has_no_cache_ref_secret_unpinned_action_or_open_publish(self):
        ok = self.VULN_REUSABLE
        sha = self.SHA
        for label, text in (
                ("tag pin", ok.replace(sha, "v4")),
                ("cache action", ok.replace("    steps:", f"    steps:\n      - uses: actions/cache@{sha}")),
                ("pip cache", ok.replace(f"      - uses: actions/checkout@{sha}",
                                         f"      - uses: actions/setup-python@{sha}\n        with:\n          cache: pip")),
                ("cache true to the docs", ok.replace("cache: false", "cache: true")),
                ("no cache input to the docs", ok.replace("      cache: false\n", "")),
                ("ref", ok.replace(f"      - uses: actions/checkout@{sha}",
                                   f"      - uses: actions/checkout@{sha}\n        with:\n          ref: ${{{{ inputs.x }}}}")),
                ("secrets", ok + "    secrets: inherit\n"),
                ("publish without a guard", ok.replace(
                    "    if: ${{ github.ref == format('refs/heads/{0}', github.event.repository.default_branch) }}\n", "")),
                ("publish guarded by something else", ok.replace("github.ref ==", "github.event_name =="))):
            self.assertEqual(self.check("ci-vulnerabilities.yml", text).returncode, 1, label)

    def test_a_cache_free_docs_call_that_does_not_refresh_needs_no_cache_input(self):
        text = self.VULN_REUSABLE.replace("      refresh_vulnerabilities: true\n", "").replace(
            "      cache: false\n", "")
        self.assertEqual(self.check("ci-vulnerabilities.yml", text).returncode, 0)


    DOCS_SITE = textwrap.dedent("""\
        on:
          push:
            branches: [main]
            tags: ['v*']
          pull_request:
          workflow_dispatch:
        permissions:
          contents: read
        jobs:
          docs:
            uses: ./.github/workflows/ru-mkdocs-publish.yml
            permissions:
              contents: write
            with:
              deploy: true
              cache: ${{ github.event_name != 'workflow_dispatch' }}
          selftest:
            if: ${{ github.event_name != 'workflow_dispatch' }}
            uses: ./.github/workflows/ru-docs-publish.yml
            permissions:
              contents: write
        """)

    def test_the_documentation_site_may_be_started_by_the_release(self):
        self.assertEqual(self.check("ci-docs-publish.yml", self.DOCS_SITE).returncode, 0)
        here = os.path.join(HERE, "..", "workflows")
        for name in ("ci-docs-publish.yml", "release.yml"):
            self.assertEqual(run("check_triggers.py", os.path.join(here, name)).returncode, 0, name)

    def test_the_documentation_exception_is_only_for_its_file_name(self):
        for name in ("docs.yml", "ci-docs.yml", "release.yml", "ru-mkdocs-publish.yml", "weekly-vulnerabilities.yml"):
            self.assertEqual(self.check(name, self.DOCS_SITE).returncode, 1, name)

    def test_the_documentation_exception_must_stay_narrow(self):
        ok = self.DOCS_SITE
        local = "./.github/workflows/ru-mkdocs-publish.yml"
        for label, text in (
                ("a repository that calls ci-tools", ok.replace(
                    local, "kokeb-labs/ci-tools/.github/workflows/ru-mkdocs-publish.yml@v1")),
                ("pinned remote", ok.replace(
                    local, f"kokeb-labs/ci-tools/.github/workflows/ru-mkdocs-publish.yml@{self.SHA}")),
                ("inputs", ok.replace("  workflow_dispatch:", "  workflow_dispatch:\n    inputs:\n      tag: {}")),
                ("a self-test that runs too", ok.replace(
                    "    if: ${{ github.event_name != 'workflow_dispatch' }}\n", "")),
                ("a self-test under another condition", ok.replace(
                    "    if: ${{ github.event_name != 'workflow_dispatch' }}", "    if: ${{ always() }}")),
                ("a condition that only contains the guard", ok.replace(
                    "    if: ${{ github.event_name != 'workflow_dispatch' }}",
                    "    if: ${{ github.event_name != 'workflow_dispatch' || true }}")),
                ("cache", ok.replace("cache: ${{ github.event_name != 'workflow_dispatch' }}", "cache: true")),
                ("no cache input", ok.replace(
                    "      cache: ${{ github.event_name != 'workflow_dispatch' }}\n", "")),
                ("secrets", ok.replace("    with:\n", "    secrets: inherit\n    with:\n")),
                ("ref", ok.replace("      deploy: true\n", "      deploy: true\n      theme_ref: x\n")),
                ("more rights", ok.replace(
                    "      contents: write\n    with", "      contents: write\n      actions: write\n    with")),
                ("top-level write", ok.replace("  contents: read", "  contents: write")),
                ("schedule too", ok.replace("  workflow_dispatch:", "  workflow_dispatch:\n  schedule: []")),
                ("workflow_run too", ok.replace("  workflow_dispatch:", "  workflow_dispatch:\n  workflow_run: {}"))):
            self.assertNotEqual(text, ok, label)
            self.assertEqual(self.check("ci-docs-publish.yml", text).returncode, 1, label)

    def test_a_release_job_that_starts_a_workflow_uses_nothing(self):
        ok = ("on:\n  workflow_run: {}\npermissions: {}\njobs:\n  docs-site:\n    runs-on: x\n"
              "    permissions:\n      actions: write\n    steps:\n      - run: gh workflow run x.yml\n")
        here = "ru-mkdocs-publish.yml"  # the file that makes it this repository
        self.assertEqual(self.check("release.yml", ok, here).returncode, 0)
        self.assertEqual(self.check("release.yml", ok.replace("actions: write", "actions: write\n      contents: write")
                                    ).returncode, 0, "a caller's release.yml")
        for label, text in (
                ("checkout", ok + f"      - uses: actions/checkout@{self.SHA}\n"),
                ("more rights", ok.replace("actions: write", "actions: write\n      contents: write")),
                ("write-all", ok.replace("permissions:\n      actions: write", "permissions: write-all")),
                ("dispatch", ok.replace("  workflow_run: {}", "  workflow_dispatch:"))):
            self.assertEqual(self.check("release.yml", text, here).returncode, 1, label)


class CompatTrigger(unittest.TestCase):
    """daily-driver-compat.yml may run on a schedule only in its narrow shape."""

    WORKFLOW = textwrap.dedent("""\
        on: {schedule: [{cron: "1 2 * * *"}]}
        permissions: {}
        jobs:
          look:
            runs-on: ubuntu-24.04
            permissions: {contents: read}
            steps: [{run: echo}]
          sign:
            if: github.ref == format('refs/heads/{0}', github.event.repository.default_branch)
            runs-on: ubuntu-24.04
            permissions: {contents: read, id-token: write, attestations: write}
            steps: [{run: echo}]
        """)

    def check(self, text: str, name: str = "daily-driver-compat.yml") -> int:
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / name
            path.write_text(text, encoding="utf-8")
            return run("check_triggers.py", str(path)).returncode

    def test_narrow_shape_passes(self) -> None:
        self.assertEqual(self.check(self.WORKFLOW), 0)

    def test_other_name_fails(self) -> None:
        self.assertNotEqual(self.check(self.WORKFLOW, "daily-other.yml"), 0)

    def test_wider_permission_fails(self) -> None:
        self.assertNotEqual(self.check(self.WORKFLOW.replace("{contents: read}", "{contents: write}")), 0)

    def test_unguarded_signer_fails(self) -> None:
        self.assertNotEqual(self.check(self.WORKFLOW.replace("default_branch", "name")), 0)


class PublishOrder(unittest.TestCase):
    """ru-mkdocs-publish never replaces a site published from a newer commit with an older one."""

    def test_only_an_older_commit_is_skipped(self):
        import yaml
        with open(os.path.join(HERE, "..", "workflows", "ru-mkdocs-publish.yml"), encoding="utf-8") as fh:
            steps = yaml.safe_load(fh)["jobs"]["deploy"]["steps"]
        script = next(s["run"] for s in steps if s.get("id") == "order")
        with tempfile.TemporaryDirectory() as d:
            def git(*args):
                return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                                      check=True, capture_output=True, text=True).stdout.strip()

            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "old")
            old = git("rev-parse", "HEAD")
            git("commit", "-q", "--allow-empty", "-m", "new")
            new = git("rev-parse", "HEAD")
            git("remote", "add", "origin", d)

            def stale(commit, published):
                git("checkout", "-q", "-B", "gh-pages", old)
                git("commit", "-q", "--allow-empty", "-m", f"Publish docs dev from {published[:12]}")
                git("commit", "-q", "--allow-empty", "-m", "Add API reference to docs dev")
                out = os.path.join(d, "output")
                open(out, "w", encoding="utf-8").close()
                env = {"PATH": os.environ["PATH"], "GITHUB_OUTPUT": out, "GITHUB_SHA": commit, "BRANCH": "gh-pages",
                       "SUBJECT": "Publish docs dev from"}
                subprocess.run(["bash", "-e", "-c", script], cwd=d, env=env, check=True, capture_output=True)
                with open(out, encoding="utf-8") as fh:
                    return "stale=true" in fh.read()

            self.assertTrue(stale(old, new))
            self.assertFalse(stale(new, old))
            self.assertFalse(stale(new, new))


if __name__ == "__main__":
    unittest.main()
