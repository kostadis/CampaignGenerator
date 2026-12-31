# Tasks: Epistemic Chapter Summary Extraction & GM Review Sheet

**Input**: Design documents from `/specs/074-epistemic-chapter-extract/` (Sub-Issue `#826`, Parent `#824`)

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/cli.md](contracts/cli.md), [quickstart.md](quickstart.md)

**Organization**: Tasks are grouped by user story (`US1`, `US2`, `US3`) for independent implementation and verification inside `/home/kostadis/src/CampaignGenerator-074`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (distinct files, no incomplete task dependencies)
- **[Story]**: User story label (`[US1]`, `[US2]`, `[US3]`) for story phases

---

## Phase 1: Setup (Error Codes & Data Models)

**Purpose**: Add Slice 2 exit code (`EXIT_MODEL = 4`), extraction error constants, and typed models.

- [X] T001 [P] Add `EXIT_MODEL = 4` and extraction error codes (`EPISTEMIC_CANDIDATE_EXISTS`, `EPISTEMIC_SUMMARY_NOT_FOUND`, `EPISTEMIC_SUMMARY_AMBIGUOUS`, `EPISTEMIC_MODEL_CALL_FAILED`, `EPISTEMIC_MODEL_OUTPUT_INVALID`) in `pipelines/summary_native/epistemic/errors.py`
- [X] T002 [P] Add frozen dataclasses `ProposedSecret`, `DeceptionSnapshot`, `PreChapterState`, and `ExtractRunResult` in `pipelines/summary_native/epistemic/models.py`

---

## Phase 2: Foundational (Kernel Pre-Chapter State & Clean Candidate Evaluator)

**Purpose**: Expose exact Lean-evaluated pre-chapter epistemic state and non-dirtying candidate violation evaluation so `epistemic check` remains clean after `extract`.

- [X] T003 Keep `RULES_LEAN` in `pipelines/summary_native/epistemic/lean_assets.py` byte-identical to Slice 1 (`HEAD` `fe3dc99`) and provide `EpistemicEvalJson.stateToJson` / `safeViolationsToJson` (escaping `< 0x20`, `U+0085`, `U+2028`, `U+2029`) in `pipelines/summary_native/epistemic/lean_runner.py`
- [X] T004 Implement `eval_pre_chapter_state` (unconditionally running `run_lake_build`, evaluating `runHistory initialState` over locked chapters `< N` via `EPISTEMIC_STATE_JSON:` sentinel, splitting strictly on `\n`, and unlinking temp `.lean` file in `finally`) in `pipelines/summary_native/epistemic/lean_runner.py`
- [X] T005 Implement `get_pre_chapter_state` and `evaluate_unlocked_candidate` (evaluating candidate events inline via `eval_violations(..., extra_lean_code=...)` over `sorted(approved_chapters ∪ {N})` with zero writes anywhere under `docs/epistemic/lean/`) in `pipelines/summary_native/epistemic/service.py`

**Checkpoint**: Foundation ready — Lean kernel can now snapshot pre-chapter state and evaluate unlocked candidates with zero residual changes in `docs/epistemic/lean/`.

---

## Phase 3: User Story 1 - Extract Candidate Epistemic Events & Review Sheet For One Chapter (Priority: P1) 🎯 MVP

**Goal**: Implement `cg summary_native epistemic extract --chapter N` end-to-end through `campaignlib.api.client`, writing unlocked `docs/epistemic/chapters/chNNN.json` + `docs/epistemic/runs/<run_id>/`, rendering the compact review sheet, and integrating cleanly with `epistemic approve --chapter N`.

**Independent Test**: Run `epistemic extract --chapter 20` against a stubbed/mocked `call_api` returning valid JSON events; verify `ch020.json` is written unlocked, `epistemic check` passes immediately afterward, `--force` is required to overwrite `ch020.json`, and `epistemic approve --chapter 20` locks it cleanly.

- [X] T006 [US1] Implement chapter summary discovery (`--summary` and `--summaries-dir` integer-prefix matcher refusing missing/ambiguous files), system/user prompt construction (injecting `PreChapterState` + closed `Actor`/`Secret` vocab + summary), `client_from_args`/`call_api` invocation seam (separated from file retrieval per Principle III), `runs/<run_id>/` artifact writer, and human review-sheet formatter in `pipelines/summary_native/epistemic/extract.py` and export from `pipelines/summary_native/epistemic/__init__.py`
- [X] T007 [US1] Register `epistemic extract` subparser (`--chapter`, `--summary`, `--summaries-dir`, `--force`, `--dump-only`, `--max-tokens`, `--model` with `default=None`, `add_backend_args(..., default_backend=None)`, `resolve_cli_model`) and exit-code `0`/`1`/`2`/`4` handling in `pipelines/summary_native/epistemic/cli.py`
- [X] T008 [US1] Update backend-seam and no-LLM guardrail inventories in `tests/test_backend_seam_guardrails.py`, `tests/test_codex_cli_family.py`, and `tests/test_summary_native_no_llm.py` for `epistemic/cli.py` and `epistemic/extract.py`
- [X] T009 [US1] Write `US1` tests (happy-path `extract` -> `check` stays green -> `approve` locks cleanly, `--force` refusal/overwrite on unlocked candidate, already-locked chapter refusal even with `--force`, missing/ambiguous summary refusals, and tampered-ledger pre-flight refusal before model call) in `tests/test_summary_native_epistemic_extract.py`

