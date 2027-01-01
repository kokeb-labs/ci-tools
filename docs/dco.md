# dco

Fail a pull request when any of its commits lacks a `Signed-off-by:` line that matches the commit's author.

`dco.yml` enforces the [Developer Certificate of Origin](https://developercertificate.org/) that every Kokeb Labs
repository asks of its contributors. It reads the pull request's commits through the GitHub API with
`actions/github-script`; it checks out nothing, so no code of the pull request runs.

## What it does

1. Lists the commits of the pull request (up to 250, the API's limit; a longer pull request fails with a message).
2. Skips merge commits (`skip_merge_commits`) and the genuine commits of [listed bots](#bots) (`allow_bots`).
3. Skips the pull request author's own commits when GitHub gives that author an association in
   `exempt_associations` (by default `OWNER` and `MEMBER`: the organisation's own people) or their login is in
   `exempt_logins` (by default the maintainer, `N3b3x`). GitHub reports a member whose membership is private as
   `CONTRIBUTOR`, so a login list is the reliable way to name the maintainers. The association and the login come
   from GitHub, not from the commits. Commits by anyone else in that pull request, and every commit of an outside
   contributor (including an outside `COLLABORATOR`), still need a sign-off. Set both inputs to `""` to make
   everyone sign off.
4. Accepts a commit when one of its `Signed-off-by: Name <email>` trailers has the author's name and email,
   compared without case and with runs of spaces collapsed.
5. Fails with one error per commit and a table in the job summary: the commit, its subject, and the sign-off it
   has (or that it has none).

On an event without a pull request (a push, `merge_group`) it passes with a notice.

## Bots

The bots that need no sign-off are named, each with its account id, in
[`tools/trusted_bots/bots.json`](https://github.com/kokeb-labs/ci-tools/blob/main/tools/trusted_bots/bots.json):
today Dependabot only. Add a bot by a reviewed pull request to that file; a caller cannot add one. Both this
workflow and [`ru-repo-checks`](ru-repo-checks.md) read it at their own commit, and exempt nobody if they cannot.

A commit's author is only text, and GitHub shows any commit that carries a bot's email as the bot's. So a commit of a
listed bot is skipped only when all of this holds:

- the bot opened the pull request;
- GitHub resolves the commit's author to the bot (login and account id);
- GitHub committed it (`web-flow`) and its signature verifies.

Every other commit of that pull request is checked, a maintainer's fix included. A bot's commit that a person rebases
is no longer the bot's: ask the bot to rebase or recreate it instead. A bot that does not commit through GitHub's API
(unsigned commits) cannot pass this way; sign its commits off.

## Caller

```yaml
on:
  pull_request:

jobs:
  dco:
    uses: kokeb-labs/ci-tools/.github/workflows/dco.yml@v1
    permissions:
      contents: read
      pull-requests: read
```

Put it in the same workflow as the [CI gate](ru-ci-gate.md) and list it in the gate's `needs`, so the sign-off is
part of the one required check.

## Jobs and permissions

<!-- generated: jobs-dco -->
| Job | Permissions | Steps |
| --- | --- | --- |
| `dco` (DCO) | `contents: read`, `pull-requests: read` | Check the sign-off of every commit |
<!-- /generated -->

## Inputs

<!-- generated: inputs-dco -->
| Input | Type | Default | Description |
| --- | --- | --- | --- |
| `allow_bots` | boolean | `true` | Accept without a sign-off the genuine commits of the bots named in ci-tools tools/trusted_bots/bots.json (Dependabot), on the pull requests those bots open. Genuine: GitHub committed and signed the commit. Every other commit of such a pull request is still checked. |
| `skip_merge_commits` | boolean | `true` | Accept merge commits (more than one parent) without a sign-off; they add no authored change of their own. |
| `exempt_associations` | string | `OWNER,MEMBER` | Pull request authors whose association with the repository (GitHub's author_association, such as OWNER, MEMBER or COLLABORATOR) exempts their own commits from the sign-off, separated by commas or spaces. Empty: everyone signs off. Commits by anyone else in the same pull request still need a sign-off. |
| `exempt_logins` | string | `N3b3x` | GitHub logins whose pull requests are treated like an exempt association, separated by commas or spaces. GitHub reports a member whose organisation membership is private as CONTRIBUTOR, so the organisation's maintainers are listed here by login (the same owner as CODEOWNERS); a machine user goes here too. |
<!-- /generated -->

## When it fails

| Symptom | Cause | Fix |
| --- | --- | --- |
| `no Signed-off-by line` | The commit was made without `-s` | `git commit --amend -s` (last commit) or `git rebase --signoff <base>`, then force-push |
| `sign-off is ..., author is ...` | The trailer names someone else, or another email | Set `user.name` and `user.email` to the values in the trailer, or sign off again |
| `the API listed N of M commits` | More than 250 commits in one pull request | Split the pull request |
| `startup_failure` | The caller does not grant `contents: read` and `pull-requests: read` | Grant both on the calling job |
