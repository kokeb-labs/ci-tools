# Verification

**Requirements traced to host tests; not verified on hardware; not certified.**

Each requirement of this component, and the host tests that verify it. This page shows the links
only. The results are in the `traceability` artifact of each CI run, read from that run.

This page is generated from `docs/requirements.yml` and the tags in the tests; do not edit it.

| Count | |
| --- | --- |
| Requirements | 3 |
| Approved by a person | 0 of 3 |
| Safety requirements | 1 |
| With at least one linked test | 3 |
| Verified on hardware | 0 of 3 (not run) |

A link is a claim that the test proves the requirement; a reviewer decides whether it does. The host
tests run against a model written from the datasheet, so a pass says nothing about a real chip.

## Matrix

| Requirement | Linked tests | Hardware |
| --- | --- | --- |
| [REQ-DEMO-001](#req-demo-001) | 2 | not run |
| [REQ-DEMO-002](#req-demo-002) | 1 | not run |
| [REQ-DEMO-003](#req-demo-003) | 1 | not run |

## Reading

### REQ-DEMO-001

A reading outside the window is an error; it is never limited to the window edge.

- **Status:** proposed, version 1
- **Source:** Fixture datasheet, 3.2, p. 9
- **Safety requirement.** If it fails: A wrong value is taken as valid.
- **Code:** `src/demo.cpp`

Tests:

- A failed reading is zero (`tests/test_demo.cpp`)
- A reading one step outside the window is "OutputLow", one inside is not (`tests/test_demo.cpp`)

### REQ-DEMO-002

A failed reading returns the value zero.

- **Status:** proposed, version 2
- **Source:** Design decision

Tests:

- A failed reading is zero (`tests/test_demo.cpp`)

## Port

### REQ-DEMO-003

A port without a delay does not compile.

- **Status:** proposed, version 1
- **Source:** Design decision

Tests:

- compile\_fail\_no\_delay (`tests/compile_fail/no_delay.cpp`)
