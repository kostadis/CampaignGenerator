---
description: "Dependency-ordered implementation tasks for attributing sheets by export ID"
---

# Tasks: Attribute Sheets by Export ID

**Inputs** [Specification](spec.md), [implementation plan](plan.md), [research](research.md), [data model](data-model.md), [import contract](contracts/sheet-import.md), and [validation guide](quickstart.md)

**Format** `[Task ID] [P?] [Story?] Description`. `[P]` marks tasks that can run concurrently after their stated prerequisites. File paths are repository-relative.

## Phase 1: Setup

- [X] T001 Run the baseline for `tests/test_party_config.py`, `tests/test_party_config_service.py`, `tests/test_sheet_naming.py`, `tests/test_dnd_sheet.py`, and `tests/test_setup_routes.py`. Record the commands and results in `specs/068-sheet-export-id/validation.md`.
- [X] T002 Extend the disposable campaign harness in `tests/test_dnd_sheet.py` with mapped and unmapped characters, live sheets with known archive levels, synthetic original and renamed PDF paths, and a stub that records client creation and model calls and can return the wrong title or fail a conversion.

## Phase 2: Foundational Character Mapping

- [X] T003 [P] Add round-trip and validation coverage in `tests/test_party_config.py` for omitted, cleared, quoted, numeric YAML, padded and invalid IDs. Verify existing roster keys persist.
- [X] T004 [P] Add create, update and replace-all tests in `tests/test_party_config_service.py` for saving, clearing and rejecting duplicate IDs without changing the saved roster.
- [X] T005 Extend `PartyCharacter` and `save_party_config` in `campaignlib/party_config.py` with the optional canonical positive decimal `dndbeyond_id`. Preserve `sheet_name` for its existing readers and document that the import no longer uses it for attribution.
- [X] T006 Enforce unique mappings on roster mutations through `server/party_config_service.py` and the shared roster save validation in `campaignlib/party_config.py`. Keep hand-edited duplicates readable for per-ID importer diagnostics. A failed mutation must preserve the current roster file.

**Checkpoint** The GM's character mapping survives a reload, while older rosters can still be read.

## Phase 3: User Story 1 - Import an Export into the Right Sheet (P1)

**Goal** Use the original basename and GM-authored ID to choose a campaign sheet before conversion.

**Independent test** Submit a mapped export while the stub returns another character's title. Verify the selected sheet alone is archived and replaced. Repeat with a different downloader prefix and with two characters sharing a player.

- [X] T007 [P] [US1] Add parser and mapping cases in `tests/test_sheet_naming.py` for a final numeric suffix, multiple underscores, prefix typos, extension casing, and filenames containing unrelated digits.
- [X] T008 [P] [US1] Extend `tests/test_dnd_sheet.py` with a mapped export whose stub output names a different character, an alias or renamed character with the same ID, two characters sharing a player, and an exact assertion that the existing destination is checked before conversion.
- [X] T009 [US1] Add deterministic export-ID parsing and a resolved import entry in `campaignlib/sheet_naming.py`. Match the submitted basename before source path resolution, use the mapping on the character, and reuse existing destination validation for the approved directory and canonical basename.
- [X] T010 [US1] Connect eligible roster inputs to the new attribution path in `pipelines/content_ingest/dnd_sheet.py`. Use the preselected destination regardless of the rendered title. Keep roster-owned name and player rendering and reuse the locked archive-and-replace writer.
- [X] T011 [US1] Recheck the selected ID, character and destination before publication in `pipelines/content_ingest/dnd_sheet.py`. Add a test in `tests/test_dnd_sheet.py` that changes the mapping during the stub conversion and verifies that the existing sheet and archive survive.

## Phase 4: User Story 2 - Reject Unidentified and Conflicting Exports Early (P2)

**Goal** Finish batch preflight before creating a client, refuse unsafe inputs individually and retain independent valid work.

**Independent test** Run a batch with a mapped export, a renamed file, an unknown ID, a hand-edited duplicate ID and two exports for a single destination. Verify only the independent mapped input reaches the converter and all inputs receive a result.

