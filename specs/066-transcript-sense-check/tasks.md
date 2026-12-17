---
description: "Implementation tasks for the transcript sense check"
---

# Tasks — Transcript sense check

**Input** [Spec](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [contract](contracts/cli-and-editor.md), and [quickstart](quickstart.md).

**Tests** The reference replay, ordinary-speech controls, correction custody checks, and editor parity are acceptance criteria. Tests for each story precede its implementation.

## Phase 1 — Setup

- [x] T001 [P] Create a sanitized reference fixture and independent genuine-use, interruption, and repeated-phrase controls in `tests/fixtures/transcript_sense/`. Document how to replay the original recording without the three later corrections in `specs/066-transcript-sense-check/quickstart.md`.
- [x] T002 [P] Identify reusable glossary, registry, and phonetic helpers for the packaged CLI, confirm the phonetic helper's provenance and license, and record the selected integration in `specs/066-transcript-sense-check/research.md`.

## Phase 2 — Shared foundation

- [x] T003 Define source snapshots, candidate and finding identity, report revisions, and saved decision validation in `session_doc/transcript_sense.py` using the [data model](data-model.md).
- [x] T004 Implement explicit session source resolution, raw and correction-record fingerprints, and effective cue projection in `session_doc/transcript_sense.py`. Reuse `campaignlib/vtt.py` and `campaignlib/transcript_corrections.py`. Detect unexplained changes to any declared cleaned transcript.
- [x] T005 Add the command skeleton and register its installed entry point and discovery entry in `session_doc/sd_sense_check.py`, `pyproject.toml`, and `pipelines/cli.py`.

## Phase 3 — User Story 1 · Find plausible transcription errors (P1)

**Goal** Detect ordinary-word and multiword garbles before enhancement from the selected transcript.

**Independent test** Scan the reference input without the recap or target cue corrections. Recover cues 880, 892, and 946 within 100 assessed cues and 40 findings shown to the GM. The controls yield no correction proposals for their expected-valid passages.

- [x] T006 [P] [US1] Add candidate recall and budget regression tests plus independently authored contextual controls in `tests/test_transcript_sense_candidates.py`, using `tests/fixtures/transcript_sense/`.
- [x] T007 [P] [US1] Add scan CLI contract tests with a stubbed backend in `tests/test_sd_sense_scan.py`. Assert exact cue evidence, bounded context, no recap input, and no transcript or correction-record writes.
- [x] T008 [US1] Implement local vocabulary and rules-context matching and the nearby repetition detector in `session_doc/transcript_sense.py`. Rank and group results by cue deterministically. Prove all three reference cues reach the assessment budget before tuning triage.
- [x] T009 [US1] Implement bounded model triage and structured finding validation in `session_doc/transcript_sense.py` using the existing `campaignlib/api/client.py` adapter. Require candidate IDs from the request and validate proposed spans against exact cue text.
- [x] T010 [US1] Wire scan and report writing in `session_doc/sd_sense_check.py` with the declared or explicit pre-roll boundary and session-relative evidence locations.
- [x] T011 [US1] Expose Scan through the existing editor router and session workflow in `server/routers/scene_editor.py` and `frontend/src/views/session/SessionDocEditor.vue`. Forward the selected transcript, boundary, and model settings and display the run report.

## Phase 4 — User Story 2 · Approve individual cue corrections (P2)

**Goal** Turn explicit GM approvals into scoped ledger entries and regenerate with the existing correction command.

**Independent test** Given a saved report, approve one cue, enter and approve different wording for another, and keep or defer a third. Regenerate and compare cue text, timing, speaker labels, and raw bytes. Replay a decision and verify that stale evidence causes no write.

- [x] T012 [P] [US2] Add ledger merge and stale-input tests in `tests/test_transcript_corrections.py`. Cover prior verified edits, overlap, unverified prior entries, idempotency, and exact raw-text validation.
- [x] T013 [P] [US2] Add stub-free record CLI tests using a saved report in `tests/test_sd_sense_record.py`. Cover dry-run, accept, replacement, keep, defer, source changes, and regeneration through the existing corrections CLI.
- [x] T014 [US2] Implement approved span composition into one existing-format entry per cue in `campaignlib/transcript_corrections.py`. Revalidate the whole prospective record and share the read-check-write guard with the import writer in `session_doc/sd_corrections.py`.
- [x] T015 [US2] Implement Record and dry-run in `session_doc/sd_sense_check.py`. Recheck saved decision fingerprints and current source, preserve unaffected entries, and publish the record atomically. The existing apply command owns VTT regeneration.
- [x] T016 [US2] Expose Record, dry-run, and existing Regenerate through `server/routers/scene_editor.py` and `frontend/src/views/session/SessionDocEditor.vue`. Pass the saved approval inputs through to the CLI.

## Phase 5 — User Story 3 · See the limits of each run (P3)

**Goal** Report eligible, assessed, and deferred scope even when no findings are returned or assessment fails.

**Independent test** Verify a clear transcript, no-boundary run, invalid boundary, over-budget run, and interrupted model assessment. Confirm which candidates remain and that an empty candidate set uses no model.

- [x] T017 [P] [US3] Add boundary, budget, empty-set, and interrupted-run contract tests in `tests/test_sd_sense_coverage.py`.
- [x] T018 [US3] Complete report accounting, explicit incomplete reasons, and exit status handling in `session_doc/transcript_sense.py` and `session_doc/sd_sense_check.py`. Keep assessed findings usable and identify which candidates were deferred.
- [x] T019 [US3] Present complete, incomplete, and empty results with their run evidence in `frontend/src/views/session/SessionDocEditor.vue`. Cover the router contract and UI states in `tests/test_editor_sense_check_routes.py` and `frontend/src/views/session/SessionDocEditor.sense-check.test.ts`.

## Phase 6 — Cross-cutting validation and documentation

- [x] T020 [P] Document the stage order, GM review, and recovery in `docs/design/SkillPipelineOrder.md` and `docs/cli/transcript_corrections_howto.md`.
- [x] T021 [P] Update `docs/core/architecture.md` and refresh the codebase-memory architecture decision record for the discovery, backend, and correction boundaries.
- [x] T022 Run the sanitized and authorized local reference replays and record counts and controls in `specs/066-transcript-sense-check/quickstart.md`. Verify that all three target cues reach GM review within both budgets.
- [x] T023 Run the relevant Python, editor, command-discovery, and architecture checks covering `tests/test_sd_sense_scan.py`, `tests/test_sd_sense_record.py`, `tests/test_sd_sense_coverage.py`, `tests/test_transcript_sense_candidates.py`, `tests/test_transcript_corrections.py`, `tests/test_editor_sense_check_routes.py`, `tests/test_architecture_doc.py`, and `frontend/src/views/session/SessionDocEditor.sense-check.test.ts`.

## Dependencies and Execution Order

| Stage | Dependencies |
| --- | --- |
| Foundation | T001–T002 precede T003. T004 and T005 follow T003. |
| US1 | Depends on foundation. T006–T007 establish tests. T008 precedes triage and scan integration. T011 follows T010. |
| US2 | Implement independently against a fixture report using the shared schema. T012–T013 precede T014–T015. T016 follows Record and the editor Scan integration. |
| US3 | T017 can use fixed report inputs. T018 extends the scan. T019 follows the editor Scan integration and T018. |
| Final verification | T020 and T021 can proceed together once the interface settles. T022 and T023 require the completed feature. |

## Parallel Execution Examples

- **US1** Write candidate tests (T006) and CLI scan tests (T007) in parallel after the foundation.
- **US2** Write ledger and CLI record tests (T012 and T013) in parallel using the agreed saved-report contract.
- **US3** Write failure and coverage tests (T017) while US1 is finishing its editor integration (T011). Sequence edits to shared CLI and editor files.

## Implementation Strategy

Deliver US1 first as a read-only discovery MVP. Gate it on independent controls and the three-cue replay. Add US2 to carry explicit GM decisions into the established correction workflow. Complete US3 and editor verification before calling the feature done.

## Verification status

The repository architecture map and the codebase-memory ADR were updated in T021. The ADR write was retried after explicit user approval and verified by reading it back.

The private Spark replay recovered all three reference cues from both the raw archive and the pre-enhancement cleaned projection. The assessment evaluated six cues and presented four in each run.
