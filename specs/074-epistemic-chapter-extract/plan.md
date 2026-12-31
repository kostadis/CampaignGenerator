# Implementation Plan: Epistemic Chapter Summary Extraction & GM Review Sheet

**Branch**: `074-epistemic-chapter-extract` | **Date**: 2026-12-31 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/074-epistemic-chapter-extract/spec.md` (GitHub Sub-Issue `#826`, Parent `#824`, building on Slice 1 PR `#841`)

## Summary

Deliver Slice 2 (`#826`) of the advisory `summary_native epistemic` ledger: `cg summary_native epistemic extract --chapter N`, connecting reviewed chapter summaries (`docs/summaries/NNN-*.md`) and Lean-verified pre-chapter epistemic state to CampaignGenerator's unified model/backend seam (`campaignlib.api.client`). Produces an unlocked, schema-validated `docs/epistemic/chapters/chNNN.json` (with 5–12 closed-vocabulary epistemic events + advisory `proposed_secrets`), runs non-short-circuiting Lean 4 `collectViolations` without dirtying the locked Lean workspace, writes diagnostic run artifacts under `docs/epistemic/runs/`, and renders a compact human review sheet ahead of the GM's `epistemic approve --chapter N` checkpoint.

## Technical Context

**Language/Version**: Python 3.12+ + Lean `v4.37.1` / Lake `5.0.0`

**Primary Dependencies**: Standard library, `PyYAML`, `campaignlib` (`DEFAULT_MODEL`, `add_backend_args`, `campaignlib.api.client` `resolve_cli_model` / `client_from_args` / `call_api`, `util`), Slice 1 `pipelines/summary_native/epistemic/` modules

**Storage**: Unlocked candidate `docs/epistemic/chapters/chNNN.json` and run logs `docs/epistemic/runs/<run_id>/` on disk inside `<campaign-dir>`

**Testing**: `pytest` (`tests/test_summary_native_epistemic_extract.py`, `tests/test_summary_native_epistemic.py`, `tests/test_summary_native_no_llm.py`, `tests/test_backend_seam_guardrails.py`, `tests/test_codex_cli_family.py`, `tests/test_cg_cli.py`, `tests/test_architecture_doc.py`)

**Target Platform**: Linux developer workstation (supports local DGX Spark `dgx` backend as well as `anthropic`, `claude-code`, `codex-cli`, `agy`, `openrouter`)

**Project Type**: CLI subcommand extension under `pipelines/summary_native/epistemic/`

**Performance Goals**: Pre-flight lock check + Lean pre-chapter state dump + post-model Lean candidate check < 3 s outside the model call itself (`SC-001`)

**Constraints**: Slice 1 deterministic kernel/lock modules remain 100% free of LLM imports (`test_summary_native_no_llm.py`); all model calls go strictly through `campaignlib.api.client` (`test_backend_seam_guardrails.py` & `test_codex_cli_family.py`); `extract` never modifies `locks.json`, `secrets.yaml`, or locked `.lean` files (`SC-002`)

**Scale/Scope**: Single-chapter extraction over summaries up to ~60–100 KB and vocabularies up to ~600 entities / ~50 secrets

## Constitution Check

*GATE: Evaluated before Phase 0 research and re-verified after Phase 1 design — PASS across all 16 principles.*

