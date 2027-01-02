# Trigger policy

Which events may start a workflow in this repository and in the repositories made from the templates, and why.

## The rule

A workflow starts only from:

| Trigger | Runs in the context of |
| --- | --- |
| `push` | The pushed branch or tag |
| `pull_request` | The pull request's merge ref, with a read-only token for forks |
| `merge_group` | The merge queue's temporary branch |
| `workflow_call` | The caller's event: one of the rows above |

`release.yml` is the one exception: it starts from `workflow_run` when the self-CI finishes on `main`, and checks out
only the commit that self-CI tested.

Three narrow exceptions, below: the weekly floor-compiler caller, the weekly vulnerability-scan caller, and the
documentation site of this repository after a release. Otherwise not allowed: `workflow_dispatch`, `schedule`,
`pull_request_target`, `issue_comment`, `workflow_run` (outside `release.yml`) and the other events that run in the
default branch's context. To run a workflow again, use **Re-run jobs** on its run; to run it on a branch, push the
branch or open a draft pull request.

The self-CI enforces the rule: `.github/scripts/check_triggers.py` fails on any other trigger in
`.github/workflows/` or in a template's workflows.

## The driver-compatibility exception

`daily-driver-compat.yml` (kb-core, ADR-0045) may use `schedule` and `workflow_dispatch`: once a day it looks for a
driver tag without a compatibility record and tests it. It runs driver code on the default branch, so the file must
keep to this: top-level `permissions: {}`; every job `contents: read`, except `sign`, which may also hold
`id-token: write` and `attestations: write`, only on the default branch; no secrets, no cache, no called workflow, no
computed checkout ref, actions pinned by commit SHA. That `sign` runs no driver code is checked in review, not by the
script.

## The scheduled workflows

