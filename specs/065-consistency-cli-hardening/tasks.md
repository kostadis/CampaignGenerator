---

description: "Actionable, dependency-ordered task list for 065-consistency-cli-hardening"
---

# Tasks: Consistency Check CLI Hardening

**Input**: Design documents from `/specs/065-consistency-cli-hardening/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/cli-and-manifest.md`, `quickstart.md`

**Tests**: Included per repository TDD practice and spec acceptance scenarios — write story tests first and confirm they fail before implementing.

**Organization**: Tasks are grouped by user story (`US1` P1 MVP, `US2` P2) so each story is independently testable and deliverable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`, `[US2]`) for story-phase tasks only
- Every task names exact repository file path(s)

---

## Phase 1: Setup (Baseline Verification)

**Purpose**: Confirm existing consistency and editor tests pass on branch `065-consistency-cli-hardening` before making changes.

- [X] T001 Run baseline pytest on existing consistency suites (`tests/test_consistency_grouped.py`, `tests/test_consistency_canonical.py`, `tests/test_check_consistency_batch.py`, `tests/test_check_consistency_codex.py`, `tests/test_sd_consistency_batch.py`) to confirm clean starting state

---

## Phase 2: Foundational (Shared Data Structures & Field Matchers)

**Purpose**: Define the pure, deterministic data types and colon-resilient field matchers in `campaignlib/consistency.py` that both US1 and US2 depend on.

**⚠️ CRITICAL**: Complete Phase 2 before starting US1 or US2 implementation.

- [X] T002 Add `ParsedFindingSummary` and `LoadedContextSource` frozen dataclasses and extend `GroupedConsistencyResult` with `issue_lines: tuple[str, ...] = ()` in `campaignlib/consistency.py`
- [X] T003 Define colon-resilient regex patterns for required finding fields (`Location`, `Issue`, `Evidence`, `Suggested fix`, `Target text`, `Affected documents`) and helper `sha256_text()` in `campaignlib/consistency.py`

**Checkpoint**: Shared types and regex primitives are in place for both user stories.

---

## Phase 3: User Story 1 - Accurate Finding Detection and Loaded-Context Confirmation (Priority: P1) 🎯 MVP

**Goal**: Eliminate false `"No issues found."` banners across single-doc (`check_consistency`, `sd_consistency`) and multi-doc grouped audits regardless of colon-inside-bold vs. colon-outside-bold or alternative heading/numbered formats, and display every loaded `[auto]` / `[context]` source with path and character count before the model call.

**Independent Test**: Run `pytest tests/test_consistency_parser.py tests/test_consistency_grouped.py tests/test_consistency_canonical.py -q` covering colon-inside-bold, colon-outside-bold, mixed formatting, `### N.` + sub-bullets (no 4× overcount), numbered bold fallback, explicit clean reports, unparsed warning, grouped colon-inside-bold validation, `Sources :` header listing, duplicate `--context` dedup, and `sd_consistency` Pass 1 counting.

### Tests for User Story 1 ⚠️

> **NOTE: Write these tests FIRST and verify they FAIL before implementation.**

- [X] T004 [P] [US1] Create unit tests for `parse_consistency_findings()` (colon-outside-bold, colon-inside-bold, mixed, `### N.` + 4 sub-bullets = 1 finding, numbered bold fallback, bullet fallback, explicit clean reports, non-empty unparsed warning) and `format_loaded_context_lines()` in `tests/test_consistency_parser.py`
- [X] T005 [P] [US1] Add grouped-audit tests covering colon-inside-bold field markers (`**Location:**`, `**Target text:**`, `**Issue:**`, `**Evidence:**`, `**Suggested fix:**`, `**Affected documents:**`) and `issue_lines` extraction in `tests/test_consistency_grouped.py`
- [X] T006 [P] [US1] Add CLI tests for `Sources :` loaded-context header output, duplicate `--context` deduplication (plus baseline-doc dedup), unparsed warning banner, and `sd_consistency` colon-inside-bold counting in `tests/test_consistency_canonical.py`

### Implementation for User Story 1

- [X] T007 [US1] Implement `parse_consistency_findings()`, `format_loaded_context_lines()`, and update `_validate_body()` / `normalize_grouped_response()` to use colon-resilient field matchers and populate `issue_lines` in `campaignlib/consistency.py`
- [X] T008 [US1] Wire `LoadedContextSource` collection (with duplicate path skipping and stderr notes), `Sources :` header output, `parse_consistency_findings()`, and unparsed warning banner into `session_doc/check_consistency.py`
- [X] T009 [P] [US1] Wire `parse_consistency_findings()` and `format_loaded_context_lines()` (`Sources :` header) into Pass 1 output in `session_doc/sd_consistency.py`

**Checkpoint**: User Story 1 (MVP) is complete and independently verifiable — all single-doc, grouped, and `sd_consistency` runs report accurate finding counts and explicit loaded sources.

---

## Phase 4: User Story 2 - Reproducible Provenance Manifest and Structured Run Summary (Priority: P2)

