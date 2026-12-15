# Tasks: Unify Campaign Reference Scope Across Retrieval, Catalog, and Ingest

**Input**: Design documents from `/specs/063-unify-refs-scope/`
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/cli-and-mcp-contracts.md`, `quickstart.md`

**Tests**: Included per story (TDD / verification-first) to satisfy `quickstart.md` and CampaignGenerator's constitutional guardrails.

**Organization**: Tasks are grouped by user story (P1 → P4) so each increment can be implemented and tested independently.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story this task belongs to (`US1`, `US2`, `US3`, `US4`)
- Exact file paths are included in every task description.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Verify baseline tests and isolated branch/worktree readiness before editing production code.

- [X] T001 Confirm isolated branch/worktree on `063-unify-refs-scope` (rebased cleanly on latest `main`) and run baseline verification across `tests/test_resolve_refs.py`, `tests/test_fivetools_catalog.py`, `tests/test_rpg_retriever.py`, `tests/test_dossier_proposer.py`, `tests/test_fivetools_ingest.py`, and `tests/test_mcp_server.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared scope-resolution helpers and single-source-of-truth adventure source parsing that ALL user stories depend on.

**⚠️ CRITICAL**: No user story work begins until this phase is complete.

- [X] T002 Add `in_scope_ref_paths(scope)`, `scope_file_signature(campaign_dir)`, and `resolve_campaign_scope(campaign_dir, *, required: bool = False)` (returning `None` only when `config/refs.yaml` is absent and `required=False`, while raising `SystemExit` whenever `config/refs.yaml` is present and invalid), and update `_required_roots()` / `resolve_canonical()` so an explicit empty canonical whitelist (`canonical: []`) skips requiring `fivetools_data` and skips reading `data_root` indexes in `pipelines/rlm/resolve_refs.py`
- [X] T003 [P] Add unit tests for `in_scope_ref_paths`, `scope_file_signature`, `resolve_campaign_scope` (absent vs. valid vs. malformed `refs.yaml`, `required=True` vs. `required=False`, `refs.local.yaml` signature changes), and pure-homebrew `canonical: []` resolution without a `fivetools_data` root in `tests/test_resolve_refs.py`
- [X] T004 [P] Promote `_adventure_source_code(raw)` to shared public helper `adventure_source_code(raw)` in `pipelines/content_ingest/fivetools_ingest.py` and delegate `fivetools_catalog._adventure_source_code()` to it in `pipelines/rlm/fivetools_catalog.py`

**Checkpoint**: Foundation ready — `resolve_campaign_scope`, `in_scope_ref_paths`, `scope_file_signature`, and `adventure_source_code` are tested and green. User story implementation can now proceed.

---

## Phase 3: User Story 1 - Campaign-Scoped CLI Retrieval Matches MCP Retrieval (Priority: P1) 🎯 MVP

**Goal**: Make `cg rpg_retriever` and `cg dossier_proposer` resolve and enforce the campaign's `config/refs.yaml` scope by default (matching MCP `rpg_search` / `propose_dossier`), with a consistent `--campaign-dir` / `--full-library` opt-out.

**Independent Test**: Configure a temp campaign with `config/refs.yaml` whitelisting only `MM` (or excluding `MPMM`); run `cg rpg_retriever` and `cg dossier_proposer` against that campaign and verify only in-scope canonical candidates appear by default, `--full-library` surfaces out-of-scope canonical entities, invalid `refs.yaml` exits non-zero, and results match `retrieve_scoped(scope=...)`.

### Tests for User Story 1

> **NOTE: Write these tests FIRST and verify they FAIL before implementation.**

- [X] T005 [P] [US1] Add CLI scope tests for `cg rpg_retriever` (`--campaign-dir`, CWD auto-detection, `--full-library` override, `--source <excluded>` intersected with `--campaign-dir` vs. `--full-library`, `refs.local.yaml` `fivetools_data` root overriding ambient env/wiring, `"scope_status"` reporting `"scoped"` / `"undeclared"` / `"full_library"`, explicit broken `refs.yaml` failure, and parity with `retrieve_scoped`) in `tests/test_rpg_retriever.py`
- [X] T006 [P] [US1] Add CLI scope tests for `cg dossier_proposer` (default campaign scoping via `--campaign-dir` / CWD, `--full-library` override, `refs.local.yaml` root overriding ambient env/wiring, and broken `refs.yaml` failure) in `tests/test_dossier_proposer.py`

