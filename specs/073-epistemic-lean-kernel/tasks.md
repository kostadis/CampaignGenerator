# Tasks: Epistemic Continuity Ledger Foundation & Tamper-Evident Verification

**Input**: Design documents from `/specs/073-epistemic-lean-kernel/` (Sub-Issue `#825`, Parent `#824`)

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/cli.md](contracts/cli.md), [quickstart.md](quickstart.md)

**Organization**: Tasks are grouped by user story (`US1`, `US2`, `US3`) so each increment can be implemented and verified independently in `/home/kostadis/src/CampaignGenerator-073`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (distinct files, no incomplete task dependencies)
- **[Story]**: User story label (`[US1]`, `[US2]`, `[US3]`) for story phases

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Create the `pipelines/summary_native/epistemic/` subpackage skeleton and domain error/model primitives.

- [X] T001 Create package exports in `pipelines/summary_native/epistemic/__init__.py`
- [X] T002 [P] Implement `EpistemicError` and error-code/exit-code constants (`0`, `1`, `2`) in `pipelines/summary_native/epistemic/errors.py`
- [X] T003 [P] Define typed dataclasses (`SecretSpec`, `VocabEntry`, `VocabManifest`, `EpistemicEvent`, `ChapterRecord`, `LockManifest`, `ViolationReport`) in `pipelines/summary_native/epistemic/models.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core Lean 4 templates, toolchain runner, and SHA-256 lock primitives required by all user stories.

- [X] T004 [P] Author bundled Lean 4 assets (`lakefile.toml`, `lean-toolchain`, `Epistemic.lean`, flat-state pure-epistemic `Rules.lean` with `collectViolations`, and 5 universally quantified `Metatheory.lean` safety theorems with 0 `sorry`s) in `pipelines/summary_native/epistemic/lean_assets.py`
- [X] T005 [P] Implement SHA-256 lockfile read, tamper/missing-file verification, and atomic write helpers in `pipelines/summary_native/epistemic/locks.py`
- [X] T006 [P] Implement single-seam Lean/`lake` toolchain resolver (`PATH`, `~/.elan/bin`, `EPISTEMIC_LAKE_BIN`), `lake build` runner, and `collectViolations` `#eval` diagnostic runner in `pipelines/summary_native/epistemic/lean_runner.py`

**Checkpoint**: Foundation ready — `US1`, `US2`, and `US3` can now be built and tested in priority order.

---

## Phase 3: User Story 1 - Initialize Closed Epistemic Ledger From Campaign Canon (Priority: P1) 🎯 MVP

**Goal**: Allow a GM to run `summary_native epistemic init` on a campaign workspace to build the closed `Actor`/`Faction`/`Secret` vocabulary (`vocab.json` + `Schema.lean`), verify all 5 metatheorems via `lake build`, and record baseline SHA-256 locks in `locks.json`.

**Independent Test**: Run `cg summary_native epistemic init --campaign-dir <tmp_campaign> --json` on a campaign with `docs/entity_registry.yaml`, `config/party.yaml`, and `docs/epistemic/secrets.yaml` (and without `secrets.yaml`); confirm exit `0`, generated `Schema.lean` + `locks.json`, `lake build` passing with 0 `sorry`s, and exit `2` refusal on unknown `initial_knowers`.

- [X] T007 [US1] Implement canonical `Actor` and `Faction` loader (`docs/entity_registry.yaml` + `config/party.yaml` + `config/planning.yaml` + `docs/epistemic/secrets.yaml` validation, deterministic `a_`/`f_`/`s_` Lean constructor mangling, and `Schema.lean` + `vocab.json` generation) in `pipelines/summary_native/epistemic/vocab.py`
- [X] T008 [US1] Implement `init_epistemic_ledger` orchestration (scaffolding `secrets.yaml` when absent, writing base Lean package + empty `History.lean`, running `lake build Epistemic`, and writing `locks.json`) in `pipelines/summary_native/epistemic/service.py`
- [X] T009 [US1] Implement `epistemic init` CLI subparser, workspace resolution (`--campaign-dir` / `--config` via `find_default_config()`), and human/`--json` output envelope in `pipelines/summary_native/epistemic/cli.py` and wire `epistemic` into `pipelines/summary_native/cli.py`
- [X] T010 [US1] Write `US1` unit and real Lean 4 integration tests (clean `init`, scaffolded `secrets.yaml`, unknown `initial_knowers` refusal, missing toolchain error, already-initialized refusal) in `tests/test_summary_native_epistemic.py`

**Checkpoint**: User Story 1 (`epistemic init`) is independently functional and verified.

---

## Phase 4: User Story 2 - Validate and Approve Chapter Epistemic Events Into Locked History (Priority: P2)

**Goal**: Allow a GM to validate and lock a structured chapter event record (`docs/epistemic/chapters/chNNN.json`) via `summary_native epistemic approve --chapter N`, deterministically transpiling JSON to `ChNNN.lean`, reporting all violations without short-circuiting on failure, and pinning SHA-256 digests in `locks.json` on pass.

