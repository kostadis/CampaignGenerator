# Tasks: Verified 'Who Knows What?' & Faction-Asymmetry Prep Queries + Operator Guide

**Input**: Design documents from `/specs/075-epistemic-prep-queries/` (Sub-Issue `#827`, Parent `#824`)

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/cli.md](contracts/cli.md), [quickstart.md](quickstart.md)

**Organization**: Tasks are grouped by user story (`US1`, `US2`, `US3`) for independent implementation and verification inside `/home/kostadis/src/CampaignGenerator-075`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (distinct files, no incomplete task dependencies)
- **[Story]**: User story label (`[US1]`, `[US2]`, `[US3]`) for story phases

---

## Phase 1: Setup (Error Codes & Query Data Models)

**Purpose**: Add `EPISTEMIC_UNAPPROVED_CHAPTERS` and typed query/rollup dataclasses without modifying `lean_assets.py`.

- [X] T001 [P] Add `EPISTEMIC_UNAPPROVED_CHAPTERS` (`DEFAULT_EXIT_BY_CODE` -> `EXIT_VIOLATION`) in `pipelines/summary_native/epistemic/errors.py`
- [X] T002 [P] Add frozen dataclasses `KnowEntry`, `ClassifiedDeception`, `EvaluatedLedgerState`, `FactionSecretRollup`, and `QueryResult` in `pipelines/summary_native/epistemic/models.py`

---

## Phase 2: Foundational (Kernel Snapshot Evaluators & Verified Ledger Loader)

**Purpose**: Expose structured Lean-4-evaluated knowledge/deception snapshots for both strict verified ledgers and non-mutating `--allow-unapproved` ephemeral previews.

- [X] T003 Implement `eval_epistemic_snapshot` (evaluating `collectViolations initialState` / `runHistory initialState` over approved chapters via `_SAFE_LEAN_JSON_HELPERS` and returning structured `KnowEntry`, `DeceptionSnapshot`, `dead_actors`, and `ViolationReport` tuples while keeping `lean_assets.py` byte-identical) in `pipelines/summary_native/epistemic/lean_runner.py`
- [X] T004 Implement `eval_ephemeral_preview_snapshot` (building a temporary Lean package inside `tempfile.TemporaryDirectory` from live in-memory `VocabManifest` + `RULES_LEAN` + inline candidate chapters and evaluating `collectViolations initialState` with zero writes to `<campaign-dir>`) in `pipelines/summary_native/epistemic/lean_runner.py`
- [X] T005 Implement `load_evaluated_ledger_state` (enforcing `EPISTEMIC_UNAPPROVED_CHAPTERS` scan on `docs/epistemic/chapters/` + full `check_epistemic_ledger` gate by default, and routing `--allow-unapproved` through live `build_vocab_manifest` + `parse_chapter_events_file` + `eval_ephemeral_preview_snapshot` with `drift_warnings` and `unapproved_chapters`) in `pipelines/summary_native/epistemic/query.py`

**Checkpoint**: Foundation ready — read-only verified and `--allow-unapproved` Lean state loaders work with zero workspace mutation and zero LLM imports.

---

## Phase 3: User Story 1 - Query Secret & Actor Provenance Across Verified Ledger (`--secret` & `--actor`) (Priority: P1) 🎯 MVP

**Goal**: Deliver `cg summary_native epistemic query --secret <id>` and `--actor <name>` with exact chapter/scene/method provenance, active-vs-superseded deception classification, life status, and default tampering/unapproved refusals.

**Independent Test**: Initialize a multi-chapter ledger with direct discoveries, revelations, cover-story deceptions (one active, one later superseded by learning the truth), death, and `speakWithDead`; verify `--secret` and `--actor` outputs (human + `--json`), mode/OOV exit-`2` refusals, and default exit-`1` refusal when an unapproved `chNNN.json` or tampered file is present.

- [X] T006 [US1] Implement `--secret <id>` and `--actor <name>` resolution, active-vs-superseded deception classifier, faction-grouped knower/unaware aggregator, and human/`--json` formatters in `pipelines/summary_native/epistemic/query.py` and export from `pipelines/summary_native/epistemic/__init__.py`
- [X] T007 [US1] Register `epistemic query` subparser (`--secret`, `--actor`, `--faction`, `--matrix`, `--allow-unapproved`, `--campaign-dir`, `--config`, `--json`) and handler-level single-mode validation (`EPISTEMIC_CONFIG_ERROR`, exit `2`, preserving `--json` envelopes) in `pipelines/summary_native/epistemic/cli.py`
- [X] T008 [US1] Add `pipelines/summary_native/epistemic/query.py` to deterministic no-LLM module guardrails in `tests/test_summary_native_no_llm.py`
- [X] T009 [US1] Write `US1` tests covering `--secret` and `--actor` provenance (`initial`, `direct`, `revealedBy`, `speakWithDead`, `[DEAD]`), active vs. superseded deceptions, multi-deception ordering, OOV/mode usage refusals (exit `2` with `--json` parity), and default unapproved-draft / tampered-lock refusals (exit `1`) in `tests/test_summary_native_epistemic_query.py`

