---

description: "Actionable, dependency-ordered task list for Known-Additions Registry Triage (064)"
---

# Tasks: Known-Additions Registry Triage

**Input**: Design documents from `/specs/064-known-additions-triage/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/cli-and-mcp.md`, `quickstart.md`

**Tests**: Included per story (following repository TDD and quickstart verification contracts).

**Organization**: Tasks are grouped by user story in priority order (P1 → P2) so each story can be implemented and validated independently.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story this task belongs to (`US1`, `US2`, `US3`, `US4`)
- Exact file paths are included in every task description

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Establish feature branch and confirm green baseline on affected registry test suites

- [X] T001 Create feature branch `064-known-additions-triage` from `main` and confirm baseline tests pass in `tests/test_resolve_name.py`, `tests/test_triage_candidates.py`, `tests/test_registry_summary_native_sources.py`, `tests/test_registry_mcp.py`, and `tests/test_cg_cli.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared glossary wrong-form matching helper required by both `triage-candidates` contradiction detection (US3) and `mark-vtt-only` write refusal (US2)

**⚠️ CRITICAL**: Complete before implementing US2 write validation and US3 contradiction detection

- [X] T002 Implement `glossary_wrong_form(surface, glossary_rows)` helper (exact canonical fold check first, then exact wrong-form fold or distinct-key `norm_subject` match returning `{"canonical", "line", "source"} | None`) in `entity_registry/resolve.py`
- [X] T003 Add unit tests for `glossary_wrong_form()` covering spelling mismatch, punctuation-only repair (`Drows Rest` vs `Drow's Rest`), canonical non-match, and empty glossary in `tests/test_resolve_name.py`

**Checkpoint**: Shared glossary wrong-form helper is tested and ready for downstream user stories

---

## Phase 3: User Story 1 - Surface Unpromoted VTT Known Additions for Entity Triage (Priority: P1) 🎯 MVP

**Goal**: Automatically read `notes/vtt_known_additions.md` in `registry triage-candidates` across all corpus modes (`auto`, `summary-native`, `ensemble`, legacy summaries), merge duplicates with session outputs by normalized key, emit `notes/vtt_known_additions.md:<line>` provenance and near-miss hints, and keep queue generation strictly read-only.

**Independent Test**: Place unpromoted bold entries in `notes/vtt_known_additions.md` across summary-native, ensemble, legacy summary, and empty-session campaigns, run `registry triage-candidates`, and confirm every unpromoted entry surfaces with exact file-and-line provenance, merged counts, near-miss hints, and `generated_from` metadata while all campaign files stay unchanged.

### Tests for User Story 1

- [X] T004 [P] [US1] Add tests for unpromoted known-additions surfacing (ensemble/legacy/empty sources, norm-based merge with session outputs, near-miss hints, duplicate lines, missing file, and read-only invariant) in `tests/test_triage_candidates.py`
- [X] T005 [P] [US1] Add test verifying unpromoted known-additions entries surface alongside summary-native missing-evidence packs and populate `generated_from` in `tests/test_registry_summary_native_sources.py`

### Implementation for User Story 1

- [X] T006 [US1] Integrate `resolve.parse_known_additions()` into `cmd_triage_candidates()` across all `--source` modes (norm-based candidate merging, `notes/vtt_known_additions.md:<line>` source attribution, `generated_from` recording, near-miss hints, and count accumulation) in `entity_registry/registry.py`

**Checkpoint**: User Story 1 is independently functional and verifiable (MVP)

---

## Phase 4: User Story 2 - Keep VTT-Only Vocabulary Out of the Registry Without Repeating Prompts (Priority: P1)

**Goal**: Support co-located in-file VTT-only rulings (`## VTT-only` section heading and inline `[vtt-only]` bullet tag) inside `notes/vtt_known_additions.md`, suppress VTT-only terms across all triage sources (alongside registered entities, aliases, PCs, and registry `not_entities`) while retaining Tier 5 resolution, and provide a deterministic CLI/MCP write action `registry mark-vtt-only` / `registry_mark_vtt_only_tool`.

**Independent Test**: Mark entries via both `## VTT-only` heading and `registry mark-vtt-only` (and MCP tool), verify idempotency and refusal on missing/glossary-conflicting names, verify `docs/entity_registry.yaml` stays untouched, verify `triage-candidates` omits VTT-only entries even when they also appear in session outputs, and verify `resolve_name()` still resolves them at Tier 5.