### Implementation for User Story 1

- [X] T007 [P] [US1] Add `--campaign-dir` and `--full-library` flags to `_parse_args()`, resolve `scope` via `resolve_campaign_scope(campaign_dir, required=False)` with `fivetools_data_root` precedence (`--fivetools-data-root` > `scope.roots["fivetools_data"].path` > env/wiring), add additive `"scope_status"` (`"scoped"` | `"undeclared"` | `"full_library"`) to `retrieve_scoped()`, and switch `main()` from `retrieve()` to `retrieve_scoped(..., scope=scope, scope_status=...)` in `pipelines/rlm/rpg_retriever.py`
- [X] T008 [P] [US1] Add `--full-library` flag to `_parse_args()`, resolve `scope` from `campaign_dir` via `resolve_campaign_scope(campaign_dir, required=False)` with `fivetools_data_root` precedence (`--fivetools-data-root` > `scope.roots["fivetools_data"].path` > env/wiring), and call `propose(..., scope=scope, retriever=retrieve_scoped)` in `pipelines/rlm/dossier_proposer.py`
- [X] T009 [US1] Run `pytest tests/test_rpg_retriever.py tests/test_dossier_proposer.py -q` and confirm all User Story 1 tests pass

**Checkpoint**: User Story 1 (MVP) is complete and independently verifiable — CLI retrieval and dossier proposal match MCP scope behavior by default.

---

## Phase 4: User Story 2 - Unified Campaign-Scoped Catalog Over Canonical and Non-Canonical References (Priority: P2)

**Goal**: Index declared non-canonical `refs:` JSON files (`rpglib:`, `homebrew_private:`, `path:`) alongside in-scope canonical books in `fivetools_catalog` (with isolated, mtime-tracked caches and empty-canonical support), thread `extra_files` through `retrieve_scoped()`, and expose `--campaign-dir` / `--full-library` on `cg fivetools_catalog build|search`.

**Independent Test**: Build and search a campaign-scoped catalog over a canonical whitelist plus a declared non-canonical homebrew/library JSON; verify both canonical and non-canonical entities appear, excluded canonical books do not appear, editing the non-canonical JSON invalidates the cache on next load, empty canonical + non-canonical refs returns only the non-canonical entities, and two campaigns with different scopes use distinct cache files without colliding.

### Tests for User Story 2

> **NOTE: Write these tests FIRST and verify they FAIL before implementation.**

- [X] T010 [P] [US2] Add unit and CLI tests for `extra_files` indexing, fallback source naming on non-canonical files, scope+`extra_files` cache keying (preserving byte-identical unscoped and canonical-only cache filenames), mtime invalidation when an extra file changes, empty canonical `in_scope=set()` with non-canonical `extra_files`, and `cg fivetools_catalog build|search --campaign-dir` / `--full-library` in `tests/test_fivetools_catalog.py`
- [X] T011 [P] [US2] Add integration tests verifying `retrieve_scoped(scope=...)` surfaces cheap candidates from declared non-canonical `scope.refs` JSONs alongside in-scope canonical entities (including when `canonical: []`) in `tests/test_rpg_retriever.py`

### Implementation for User Story 2

- [X] T012 [US2] Extend `CatalogIndex` with `extra_files: tuple[str, ...] = ()`, update `build_catalog()`, `cache_path()`, `_deepest_mtime()`, and `load_or_build()` to index `extra_files` unconditionally with fallback source naming, skip canonical walk when `in_scope == set()`, handle in-memory build when `data_root is None` and `extra_files` is non-empty, and invalidate cache on `extra_files` mtime/membership changes in `pipelines/rlm/fivetools_catalog.py`
- [X] T013 [US2] Add `--campaign-dir` and `--full-library` options to `build` and `search` subcommands in `_parse_args()` and `main()` (requiring `config/refs.yaml` when `--campaign-dir` is given without `--full-library`, applying `data_root` precedence explicit CLI arg > `scope.roots["fivetools_data"].path` > default, and emitting `"in_scope"`, `"extra_files"`, and scoped `"cache"` in `build` JSON output) in `pipelines/rlm/fivetools_catalog.py`
- [X] T014 [US2] Thread `extra_files = rr.in_scope_ref_paths(scope)` from `retrieve_scoped()` into `_load_catalog_silently()` and `fc.load_or_build()` in `pipelines/rlm/rpg_retriever.py`
- [X] T015 [US2] Run `pytest tests/test_fivetools_catalog.py tests/test_rpg_retriever.py -q` and confirm all User Story 2 tests pass

