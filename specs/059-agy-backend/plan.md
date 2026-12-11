# Implementation Plan: Antigravity CLI Subscription Backend

**Branch**: `059-agy-backend` (worktree: `worktrees/059-agy-backend`) | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/059-agy-backend/spec.md` (GitHub issue [#729](https://github.com/kostadis/CampaignGenerator/issues/729))

## Summary

Add the Antigravity CLI (`agy`) as a first-class, isolated, unmetered subscription backend (`--backend agy`) with provider-scoped reasoning effort control (`--agy-effort {low,medium,high,xhigh,max}`, persisted as `agy_effort`, env fallback `CG_AGY_EFFORT`) across CampaignGenerator's shared client seam (`campaignlib/`), every model-bearing CLI and orchestrator (`pipelines/`), the FastAPI selection/config/router layer (`server/`), and the Vue frontend (`frontend/`).

Execution runs through a single dedicated boundary module (`campaignlib/api/agy_cli.py`, mirroring `campaignlib/api/codex_cli.py`) that pipes nonce-delimited `(system, user)` prompts via `stdin` to headless `agy --disable-slash-commands --sandbox --output-format json --print-timeout <Ns> --settings <temp_settings>` in an ephemeral temporary working directory with metered API keys stripped and all native tools/MCP servers denied. Application-brokered polish turns (`pipelines/ensemble/polish.py`) reuse shared structured-output broker helpers extracted into `campaignlib/api/_broker.py` via `agy --json-schema`.

## Technical Context

**Language/Version**: Python 3.14 (backend/CLIs/server, `~/.venv/bin/python`) + TypeScript / Vue 3 (frontend)

**Primary Dependencies**: Pydantic v2 (`campaignlib/selection.py`), FastAPI (`server/`), stdlib `subprocess`/`tempfile`/`json` (`campaignlib/api/agy_cli.py`), Vue 3 + Pinia (`frontend/`), local Antigravity CLI (`agy`, verified at `1.5.28`)

**Storage**: Existing campaign YAML configuration files (`platform.yaml`, `session_doc.yaml`, `ensemble.yaml`, `party.yaml`, `planning.yaml`, `grounding.yaml`); strictly additive optional fields (`agy_effort`, `default_agy_effort`) requiring zero schema migration

**Testing**: `pytest` (`PYTHONPATH="$PWD" ~/.venv/bin/pytest`, mocked subprocess & FastAPI TestClient) + `npm run build` (and Vitest/Playwright fixtures where applicable) in `frontend/`

**Target Platform**: Linux workstation / local FastAPI server with installed `agy` CLI (`PATH` or `~/.local/bin/agy` or `CG_AGY_BIN`)

**Project Type**: Shared Python library (`campaignlib`) + CLI toolchain (`pipelines/`) + FastAPI web server (`server/`) + Vue 3 SPA (`frontend/`)

**Performance Goals**: Zero overhead on existing backends; fast-fail pre-launch validation (<50ms) for invalid effort, incompatible models, `--batch`, or invalid timeout; configurable child timeout (`CG_AGY_TIMEOUT`, default `1800s`)

**Constraints**: No silent fallback to metered APIs or other backends; no autonomous file/shell/web/MCP/subagent execution in `agy` child processes; no `ARG_MAX` prompt truncation (stdin transport); worktree tests MUST run with `PYTHONPATH="$PWD"` to avoid main-checkout editable-install shadowing

**Scale/Scope**: Full family-wide parity across all ~30 model-bearing CLIs/dispatchers (verified by automated inventory test), all 5+ FastAPI config/run routers, and all backend-aware Vue components/views

## Constitution Check

*GATE: Evaluated against all thirteen principles of `.specify/memory/constitution.md` (v2.0.0) pre-design (Phase 0) and re-verified post-design (Phase 1).*

| Principle | Status | Verification (Pre- & Post-Design) |
|---|---|---|
| **I. Disk is Truth, the Model is a Draft** | PASS | `agy` runs are pure text-in/text-out (or structured broker proposals) returning drafts through existing disk-writing pipelines; partial output on failure and empty/whitespace output are rejected before any artifact is written (`contracts/cli-agy-backend.md` §4). |
| **II. The Human Checkpoint is Non-Negotiable** | PASS | Adds no new autonomous LLM pass or bypassed checkpoint. All existing stage gates, review queues, and approval files remain identical across backends; polish brokering (`_broker.py`) executes only the existing application-validated `WorkingDoc` operations. |
| **III. Retrieval and Render are Separated** | PASS | `_AgyCliClient` sits strictly behind `call_api` / `stream_api` / `call_api_with_tools` in `campaignlib/api/`; no retrieval calls are mixed with render calls (`tests/test_retrieve_render_isolation.py` stays green). |
| **IV. Verbatim is Sacred** | PASS | Nonce-delimited `stdin` framing preserves user prompt content byte-for-byte without truncating, normalizing, or colliding with markdown separators (`research.md` R2); `--disable-slash-commands` prevents prompt content from triggering slash commands or skills. |
| **V. One Seam per Boundary** | PASS | `campaignlib/api/agy_cli.py` is the **sole** module invoking `agy` subprocesses; `campaignlib/selection.py` owns the canonical `Backend`/`AgyEffort` vocabulary; `campaignlib/api/client.py` owns `make_client` / `client_from_args` / `resolve_cli_agy_effort`. Guarded by `tests/test_backend_seam_guardrails.py`. |
| **VI. CLI is the Engine, UI is a Face** | PASS | FastAPI routers never invoke `agy` directly; `resolve_selection` + `selection_cli_args` forward `--backend agy` and `--agy-effort` to existing CLI subprocesses via `server/subprocess_runner.py` (`contracts/api-selection-agy.md` §2). |
| **VII. Extract Once, Synthesize Deliberately** | PASS | Preserves every pipeline's chunking, caching, resume, and separate extract/synthesize pass structure unchanged; only adds a transport backend behind `client_from_args`. |
| **VIII. State is Discoverable** | PASS | `AgyRunIdentity` prints a pre-run status line and serializes `backend`, `model`, `model_source`, `agy_effort`, `agy_effort_source`, `agy_effort_override`, and `max_tokens_effect` (`"ignored"` / `"unset"`) into run logs and sidecars (`data-model.md` §3). |
| **IX. The UI Mechanizes; Claude Converses** | PASS | UI exposes only backend/model/effort selection and invocation; all selections persist to campaign YAML files on disk and can be inspected or invoked identically from the CLI. |
| **X. Selection is Explicit; There is No Silent "All"** | PASS | Does not alter any batch/chapter/scene selection semantics; explicit empty selection refusals remain intact; explicit `--agy-effort` on wrong backend fails rather than silently dropping. |
| **XI. Parity is Bidirectional; Every CLI Capability Has a Face** | PASS | Ships full CLI **and** UI parity in this same feature (`AppSidebar`, `SelectionPanel`, `BackendModelPicker`, `KnobDrawer`, and all backend-aware views); zero CLI-only exemptions requested (`contracts/api-selection-agy.md` §3). |
| **XII. One Spelling per Option; No Configuration Drift Across CLIs** | PASS | One canonical `--backend agy` and one canonical `--agy-effort` registered in `add_backend_args` (and mirrored across explicit forwarders), one env family (`CG_AGY_MODEL`, `CG_AGY_EFFORT`, `CG_AGY_TIMEOUT`, `CG_AGY_BIN`), verified across the entire CLI family by an automated inventory test (`tests/test_agy_cli_family.py`). |
| **XIII. Breaking State Changes Migrate Out of Band and Ship a Migration Document** | PASS | Strictly additive schema change (`Backend` enum addition + optional nullable `agy_effort` / `default_agy_effort` defaulting to `None`). Existing YAML files load unchanged with zero silent rewrites and require no migration. |

**Gate Result**: **PASS** (13/13 principles satisfied, 0 violations).

## Project Structure

### Documentation (this feature)

```text
specs/059-agy-backend/
├── spec.md                           # Feature specification (Q1=A, Q2=A resolved)
├── plan.md                           # This file (/speckit-plan output)
├── research.md                       # Phase 0 empirical agy 1.5.28 & codebase research
├── data-model.md                     # Phase 1 vocabulary, intent, run-identity, config entities
├── quickstart.md                     # Phase 1 validation & smoke-test guide
├── checklists/
│   └── requirements.md               # Spec quality checklist (16/16 passed)
├── contracts/
│   ├── cli-agy-backend.md            # CLI flags, env vars, subprocess, JSON & broker contracts
│   └── api-selection-agy.md          # Server selection API, CLI forwarding & UI parity contract
└── tasks.md                          # Phase 2 output (/speckit-tasks — not created here)
```

### Source Code (repository root)

```text
campaignlib/
├── __init__.py                       # Re-export AgyEffort, AGY_EFFORTS, AgyEffortIntent, AgyCliError, AgyRunIdentity, add_agy_effort_arg, resolve_cli_agy_effort
├── selection.py                      # Add "agy" to Backend/BACKENDS, AgyEffort/AGY_EFFORTS, ModelSelection.agy_effort, compatible(model, "agy")
└── api/
    ├── _broker.py                    # NEW: shared pure polish-broker schema, transcript, developer instructions, and response parser
    ├── agy_cli.py                    # NEW: sole Antigravity CLI boundary (_AgyCliClient, AgyCliError, AgyRunIdentity, isolation & JSON parsing)
    ├── codex_cli.py                  # Refactor polish broker helpers to import from _broker.py (zero behavior change)
    └── client.py                     # AgyEffortIntent, resolve_cli_agy_effort, add_agy_effort_arg, resolve_cli_model, _KEYLESS_CLIENTS, make_client, client_from_args