**Checkpoint**: User Story 1 (`--secret` & `--actor` verified queries + strict refusal gate) works end-to-end.

---

## Phase 4: User Story 2 - Audit Faction Rollups, Internal Asymmetries & Prep Matrix (`--faction` & `--matrix`) (Priority: P2)

**Goal**: Deliver `--faction <name>` (highlighting internal faction knowledge/deception asymmetries) and `--matrix` (compact Markdown `Secret × Faction` + `Secret × Knowers/Deceptions` tables and structured `--json` rollups).

**Independent Test**: Run `epistemic query --faction "The Party"`, `--faction <campaign-faction>`, and `--matrix` on a multi-faction ledger (including empty-member factions, multi-faction actors, unaffiliated actors, and cover-story-only faction asymmetries) and verify both Markdown and `--json` outputs.

- [X] T010 [US2] Implement `FactionSecretRollup` builder, `--faction <name>` view (internal asymmetries, uniformly known `M/M`, unknown `0/M`, empty-member factions), and `--matrix` Markdown + JSON formatters in `pipelines/summary_native/epistemic/query.py`
- [X] T011 [US2] Write `US2` tests covering `--faction` internal asymmetries (`0 < knowers < M` and `0/M` with active deception), `"The Party"` resolution, multi-faction & unaffiliated actors, empty-faction / empty-secrets edge cases, and `--matrix` Markdown/JSON parity in `tests/test_summary_native_epistemic_query.py`

**Checkpoint**: User Stories 1 and 2 (all four query modes over verified ledgers) are complete and verified.

---

## Phase 5: User Story 3 - Preview Unapproved Candidates (`--allow-unapproved`), Ship Operator Guide & Phandalin Smoke Test (Priority: P3)

**Goal**: Verify `--allow-unapproved` non-mutating previews across all four query modes, publish `docs/cli/summary_native_epistemic.md` + index/architecture links, and validate the full 5-command lifecycle on a multi-chapter *Phandalin* temporary copy.

**Independent Test**: Place an unapproved candidate `chNNN.json` (with and without continuity violations) and an unsynced `secrets.yaml` edit on disk, run `epistemic query --allow-unapproved` confirming zero bytes mutated and `verified: false` banner/violations shown, verify `test_architecture_doc.py` link checks pass on the new operator guide, and run the multi-chapter *Phandalin* temp-copy end-to-end smoke test.

- [X] T012 [P] [US3] Write complete operator guide `docs/cli/summary_native_epistemic.md` (covering `secrets.yaml` & `faction_members`, `init` / `init --sync`, `extract` on DGX Spark & cloud + `--dump-only`, `approve`, `check`, `query` across all 4 modes + `--allow-unapproved`, exit/error codes `0`/`1`/`2`/`4`, and clean post-trial removal)
- [X] T013 [P] [US3] Update `docs/README.md` and `docs/core/architecture.md` to document `epistemic query` and link `docs/cli/summary_native_epistemic.md`
- [X] T014 [US3] Write `US3` tests for `--allow-unapproved` (unapproved `chNNN.json` preview, unsynced `secrets.yaml` edit preview, candidate violation warning display, symlink/OOV exit-`2` refusals, and byte-for-byte zero workspace mutation) plus a multi-chapter *Phandalin* temp-copy end-to-end smoke test (`init` -> multi-chapter `approve` -> `check` -> `query` across `--secret`, `--actor`, `--faction`, `--matrix`, `--allow-unapproved`) in `tests/test_summary_native_epistemic_query.py`

**Checkpoint**: All three user stories (`US1`, `US2`, `US3`) and documentation deliverables are complete.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Run the full epistemic + CLI + no-LLM + architecture guardrail suite and confirm zero regressions.

- [X] T015 Run full verification suite (`tests/test_summary_native_epistemic.py`, `tests/test_summary_native_epistemic_extract.py`, `tests/test_summary_native_epistemic_query.py`, `tests/test_summary_native_no_llm.py`, `tests/test_retrieve_render_isolation.py`, `tests/test_backend_seam_guardrails.py`, `tests/test_codex_cli_family.py`, `tests/test_cg_cli.py`, `tests/test_architecture_doc.py`)

---

## Dependencies & Execution Order

- **Phase 1 (Setup)** → **Phase 2 (Foundational)** → **Phase 3 (`US1`, MVP)** → **Phase 4 (`US2`)** → **Phase 5 (`US3`)** → **Phase 6 (Polish)**.
- **Parallel opportunities**:
  - `T001` and `T002` run in parallel `[P]`.
  - `T012` (`docs/cli/summary_native_epistemic.md`) and `T013` (`docs/README.md` + `docs/core/architecture.md`) run in parallel `[P]`.
- **Suggested MVP Scope**: Phase 1 + Phase 2 + Phase 3 (`US1` — verified `--secret` and `--actor` provenance queries with strict unapproved/tampering refusal gate).