**Goal**: Emit an atomic `<report-stem>.sources.yaml` provenance manifest via `--write-manifest [PATH]` (and automatically from the Session Doc Editor Web UI), plus machine-readable stdout via `--json` (with human output routed to `stderr`), never writing a manifest on failed/rejected runs and never inventing human adjudication rulings.

**Independent Test**: Run `pytest tests/test_consistency_parser.py tests/test_consistency_grouped.py tests/test_editor_pipeline.py -q` verifying default and explicit `--write-manifest` paths, exact `chars`/`sha256`/`resolved_path`/`adjudication.status == "pending"` schema, fail-closed non-creation on backend or grouped-protocol error, valid JSON-only stdout on `--json`, and `--write-manifest` presence in `scene_editor._build_check_consistency_cmd()`.

### Tests for User Story 2 ⚠️

> **NOTE: Write these tests FIRST and verify they FAIL before implementation.**

- [X] T010 [P] [US2] Add unit and CLI tests for `default_manifest_path()`, `build_provenance_manifest()`, atomic `--write-manifest` (default paired path + explicit path), prior-human-rulings archive guard (preserving non-empty `adjudication.rulings` before replacing), fail-closed no-manifest on backend error, and `--json` stdout/stderr separation + harmonized keys in `tests/test_consistency_parser.py`
- [X] T011 [P] [US2] Add fail-closed test asserting grouped protocol rejection does not create or overwrite a requested `--write-manifest` file in `tests/test_consistency_grouped.py`
- [X] T012 [P] [US2] Add router command-builder test asserting `_build_check_consistency_cmd()` includes `--write-manifest` in `tests/test_editor_pipeline.py`

### Implementation for User Story 2

- [X] T013 [US2] Implement `default_manifest_path()`, `build_provenance_manifest()`, `write_provenance_manifest()` (using `atomic_write_text` + `yaml.safe_dump` + prior-human-rulings archive guard), and `build_run_summary_json()` (with harmonized `config`/`config_resolved_path`/`report`/`report_resolved_path` keys) in `campaignlib/consistency.py`
- [X] T014 [US2] Add `--write-manifest [PATH]` and `--json` CLI flags, route human headers/banners to `stderr` when `--json` is active, write manifest atomically on success only, and emit structured JSON to `stdout` in `session_doc/check_consistency.py`
- [X] T015 [P] [US2] Append `"--write-manifest"` in `_build_check_consistency_cmd()` in `server/routers/scene_editor.py`

**Checkpoint**: User Stories 1 and 2 are both complete and independently verified across CLI and Web UI command paths.

---

## Phase 5: Polish & Cross-Cutting Verification

**Purpose**: Full guardrail regression check and documentation/quickstart verification.

- [X] T016 Run full quickstart and guardrail verification suite (`tests/test_consistency_parser.py`, `tests/test_consistency_grouped.py`, `tests/test_consistency_canonical.py`, `tests/test_check_consistency_batch.py`, `tests/test_check_consistency_codex.py`, `tests/test_sd_consistency_batch.py`, `tests/test_editor_pipeline.py`, `tests/test_cg_cli.py`, `tests/test_backend_seam_guardrails.py`, `tests/test_architecture_doc.py`) and confirm 0 failures
- [X] T017 [P] Verify `specs/065-consistency-cli-hardening/quickstart.md` and `specs/065-consistency-cli-hardening/contracts/cli-and-manifest.md` match implemented flag names, output headers, and YAML/JSON schemas

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: Starts immediately (`T001`).
- **Phase 2 (Foundational)**: Depends on `T001` (`T002` → `T003` in `campaignlib/consistency.py`).
- **Phase 3 (US1 — P1 MVP)**: Depends on Phase 2.
  - Tests `T004`, `T005`, `T006` run in parallel (separate test files).
  - Implementation: `T007` first (`campaignlib/consistency.py`), then `T008` (`check_consistency.py`) and `T009` (`sd_consistency.py`) in parallel.
- **Phase 4 (US2 — P2)**: Depends on Phase 2 and builds on `T007`/`T008` in `check_consistency.py`.
  - Tests `T010`, `T011`, `T012` run in parallel (separate test files).
  - Implementation: `T013` (`campaignlib/consistency.py`) → `T014` (`check_consistency.py`); `T015` (`server/routers/scene_editor.py`) can run in parallel with `T013`/`T014`.
- **Phase 5 (Polish)**: Depends on Phases 3 and 4 (`T016`, `T017`).

### Parallel Opportunities

- **US1 tests**: `T004`, `T005`, `T006` touch three distinct test files.
- **US1 CLI wiring**: `T008` (`check_consistency.py`) and `T009` (`sd_consistency.py`) touch distinct files once `T007` lands.
- **US2 tests**: `T010`, `T011`, `T012` touch three distinct test files.
- **US2 implementation**: `T015` (`server/routers/scene_editor.py`) touches an independent file from `T013`/`T014`.

### Implementation Strategy

1. **MVP First**: Complete Phases 1–3 (`T001`–`T009`) and validate US1 independently before moving to US2.
2. **Incremental Delivery**: Complete Phase 4 (`T010`–`T015`) for provenance manifests, `--json`, and Web UI parity, then run Phase 5 (`T016`–`T017`).
