---

description: "Actionable, dependency-ordered task list for Antigravity CLI Subscription Backend (059-agy-backend / #729)"
---

# Tasks: Antigravity CLI Subscription Backend

**Input**: Design documents from `/specs/059-agy-backend/` (`spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/cli-agy-backend.md`, `contracts/api-selection-agy.md`, `quickstart.md`)

**Worktree / Branch**: `/home/kostadis/src/CampaignGenerator/worktrees/059-agy-backend` (`059-agy-backend`)

**Tests**: Included per spec success criteria (`SC-001`–`SC-006`) and TDD discipline. Always run `pytest` inside the worktree with `PYTHONPATH="$PWD" /home/kostadis/.venv/bin/pytest` so imports resolve to the worktree rather than the main checkout's editable install.

**Organization**: Tasks are grouped by user story (`US1`–`US4`) in priority order so each slice can be implemented and verified independently.

## Format: `[ID] [P?] [Story?] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Maps task to its user story (`[US1]`, `[US2]`, `[US3]`, `[US4]`); omitted in Setup, Foundational, and Polish phases
- Exact repository-relative file paths are included in every task

---

## Phase 1: Setup (Shared Infrastructure & Baseline Audit)

**Purpose**: Confirm isolated worktree readiness and inventory existing guardrail tests that pin the backend list.