**Independent Test**: On an initialized ledger, run `epistemic approve --chapter 17` with valid events (`discovered`, `revealed`, `deceived`, `speakWithDead`, `died`) and confirm exit `0` + updated `locks.json`; run with multi-violation and out-of-vocabulary chapters and confirm exit `1` / `2` with all violations reported and `locks.json` untouched.

- [X] T011 [US2] Implement `chNNN.json` schema/vocabulary validator (resolving canonical names & aliases via `vocab.json`) and deterministic JSON-to-Lean transpiler (`ChNNN.lean` + chapter-sorted `History.lean`) in `pipelines/summary_native/epistemic/transpile.py`
- [X] T012 [US2] Implement `approve_chapter` orchestration (pre-check `locks.json`, refuse already-locked chapters, transpile candidate, run non-short-circuiting `collectViolations`, roll back unlocked candidate Lean artifacts on failure, run `lake build Epistemic`, and atomically update `locks.json`) in `pipelines/summary_native/epistemic/service.py`
- [X] T013 [US2] Wire `epistemic approve --chapter N [--file PATH]` subcommand and multi-violation human/`--json` formatting in `pipelines/summary_native/epistemic/cli.py`
- [X] T014 [US2] Add `US2` tests covering all 5 event types (`discovered`, `revealed`, `deceived` not granting `knows`, `speakWithDead`, `died`), multi-violation non-short-circuit reporting, `allow_direct_discovery: false` rejection, gap/out-of-order chapters, and out-of-vocabulary rejection in `tests/test_summary_native_epistemic.py`

**Checkpoint**: User Stories 1 and 2 (`init` + `approve`) work end-to-end with real Lean 4 kernel verification.

---

## Phase 5: User Story 3 - Audit Full Campaign Epistemic Integrity and Detect Tampering (Priority: P3)

**Goal**: Allow a GM to audit full ledger integrity (`epistemic check`) and intentionally refresh vocabulary (`epistemic init --sync`) when adding new secrets or registry entities without losing or compromising locked chapters.

**Independent Test**: Approve two chapters, verify `epistemic check` exits `0`, flip 1 byte in a locked file and confirm `epistemic check` exits `1` (`EPISTEMIC_LOCK_TAMPERED`), then restore, add a new secret to `secrets.yaml`, run `epistemic init --sync`, and confirm previously locked chapters re-verify cleanly.

- [X] T015 [US3] Implement `check_epistemic_ledger` and `sync_epistemic_vocab` (`init --sync` preserving and re-verifying all locked chapters) in `pipelines/summary_native/epistemic/service.py`
- [X] T016 [US3] Wire `epistemic check` and `epistemic init --sync` CLI options and status reporting in `pipelines/summary_native/epistemic/cli.py`
- [X] T017 [US3] Add `US3` tests for clean `check`, tampered/deleted locked file detection (`Rules.lean`, `Ch017.lean`, `ch017.json`), `init --sync` vocabulary expansion across locked chapters, and 600-entity / 20-chapter performance bounds (`SC-001`, `SC-002`) in `tests/test_summary_native_epistemic.py`

**Checkpoint**: All three user stories (`init`, `init --sync`, `approve`, `check`) are complete and independently tested.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Architecture documentation sync, `cg` hub guardrails, and advisory isolation check.

- [X] T018 [P] Update `docs/core/architecture.md` to document `pipelines/summary_native/epistemic/` and `docs/epistemic/` per Constitution Principle XV
- [X] T019 Run full guardrail & feature verification suite (`tests/test_summary_native_epistemic.py`, `tests/test_cg_cli.py`, `tests/test_architecture_doc.py`, `tests/test_retrieve_render_isolation.py`) and read-only Phandalin `entity_registry.yaml` smoke test (in temp copy)

---

## Dependencies & Execution Order

- **Phase 1 (Setup)** → **Phase 2 (Foundational)** → **Phase 3 (`US1`, MVP)** → **Phase 4 (`US2`)** → **Phase 5 (`US3`)** → **Phase 6 (Polish)**.
- Within Phase 1: `T002` and `T003` run in parallel `[P]`.
- Within Phase 2: `T004`, `T005`, and `T006` run in parallel `[P]`.
- `US2` builds on `US1`'s initialized workspace and `vocab.json`; `US3` (`check` + `init --sync`) exercises multi-chapter locked ledgers produced by `US1` + `US2`.

## Parallel Example: Phase 2 Foundational

```text
Task T004: pipelines/summary_native/epistemic/lean_assets.py
Task T005: pipelines/summary_native/epistemic/locks.py
Task T006: pipelines/summary_native/epistemic/lean_runner.py
```

## Implementation Strategy

1. **MVP First (`US1`)**: Complete Phases 1–3 and run `T010` against real Lean `v4.37.1` so `Metatheory.lean` (0 `sorry`s) and `Schema.lean` generation from real *Phandalin* registry shapes are proven immediately.
2. **Incremental Delivery (`US2` → `US3` → Polish)**: Layer `approve` (`T011`–`T014`), then `check` + `init --sync` (`T015`–`T017`), then `docs/core/architecture.md` + guardrail suite (`T018`–`T019`), followed by one code-review subagent pass before presenting the working tree for GM commit approval.