There are two, each a caller with a fixed file name. Apart from them and the
[documentation site](#the-documentation-site-after-a-release), everything that uses `schedule` or `workflow_dispatch`
fails, and a new one needs a new exception here, with its reasoning.

### The weekly floor-compiler check

A driver checks every week that it still builds with the oldest compilers it promises (GCC 10 and Clang 13). The
caller is `weekly-floor-compilers.yml` and may use `schedule` and `workflow_dispatch`; no other file may. It is safe
because a scheduled run of it cannot write anything a later run restores, and cannot run code a pull request chose:

- it is only a call of `ru-floor-compilers.yml`: no steps of its own, no secrets, `contents: read` and nothing more;
- the reusable has no `actions/cache` or other restore or save step, so the run leaves nothing in the cache;
- it checks out the default branch only, with no `ref:` input, and every action in it is pinned by a commit SHA;
- the images it runs in are pinned by digest.

`check_triggers.py` enforces all of this: the file name is the only place `schedule` or `workflow_dispatch` is
accepted, a file of that name that does more than the call fails, and the reusable fails on a cache step, a `ref`,
a secret or an action not pinned by SHA.

### The weekly vulnerability scan

A library that publishes a vulnerability snapshot with its documentation (kb-core) checks every week that the data is
fresh. The caller is `weekly-vulnerabilities.yml` and may use `schedule` and `workflow_dispatch`; no other file may.
Unlike the floor check, the run needs a write token: the scan opens one issue (`issues: write`) and the rebuilt site
is pushed to the deployment branch (`contents: write`). It is safe for the same reason as the floor check, that the
run cannot leave anything a later run restores, and cannot run code a pull request chose:

- it is only a call of `ci-vulnerabilities.yml`, either the local file (`./.github/workflows/ci-vulnerabilities.yml`,
  the default branch's own copy) or a copy pinned by a 40-hex commit SHA, never a tag or branch: no steps of its own,
  no secrets, no `ref:` input;
- top-level `permissions: {}`, and for the called job exactly `contents: write` and `issues: write`;
- the reusable has no `actions/cache` or other restore or save step and no `cache:` input other than `false` (a
  call of `ru-mkdocs-publish` passes `cache: false`, see [its guide](ru-mkdocs-publish.md#runs-that-use-no-cache)),
  so the run leaves nothing in the cache; a call of `ci-docs.yml` that passes `refresh_vulnerabilities: true` must
  pass `cache: false` too;
- the reusable checks out the default branch only, with no `ref:` input, and every action in it is pinned by a commit
  SHA;
- every job of the reusable that has `contents: write` (the publish) is guarded by
  `github.ref == format('refs/heads/{0}', github.event.repository.default_branch)`, so a scheduled or dispatched run
  on any other branch cannot publish. A manual dispatch of the caller from another branch therefore only scans.

`check_triggers.py` enforces all of this: the file name is the only place `schedule` or `workflow_dispatch` is
accepted for the scan, a file of that name that does more than the call, asks for other permissions or calls anything
else fails, and `ci-vulnerabilities.yml` fails on a cache step, a `cache:` input, a `ref`, a secret, an unpinned action
or an unguarded write job. A copy of the caller in the other direction does not widen anything: the floor caller still
accepts only `contents: read`.

## The documentation site after a release

`release.yml` makes the release tag with `GITHUB_TOKEN`, and GitHub starts no workflow for such a tag. The site of this
repository therefore got no page for a release, and `latest` stayed at an old version. GitHub makes one exception for
that token: it may start a workflow that has `workflow_dispatch`. So `ci-docs-publish.yml` has that trigger, in this
repository only, and the last job of `release.yml` starts it on the new tag. The other way, a GitHub App token, would
need a stored key. It is safe because the run does no more than a pushed release tag would do:

- it runs in the context of the tag it is started on, with the workflow and the code of that tag. It has no inputs;
- only the site is built: the one job that runs is the call of the local `ru-mkdocs-publish.yml`, with no secrets and no
  ref, and the self-tests in the same file do not run;
- it reads and writes no cache (`cache: false`);
- a person with write access can start it by hand on another branch. That run only builds: `ru-mkdocs-publish` publishes
  from the default branch or a `v*` tag only;
- in `release.yml`, the right to start workflows (`actions: write`) is in a job of its own, which has no checkout and no
  action.

`check_triggers.py` enforces the file name, the absence of inputs, the single call, its permissions and the cache, and
the limits of that job in `release.yml`. A repository made from a template calls `ru-mkdocs-publish` from ci-tools and
not as a local file, so the exception does not hold there.

## Why

A run started by one of those events executes in the context of the default branch. It can write the Actions cache
entries that every later run on `main`, and every release built from `main`, restores. If such a run executes code
it checked out by a computed ref, that code could leave a poisoned cache entry behind
([CodeQL `actions/cache-poisoning/poisonable-step`](https://codeql.github.com/codeql-query-help/actions/actions-cache-poisoning-poisonable-step/)).

Several workflows here must run code checked out by a computed ref: the handbook checker and the template drift
check run ci-tools' own scripts at the commit of the workflow (`job.workflow_sha`), and template drift runs
driver-template's scaffold at the caller's recorded version. Those refs are trusted, but neither CodeQL nor a
reviewer can tell that from the expression alone. Removing the privileged triggers removes the risk instead of
explaining it away: no run of these workflows can write the default branch's cache from code that a pull request
chose.

A manual trigger for the checks bought nothing a re-run does not give: every check already runs on each push and pull
request.

## For callers

Repositories made from driver-template follow the same rule: their workflow files have no `workflow_dispatch`
either, not even the documentation workflow. An ESP-IDF clean build needs no manual input: the caches are keyed by IDF commit and source, and
`gh cache delete --all` empties them when a clean build is wanted.

## Code scanning: untrusted checkout

Code scanning runs `security-and-quality`, which includes `actions/untrusted-checkout/medium`. That query reports
every `actions/checkout` whose `ref:` names a ref, SHA or head in a workflow a pull request can start; it cannot
tell a pinned ci-tools or handbook commit from a pull request's branch. Every reusable workflow here checks out that
way by design, and what the query warns about (a self-hosted runner, a cache or artifact that a privileged workflow
later trusts) is ruled out by this trigger policy, GitHub-hosted runners, read-only tokens and
`persist-credentials: false`. `.github/codeql/codeql-config.yml` therefore excludes the medium variant, with this
reasoning, and keeps `actions/untrusted-checkout/high` (privileged triggers), which reports any regression.
