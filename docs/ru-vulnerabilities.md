# ru-vulnerabilities

Learn every week whether the third-party C and C++ source a repository pins has a known vulnerability.

Dependabot reads package manifests (npm, pip, cargo, GitHub Actions). It does not see a library that is a submodule or
a copy in the tree. `ru-vulnerabilities.yml` reads those from two places a repository already has:

- **Submodules**: the pinned commit of each one, except the submodules of the owners in `own`, which scan themselves.
- **`vendor.lock`**, if there is one: every download with a `commit`, or with a GitHub `url` and a `tag`. This is where
  a copied library belongs (the kb BSP vendor lock of kb-core).

Each commit is asked about in [OSV](https://osv.dev). OSV has only a part of the Mbed TLS advisories, so for Mbed TLS
the project's own list is read too; its entry needs a version, so it must be in `vendor.lock`.

## Result

- Known advisories open **one issue**, "Known vulnerabilities in pinned third-party source". A later scan updates it
  only when the list changes. The scan never closes it: a person does, after an update or a review.
- The job fails when the scan itself fails (no answer, an unreadable lock, nothing to scan), never because of an
  advisory. So "green" means "scanned", and the issue says what was found.
- A component without a commit is listed under "Not scanned" with the reason.

Only public upstream commit ids are sent to OSV. A private repository's name, code and file names are not.

An advisory can depend on the build configuration, which the scan does not know. Read each one against the
configuration, then update the component, or write in the issue why it does not apply.

## Caller

Two files. The [trigger policy](triggers.md#the-weekly-vulnerability-scan) allows a schedule only in
`weekly-vulnerabilities.yml`, and only as a bare call of `ci-vulnerabilities.yml`:

```yaml
# .github/workflows/weekly-vulnerabilities.yml
name: Weekly vulnerabilities
on:
  schedule:
    - cron: "17 4 * * 1"  # Mondays 04:17 UTC
permissions: {}
jobs:
  scan:
    uses: ./.github/workflows/ci-vulnerabilities.yml
    permissions:
      contents: write
      issues: write
```

```yaml
# .github/workflows/ci-vulnerabilities.yml
name: Vulnerabilities
on:
  workflow_call:
permissions: {}
jobs:
  scan:
    uses: kokeb-labs/ci-tools/.github/workflows/ru-vulnerabilities.yml@<commit SHA>  # vX.Y.Z
    permissions:
      contents: read
      issues: write
```

The policy fixes the permissions of the first file (`contents: write` is there for a library that republishes its
site); the second gives the scan only what it uses. Pin the reusable by its commit SHA: the trigger check refuses a tag
in a scheduled run.

## Related

- [Trigger policy](triggers.md)
- [`ru-pin-hygiene`](ru-pin-hygiene.md): the pins themselves are real, reviewed commits