### Tests for User Story 2

- [X] T007 [P] [US2] Add parser and Tier 5 name-resolution tests for `## VTT-only` section headings (case-insensitive, heading-level scoping) and inline `[vtt-only]` tags (stripped from `note`) in `tests/test_resolve_name.py`
- [X] T008 [P] [US2] Add CLI tests for global suppression of VTT-only entries across known-additions and session outputs, filtering of registered entities/aliases/PCs/registry `not_entities`, and `registry mark-vtt-only` (tagging, idempotency, atomic preservation of untouched lines, refusal on missing file/name or glossary wrong-form, registry untouched) in `tests/test_triage_candidates.py`
- [X] T009 [P] [US2] Add MCP wrapper and tool-registration tests for `registry_mark_vtt_only` and `registry_mark_vtt_only_tool` in `tests/test_registry_mcp.py`

### Implementation for User Story 2

- [X] T010 [US2] Extend `parse_known_additions()` to track `## VTT-only` section scope (heading level stack, case-insensitive) and inline `[vtt-only]` tags (case-insensitive, stripped from `note`), returning additive `vtt_only: bool` on each entry in `entity_registry/resolve.py`
- [X] T011 [US2] Update `cmd_triage_candidates()` to add non-conflicting `vtt_only` entry norms to `known` so VTT-only terms are suppressed across all triage sources (known-additions and session outputs) in `entity_registry/registry.py`
- [X] T012 [US2] Implement `cmd_mark_vtt_only()` (wrapped in `_campaign_locked(exclusive=True)`, all-or-nothing validation, glossary wrong-form refusal via `glossary_wrong_form`, idempotency, atomic temp-file + `os.replace` write preserving untouched lines) and register the `mark-vtt-only` subparser in `entity_registry/registry.py`
- [X] T013 [US2] Add `registry_mark_vtt_only()` wrapper and register `registry_mark_vtt_only_tool(names: list[str])` in `build_server()` in `entity_registry/registry_mcp.py`

**Checkpoint**: User Stories 1 and 2 both work independently and together end-to-end

---

## Phase 5: User Story 3 - Detect Stale Known-Additions Entries That Contradict the Corrections Glossary (Priority: P2)

**Goal**: Cross-check every parsed known-additions entry against `notes/vtt_transcription_corrections.md` wrong-forms and emit contradictions as `kind: "fix_at_source"` candidates carrying `glossary_canonical` and `glossary_source`, bypassing `--min-count`, canonical-registered, and `vtt-only` suppression.

**Independent Test**: Place a glossary wrong-form in `notes/vtt_known_additions.md` (both unmarked and marked `vtt-only`, with and without its canonical target registered, and with `--min-count 3`), run `registry triage-candidates`, and confirm it surfaces once with `kind: "fix_at_source"`, `glossary_canonical`, and `glossary_source`.

### Tests for User Story 3

- [X] T014 [P] [US3] Add tests for stale glossary wrong-forms in `notes/vtt_known_additions.md` (`kind: "fix_at_source"`, `glossary_canonical`, `glossary_source`, bypassing `--min-count > 1`, bypassing registered canonical target, overriding `vtt-only`, deduplicating stale-alias overlap, and missing-glossary clean handling) in `tests/test_triage_candidates.py`

### Implementation for User Story 3

- [X] T015 [US3] Wire `resolve.parse_glossary()` and `resolve.glossary_wrong_form()` into `cmd_triage_candidates()` to flag stale known-additions wrong-forms with `kind: "fix_at_source"`, `glossary_canonical`, and `glossary_source` without duplicate records in `entity_registry/registry.py`

**Checkpoint**: Stale glossary contradictions are deterministically caught before any entity promotion

---

## Phase 6: User Story 4 - Parse Real-World Known-Additions Formatting Consistently (Priority: P2)

**Goal**: Harden `parse_known_additions()` so single bold names, separate bold spans (`**A** / **B**`), slash-delimited variants inside a single bold span (`**A / B**`), and escaped apostrophes (`\'` → `'`) parse identically for both name resolution and triage candidate discovery, while strictly ignoring un-bolded bullets and prose.

**Independent Test**: Parse a known-additions file containing all documented bold formats, escaped apostrophes, duplicate variants on one line, and un-bolded note bullets, and verify identical extracted surface forms in both `resolve_name()` and `registry triage-candidates`.

