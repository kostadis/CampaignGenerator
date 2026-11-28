# Tasks for Hillsfar Ch. 62 Prep Replay

**Input** [Specification](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [observation contract](contracts/replay-observations.md), and [quickstart](quickstart.md).

**Repository scope** Keep edits in CampaignGenerator. Read Hillsfar and mytools as sources. If separately authorized edits become necessary, use a sparse Hillsfar worktree and a full mytools clone.

## Phase 1 — Setup

- [X] T001 Confirm the active feature and test environment against `specs/045-hillsfar-prep-replay/quickstart.md`. Create `tests/fixtures/hillsfar_prep_replay/` for the fixture and baseline report.
- [X] T002 Pin the before, after, and corrected checker revisions from `specs/045-hillsfar-prep-replay/research.md` in `tests/fixtures/hillsfar_prep_replay/sources.md`. Record the relevant source paths and locations, and distinguish summary evidence, GM rulings, and prose approval.

## Phase 2 — Shared foundation

- [X] T003 Write the fixture and reset contract in `tests/fixtures/hillsfar_prep_replay/README.md`. Define the selected-case manifest, expected observations versus observed results, temporary copy boundary, and how reviewers record missing or conflicting evidence.
- [X] T004 Add focused shared checks in `tests/test_hillsfar_prep_replay.py` for stable case identity, explicit selection, and isolation of two temporary reset copies. Mutate one copy and verify the source and second copy retain their original bytes.

## Phase 3 — User Story 1, replay recorded decisions (P1, MVP)

**Independent test** Reset both historical cases twice. Verify one dated answer for Mother, a pending move with zero firings, and the heist-window change with cited dependencies and preserved approved text.

- [X] T005 [US1] Add historical acceptance checks in `tests/test_hillsfar_prep_replay.py` for Mother's answer status, date, contingency, and firing status independently. Cover a same-date ruling and stale or missing answers using the corrected check as the reference. Add checks for the heist-window transition, dependent views, and exact prose with a separate review status.
- [X] T006 [P] [US1] Capture the selected Day 9 preconditions, Mother's pending horizon move, and the dated A4 verdict and associated A9 scope in `tests/fixtures/hillsfar_prep_replay/mother/`. Record the before and after observations, including the pending state and the conditional losses, with source references.
- [X] T007 [P] [US1] Capture the retreat deadline, A7 verdict, and Undying Temple deadline in `tests/fixtures/hillsfar_prep_replay/heist_window/`. Inventory the affected Soulcoin Ledger, sandbox, Audit clock, and prep ruling entry. Filter changes from unrelated prep decisions and record a source and expected disposition for each selected use.
- [X] T008 [US1] In `tests/fixtures/hillsfar_prep_replay/heist_window/`, store the approved passage separately so the test compares its exact bytes. Cite historical approval only if independently sourced. Otherwise use a clearly labeled synthetic approved passage and an expected review item with no replacement verdict.
- [X] T009 [US1] Connect the two historical cases to the test in `tests/test_hillsfar_prep_replay.py`. Check actual observable state and view differences against the fixture expectations. Record any consequential gap in `tests/fixtures/hillsfar_prep_replay/sources.md` and obtain explicit GM confirmation before using a reconstruction as historical evidence. Verify repeatable resets and the exact-text comparison.

## Phase 4 — User Story 2, measure bookkeeping (P2)

**Independent test** Produce a baseline for the selected historical cases. Check that another maintainer can record a second run using the same comparison rules.

- [X] T010 [P] [US2] Add the observation report structure and a separately labeled archival-pilot section in `tests/fixtures/hillsfar_prep_replay/baseline.md`. Use `specs/045-hillsfar-prep-replay/contracts/replay-observations.md` to define count units, boundaries, and unavailable versus zero values.
- [X] T011 [US2] Walk the existing skill workflow on a fresh disposable copy of the US1 fixture using the recorded decisions. Capture the actual outputs and count distinct GM questions, repeated asks, model-issued reads and edits per target, changed paths, and tool calls in `tests/fixtures/hillsfar_prep_replay/baseline.md`. Record tool versions, interruptions, manual interventions, and timing/tokens where observable. Document any question outside the fixed decisions and route it to the GM if needed.
- [X] T012 [US2] Compare the observed outputs with the expectations, record deviations and their evidence in `tests/fixtures/hillsfar_prep_replay/baseline.md`, and mark the paired persistence run pending. Verify archival pilot counts, fresh observations, and unavailable metrics are independently identifiable.

## Phase 5 — User Story 3, cover untested transitions (P3)

**Independent test** Run each synthetic case from its own reset. Check the expected transition and synthetic provenance without modifying the historical fixture or report.

- [X] T013 [US3] Add focused synthetic transition checks in `tests/test_hillsfar_prep_replay.py`. Assert travel can make a trigger due without firing it, a commitment is distinct from firing, and offscreen firing records the applicable authorization and source.
- [X] T014 [P] [US3] Create the labeled travel-past-Day-9 case under `tests/fixtures/hillsfar_prep_replay/synthetic/travel/` with initial calendar state, explicit date decision, and expected due-but-unfired result.
- [X] T015 [P] [US3] Create the labeled commitment case under `tests/fixtures/hillsfar_prep_replay/synthetic/commitment/` with a dated commitment, initial state, and separate firing status.
- [X] T016 [P] [US3] Create the labeled offscreen firing case under `tests/fixtures/hillsfar_prep_replay/synthetic/offscreen_firing/` with its committed trigger, applicable ADVANCE report and overrule boundary, source, and explicit expected fired state.
- [X] T017 [US3] Connect all three cases in `tests/test_hillsfar_prep_replay.py` and verify each resets independently. Check that synthetic observations stay out of the historical measurement totals.

## Phase 6 — Final verification

- [X] T018 Align `specs/045-hillsfar-prep-replay/quickstart.md` and `tests/fixtures/hillsfar_prep_replay/README.md` with the delivered case selection, reset and baseline instructions. Document the handoff for measuring the later persistence path.
- [X] T019 Run `python -m pytest tests/test_hillsfar_prep_replay.py -q` and the `specs/045-hillsfar-prep-replay/quickstart.md` checks. Confirm the selected historical and synthetic cases pass, source campaign files were untouched, and the baseline is reproducible or any remaining unavailable observations are explicitly recorded.

## Dependencies & Execution Order

- Setup precedes foundation. Foundation precedes story work.
- US1 tests precede fixture integration. The Mother and heist source capture can proceed in parallel after the checks are defined.
- US2 report setup can begin after foundation. The measured run requires the resettable historical fixture from US1. The report can be validated independently from US3.
- US3 fixture work can proceed independently after foundation and T013. T005 and T013 share a test file and should be coordinated or run sequentially. The three synthetic case directories can be prepared in parallel.
- Final verification follows all three stories.

## Implementation Strategy

Deliver US1 first. Use the two historical decisions to prove repeatable reset, explicit decision replay, and exact prose preservation. Then add the measured baseline and the separate synthetic cases. Keep future persistence observations pending until the corresponding workflow exists.