- [X] T012 [US2] [US2] Add preflight and failure regressions in `tests/test_dnd_sheet.py` for missing or malformed rosters, missing or unreadable files, renamed and malformed basenames, unknown or ambiguous IDs, two files for the same destination, repeated input paths, source path aliases, and an empty or entirely refused run. Verify zero client construction for the entirely refused run and a per-file result for each input in a mixed run.
- [X] T013 [US2] [US2] Resolve eligible entries for the whole explicit batch before creating the client in `pipelines/content_ingest/dnd_sheet.py` and `campaignlib/sheet_naming.py`. Group competitors by resolved destination and character, refuse every competitor, emit distinct filename and mapping diagnostics, and keep explicitly requested roster mode when the roster is unusable.
- [X] T014 [US2] [US2] Preserve partial success and per-file failure handling in `pipelines/content_ingest/dnd_sheet.py`. Confirm normal conversion or write errors leave the affected files intact and allow unrelated eligible inputs to finish. Keep valid standalone output, and reject the invalid combination of a single output file and multiple inputs.
- [X] T015 [US2] [US2] Update former roster test expectations in `tests/test_dnd_sheet.py` and `tests/test_sheet_naming.py` where they relied on rendered title attribution. Retain coverage for archive collision, existing naming rules, explicit-output behavior, nonzero partial failure, and successful archive rollback.

## Phase 5: User Story 3 - Record and Use the Character Mapping (P3)

**Goal** Give the GM the same ID-backed workflow through the existing party editor, CLI and Setup conversion page.

**Independent test** Save a mapping through the party editor and reload it. Run a mapped and a renamed export through Setup and the CLI, compare results, and reach the refusal and recovery guidance with keyboard and pointer at both agreed window sizes.

- [X] T016 [P] [US3] [US3] Add component tests in `frontend/src/components/shared/PartyConfigEditor.test.ts` for load, author, save and clear of the optional ID, and for surfacing duplicate-owner errors from the existing roster API.
- [X] T017 [P] [US3] [US3] Add route coverage in `tests/test_setup_routes.py` for preserving the original basename and selected PDF order, streaming agreed outcomes, and the behavior of single-file and directory output choices. Verify no second attribution policy runs in the route.
- [X] T018 [US3] [US3] Add an accessible optional D&D Beyond ID field to `frontend/src/components/shared/PartyConfigEditor.vue`. Use the existing roster update path and shared controls, keep the field on the character row, and update the legacy `sheet_name` help to reflect its current role.
- [X] T019 [US3] [US3] Update `frontend/src/views/setup/DndSheet.vue` and the forwarding contract in `server/routers/setup.py` to explain original filenames, show actionable refusal and mapping guidance, and prevent a stale single-file output control from silently changing modes. Keep streamed CLI outcomes reachable in short windows.
- [X] T020 [US3] [US3] Add `frontend/e2e/dnd-sheet.spec.ts` for the roster-backed Setup workflow, including filename and mapping diagnostics, no fallback, and pointer and keyboard reachability for a long path and run output at 1280×720 and 1024×600. Check the command-reference coexistence in `frontend/e2e/setup-command-reference.spec.ts`.

## Phase 6: Documentation and Acceptance

- [X] T021 [P] Update the D&D sheet entry in `README.md` and the active usage guidance referenced from `docs/cli/cli_tools.md` for the character ID, canonical example, file refusal reasons and explicit-output scope. Leave the historical Feature 008 specification as its original decision record.
- [X] T022 Run the focused Python suites, frontend unit tests, build, and Chromium coverage. Perform the CLI and browser acceptance scenarios from `specs/068-sheet-export-id/quickstart.md` and record outputs, model-call counts, viewport results and any verification limits in `specs/068-sheet-export-id/validation.md`.

## Dependencies & Execution Order

```text
T001 → T002 → T003 / T004 → T005 → T006
T006 → US1 (T007–T011) → US2 (T012–T015)
T006 → US3 roster and forwarding work (T016–T018)
US2 + T016–T018 → US3 workflow integration (T019–T020)
US1 + US2 + US3 → T021 / T022
```

- US1 parser tests and CLI behavior tests touch different files and can run together after the foundation.
- US2 tests, preflight integration and compatibility updates share the importer and its test file. Keep them sequential. Its verification scenario is independent of the roster editor presentation.
- US3 component and route tests can run concurrently. The editor can be built after the optional field lands. Setup acceptance needs both successful attribution and strict refusal behavior.
- Update operator guidance and run the final acceptance suite once all story behavior is stable.

## Implementation Strategy

Start with a correctly attributed original export and the existing archive workflow. Finish batch and refusal safeguards before enabling the new import behavior for operators. Add roster and Setup parity before closing #312.

| Requirement | Tasks | Acceptance |
|-------------|-------|------------|
| FR-001 | T003–T006, T016, T018 | SC-001, SC-004 |
| FR-002, FR-003 | T007–T011, T015 | SC-001 |
| FR-004, FR-005 | T012–T015, T022 | SC-002, SC-003 |
| FR-006 | T016–T022 | SC-004 |