pipelines/
├── ensemble/
│   ├── ensemble.py                   # Forward --agy-effort to child stages
│   ├── ensemble_batch.py             # Forward --agy-effort
│   ├── ensemble_extract.py           # Handle agy backend / effort forwarding
│   ├── facts_to_state.py             # Register/forward --agy-effort
│   └── polish.py                     # Validate/report resolve_cli_agy_effort (broker loop already works via brokered_messages)
├── npc_agent/
│   └── agent.py                      # Accept/forward agy backend and effort
└── summary_native/
    ├── cli.py                        # Forward --agy-effort and handle agy in CLI options
    ├── extract.py                    # Record agy run identity / effort in chunk metadata where applicable
    ├── synth.py                      # Record agy run identity / effort
    ├── thread_propose.py             # Forward --agy-effort
    └── delta/
        ├── client.py                 # Forward --agy-effort / agy selection
        ├── cli.py                    # Expose --agy-effort
        ├── cli_grounding.py          # Forward --agy-effort
        └── cli_plan.py               # Forward --agy-effort

server/
├── platform_config_shared.py         # Re-export AGY_EFFORTS, AgyEffort; add PlatformRuntime.default_agy_effort
├── platform_config_service.py        # ResolvedSelection.agy_effort*, resolve_selection() agy branch & pairing rule, selection_cli_args()
├── session_editor_config_shared.py   # Support agy / agy_effort on session-editor profiles
├── session_editor_config_service.py  # Persist/resolve agy_effort on editor profiles
├── ensemble_config_shared.py         # Support agy / agy_effort on ensemble backend profiles
└── routers/
    ├── config_routes.py              # Accept/persist default_backend="agy" and default_agy_effort
    ├── ensemble.py                   # Forward agy / --agy-effort in _build_*_cmd
    ├── projections.py                # Forward agy / --agy-effort
    ├── scene_editor.py               # Forward agy / --agy-effort
    └── summary_native.py             # Forward agy / --agy-effort

