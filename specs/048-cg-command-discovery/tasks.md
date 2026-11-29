# Tasks for CampaignGenerator Command Discovery

**Input** [Spec](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [command contract](contracts/cg.md), and [quickstart](quickstart.md).

## Phase 1 — Setup

- [X] T001 Verify the active feature and inspect the console script inventory in `pyproject.toml`, the installed-wheel test harness in `tests/test_installable_wheel.py`, and the setup routes in `server/routers/setup.py`.

## Phase 2 — Shared command inventory

- [X] T002 Add inventory tests in `tests/test_cg_cli.py` for scope to the CampaignGenerator distribution, exact public names, no self-entry, and rejection of duplicate names.
- [X] T003 Implement installed entry-point inventory loading in `pipelines/cli.py`. Keep the module independent of campaign and backend imports. Use the same inventory for index generation and dispatch.

## Phase 3 — User Story 1, find a command (P1, MVP)

**Independent test** Install the wheel, run `cg` and `cg --help` outside a workspace, and verify the same complete public index without configuring a backend.

- [X] T004 [US1] Add index tests in `tests/test_cg_cli.py` for no-argument and explicit help parity, meaningful descriptions, deterministic ordering, automatic discovery of a newly registered command, and no child entry-point loads.
- [X] T005 [US1] Implement the command index and presentation metadata in `pipelines/cli.py`. List each public name exactly once and use a descriptive fallback for new commands. Register `cg` in `pyproject.toml`.
- [X] T006 [US1] Extend `tests/test_installable_wheel.py` to compare public scripts declared in `pyproject.toml`, installed entry points, and the names in the clean wheel's index. Run from an unrelated directory without campaign configuration. Assert that absent, extra, and duplicate names are detectable.

## Phase 4 — User Story 2, inspect and run a command (P1)

**Independent test** Compare direct and nested help and representative command outcomes with the standalone invocations across prep, registry, and story decisions.

- [X] T007 [US2] Add lazy dispatch and exact argument forwarding tests in `tests/test_cg_cli.py`. Cover spaces, option order, repeated flags, a leading dash in a value, the end-of-options delimiter, standard streams, and normal and nonzero exits. Mock server entry points and prove help-only invocations do not load them.
- [X] T008 [US2] Implement selected-entry-point forwarding in `pipelines/cli.py`. Invoke the existing callable with standalone-style arguments and preserve the child exit convention and caller environment. Render the usage note for known servers without native help before loading the entry point when the only child argument is `--help` or `-h`.
- [X] T009 [US2] Compare installed `prep`, `registry check`, and `story_decision answered` help and representative execution with their umbrella equivalents in `tests/test_installable_wheel.py`. Include at least one side-effect-free successful invocation, workspace or config resolution and a child argument rejection. Exercise help-only calls for the known MCP servers in the installed wheel with a timeout.

## Phase 5 — User Story 3, errors and compatibility (P2)

**Independent test** Invoke an unknown name and a selected command with an unavailable optional dependency. Verify clear diagnostics, continued discovery, and standalone compatibility.

- [X] T010 [US3] Add unknown-command, unsupported hub input, and missing optional dependency tests in `tests/test_cg_cli.py`. Verify no unintended command loads and that a child failure leaves the index and unrelated commands usable.
- [X] T011 [US3] Add actionable unknown-name behavior in `pipelines/cli.py` and preserve child usage and dependency diagnostics. Verify that hub errors and child errors retain nonzero exits.
- [X] T012 [US3] Complete standalone compatibility and a packaged unknown-name check in `tests/test_installable_wheel.py`. Confirm existing standalone entry points remain present and callable.

## Phase 6 — Web discovery and final verification

- [X] T013 Add web route tests in `tests/test_setup_routes.py` for the fixed `cg --help` invocation, streamed index and refusal of command or argument overrides.
- [X] T014 Implement the read-only command index route in `server/routers/setup.py` through the existing subprocess runner. Keep command execution scoped to the fixed discovery invocation.
- [X] T015 Implement the command reference in `frontend/src/views/SetupTools.vue`. Show the index and a concise error state. Verify it is reachable from Setup without altering existing workflow controls.
- [X] T016 [P] Document terminal discovery, nested help, and standalone compatibility in `README.md` and `specs/048-cg-command-discovery/quickstart.md`.
- [X] T017 Run dispatcher, installed-wheel and setup route tests, plus frontend tests and the production build. Check the shipped paths against `specs/048-cg-command-discovery/contracts/cg.md` and record the verification in `specs/048-cg-command-discovery/quickstart.md`.

## Dependencies & Execution Order

- Setup precedes shared inventory. The inventory is the common dependency for all three user stories.
- Finish index help before the installed discovery test. Dispatch tests can be drafted alongside wheel coverage when working in distinct files. Keep edits to the shared dispatcher and wheel test file sequential.
- US3 can be tested independently with an unknown name and a deliberately failing selected entry once the dispatcher exists.
- Web route tests can be written alongside the CLI work against the fixed invocation contract. Web integration depends on the installed help command. Documentation can proceed alongside web integration.

## Implementation Strategy

Start with an installed, offline command index. Then verify that the same inventory dispatches selected commands with standalone behavior. Finish with failure isolation, web discovery and clean wheel checks.