**Checkpoint**: User Story 1 (`extract` -> review sheet -> `approve`) works end-to-end with zero model-seam violations.

---

## Phase 4: User Story 2 - Surface Continuity Violations & Out-of-Vocabulary Rejections Before Approval (Priority: P2)

**Goal**: Ensure `extract` reports all non-short-circuited Lean 4 continuity violations (exit `1`, keeping unlocked `chNNN.json` for editing while leaving `locks.json` and `lean/` clean) and rejects malformed or out-of-vocabulary model outputs (exit `4`, saving `raw_response.txt` without writing `chNNN.json`).

**Independent Test**: Feed a 2-violation JSON response and an out-of-vocabulary JSON response into `epistemic extract --chapter N`; confirm exit `1` with both violations on the review sheet (and `epistemic check` still exiting `0`) for the first, and exit `4` with no `chNNN.json` written and `raw_response.txt` saved for the second.

- [X] T010 [US2] Harden model JSON extractor (code-fence stripping, duplicate-key rejection, closed-vocab event validation, raw-response preservation on error with `EPISTEMIC_MODEL_OUTPUT_INVALID` / `EPISTEMIC_MODEL_CALL_FAILED` exit `4`, and multi-violation exit `1` reporting) in `pipelines/summary_native/epistemic/extract.py`
- [X] T011 [US2] Write `US2` tests covering multi-violation candidate extraction (including gap-chapter extraction conflicting with an already-locked later chapter `M > N`), malformed JSON, out-of-vocabulary actor/secret rejection, model API exception handling, and `epistemic check` cleanliness after exit `1` / `4` in `tests/test_summary_native_epistemic_extract.py`

**Checkpoint**: User Stories 1 and 2 are complete and verified.

---

## Phase 5: User Story 3 - Propose New Plot Secrets & Inspect Prompts Offline (`--dump-only`) (Priority: P3)

**Goal**: Validate and display advisory `proposed_secrets` (never mutating `secrets.yaml` or `Schema.lean`) and support `--dump-only` offline prompt/state inspection with zero model calls.

**Independent Test**: Run `epistemic extract --chapter 21 --dump-only` (confirming 0 model calls and written prompt files) and run `extract` with `proposed_secrets` (including when `secrets.yaml` has `secrets: []`), confirming `secrets.yaml` is untouched and proposed secrets appear on the review sheet and in `ch021.json`.

- [X] T012 [US3] Implement `proposed_secrets` schema validation/deduplication against tracked `vocab.json` secrets and `--dump-only` execution path in `pipelines/summary_native/epistemic/extract.py`
- [X] T013 [US3] Write `US3` tests for `--dump-only` (asserting model client is never constructed/called), `proposed_secrets` rendering & `secrets.yaml` immutability, and extraction when `secrets.yaml` is empty (`secrets: []`) in `tests/test_summary_native_epistemic_extract.py`

**Checkpoint**: All three user stories (`US1`, `US2`, `US3`) are complete and verified.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Update `docs/core/architecture.md` and run the complete guardrail + real Lean 4 test suite.

- [X] T014 [P] Update `docs/core/architecture.md` description of `pipelines/summary_native/epistemic/` to document `extract` and `docs/epistemic/runs/`
- [X] T015 Run full verification suite (`tests/test_summary_native_epistemic.py`, `tests/test_summary_native_epistemic_extract.py`, `tests/test_summary_native_no_llm.py`, `tests/test_backend_seam_guardrails.py`, `tests/test_codex_cli_family.py`, `tests/test_retrieve_render_isolation.py`, `tests/test_cg_cli.py`, `tests/test_architecture_doc.py`)

---

## Dependencies & Execution Order

- **Phase 1 (Setup)** → **Phase 2 (Foundational)** → **Phase 3 (`US1`, MVP)** → **Phase 4 (`US2`)** → **Phase 5 (`US3`)** → **Phase 6 (Polish)**.
- `T001` and `T002` run in parallel `[P]`.
- `T003` → `T004` → `T005` build the Lean pre-chapter state dump and clean candidate evaluator.
- `US1` (`T006`–`T009`) establishes the end-to-end `extract` CLI and seam guardrails; `US2` (`T010`–`T011`) and `US3` (`T012`–`T013`) layer violation/invalid-output hardening, `proposed_secrets`, and `--dump-only`.