frontend/src/
├── stores/
│   └── config.ts                     # Add 'agy' backend + agy_effort state & persistence
├── components/
│   ├── layout/
│   │   └── AppSidebar.vue            # Platform backend selector ('agy') + Antigravity effort dropdown + per-backend model memory
│   ├── scene-editor/
│   │   └── KnobDrawer.vue            # Expose 'agy' and agy_effort
│   └── shared/
│       ├── BackendModelPicker.vue    # Add 'agy' to BACKENDS
│       └── SelectionPanel.vue        # Read/edit/save/clear agy_effort alongside codex/claude-code controls
└── views/
    ├── ensemble/
    │   ├── EnsembleSetup.vue         # Expose 'agy' + agy_effort
    │   └── useEnsembleRun.ts         # Forward agy_effort query/body params
    ├── grounding/
    │   ├── SummaryNative.vue         # Support 'agy' in backend pickers
    │   └── Threads.vue               # Support 'agy' in backend pickers
    ├── npcs/
    │   └── NpcDossiers.vue           # Support 'agy' in backend pickers
    ├── prep/
    │   └── ConnectionGraph.vue       # Support 'agy' + agy_effort
    └── session/
        ├── ReviewAssemble.vue        # Support 'agy'
        └── SessionDocEditor.vue      # Support 'agy' + agy_effort

tests/
├── test_agy_cli_backend.py           # NEW: unit tests for agy_cli.py (isolation, stdin framing, JSON parsing, errors, timeout, usage, identity)
├── test_agy_cli_family.py            # NEW: family-wide CLI inventory parity & dispatcher forwarding tests
├── test_agy_effort_config.py         # NEW: selection.py, platform_config_service.py, and session/ensemble config persistence tests
├── test_agy_effort_ui.py             # NEW: router command-building & UI contract tests
├── test_polish_agy.py                # NEW: application-brokered polish loop via --json-schema / structured_output
└── (existing guardrail/seam tests updated where BACKENDS tuple or keyless clients are asserted)
```

**Structure Decision**: Follow the existing single-repo multi-layer structure (`campaignlib/` shared boundary → `pipelines/` CLI engines → `server/` FastAPI face → `frontend/` Vue 3 SPA). Placing the new subprocess boundary in `campaignlib/api/agy_cli.py` alongside `campaignlib/api/codex_cli.py` (with shared broker protocol in `campaignlib/api/_broker.py`) keeps every external CLI boundary in exactly one module (Constitution Principle V) and avoids inflating `campaignlib/api/backends.py`.

## Complexity Tracking

No Constitution Check violations. Extracting `campaignlib/api/_broker.py` reduces net complexity by eliminating duplicate structured-output polish broker code between `codex_cli.py` and `agy_cli.py`.
