# Tasks: Honor Unchanged Attestations for Key NPC Dossier Carryover

**Input**: Design documents from `/specs/061-npc-attestation-carryover/`

**Prerequisites**: `plan.md` (required), `spec.md` (required for user stories), `research.md`, `data-model.md`, `contracts/carryover-contract.md`, `quickstart.md`

**Tests**: Included per user-story independent test criteria in `spec.md` and `quickstart.md` (write failing tests first within each story, then implement).

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story this task belongs to (`[US1]`, `[US2]`, `[US3]`)
- Every task includes exact repository-relative file path(s)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Confirm clean worktree test baseline and import resolution before modifying code

- [X] T001 Verify clean worktree baseline (`pytest -q tests/test_summary_native_no_llm.py tests/test_summary_native_key_npcs.py tests/test_summary_native_planning.py tests/test_summary_native_routes.py tests/test_summary_native_followups.py tests/test_delta_attest.py`) and confirm `pipelines.summary_native` resolves to the worktree via `tests/conftest.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core deterministic primitives in `key_npcs.py` that all three user stories build upon

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T002 Extend `PublishedView` with optional `body_sha: str | None = None` and `header_sha: str | None = None` computed via `npc_publish.published_body_sha` during `_read_sections()` in `pipelines/summary_native/key_npcs.py`
- [X] T003 Add internal `AttestationCheck` dataclass and `KeyNpc.carried_attestations: tuple[str, ...] = ()` plus `KeyNpc.published_sha: str | None = None` fields in `pipelines/summary_native/key_npcs.py`
- [X] T004 Implement per-chapter `_touched_chapters(name, after, until, results, forms) -> set[int]` inspecting every citation in each checked note, and keep `_touched(...)` as a `bool(_touched_chapters(...))` wrapper in `pipelines/summary_native/key_npcs.py`
- [X] T005 Implement defensive `_load_npc_attestations(campaign, slug, name, forms, *, reader=None, attestation_paths=None)` reading `npc_baseline.ATTESTATIONS_REL` for GM builds (`reader is None`), matching records where `rec.get("slug") == slug` or `forms`-canonicalized `rec.get("subject")` equals `forms`-canonicalized `name` (casefolded), skipping malformed/non-dict JSON safely, and never touching raw disk files when `reader is not None` in `pipelines/summary_native/key_npcs.py`

**Checkpoint**: Foundation ready — deterministic per-chapter mention tracking, dossier body-digest reading, and audience-safe attestation loading are in place.

---

## Phase 3: User Story 1 - Carry Over an Attested-Unchanged NPC Dossier During Grounding Builds (Priority: P1) 🎯 MVP

**Goal**: Allow `summary_native synth world_state` and `summary_native synth planning` to reuse an earlier verified published NPC dossier when every added chapter mentioning the NPC (by name or alias) is covered by valid GM unchanged attestation(s), including cumulative multi-chapter attestations and untouched later chapters, without modifying the published dossier.

**Independent Test**: Run `world_state` and `planning` builds for an extended chapter range where a selected Key NPC is published through an earlier chapter, mentioned incidentally in an added chapter's checked note (under a remote-publication latch), and covered by a valid unchanged attestation; confirm both builds exit `0` reusing the published dossier without `--fallback-npc-lines` and without modifying the dossier bytes.

### Tests for User Story 1 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T006 [P] [US1] Create unit tests for `_touched_chapters`, single-chapter attested carryover, alias-matched attested carryover, multi-chapter mixed attested + untouched carryover, cumulative multi-attestation carryover, and dossier immutability (FR-001..FR-004, FR-010) in `tests/test_summary_native_key_npcs_attestation.py`
- [X] T007 [P] [US1] Add CLI integration tests verifying `synth world_state` (in `tests/test_summary_native_key_npcs.py`) and `synth planning` (in `tests/test_summary_native_planning.py`) succeed with an incidentally mentioned Key NPC under `config/summary-native-publication.json` once attested unchanged via `delta npc attest`

### Implementation for User Story 1

- [X] T008 [US1] Implement `_check_attestation_coverage(...) -> AttestationCheck` validating `scope == "unchanged_through_added_sources"`, non-empty `id`/`reason`, `body_sha == header_sha == publication_sha256` (plus publish-log consistency when `reader is None` and `publish_log.json` under `npc_root` is readable and logs `slug`; never reading `publish_log.json` from raw disk when `reader is not None`), and cumulative per-chapter `added_sources[].sha256` coverage in `pipelines/summary_native/key_npcs.py`
- [X] T009 [US1] Wire optional `chapter_sources`, `npc_root` (defaulting to `Path(campaign) / schema.DEFAULT_NPC_ROOT`), and `attestation_paths` parameters into `published_dossiers()`, `plan_key_npcs()`, and `plan_planning_npcs()` (preserving `published_dossiers()`'s 2-tuple return and populating `KeyNpc.carried_attestations` and `KeyNpc.published_sha`) in `pipelines/summary_native/key_npcs.py`
- [X] T010 [US1] Build `chapter_sources` from freshness-verified corpus `manifest["files"]` and pass `chapter_sources` (plus `attestation_paths=()` when `support is not None`) into `plan_key_npcs()` and `plan_planning_npcs()` in `pipelines/summary_native/synth.py`

**Checkpoint**: User Story 1 (MVP) is complete and independently verifiable — both `world_state` and `planning` break the #754 Catch-22 for validly attested Key NPCs.

---

## Phase 4: User Story 2 - Fail Closed on Missing, Incomplete, or Stale Attestations with Clear Guidance (Priority: P1)

**Goal**: Keep the conservative mention check across all checked notes (Option A / FR-005), fail closed with distinct diagnostics on every invalid/missing/stale/incomplete/unauthorized attestation case (FR-006, FR-007, FR-011), and guide the GM to `summary_native delta npc attest` alongside `npc-draft..npc-publish` in refusal output (FR-008).

**Independent Test**: Run builds against fixtures covering (a) no attestation, (b) incidental mention without attestation, (c) edited chapter summary, (d) modified/republished dossier, (e) incomplete multi-chapter coverage, (f) failed verification, (g) wrong start or future end range, (h) malformed JSON or wrong scope, and (i) restricted audience without authorized attestation files; verify every case exits `2` before any model call or draft write with the exact diagnostic reason and actionable `delta npc attest` guidance.

### Tests for User Story 2 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T011 [P] [US2] Add unit tests covering every fail-closed case (missing attestation, incidental mention without attestation, stale dossier / hand-edited header, stale added chapter summary, incomplete multi-chapter coverage, failed verification, mismatched start chapter, future end chapter, malformed JSON, wrong scope, restricted-audience isolation without reading disk or leaking `reason`) in `tests/test_summary_native_key_npcs_attestation.py`
- [X] T012 [P] [US2] Add CLI refusal integration tests asserting exit code `2` before model calls or draft writes, refined `state/missing_dossiers.json` diagnostics, and `summary_native delta npc attest` guidance alongside `npc-draft..npc-publish` and `--fallback-npc-lines` in `tests/test_summary_native_key_npcs.py`

### Implementation for User Story 2

- [X] T013 [US2] Refine added-chapter refusal strings in `published_dossiers()` to distinguish `(no covering unchanged attestation)`, `unchanged attestation is stale (published dossier changed)`, `unchanged attestation is stale (added chapter summary changed: ch NNN)`, and `unchanged attestation is incomplete (uncovered added chapters: ch NNN)` in `pipelines/summary_native/key_npcs.py`
- [X] T014 [US2] Update `refusal_message()` to emit a copy-pasteable `summary_native delta npc attest --plan <plan-id> "<name>" --publication <k.published_sha or <published-sha256>> --reason "<why unchanged>"` line for each missing NPC refused for added-chapter mentions while preserving all existing lines in `pipelines/summary_native/key_npcs.py`

**Checkpoint**: User Stories 1 and 2 both pass — valid attestations carry over, invalid/stale/missing/unauthorized cases fail closed with clear operator guidance.

---

## Phase 5: User Story 3 - Make Attested Carryover Visible in Build Reports (Priority: P2)

**Goal**: Explicitly distinguish attested carryover from untouched carryover in `key_npcs_report.md`, `planning_npcs_report.md`, and `state/runs/*/record.json` by recording prior range and covering attestation ID(s) (FR-009, FR-011).

**Independent Test**: Run `world_state` and `planning` builds containing one untouched carried-over NPC and one attested carried-over NPC; inspect `key_npcs_report.md`, `planning_npcs_report.md`, and `record.json` and confirm each NPC's carryover basis and attestation ID(s) are recorded while GM `reason` text is omitted.

### Tests for User Story 3 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T015 [P] [US3] Add unit tests for `report_md()` and `planning_report_md()` verifying untouched lines remain `- <Name>: carried over from <range>`, attested lines include `(unchanged attestation: <ids>)`, and GM `reason` text is never emitted in `tests/test_summary_native_key_npcs_attestation.py`
- [X] T016 [P] [US3] Add CLI integration tests verifying `key_npcs_report.md` and `record.json` (in `tests/test_summary_native_key_npcs.py`) and `planning_npcs_report.md` and `record.json` (in `tests/test_summary_native_planning.py`) capture `carried_from` and `carried_attestations` provenance

### Implementation for User Story 3

- [X] T017 [P] [US3] Update `report_md()` and `planning_report_md()` to append `(unchanged attestation: <id>[, ...])` to carried-over lines when `k.carried_attestations` is non-empty in `pipelines/summary_native/key_npcs.py`
- [X] T018 [P] [US3] Include `"carried_from"` and `"carried_attestations"` in `record["key_npcs"]["selected"]` entries in `pipelines/summary_native/synth.py`

**Checkpoint**: All three user stories are complete, independently tested, and audit-visible on disk.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Full verification against deterministic/isolation guards and quickstart scenarios

- [X] T019 Run all quickstart validation suites (`pytest -q tests/test_summary_native_no_llm.py tests/test_summary_native_key_npcs.py tests/test_summary_native_key_npcs_attestation.py tests/test_summary_native_planning.py tests/test_summary_native_routes.py tests/test_summary_native_followups.py tests/test_delta_attest.py tests/test_retrieve_render_isolation.py tests/test_state_docs_no_secrets.py`) per `specs/061-npc-attestation-carryover/quickstart.md`
- [X] T020 Review `git diff` and `git status` against Constitution Principles I–XIII and `specs/061-npc-attestation-carryover/contracts/carryover-contract.md` in `worktrees/061-npc-attestation-carryover`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: Starts immediately (`T001`).
- **Foundational (Phase 2)**: Depends on Setup (`T002` → `T003` → `T004` → `T005`, sequential in `pipelines/summary_native/key_npcs.py`). **BLOCKS all user stories.**
- **User Story 1 (Phase 3, P1 — MVP)**: Depends on Phase 2. Tests `T006` & `T007` run in parallel; implementation runs `T008` → `T009` → `T010`.
- **User Story 2 (Phase 4, P1)**: Depends on Phase 2 and `T008`/`T009` (reuses `_check_attestation_coverage` and `published_dossiers`). Tests `T011` & `T012` run in parallel; implementation runs `T013` → `T014`.
- **User Story 3 (Phase 5, P2)**: Depends on Phase 2 and `T009` (`KeyNpc.carried_attestations` populated). Tests `T015` & `T016` run in parallel; implementation `T017` (`key_npcs.py`) and `T018` (`synth.py`) run in parallel.
- **Polish (Phase 6)**: Depends on Phases 3–5 (`T019` → `T020`).

### Parallel Opportunities

- **US1 Tests**: `T006` (`tests/test_summary_native_key_npcs_attestation.py`) and `T007` (`tests/test_summary_native_key_npcs.py`) can be authored in parallel.
- **US2 Tests**: `T011` (`tests/test_summary_native_key_npcs_attestation.py`) and `T012` (`tests/test_summary_native_key_npcs.py`) can be authored in parallel.
- **US3 Tests & Implementation**: `T015` and `T016` can be authored in parallel; `T017` (`key_npcs.py`) and `T018` (`synth.py`) edit separate files and can run in parallel.

### Parallel Example: User Story 3

```bash
# Author US3 unit and CLI tests in parallel (separate test files):
Task: "T015 [P] [US3] Unit tests for report_md / planning_report_md in tests/test_summary_native_key_npcs_attestation.py"
Task: "T016 [P] [US3] CLI integration test for reports and record.json in tests/test_summary_native_key_npcs.py"

# Implement US3 report and run-record changes in parallel (separate source files):
Task: "T017 [P] [US3] Update report_md() and planning_report_md() in pipelines/summary_native/key_npcs.py"
Task: "T018 [P] [US3] Record carried_from and carried_attestations in pipelines/summary_native/synth.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1 (Setup) and Phase 2 (Foundational).
2. Complete Phase 3 (User Story 1): write failing tests `T006`–`T007`, implement `T008`–`T010`, verify green.
3. **STOP and VALIDATE**: Confirm the #754 Catch-22 is resolved for both `world_state` and `planning`.

### Incremental Delivery

1. Phase 1 + Phase 2 → deterministic foundation ready.
2. Phase 3 (US1) → attested carryover works end-to-end (MVP).
3. Phase 4 (US2) → fail-closed staleness/completeness diagnostics and `delta npc attest` refusal guidance.
4. Phase 5 (US3) → attested carryover provenance in reports and `record.json`.
5. Phase 6 (Polish) → full guard + regression verification (`test_summary_native_no_llm.py`, `test_retrieve_render_isolation.py`, `test_state_docs_no_secrets.py`).