**Checkpoint**: User Stories 1 and 2 are complete — canonical and non-canonical `refs.yaml` files share one unified catalog across CLI and MCP retrieval.

---

## Phase 5: User Story 3 - Scope-Guarded Single-File and Campaign-Scoped Batch Ingestion (Priority: P3)

**Goal**: Protect single-file `cg fivetools_ingest` against out-of-scope canonical leaks when `--campaign-dir` is passed (allowing declared `refs:`, filtering multi-source canonical files with scope-keyed sidecars, refusing wholly out-of-scope files with exit 2 unless `--full-library` is set), and add deliberate, previewable `--from-refs` campaign batch ingestion over declared `refs:` plus explicit repeatable `--canonical-source CODE`.

**Independent Test**:
1. Run `cg fivetools_ingest` on an excluded canonical file with `--campaign-dir` and verify exit 2 and 0 drawers written; verify `--full-library` succeeds; verify a multi-source file ingests only in-scope entities and reports `skipped_out_of_scope` + `skipped_sources`; verify a declared `refs:` file succeeds and inherits `book_id`.
2. Run `cg fivetools_ingest --from-refs --campaign-dir DIR --palace P --dry-run` and live apply; verify preview writes 0 drawers and lists all targets, live run reuses one `MempalaceClient` session, `--canonical-source` validates against `in_scope`, and empty `refs:` with no `--canonical-source` exits 2 (Principle X).

### Tests for User Story 3

> **NOTE: Write these tests FIRST and verify they FAIL before implementation.**

- [X] T016 [US3] Add unit and CLI tests for single-file campaign scope guard (`ScopeRefusalError` / exit 2 on excluded adventure & catalog files, `--full-library` bypass, multi-source catalog entity filtering with `skipped_out_of_scope`/`skipped_sources` and scope-keyed idempotence sidecar re-ingest when scope widens, `--filter` matching 0 entities vs. matching only out-of-scope entities, and declared `scope.refs` file allowance + `book_id` inheritance) in `tests/test_fivetools_ingest.py`
- [X] T017 [US3] Add unit and CLI tests for `--from-refs` campaign batch ingestion (`--dry-run` preview with zero writes and no `MempalaceClient` startup, live apply reusing one shared `MempalaceClient` session, idempotent re-run skipping unchanged targets, repeatable `--canonical-source CODE` across both adventure files (`filters=None`, no filter warnings) and multi-source catalog files (`filters={"source": CODE}`) plus out-of-scope refusal, empty-selection refusal under Principle X, and CLI arg validation for mutually exclusive `json_path` / `--from-refs` / `--full-library`) in `tests/test_fivetools_ingest.py`

### Implementation for User Story 3

- [X] T018 [US3] Add `ScopeRefusalError` and campaign scope enforcement (`scope: ResolvedScope | None = None`, `full_library: bool = False`) to `build_drawers_from_json()` and `ingest_file()` (recognizing `scope.refs` paths + inheriting `ref.book_id`, checking `adventure_source_code(raw)` for adventures, filtering multi-source catalog entities with `skipped_out_of_scope` + `skipped_sources` + scope-keyed `filter_key`, and refusing wholly out-of-scope files with exit 2 and zero writes) in `pipelines/content_ingest/fivetools_ingest.py`
- [X] T019 [US3] Implement `CampaignIngestTarget` (including `doc_kind`), `resolve_canonical_source_files()` (scanning canonical JSONs under `fivetools_data` for matching adventures with `filters=None` and catalog files with `filters={"source": code}`), `plan_campaign_ingest()`, and `ingest_campaign_refs()` (collecting `scope.refs` + validated `--canonical-source` canonical files, refusing empty selection or out-of-scope canonical codes with exit 2, supporting zero-write `--dry-run`, and reusing one `MempalaceClient` session across batch targets) in `pipelines/content_ingest/fivetools_ingest.py`
- [X] T020 [US3] Update `_parse_args()` and `main()` to make `json_path` optional (`nargs="?"`), add `--campaign-dir`, `--full-library`, `--from-refs`, and repeatable `--canonical-source`, validate option combinations, and dispatch single-file vs. `--from-refs` modes in `pipelines/content_ingest/fivetools_ingest.py`
- [X] T021 [US3] Run `pytest tests/test_fivetools_ingest.py -q` and confirm all User Story 3 tests pass

