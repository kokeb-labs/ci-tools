# ru-traceability

Trace every requirement of a component to the host tests that verify it, and read each test's result from the CI run.

`ru-traceability.yml` runs `tools/traceability/traceability.py` over the caller's repository. The format is the
[handbook's](https://github.com/kokeb-labs/handbook/blob/main/docs/evidence.md): one YAML file with the requirements
and one comment line above each test. Everything else is generated.

- A result comes only from the CTest JUnit files of the same run. The committed page never holds one.
- A hardware result comes only from the serial log of a bench run of the same commit ([below](#hardware-results)). A
  host pass never fills the hardware column.
- A complete matrix shows that every written requirement has a test. It does not show that the list of requirements is
  complete, that a test proves its requirement, or that the component is certified.

## Requirements

`docs/requirements.yml`:

```yaml
schema: kokeb.requirements/1
component: XMPL100
approval:                 # who approved the entries with status approved
  by: null
  date: null
requirements:
  - id: REQ-XMPL100-005
    version: 1
    topic: Reading
    text: A reading outside the window is an error; it is never limited to the window edge.
    source: "DS12345 rev C, 3.2, p. 9; design decision"
    safety: true
    failure: A wrong value is taken as valid.
    verify: [test]
    status: proposed
```

| Field | Meaning |
| --- | --- |
| `id` | `REQ-<component>-NNN`. Never reused; a dropped requirement stays with `status: superseded` |
| `version` | Goes up when the meaning changes. Every tag must then name the new version |
| `topic`, `text`, `source` | The heading it is listed under, one testable promise, and where it comes from |
| `safety`, `failure` | `true` when a failure can mislead or harm at chip level, and then what goes wrong |
| `verify` | `test`, `analysis` or `review`. The last two name their record in `evidence` |
| `status` | `proposed`, `approved` or `superseded`. Only a person sets `approved`, with `approval` filled in |
| `hardware` | Optional: how hardware can show it. `bench` by a measurement, `target` by the driver's calls on the microcontroller, or `'none: <why not>'` |
| `waiver` | Optional: `reason`, `approved_by` and `expires`, for a requirement with no test yet |

## Tags

```cpp
// Implements: REQ-XMPL100-005
Result<Reading> Evaluate(...);

// Verifies: REQ-XMPL100-005, REQ-XMPL100-006@2
TEST_CASE("A reading one step outside the window is OutputLow") {
```

- The tag is a comment line of its own, directly above the test. `@2` is the version of the requirement the test was
  written for; without it the version is 1.
- `Implements:` is required for safety requirements only.
- A file under `compile_fail/` is one test, the CTest entry `*_compile_fail_<file>`. A file under `fuzz/` is its corpus
  replay, `*_<file>_corpus`.
- Any other test program names its CTest entry: `// Verifies: REQ-XMPL100-007 [ctest: xmpl100_version]`.

## Rules

Each rule has at least one failing example in `tools/traceability/test_traceability.py`.

| Id | Finding |
| --- | --- |
| TRACE-001 | The requirements file cannot be read, or an entry's fields are wrong (an expired waiver included) |
| TRACE-002 | An id is used twice or is not `REQ-<component>-NNN` |
| TRACE-003 | An entry is `approved`, but `approval` names no person and date |
| TRACE-004 | A tag is malformed, in the wrong folder, or not on a test |
| TRACE-005 | A tag names a requirement that does not exist or is superseded |
| TRACE-006 | A tag is for another version of the requirement |
| TRACE-007 | A requirement has no test and no waiver |
| TRACE-008 | A safety requirement has no `Implements:` tag |
| TRACE-009 | Two tests share the name of a linked test, so their results cannot be told apart |
| TRACE-010 | A generated page is not what the requirements and tags give |
| TRACE-011 | There are no readable test results |
| TRACE-012 | A linked test did not run |
| TRACE-013 | A linked test failed |
| TRACE-014 | The bench log is cut off, holds several runs, or was built from another commit or from uncommitted changes |
| TRACE-015 | The bench log fails, skips or lacks a requirement marked `bench` or `target`, or has one that is not |

## Hardware results

A bench firmware prints one line per result on its serial port, between a start and an end line:

```text
BENCH START driver=0.1.0 commit=v0.1.0-3-gabc1234 part=XMPL100
BENCH REQ-XMPL100-005 PASS hw pin 10 mV: a reading says OutputLow
BENCH REQ-XMPL100-006 PASS mcu one reading: 9 conversions (9)
BENCH END pass=2 fail=0 skip=0
```

The verdict is `PASS`, `FAIL` or `SKIP`. `hw` means a measurement decided it, `mcu` that the driver's logic ran on the
target. An `mcu` line never fills a `bench` requirement. `commit` is the output of `git describe --always --dirty`.
Give the log to the same command as the test results:

```bash
python3 tools/traceability/traceability.py results --repo <repository> --commit <commit> \
  --junit gcc=gcc.xml --bench bench.log --out evidence
```

The reusable workflow has no input for a bench log yet: a bench run is made by hand, for one commit. A log is plain
text, so whoever keeps it must also keep who ran it and on which rig (the driver's `docs/bench-rig.md`).

## Caller

The test job writes one JUnit file per compiler and uploads them. CTest shortens the output of a passing test to 1 KB
by default, which hides the test cases, so raise the limit:

```yaml
jobs:
  host-tests:
    steps:
      # ... build ...
      - run: |
          ctest --test-dir build-gcc --output-on-failure --output-junit "$PWD/junit/gcc.xml" \
            --test-output-size-passed 10000000 --test-output-size-failed 10000000
      - uses: actions/upload-artifact@v7
        if: ${{ !cancelled() }}
        with:
          name: host-tests-junit
          path: junit

  traceability:
    needs: host-tests
    if: ${{ !cancelled() }}
    uses: kokeb-labs/ci-tools/.github/workflows/ru-traceability.yml@v1
    permissions:
      contents: read
    with:
      junit_artifact: host-tests-junit
```

The checker reads the lines `[ RUN  ] name` and `[  OK  ] name` that the driver template's test harness prints. A test
that starts and prints no result counts as failed.

## Merges and releases

Traceability never blocks a merge: a finding is a warning. A release is where it must be complete.
[`ru-release-firmware`](ru-release-firmware.md#requirements-traceability) reads the matrix of the tagged commit's run
and refuses the release on any finding. A requirement that is still `proposed` is not a finding; the release log and
notes name it.

## Generated pages

`python3 tools/traceability/traceability.py write --repo <repository>` writes `docs/verification.md`, and the promises
of `docs/contract.md` between these two lines when the page has them:

```text
<!-- requirements: promises -->
<!-- /requirements -->
```

## Report

Each finding is an annotation, a warning or with `enforce: true` an error. The run summary has the counts per
compiler. With `junit_artifact` the artifact holds `verification.md` and `verification.json` with the results, the
commit and the run, and the exact inputs: `requirements.yml` and the JUnit files. Attach it to a release with
[`ru-release-firmware`](ru-release-firmware.md#attach-the-verification-evidence).

## Inputs

<!-- generated: inputs-ru-traceability -->
| Input | Type | Default | Description |
| --- | --- | --- | --- |
| `root` | string | `.` | Folder the other paths are relative to |
| `requirements_file` | string | `docs/requirements.yml` | Requirements of the component (schema kokeb.requirements/1) |
| `code_paths` | string | `inc src` | Space-separated folders whose code carries the // Implements: tags |
| `test_paths` | string | `tests` | Space-separated folders whose tests carry the // Verifies: tags |
| `junit_artifact` | string | empty | Artifact of this run with the CTest --output-junit files, one per compiler (gcc.xml, clang.xml): the file name is the column's name. Empty checks the links only. |
| `enforce` | boolean | `false` | Fail the job on a finding. False, the default, reports only (the counts are in the outputs), so traceability never blocks a merge; ru-release-firmware refuses the release instead. |
| `artifact_name` | string | `traceability` | Name of the artifact with the matrix and its results (written when junit_artifact is set) |
<!-- /generated -->

## Jobs and permissions

<!-- generated: jobs-ru-traceability -->
| Job | Permissions | Steps |
| --- | --- | --- |
| `trace` (requirements) | `contents: read` | `actions/checkout`; `actions/checkout`; Get the test results of this run; Install PyYAML (pinned, hash-checked); Check the requirements, their tags and results; Keep the matrix with its results |
<!-- /generated -->

## Self-test

[`ci-traceability.yml`](https://github.com/kokeb-labs/ci-tools/blob/main/.github/workflows/ci-traceability.yml) runs
the fixture four ways and checks the outputs exactly: links only, results that pass, a failed test, and no results.