- [X] T001 Verify clean baseline in `worktrees/059-agy-backend` by running `PYTHONPATH="$PWD" /home/kostadis/.venv/bin/pytest tests/test_selection*.py tests/test_codex_cli*.py tests/test_claude_code*.py -q`
- [X] T002 [P] Audit existing backend-list and keyless-client assertions in `tests/test_backend_seam_guardrails.py`, `tests/test_no_credential_gate.py`, `tests/test_batch_flag_uniformity.py`, `tests/test_max_tokens_disposition.py`, and `tests/test_default_model_resolution.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared backend vocabulary, broker protocol extraction, core `agy` client skeleton, and `campaignlib` client-factory seam.

**⚠️ CRITICAL**: Complete this phase before starting any user story phase.

- [X] T003 Extend `Backend`, `BACKENDS`, `AgyEffort`, `AGY_EFFORTS`, `ModelSelection.agy_effort` (including `is_empty()`), and `compatible(model, "agy")` (`"/" not in model`) in `campaignlib/selection.py`
- [X] T004 [P] Extract shared pure polish-broker helpers (`BROKER_RESULT_SCHEMA`, `BROKER_PROTOCOL`, `broker_transcript`, `broker_developer_instructions`, `parse_brokered_response`) into `campaignlib/api/_broker.py` and refactor `campaignlib/api/codex_cli.py` to import them without changing `CodexCliError` behavior
- [X] T005 Create `campaignlib/api/agy_cli.py` defining `AgyCliError`, `AgyRunIdentity`, `_AgyUsage`, `_AgyTextBlock`, `_AgyToolUseBlock`, `_AgyCliResponse`, `_AgyCliStream`, `_AgyCliMessages`, `_AgyCliBrokeredMessages`, and `_AgyCliClient` skeleton
- [X] T006 Wire `AgyEffortIntent`, `resolve_cli_agy_effort`, `add_agy_effort_arg`, `add_backend_args`, `resolve_cli_model` (`agy` legacy default omission and compatibility refusal), `_KEYLESS_CLIENTS`, `make_client`, `client_from_args`, and `_require_anthropic_credential` error hint in `campaignlib/api/client.py`, and re-export public symbols in `campaignlib/__init__.py`

**Checkpoint**: Foundation ready — `campaignlib` exposes `--backend agy` and `--agy-effort` across the shared seam; user story phases can now proceed.

---

## Phase 3: User Story 1 - Run Any Model-Bearing CampaignGenerator CLI Through Antigravity (Priority: P1) 🎯 MVP

**Goal**: Any model-bearing CampaignGenerator CLI or dispatcher can run keyless text-in/text-out and streaming-shaped requests through `agy`, with actionable failures and zero silent fallback.

**Independent Test**: With metered API keys unset and `agy` mocked, invoke a direct CLI and a dispatcher with `--backend agy`; verify normal output, preserved prompt order, keyless execution, family-wide CLI inventory parity, and fail-closed error handling.

### Tests for User Story 1 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T007 [P] [US1] Write unit tests for `agy` headless `stdin` transport, streaming-shaped facade, JSON response parsing (`status`, `response`, `usage`), executable discovery (`CG_AGY_BIN` / `PATH` / `~/.local/bin/agy`), and fail-closed errors (missing binary, auth failure, non-zero exit with partial output, malformed JSON, empty/whitespace response, zero fallback) in `tests/test_agy_cli_backend.py`
- [X] T008 [P] [US1] Write family-wide CLI inventory and dispatcher forwarding tests verifying every production model-bearing CLI accepts `--backend agy` and `--agy-effort` in `tests/test_agy_cli_family.py`

### Implementation for User Story 1

- [X] T009 [US1] Implement headless `stdin` invocation (`--output-format json`, no `--print <arg>`), executable resolution (`CG_AGY_BIN` → `shutil.which("agy")` → `~/.local/bin/agy`), JSON envelope parsing (`status`, `response`, `error`, `usage`), and error classification in `campaignlib/api/agy_cli.py`
- [X] T010 [P] [US1] Forward `--backend agy` and `--agy-effort` in ensemble dispatchers and custom parsers in `pipelines/ensemble/ensemble.py`, `pipelines/ensemble/ensemble_batch.py`, `pipelines/ensemble/ensemble_extract.py`, and `pipelines/ensemble/facts_to_state.py`
- [X] T011 [P] [US1] Forward `--backend agy` and `--agy-effort` across summary-native CLIs in `pipelines/summary_native/cli.py`, `pipelines/summary_native/extract.py`, `pipelines/summary_native/synth.py`, and `pipelines/summary_native/thread_propose.py`
- [X] T012 [P] [US1] Forward `--backend agy` and `--agy-effort` across delta CLIs in `pipelines/summary_native/delta/client.py`, `pipelines/summary_native/delta/cli.py`, `pipelines/summary_native/delta/cli_grounding.py`, and `pipelines/summary_native/delta/cli_plan.py`
- [X] T013 [P] [US1] Support `--backend agy` and `--agy-effort` forwarding in `pipelines/npc_agent/agent.py`
- [X] T014 [US1] Update shared guardrail tests for `agy` in `tests/test_backend_seam_guardrails.py`, `tests/test_no_credential_gate.py`, `tests/test_batch_flag_uniformity.py`, and `tests/test_default_model_resolution.py`
- [X] T015 [US1] Run US1 verification: `PYTHONPATH="$PWD" /home/kostadis/.venv/bin/pytest tests/test_agy_cli_backend.py tests/test_agy_cli_family.py tests/test_backend_seam_guardrails.py tests/test_no_credential_gate.py tests/test_batch_flag_uniformity.py -v`

**Checkpoint**: User Story 1 is independently functional and tested — MVP CLI support for `--backend agy` is complete.

---

## Phase 4: User Story 2 - Keep Antigravity Runs Isolated, Unmetered, and Application-Brokered (Priority: P1)

**Goal**: Every `agy` turn runs strictly isolated outside the repository with slash commands disabled, all native tools/MCP servers denied via session-only settings, metered API keys stripped, nonce-delimited prompt framing, and full application-brokered polish loop parity via `--json-schema`.

**Independent Test**: Run mocked `agy` single-turn and polish-loop fixtures from a repo with metered keys and slash-like prompt text; verify isolated temp `cwd` + cleanup, deny-all `--settings`, `--disable-slash-commands`, `--sandbox`, stripped keys, nonce framing, and application-validated polish operations only.

### Tests for User Story 2 ⚠️

- [X] T016 [P] [US2] Add isolation tests covering nonce-delimited `(system, user)` framing, `--disable-slash-commands`, `--sandbox`, session-only deny-all `settings.json`, metered API-key stripping (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `CODEX_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`), multi-turn/image rejection on `.messages`, and temp-dir cleanup on success/error/timeout in `tests/test_agy_cli_backend.py`
- [X] T017 [P] [US2] Write application-brokered polish loop tests verifying `--json-schema`, `structured_output` parsing, declared `WorkingDoc` edits, and rejection of malformed/undeclared/out-of-scope operations in `tests/test_polish_agy.py`

### Implementation for User Story 2

- [X] T018 [US2] Implement nonce-delimited `(system, user)` stdin framing, ephemeral `TemporaryDirectory(prefix="cg_agy_")` `cwd` with guaranteed cleanup, session-only deny-all `settings.json`, `--disable-slash-commands`, `--sandbox`, and metered API-key stripping in `campaignlib/api/agy_cli.py`
- [X] T019 [US2] Implement `_AgyCliBrokeredMessages.create()` writing `BROKER_RESULT_SCHEMA` to `<temp_dir>/brokered-turn.schema.json`, passing `--json-schema`, extracting `structured_output` (or JSON-parsing `response`), and validating via `campaignlib/api/_broker.py` in `campaignlib/api/agy_cli.py`
- [X] T020 [US2] Wire `resolve_cli_agy_effort` validation and run-identity reporting in `pipelines/ensemble/polish.py`
- [X] T021 [US2] Run US2 verification: `PYTHONPATH="$PWD" /home/kostadis/.venv/bin/pytest tests/test_agy_cli_backend.py tests/test_polish_agy.py tests/test_polish_codex.py tests/test_codex_cli_backend.py -v`

**Checkpoint**: User Stories 1 and 2 are both independently verified — isolation and full polish-loop parity are complete.

---

## Phase 5: User Story 3 - Select Models, Effort Levels, and Timeouts Predictably (Priority: P1)

**Goal**: Predictable model compatibility (`gemini-*` and Antigravity-hosted `claude-*` bare IDs accepted, slash-namespaced IDs refused, inherited legacy defaults omitted), five-level `--agy-effort` + `CG_AGY_EFFORT` precedence, configurable `CG_AGY_TIMEOUT` (`--print-timeout`), and truthful `AgyRunIdentity` telemetry (`max_tokens_effect = "ignored" | "unset"`).

**Independent Test**: Exercise the complete model/effort/timeout resolution matrix and assert exact pre-launch refusals, forwarded CLI flags, pre-run status lines, and recorded run metadata.

### Tests for User Story 3 ⚠️

- [X] T022 [P] [US3] Write unit tests for `compatible(model, "agy")`, `resolve_cli_model`, `resolve_cli_agy_effort`, `CG_AGY_MODEL`, `CG_AGY_EFFORT`, `CG_AGY_TIMEOUT` (valid, non-positive, NaN, inf, non-numeric), `--print-timeout` forwarding, and `AgyRunIdentity.as_dict()`/`status_line()` in `tests/test_agy_effort_config.py`
- [X] T023 [P] [US3] Extend `tests/test_max_tokens_disposition.py` and `tests/test_render_record.py` to verify truthful `max_tokens_effect` (`"ignored"` vs `"unset"`) and `agy` run-identity serialization

### Implementation for User Story 3

- [X] T024 [US3] Implement `CG_AGY_MODEL` resolution, `CG_AGY_EFFORT` fallback, `CG_AGY_TIMEOUT` validation (default `1800.0`, `--print-timeout <ceil(timeout)>s` + subprocess timeout), and `AgyRunIdentity` (`status_line()`, `as_dict()`, `max_tokens_effect`) in `campaignlib/api/agy_cli.py`
- [X] T025 [US3] Finalize `resolve_cli_model` and `resolve_cli_agy_effort` edge-case validation (explicitly empty CLI values, whitespace-only env vars, cross-backend refusal, ambient server preview guard) in `campaignlib/api/client.py`
- [X] T026 [US3] Surface `AgyRunIdentity` fields wherever `CodexRunIdentity` / `ClaudeCodeRunIdentity` are recorded in `pipelines/summary_native/extract.py`, `pipelines/summary_native/synth.py`, and `pipelines/ensemble/polish.py`
- [X] T027 [US3] Run US3 verification: `PYTHONPATH="$PWD" /home/kostadis/.venv/bin/pytest tests/test_agy_effort_config.py tests/test_max_tokens_disposition.py tests/test_render_record.py tests/test_default_model_resolution.py -v`

**Checkpoint**: User Stories 1, 2, and 3 (all P1 stories) are complete and independently verified.

---

## Phase 6: User Story 4 - Choose and Persist Antigravity Settings Across Server & UI (Priority: P2)

**Goal**: Full bidirectional CLI/UI parity (Constitution Principle XI): every FastAPI config/selection endpoint, router command builder, and Vue UI surface supports `agy` and `agy_effort` with independent per-backend persistence and zero migration of existing configs.

**Independent Test**: Select `agy` and an effort level across server selection endpoints and every backend-aware UI surface; verify persistence across reloads and backend switches without disturbing `codex_reasoning_effort` or `claude_code_effort`, verify HTTP 409 refusals on invalid/mismatched selections, verify `selection_cli_args` and router `_build_*_cmd()` emit exact `--backend agy` / `--agy-effort` flags, and verify clean frontend build.

### Tests for User Story 4 ⚠️

- [X] T028 [P] [US4] Add server selection resolution, pairing-rule, 409 refusal, `selection_cli_args`, and additive YAML persistence tests in `tests/test_agy_effort_config.py` and `tests/test_platform_config_service.py`
- [X] T029 [P] [US4] Write FastAPI router `_build_*_cmd()` and UI parity contract tests covering config, editor, ensemble, projections, summary-native, and connections routes in `tests/test_agy_effort_ui.py`

### Server Implementation for User Story 4

- [X] T030 [US4] Re-export `AGY_EFFORTS` and `AgyEffort`, and add additive `PlatformRuntime.default_agy_effort: AgyEffort | None = None` in `server/platform_config_shared.py`
- [X] T031 [US4] Extend `ResolvedSelection` (`agy_effort`, `agy_effort_origin`, `agy_effort_override`), `resolve_selection` (request/service/platform/`CG_AGY_EFFORT` precedence, cross-backend 409 refusal, `agy` model pairing & literal fallback omission), and `selection_cli_args` (`--backend agy`, `--agy-effort` only when `agy_effort_override` is True) in `server/platform_config_service.py`
- [X] T032 [P] [US4] Support `agy` and additive `agy_effort` on per-service backend profiles in `server/session_editor_config_shared.py`, `server/session_editor_config_service.py`, and `server/ensemble_config_shared.py`
- [X] T033 [P] [US4] Wire `agy` and `agy_effort` validation and CLI flag forwarding in `server/routers/config_routes.py`, `server/routers/ensemble.py`, `server/routers/projections.py`, `server/routers/scene_editor.py`, and `server/routers/summary_native.py`

### Frontend Implementation for User Story 4

- [X] T034 [P] [US4] Add `'agy'` backend and `agy_effort` state/persistence to `frontend/src/stores/config.ts`
- [X] T035 [P] [US4] Add `'agy'` to `BACKENDS` in `frontend/src/components/shared/BackendModelPicker.vue` and wire `agy_effort` read/display/edit/save/clear/batch-remedy preservation in `frontend/src/components/shared/SelectionPanel.vue`
- [X] T036 [P] [US4] Add `'agy'` backend option, Antigravity effort dropdown ("Antigravity default" + 5 levels), and per-backend model memory in `frontend/src/components/layout/AppSidebar.vue` and `frontend/src/components/scene-editor/KnobDrawer.vue`
- [X] T037 [P] [US4] Expose `'agy'` and `agy_effort` forwarding in `frontend/src/views/ensemble/EnsembleSetup.vue`, `frontend/src/views/ensemble/useEnsembleRun.ts`, `frontend/src/views/grounding/SummaryNative.vue`, `frontend/src/views/grounding/Threads.vue`, `frontend/src/views/npcs/NpcDossiers.vue`, `frontend/src/views/prep/ConnectionGraph.vue`, `frontend/src/views/session/ReviewAssemble.vue`, and `frontend/src/views/session/SessionDocEditor.vue`
- [X] T038 [P] [US4] Update frontend e2e test fixtures with `agy_effort` fields in `frontend/e2e/fixtures/appShell.ts`, `frontend/e2e/fixtures/modelSelector.ts`, and `frontend/e2e/fixtures/sessionNarrationBundle.ts`
- [X] T039 [US4] Run US4 verification: `PYTHONPATH="$PWD" /home/kostadis/.venv/bin/pytest tests/test_agy_effort_config.py tests/test_agy_effort_ui.py tests/test_platform_config_service.py tests/test_config_routes.py tests/test_selection*.py tests/test_model_selector_ui.py -v` and `cd frontend && npm run build`

**Checkpoint**: All four user stories (CLI + isolation + polish broker + effort/telemetry + Server + UI) are complete and independently verified.

---

## Phase 7: Polish & Cross-Cutting Verification

**Purpose**: Documentation, full regression verification, independent code review, and live keyless smoke check.

- [X] T040 [P] Document `--backend agy`, `--agy-effort`, `CG_AGY_MODEL`, `CG_AGY_EFFORT`, `CG_AGY_TIMEOUT`, `CG_AGY_BIN`, isolation guarantees, and UI controls in `docs/cli/cli_tools.md`
- [X] T041 Run full validation suite from `specs/059-agy-backend/quickstart.md` (including `tests/test_retrieve_render_isolation.py`, `tests/test_summary_native_no_llm.py`, all `codex-cli` and `claude-code` regression tests, and `frontend` build) in `worktrees/059-agy-backend`
- [X] T042 Run an independent read-only code review over the complete `059-agy-backend` diff and address all Critical, Important, and Minor findings
- [X] T043 Run the live keyless `agy` smoke check in `specs/059-agy-backend/quickstart.md` §3 and confirm `git status` in `worktrees/059-agy-backend` contains no stray temporary files

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: Starts immediately.
- **Phase 2 (Foundational)**: Depends on Phase 1 — **BLOCKS** all user story phases (`US1`–`US4`).
- **Phase 3 (US1, P1)**, **Phase 4 (US2, P1)**, **Phase 5 (US3, P1)**: Depend on Phase 2. Because `US1`, `US2`, and `US3` all extend `campaignlib/api/agy_cli.py`, execute `T009 → T018/T019 → T024` sequentially while dispatching `[P]` test and pipeline-forwarding tasks in parallel.
- **Phase 6 (US4, P2)**: Depends on Phase 2 (specifically `T003`, `T006`); server tasks (`T030`–`T033`) precede frontend build verification (`T039`), while `T034`–`T038` run in parallel once `T031` settles the `ResolvedSelection` shape.
- **Phase 7 (Polish)**: Depends on Phases 3–6 completing.

### Parallel Execution Examples

```text
# Phase 2 parallel pair:
T003 (campaignlib/selection.py) || T004 (campaignlib/api/_broker.py + codex_cli.py)