**Checkpoint**: User Story 3 is complete — single-file and batch ingestion honor `refs.yaml` cleanly under Principle X.

---

## Phase 6: User Story 4 - Reliable Scope Diagnostics and Live Reload Behavior (Priority: P4)

**Goal**: Make `mcp_server.py` reload `config/refs.yaml` + `config/refs.local.yaml` live on file edits via `scope_file_signature()`, fail loudly on malformed `refs.yaml` during scoped tool calls (`full_library=False`) instead of silently falling back to unrestricted `"all"`, while keeping module import non-crashing and non-5etools campaigns working cleanly.

**Independent Test**: Run `mcp_server.rpg_search` and `mcp_server.propose_dossier` against a campaign whose `config/refs.yaml` is valid, edit `config/refs.yaml` on disk to change the whitelist, and verify the next query reflects the new scope without re-importing `mcp_server`. Introduce invalid YAML or an unknown source code into `config/refs.yaml` and verify scoped calls return `"Error: invalid refs.yaml scope: ..."` while `full_library=True` still succeeds and absent `refs.yaml` degrades gracefully.

### Tests for User Story 4

> **NOTE: Write these tests FIRST and verify they FAIL before implementation.**

- [X] T022 [US4] Update malformed-`refs.yaml` tests and add live-reload tests (`refs.yaml` and `refs.local.yaml` edits picked up on next `rpg_search` / `propose_dossier` call without restart, fail-loudly `"Error: invalid refs.yaml scope: ..."` on malformed `refs.yaml` with `full_library=False`, `full_library=True` succeeding with `"scope_status": "full_library"`, and absent `refs.yaml` remaining non-fatal while reporting `"scope_status": "undeclared"`) in `tests/test_mcp_server.py`

### Implementation for User Story 4

- [X] T023 [US4] Implement `CampaignScopeCache` and `_get_live_campaign_scope()` using `resolve_refs.scope_file_signature()` + `resolve_refs.resolve_campaign_scope(campaign_dir, required=False)`, wire it into `rpg_search()` and `propose_dossier()` (passing `scope_status="scoped" | "undeclared" | "full_library"` and preferring `scope.roots["fivetools_data"].path` over ambient env/wiring when present), and preserve non-crashing module import in `pipelines/rlm/mcp_server.py`
- [X] T024 [US4] Run `pytest tests/test_mcp_server.py -q` and confirm all User Story 4 tests pass

**Checkpoint**: All four user stories (US1–US4) are implemented and independently verified.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Documentation, `cg` hub description polish, and full cross-cutting constitutional guardrail verification.

