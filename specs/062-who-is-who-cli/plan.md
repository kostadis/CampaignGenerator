# Implementation Plan: Campaign-Agnostic Who-Is-Who Identity Resolution

**Branch**: `062-who-is-who-cli` | **Date**: 2026-12-14 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/062-who-is-who-cli/spec.md`

## Summary

Promote the Curse of the Hags unnamed-character identity experiment (`experiments/20261107-unnamed-identity/`) into a campaign-agnostic, five-subcommand CLI (`who_is_who prepare | run | evaluate | cards | record` plus `status`) with full CampaignGenerator web UI parity (`/npcs/who-is-who`). Preparation reads an explicit questions file, builds party and canon candidates dynamically from `config/party.yaml`, `docs/entity_registry.yaml`, and optional `notes/vtt_known_additions.md`, enforces single-source provenance (`summaries/` by default; explicit `--source chapters` opt-in for `docs/chapters/` with no silent fallback), freezes cross-chapter evidence hits during `prepare` (keeping retrieval strictly separate from model execution), and guards against writing campaign prose into tracked git directories. Execution runs `context`, `question_only`, and `cross_chapter` arms through `campaignlib.api.client`. Deterministic evaluation verifies exact quote traceability (with typographic quote normalization), flags later-chapter evidence as forward leaks (`summary_rewrite_allowed: false`), and flags canon-note dependencies. Cards emit `review-pages`-compatible `review_items.json` + `review_map.json`, and `record` persists GM-approved rulings into `docs/identity/identity_rulings.yaml` without altering source texts or the entity registry.

## Technical Context

**Language/Version**: Python 3.12 (`requires-python >= 3.10`), TypeScript 5.9 + Vue 3.5 (frontend)

**Primary Dependencies**:
- Backend/CLI: `pyyaml`, `pydantic` v2, `fastapi`, existing internal seams (`campaignlib.api.client`, `campaignlib.party_config`, `campaignlib.registry`, `campaignlib.util`, `pipelines.summary_native.parse`/`schema`, `pipelines.rlm.mempalace_client`, `server.platform_config_service`, `server.subprocess_runner`)
- Frontend: Vue 3, Vue Router 4, Pinia, Vite, existing shared components (`PathField.vue`, `StreamOutput.vue`, `frontend/src/api/sse.ts`)
- Optional external integration: `review-pages` skill (`build_pages.py` / `read_results.py`) via explicit path when `--build-bundle` is used (JSON contract self-contained in CG)

**Storage**: Files on disk only — private/git-ignored `--run` directory (`payload.json`, `input_hashes.json`, `registration.json`, `<arm>/*.response.json`, `<arm>/*.record.json`, `report.json`, `report.md`, `cards/`), plus GM-authorized `<campaign-dir>/docs/identity/identity_rulings.yaml`. Zero databases added.

**Testing**: `pytest` (unit, contract, router, and constitutional guardrail tests) + Vitest (`frontend`: `npm test`)

**Target Platform**: Linux workstation / server hosting CampaignGenerator CLI and FastAPI + Vue web app

**Project Type**: CLI engine + FastAPI thin router + Vue 3 SPA frontend (existing CampaignGenerator monorepo)

**Performance Goals**:
- `prepare` (lexical cross-chapter retrieval over ~100 chapters): < 2 seconds
- `evaluate` (deterministic verification over ~100 questions across 3 arms): < 1 second
- `run` supports concurrent per-chapter workers (`--workers`, default 4) and zero redundant LLM calls on resume

**Constraints**:
- Zero campaign prose, prompts, or raw model responses written into git-tracked paths (`git_guard`)
- Strict AST-enforced isolation between retrieval (`retrieval.py`/`prepare.py`) and LLM calls (`run.py`) (`tests/test_retrieve_render_isolation.py`)
- Strict layering: `pipelines/who_is_who/` never imports `server/` (`tests/test_layering.py`)
- Router never hard-codes `--backend`/`--batch` literals (`tests/test_backend_seam_guardrails.py`)

**Scale/Scope**: Campaigns of 1–150 chapters, 1–200 unnamed-character questions per run, 3 evaluation arms, single-user GM workflow.

## Constitution Check

*GATE: Evaluated before Phase 0 research and re-checked after Phase 1 design. All 13 principles pass with zero unjustified violations.*

| # | Principle | Pre-Design | Post-Design | Concrete Enforcement / Seam |
| --- | --- | --- | --- | --- |
| I | **Disk is Truth, the Model is a Draft** | PASS | PASS | Source texts hashed from disk (`input_hashes.json`); MemPalace hits verified verbatim on disk; model outputs isolated as drafts in private `--run` dir; only GM rulings enter `docs/identity/identity_rulings.yaml`. |
| II | **The Human Checkpoint is Non-Negotiable** | PASS | PASS | Zero decisions removed from GM; every identity requires GM ruling via `review-pages` (or CLI/chat) before `record`; unresolved `discuss` items never auto-apply; no model output feeds another model call. |
| III | **Retrieval and Render are Separated** | PASS | PASS | Cross-chapter retrieval lives solely in `pipelines/who_is_who/retrieval.py` (invoked by `prepare.py`), writing frozen `payload.json`. `run.py` calls `call_api` strictly on frozen `payload.json` with zero retrieval imports. Enforced by `tests/test_retrieve_render_isolation.py` + dedicated AST test. |
| IV | **Verbatim is Sacred** | PASS | PASS | `evaluate.py` verifies every surface and evidence quote as an exact substring of its cited chapter on disk (normalizing only curly vs. straight quotes/apostrophes while recording exact verbatim source text). Fabrications, paraphrases, wrong-chapter citations, and evidenceless positives are flagged and kept out of clean cards. |
| V | **One Seam per Boundary** | PASS | PASS | LLM calls exclusively via `campaignlib.api.client`; MemPalace exclusively via `pipelines.rlm.mempalace_client.MempalaceClient`; party/registry via `campaignlib.party_config` & `campaignlib.registry`; router backend args via `server.platform_config_service.selection_cli_args`. |
| VI | **CLI is the Engine, UI is a Face** | PASS | PASS | All pipeline logic lives in `pipelines/who_is_who/`; `server/routers/who_is_who.py` shells out to `console_script("who_is_who")` via `stream_subprocess`. Enforced by `tests/test_layering.py`. |
| VII | **Extract Once, Synthesize Deliberately** | PASS | PASS | `prepare` freezes inputs once; `run` caches per-(chapter, arm) outputs and resumes without redundant calls unless `--force`; `context`, `question_only`, and `cross_chapter` stay separate arms. |
| VIII | **State is Discoverable** | PASS | PASS | Every stage's state is discovered strictly from disk artifacts via `who_is_who status --json` and `GET /api/who-is-who/status`; CLI and web UI share identical disk truth. |
| IX | **The UI Mechanizes; Claude Converses** | PASS | PASS | `/npcs/who-is-who` mechanizes config, invocation, streaming logs, status/verification display, and `record` triggering; GM judgment stays in standalone `review-pages`, CLI, or chat, communicating via disk files. |
| X | **Selection is Explicit; There is No Silent "All"** | PASS | PASS | Questions file refuses empty list; CLI `--chapters` refuses empty/unknown values; Web UI `POST /api/who-is-who/run` returns HTTP `422` on empty `arms` or empty `chapters`, with explicit "Select all" button materializing the list. |
| XI | **Parity is Bidirectional; Every CLI Capability Has a Face** | PASS | PASS | Full parity per GM ruling Q2: B (no exemption). Every CLI subcommand and option is mapped in [contracts/http-api.md](./contracts/http-api.md) and shipped in `server/routers/who_is_who.py` + `frontend/src/views/npcs/WhoIsWho.vue` in this same feature. |
| XII | **One Spelling per Option; No Configuration Drift** | PASS | PASS | Reuses `--campaign-dir`, `--summaries-dir`, `--force`, `--json`, and `add_backend_args` (`--backend`, `--model`, `--endpoint`, `--batch`, `--claude-code-effort`, `--codex-reasoning-effort`, `--agy-effort`) identically across the CLI family. |
| XIII | **Breaking State Changes Migrate Out of Band** | PASS | PASS | Net-new capability and net-new `docs/identity/identity_rulings.yaml`; no breaking state changes to existing workspace files. `--source` strictly enforces single-source provenance with zero silent dual-location fallback probes. |

## Project Structure

### Documentation (this feature)

```text
specs/062-who-is-who-cli/
├── plan.md              # This file ($speckit-plan output)
├── research.md          # Phase 0 technical decisions (R1–R9)
├── data-model.md        # Phase 1 entity schemas & state transitions
├── quickstart.md        # Phase 1 end-to-end validation scenarios
├── contracts/
│   ├── cli.md           # CLI subcommands, flags, exit codes
│   └── http-api.md      # FastAPI endpoints, SSE contract, CLI↔UI parity matrix
├── checklists/
│   └── requirements.md  # Specification quality checklist (16/16 passed)
└── tasks.md             # Phase 2 output ($speckit-tasks — not created here)
```

### Source Code (repository root)

```text
pyproject.toml                                 # Register console script: who_is_who = "pipelines.who_is_who.cli:main"
pipelines/cli.py                               # Register who_is_who description under "Sources and entities"

pipelines/who_is_who/
├── __init__.py
├── schema.py                                  # Constants, closed vocabularies, Pydantic/dataclass models
├── git_guard.py                               # Refuse git-tracked / unignored --run paths (FR-009)
├── sources.py                                 # Single-source chapter/summary loader + party/registry/known-additions loader
├── retrieval.py                               # Pure retrieval (MemPalace optional + deterministic lexical cues); zero LLM imports
├── prepare.py                                 # Freeze payload.json, input_hashes.json, registration.json; zero LLM imports
├── run.py                                     # Multi-arm LLM runner via campaignlib.api.client; zero retrieval imports
├── evaluate.py                                # Deterministic verifier: quote normalization, forward-leak, canon-note, report.json/md
├── cards.py                                   # Emit review-pages review_items.json + review_map.json (+ optional bundle build)
├── record.py                                  # Import GM decisions into docs/identity/identity_rulings.yaml with conflict guard
├── status.py                                  # Read-only disk state discovery for CLI and Web UI
└── cli.py                                     # argparse entrypoint (prepare | run | evaluate | cards | record | status)

server/
├── main.py                                    # Mount who_is_who.router at /api/who-is-who
└── routers/
    └── who_is_who.py                          # Thin SSE router delegating to console_script("who_is_who") + selection_cli_args

frontend/src/
├── router.ts                                  # Route /npcs/who-is-who -> WhoIsWho.vue
├── components/layout/AppSidebar.vue           # Add "Who Is Who" item under NPCS section
├── api/
│   └── whoIsWho.ts                            # Status fetch + SSE POST helpers for /api/who-is-who/*
└── views/npcs/
    ├── WhoIsWho.vue                           # Multi-stage configuration, execution, verification display, card links, record trigger
    └── WhoIsWho.test.ts                       # Vitest unit tests (explicit selection, status display, stage calls)

tests/
├── test_who_is_who_prepare.py                 # Source modes, no silent fallback, dynamic party/canon, git_guard, cross-chapter hits
├── test_who_is_who_run.py                     # Arms, prompt hygiene (no reviewer_evidence), resume, retry/failed-attempts, isolation
├── test_who_is_who_evaluate.py                # Exact & curly quotes, wrong-chapter, forward-leak, canon-note, control abstention
├── test_who_is_who_cards_record.py            # review-pages schema, rulings append/preserve, conflict refusal, discuss pending
└── test_who_is_who_router.py                  # FastAPI status/SSE routes, 422 empty selection, 409 incompatible backend, CLI parity
```

**Structure Decision**: Extends CampaignGenerator's existing three-layer architecture — `pipelines/who_is_who/` (engine, zero `server/` imports), `server/routers/who_is_who.py` (thin SSE transport + `platform_config_service` backend seam), and `frontend/src/views/npcs/WhoIsWho.vue` (Vue 3 UI under the `NPCS` section). Retrieval (`retrieval.py`, `prepare.py`) and model invocation (`run.py`) are physically separated into distinct modules with `payload.json` on disk as the sole handoff.

## Complexity Tracking

No Constitution Check violations exist; no complexity exemptions required.