### Tests for User Story 4

- [X] T016 [P] [US4] Add parser and `resolve_name()` tests for slash-inside-bold (`**Whistlerites / Miloites / Protanthians**`), separate bold spans (`**Name A** / **Name B**`), escaped apostrophes (`Drow\'s Rest`), per-line case-insensitive deduplication, and ignoring un-bolded `- Name — note` bullets in `tests/test_resolve_name.py`
- [X] T017 [P] [US4] Add triage candidate tests verifying slash-inside-bold variants and unescaped apostrophes surface as individual whole surface forms and match registered entities cleanly while un-bolded bullets are ignored in `tests/test_triage_candidates.py`

### Implementation for User Story 4

- [X] T018 [US4] Harden `parse_known_additions()` to split `/` inside bold spans, unescape `\'` → `'`, deduplicate per bullet line case-insensitively, and strictly ignore un-bolded bullets and prose in `entity_registry/resolve.py`

**Checkpoint**: All four user stories are implemented and independently verified

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Documentation consistency across MCP tool docstrings and full regression/quickstart verification

- [X] T019 Update `registry_triage_candidates_tool` docstring and MCP server instructions to document `notes/vtt_known_additions.md` ingestion, `fix_at_source` glossary conflicts, and `registry_mark_vtt_only_tool` in `entity_registry/registry_mcp.py`
- [X] T020 Run full targeted regression suite (`tests/test_resolve_name.py`, `tests/test_triage_candidates.py`, `tests/test_registry_summary_native_sources.py`, `tests/test_registry_mcp.py`, `tests/test_cg_cli.py`, `tests/test_registry_not_entity.py`) and validate every scenario in `specs/064-known-additions-triage/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — starts immediately (`T001`).
- **Foundational (Phase 2)**: Depends on Phase 1 (`T002` → `T003`). Blocks US2 write validation (`T012`) and US3 contradiction detection (`T015`).
- **User Story 1 (Phase 3 — P1 MVP)**: Depends on Phase 1 (`T004`, `T005` in parallel → `T006`).
- **User Story 2 (Phase 4 — P1)**: Depends on Phase 2 (`T002`) and Phase 3 (`T006`). Within US2: `T007`, `T008`, `T009` in parallel → `T010` → `T011` and `T012` → `T013`.
- **User Story 3 (Phase 5 — P2)**: Depends on Phase 2 (`T002`), Phase 3 (`T006`), and Phase 4 (`T011`). `T014` → `T015`.
- **User Story 4 (Phase 6 — P2)**: Depends on Phase 4 (`T010`, same function in `entity_registry/resolve.py`). `T016`, `T017` in parallel → `T018`.
- **Polish (Phase 7)**: Depends on Phases 3–6 (`T019` → `T020`).

### Parallel Opportunities

```bash
# Phase 3 (US1) tests in parallel (different test files):
T004: tests/test_triage_candidates.py
T005: tests/test_registry_summary_native_sources.py

# Phase 4 (US2) tests in parallel (three different test files):
T007: tests/test_resolve_name.py
T008: tests/test_triage_candidates.py
T009: tests/test_registry_mcp.py

# Phase 6 (US4) tests in parallel (two different test files):
T016: tests/test_resolve_name.py
T017: tests/test_triage_candidates.py
```

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1 (`T001`).
2. Complete Phase 3 (`T004`–`T006`) to immediately bridge `notes/vtt_known_additions.md` into `registry triage-candidates` across all corpus modes.
3. Validate US1 independently before layering VTT-only rulings and glossary contradiction detection.

### Incremental Delivery

1. **MVP (Phase 1 + Phase 3 / US1):** Unpromoted known additions surface in `triage-candidates` with exact line provenance.
2. **Co-equal P1 (Phase 2 + Phase 4 / US2):** In-file `## VTT-only` / `[vtt-only]` suppression across all sources + deterministic `registry mark-vtt-only` CLI/MCP verb.
3. **Safety Guard (Phase 5 / US3):** Stale glossary wrong-forms flagged `fix_at_source` so misspellings are never promoted.
4. **Format Hardening (Phase 6 / US4):** Slash-inside-bold, escaped apostrophes, and strict bold-only parsing unified across resolution and triage.
5. **Polish & Full Verification (Phase 7):** MCP docs aligned and full regression + quickstart validation green.
