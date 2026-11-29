# Tasks for Story Records and Migration Preview

**Input** [Specification](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [migration contract](contracts/story-migration.md), and [quickstart](quickstart.md).

**Scope** All edits stay in CampaignGenerator. Treat Hillsfar and mytools as read-only sources. Any separately authorized edits require a sparse Hillsfar worktree or a full mytools clone, respectively. Rehearse authority changes only in a disposable workspace.

## Phase 1 — Setup

- [X] T001 Verify the active Spec Kit feature and the availability of the #678 fixtures. Set up `tests/fixtures/story_migration/` for selections, explicit review dispositions, and independently prepared before and accepted input snapshots. Reference the source pins in `tests/fixtures/hillsfar_prep_replay/sources.md`.

## Phase 2 — Shared record foundation

- [X] T002 Add record-contract tests in `tests/test_story_migration.py` for campaign ownership, stable identity, exact provenance, separate move answer/commitment/firing fields, uncertainty, and disclosure.
- [X] T003 Implement typed record and dependency validation in `campaignlib/story/records.py`. Cover evidence, played outcomes, GM rulings, moves, clocks, calendar spans, knowledge, approved passages, and review verdicts. Require unique identities and retain unresolved legacy claims as observations.
- [X] T004 Add generation integrity and exact-byte tests in `tests/test_story_migration.py`. Verify rejection of missing or altered record/prose files and references outside the generation.
- [X] T005 Implement verified candidate generation read/write in `campaignlib/story/snapshots.py`. Persist versioned YAML, exact Markdown passage bytes, identity mappings, source fingerprints, and content digests. Keep generation materialization independent of the active authority selector.

## Phase 3 — User Story 1, import preview (P1, MVP)

**Independent test** Preview the selected Ch. 62 inputs twice. Verify stable proposed identities, one classification per input, visible conflicts and unknown approvals, and byte-identical legacy sources.

- [X] T006 [US1] Add preview tests in `tests/test_story_migration.py` for repeatability, explicit selection, unsupported and ambiguous inputs, source preservation, and refusal of cross-campaign paths, duplicate selections and ID collisions.
- [X] T007 [P] [US1] Add explicit selectors and raw source cases to `tests/fixtures/story_migration/` for Mother, the heist deadline and competing evidence, representative clock/calendar/knowledge/review records, and a passage with unknown approval. Keep approved synthetic dialogue visibly distinct from historical evidence.
- [X] T008 [US1] Implement read-only selection and preview in `pipelines/story/migration.py`. Classify each selected observation once, preserve source locators and bytes, use authored or previously accepted identity mappings, and report unresolved or unsupported inputs without guessing a resolution.
- [X] T009 [US1] Add preview invocation and structured output to `pipelines/story/cli.py`, register the entry point in `pyproject.toml`, and test its success and refusal paths in `tests/test_story_migration.py`. Use the existing output conventions and keep preview outputs outside the selected origins.

## Phase 4 — User Story 2, canonical rebuild (P1)

**Independent test** Import separate before and accepted Ch. 62 snapshots, discard the generated views, and rebuild from each candidate. Compare against #678 expectations, including the exact embedded passage and one open prose review.

- [X] T010 [US2] Add independent preparation and rebuild tests in `tests/test_story_migration.py`. Cover stale approval, missing or incompatible dependencies, separation of GM intent and actual firing, exact embedded prose, review deduplication, uncertainty, disclosure restrictions, and regeneration after deleting outputs.
- [X] T011 [P] [US2] Add the accepted legacy observations and explicit disposition inputs to `tests/fixtures/story_migration/`. Capture them separately from expected results. Use `tests/fixtures/hillsfar_prep_replay/` as the comparison reference and keep expected edit recipes out of engine inputs.
- [X] T012 [US2] Implement candidate preparation in `pipelines/story/migration.py`. Verify the preview and selected source digests, bind recorded GM dispositions to the exact evidence revisions, refuse unresolved dependencies, and write a complete candidate using `campaignlib/story/snapshots.py`.
- [X] T013 [US2] Implement candidate-only read view assembly in `pipelines/story/migration.py`. Build Mother and heist observations from records and declared dependencies. Embed approved text as exact bytes and expose a single review item for the affected passage without applying replacement wording.
- [X] T014 [US2] Wire the prepare and rebuild operations in `pipelines/story/cli.py` and exercise both through `tests/test_story_migration.py`. Compare both rebuilt snapshots to independent expectations and verify that loss of derived output is recoverable.

## Phase 5 — User Story 3, disposable cutover and recovery (P2)

**Independent test** Rehearse a source change, interruption on each side of publication, and rollback. Verify readers resolve one complete authority and retained approvals survive rollback.

- [X] T015 [US3] Add authority publication and rollback tests in `tests/test_story_migration.py` for stale inputs, stale authority revision, failures before and after publication, corrupt selector refusal, rollback retention, and disposable-workspace enforcement.
- [X] T016 [US3] Implement the rehearsal selector lifecycle in `campaignlib/story/snapshots.py` and `pipelines/story/migration.py`. Durably stage the verified generation, validate the expected source fingerprints and authority revision under the writer lock, switch the selector once, and preserve previous and candidate records for recovery.
- [X] T017 [US3] Expose disposable rehearsal through `pipelines/story/cli.py`. Return readable and machine-readable observations for stale-input refusal, clean recovery and rollback. Verify refusal of a live campaign target in `tests/test_story_migration.py`.
- [X] T018 [US3] Document the shipped commands and verification results in `specs/046-story-record-migration/migration.md` and `docs/cli/story_migration.md`. Explain backup custody, explicit rollback, interruption states, unmigrated workspace handling, and the #682 consumer coordination needed for production activation.

## Phase 6 — CLI and web parity, final verification

- [X] T019 Add invocation parity and structured error tests for preview, prepare, rebuild and rehearsal in `tests/test_story_migration_routes.py`.
- [X] T020 Implement the thin command builders and route wiring in `server/routers/story.py` and `server/main.py`. Use the existing subprocess path and forward the explicit selections, dispositions, output destinations and refusals without duplicating migration logic.
- [X] T021 Add the operation, selection and result controls in `frontend/src/views/setup/StoryMigration.vue` and its setup navigation. Expose the same four operations and supported inputs. Present unresolved evidence and disposable recovery results without inventing approvals.
- [X] T022 Validate CLI and UI invocations against `specs/046-story-record-migration/contracts/story-migration.md`. Run `tests/test_story_migration.py`, `tests/test_story_migration_routes.py`, the existing frontend checks, and the #678 replay tests. Record scope, preservation and recovery outcomes in `specs/046-story-record-migration/quickstart.md`.

## Dependencies & Execution Order

- Setup precedes the shared record foundation. Record validation precedes generation materialization.
- US1 can be demonstrated with preview alone. Its source fixture preparation can proceed in parallel with the preview tests after the shared contract is set.
- US2 builds on US1 preview and shared generation storage. Its accepted input fixtures can be prepared independently of its test code. Verify the rebuild without running the cutover rehearsal.
- US3 uses a verified candidate from US2. Verify selector recovery separately from the generated view comparison. Run edits to shared migration and test files in sequence.
- Parity tests can be drafted against the declared contract while the engine is being completed. Route wiring follows the CLI operations, and UI verification follows the routes.

## Implementation Strategy

Deliver the preview first. Then prove the canonical records can reconstruct the selected Ch. 62 observations and preserve approved prose. Finish with the disposable authority rehearsal and verify that both interfaces expose the same behavior. Production decision application, rendering and cutover remain scoped to the follow-up issues.