# Phase 3 (US1) pipeline forwarding fan-out (all distinct directories):
T010 (pipelines/ensemble/*) || T011 (pipelines/summary_native/*) || T012 (pipelines/summary_native/delta/*) || T013 (pipelines/npc_agent/agent.py)

# Phase 4 (US2) TDD test fan-out:
T016 (tests/test_agy_cli_backend.py) || T017 (tests/test_polish_agy.py)

# Phase 6 (US4) frontend fan-out (all distinct Vue/TS files):
T034 (stores/config.ts) || T035 (BackendModelPicker + SelectionPanel) || T036 (AppSidebar + KnobDrawer) || T037 (views/*) || T038 (e2e fixtures)
```

---

## Implementation Strategy

### MVP First (Phases 1–3)
1. Complete Phase 1 (Setup) + Phase 2 (Foundational).
2. Complete Phase 3 (User Story 1) and run `T015` — delivers working keyless `--backend agy` across the CLI family.

### Full Feature Delivery (Required by Constitution Principle XI)
3. Complete Phase 4 (US2 — isolation + polish broker) and validate (`T021`).
4. Complete Phase 5 (US3 — model/effort/timeout/telemetry) and validate (`T027`).
5. Complete Phase 6 (US4 — Server + Vue UI parity) and validate (`T039`).
6. Complete Phase 7 (Docs, full regression suite, independent read-only review, live smoke check).
7. Leave changes uncommitted in `worktrees/059-agy-backend` for operator review before committing/opening PR (per Branch + PR workflow).