- **I. Disk is Truth, the Model is a Draft**: PASS — `extract` writes an **unlocked draft** (`chapters/chNNN.json` + `runs/<run_id>/`); `locks.json`, `secrets.yaml`, and locked `.lean` modules remain untouched until human `approve`.
- **II. The Human Checkpoint is Non-Negotiable**: PASS — What decision is removed from the human? **None**: the LLM only drafts candidate events + advisory `proposed_secrets` onto the review sheet; the GM reviews for omissions/errors and explicitly runs `approve --chapter N` before Chapter `N` locks or feeds Chapter `N+1`.
- **III. Retrieval and Render are Separated**: PASS — `extract.py` separates deterministic file/Lean state loading (`prepare_extraction_inputs`) from the pure model-invocation helper (`invoke_extraction_model`), keeping `tests/test_retrieve_render_isolation.py` green.
- **IV. Verbatim is Sacred**: PASS — Scene citations and deception `claim` strings are preserved verbatim; actor names/aliases normalize strictly through `vocab.json` without inventing or merging identities.
- **V. One Seam per Boundary**: PASS — Model calls go exclusively through `campaignlib.api.client` (`add_backend_args`, `resolve_cli_model`, `client_from_args`, `call_api`); Lean execution goes exclusively through `epistemic/lean_runner.py`.
- **VI. CLI is the Engine, UI is a Face**: PASS — Pure CLI engine under `pipelines/summary_native/epistemic/`.
- **VII. Extract Once, Synthesize Deliberately**: PASS — One narrow, single-chapter extraction pass cached on disk at `docs/epistemic/chapters/chNNN.json` (refusing re-extraction without `--force`).
- **VIII. State is Discoverable**: PASS — Unlocked `chapters/chNNN.json` vs. `locks.json` `approved_chapters` + `runs/<run_id>/run.json` make pending vs. approved chapters completely self-describing on disk.
- **IX. The UI Mechanizes; Claude Converses**: PASS — Plain JSON/YAML/text interchange files on disk allow editing in chat or an editor between `extract` and `approve`.
- **X. Selection is Explicit; There is No Silent "All"**: PASS — `--chapter N` is required; no multi-chapter glob or implicit "all" exists.
- **XI. Parity is Bidirectional; Every CLI Capability Has a Face**: PASS (Explicit GM Exemption Recorded) — Carries forward the GM's (**kostadis**, **2026-12-27**) Option A CLI-only 1-week trial ruling for `#824` (`#825`–`#827`).
- **XII. One Spelling per Option; No Configuration Drift Across CLIs**: PASS — Uses canonical `--campaign-dir`, `--config`, `--summaries-dir`, `--force`, `--dump-only`, `--max-tokens`, `--model`, `--json`, and `add_backend_args` spellings matching `summary_native`.
- **XIII. Breaking State Changes Migrate Out of Band and Ship a Migration Document**: PASS — Additive extension to `docs/epistemic/` (`runs/` + standardized `proposed_secrets` entries inside `chNNN.json`, backward-compatible with Slice 1).
- **XIV. Every CLI Command Is Discoverable Through `cg`**: PASS — Exposed under `cg summary_native epistemic extract`, verified by `tests/test_cg_cli.py`.
- **XV. The Architecture Map Moves With the Code**: PASS — Updates `docs/core/architecture.md` description of `pipelines/summary_native/epistemic/` to include Slice 2 `extract`, verified by `tests/test_architecture_doc.py`.
- **XVI. Consistent UI and Reachable Controls**: PASS — N/A (CLI-only per Principle XI GM exemption).

## Project Structure

### Documentation (this feature)

```text
specs/074-epistemic-chapter-extract/
├── spec.md              # Feature specification (#826)
├── plan.md              # This implementation plan
├── research.md          # Phase 0 design decisions
├── data-model.md        # Pre-chapter state, proposed_secrets & run artifact schemas
├── quickstart.md        # Runnable validation scenarios
├── contracts/
│   └── cli.md           # CLI subcommand, flag, exit-code & review-sheet contract
└── tasks.md             # Phase 2 dependency-ordered task list ($speckit-tasks)
```

### Source Code (repository root)

```text
pipelines/summary_native/epistemic/
├── __init__.py          # Export `extract_chapter_epistemic` & new models
├── errors.py            # Add EXIT_MODEL = 4 and extraction error codes
├── models.py            # Add `ProposedSecret`, `PreChapterState`, `ExtractRunResult`
├── lean_assets.py       # Unchanged from Slice 1 (keeps existing initialized ledgers 100% lock-compatible)
├── lean_runner.py       # Add `eval_pre_chapter_state` (`EPISTEMIC_STATE_JSON:` sentinel, local `EpistemicEvalJson`, temp file cleaned in `finally`)
├── service.py           # Add `evaluate_unlocked_candidate` helper (zero writes to `docs/epistemic/lean/`, inline temp Lean eval)
├── extract.py           # NEW: summary lookup, prompt builder, `client_from_args`/`call_api` model seam, JSON response parser, `runs/` writer, review-sheet formatter
└── cli.py               # Register `epistemic extract` with `--model` (`default=None`), `add_backend_args`, `resolve_cli_model`

docs/core/
└── architecture.md      # Update `epistemic/` entry to reflect `extract`

tests/
├── test_backend_seam_guardrails.py          # Register `pipelines/summary_native/epistemic/cli.py` as subcommand parser of `summary_native`
├── test_codex_cli_family.py                 # Update registrar count for `epistemic/cli.py`
├── test_summary_native_no_llm.py            # Keep deterministic kernel modules guarded; exempt only `extract.py` (and `cli.py` `resolve_cli_model`)
└── test_summary_native_epistemic_extract.py # NEW: unit + real Lean 4 integration tests for US1, US2, US3 & edge cases
```

**Structure Decision**: Isolating all prompt construction and `campaignlib.api.client` model invocation inside `pipelines/summary_native/epistemic/extract.py` keeps the Slice 1 formal verification kernel and lock manager 100% deterministic and LLM-free while satisfying `test_backend_seam_guardrails.py`, `test_codex_cli_family.py`, and `test_retrieve_render_isolation.py`.

## Complexity Tracking

No Constitution violations; table omitted.