- [X] T025 [P] Update `fivetools_catalog` description in `pipelines/cli.py` `_DESCRIPTIONS` to reflect both canonical and campaign-scoped indexing/search
- [X] T026 [P] Document unified `--campaign-dir` / `--full-library` flags, non-canonical `refs:` catalog indexing, and `cg fivetools_ingest --from-refs` in `docs/rlm/refs_yaml_reference.md` and `docs/rlm/rlm_pipeline.md`
- [X] T027 Add a 4-surface SC-001 parity test (`fivetools_catalog`, `rpg_retriever`, `dossier_proposer`, `mcp_server.rpg_search` returning identical `(name, source, file_path)` sets on one fixture campaign with canonical whitelist + non-canonical `refs:`) in `tests/test_rpg_retriever.py`, run the full `quickstart.md` verification suite (`pytest tests/test_resolve_refs.py tests/test_fivetools_catalog.py tests/test_rpg_retriever.py tests/test_dossier_proposer.py tests/test_fivetools_ingest.py tests/test_launch_5etools_mcp.py tests/test_mcp_server.py tests/test_retrieve_render_isolation.py tests/test_layering.py tests/test_cg_cli.py -q`), and verify `cg <cmd> --help` parity across all four sibling CLIs

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — starts immediately.
- **Foundational (Phase 2)**: Depends on Phase 1 — **BLOCKS** all user stories (US1–US4).
- **User Story 1 (Phase 3 — P1 MVP)**: Depends on Phase 2. Independently testable.
- **User Story 2 (Phase 4 — P2)**: Depends on Phase 2 (and coordinates on `pipelines/rlm/rpg_retriever.py` with T007, so run after Phase 3 or merge edits cleanly).
- **User Story 3 (Phase 5 — P3)**: Depends on Phase 2 only (`resolve_campaign_scope`, `in_scope_ref_paths`, `adventure_source_code`) — completely independent of Phases 3, 4, and 6 (different file: `pipelines/content_ingest/fivetools_ingest.py`).
- **User Story 4 (Phase 6 — P4)**: Depends on Phase 2 only (`scope_file_signature`, `resolve_campaign_scope`) — completely independent of Phases 3, 4, and 5 (different file: `pipelines/rlm/mcp_server.py`).
- **Polish (Phase 7)**: Depends on Phases 3–6 completing.

### Within Each User Story

- Write tests FIRST and verify RED before implementing production code.
- Run that story's pytest module(s) to verify GREEN before moving on.

### Parallel Opportunities

- **Phase 2**: T003 (`tests/test_resolve_refs.py`) and T004 (`fivetools_ingest.py` / `fivetools_catalog.py` shared helper) can run in parallel after T002 starts.
- **Phase 3 (US1)**: T005 + T006 (tests in separate files) in parallel; T007 (`rpg_retriever.py`) + T008 (`dossier_proposer.py`) in parallel.
- **Cross-Story Parallelism**: After Phase 2 completes, **Phase 5 (US3: `fivetools_ingest.py`)** and **Phase 6 (US4: `mcp_server.py`)** touch disjoint files from **Phases 3–4 (US1/US2: `rpg_retriever.py`, `dossier_proposer.py`, `fivetools_catalog.py`)** and can proceed in parallel.
- **Phase 7**: T025 (`pipelines/cli.py`) and T026 (`docs/rlm/*.md`) can run in parallel.

---

## Parallel Example: User Story 1

```bash
# Write both CLI scope test suites in parallel (RED):
Task: "T005 [P] [US1] Add CLI scope tests for cg rpg_retriever in tests/test_rpg_retriever.py"
Task: "T006 [P] [US1] Add CLI scope tests for cg dossier_proposer in tests/test_dossier_proposer.py"

# Implement both CLI scope wirings in parallel (GREEN):
Task: "T007 [P] [US1] Wire --campaign-dir / --full-library and retrieve_scoped in pipelines/rlm/rpg_retriever.py"
Task: "T008 [P] [US1] Wire --full-library and retrieve_scoped in pipelines/rlm/dossier_proposer.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1 (Setup) + Phase 2 (Foundational).
2. Complete Phase 3 (User Story 1 — CLI retrieval & dossier proposal scope parity).
3. **STOP and VALIDATE**: Confirm `cg rpg_retriever` and `cg dossier_proposer` match MCP scope behavior.

### Incremental Delivery

1. Phase 1 + Phase 2 → Shared scope helpers & `adventure_source_code` ready.
2. Phase 3 (US1) → CLI retrieval & dossier proposal parity (**MVP**).
3. Phase 4 (US2) → Unified catalog over canonical + non-canonical `refs:` + `cg fivetools_catalog --campaign-dir`.
4. Phase 5 (US3) → Scope-guarded single-file + previewable `--from-refs` batch ingest.
5. Phase 6 (US4) → Live MCP scope reload & fail-loudly malformed `refs.yaml` diagnostics.
6. Phase 7 (Polish) → Docs, `cg` description, full 10-suite guardrail run.
