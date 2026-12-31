# Implementation Plan: Verified 'Who Knows What?' & Faction-Asymmetry Prep Queries + Operator Guide

**Branch**: `075-epistemic-prep-queries` | **Date**: 2026-12-31 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/075-epistemic-prep-queries/spec.md` (GitHub Sub-Issue `#827`, Parent `#824`, completing the 3-slice sequence after PRs `#841` and `#842`)

## Summary

Deliver Slice 3 (`#827`) of the advisory `summary_native epistemic` continuity ledger: deterministic, Lean-4-kernel-verified session-prep queries (`cg summary_native epistemic query` supporting `--secret`, `--actor`, `--faction`, `--matrix`, `--allow-unapproved`, and `--json`), comprehensive operator documentation (`docs/cli/summary_native_epistemic.md` + updates to `docs/README.md` and `docs/core/architecture.md`), and a multi-chapter *Phandalin* read-only/temporary-copy end-to-end smoke test. Default queries enforce full SHA-256 lock + `lake build` proof verification and refuse when unapproved `chNNN.json` drafts sit on disk (`EPISTEMIC_UNAPPROVED_CHAPTERS`, exit `1`); `--allow-unapproved` evaluates all on-disk chapters inside an ephemeral temporary Lean package with zero workspace mutation and explicit `verified: false` preview labeling.

## Technical Context

**Language/Version**: Python 3.12+ + Lean `v4.37.1` / Lake `5.0.0`

**Primary Dependencies**: Standard library, `PyYAML`, `campaignlib` (`config`, `registry`, `party_config`, `planning_config`, `util`), Slices 1 & 2 `pipelines/summary_native/epistemic/` modules

**Storage**: Strictly read-only over `<campaign-dir>/docs/epistemic/` (ephemeral `tempfile.TemporaryDirectory` used for Lean `#eval` and `--allow-unapproved` previews; zero writes to `<campaign-dir>`)

**Testing**: `pytest` (`tests/test_summary_native_epistemic_query.py`, `tests/test_summary_native_epistemic.py`, `tests/test_summary_native_epistemic_extract.py`, `tests/test_summary_native_no_llm.py`, `tests/test_cg_cli.py`, `tests/test_architecture_doc.py`)

**Target Platform**: Linux developer workstation (100% offline/deterministic; zero LLM calls)

**Project Type**: CLI subcommand extension under `pipelines/summary_native/epistemic/` + operator documentation under `docs/cli/`

**Performance Goals**: `< 3.0 s` end-to-end per query across ledgers up to 30 chapters, 600 actors/factions, and 30 secrets (`SC-001`)

**Constraints**: Zero LLM/API imports in `query.py` (`test_summary_native_no_llm.py`); `lean_assets.py` (`RULES_LEAN`) remains byte-identical to Slices 1 & 2 so existing initialized ledgers require zero migration; zero mutation of `<campaign-dir>` or live `~/phandalin` (`SC-003`, `SC-004`)

**Scale/Scope**: Four query modes (`--secret`, `--actor`, `--faction`, `--matrix`), strict vs. `--allow-unapproved` evaluation paths, human/Markdown + `--json` outputs, and complete operator guide `docs/cli/summary_native_epistemic.md`

## Constitution Check

*GATE: Evaluated before Phase 0 research and re-verified after Phase 1 design — PASS across all 16 principles.*

- **I. Disk is Truth, the Model is a Draft**: PASS — `query` makes zero model calls and refuses unapproved draft `chNNN.json` files or tampered locks by default (`EPISTEMIC_UNAPPROVED_CHAPTERS` / `EPISTEMIC_LOCK_TAMPERED`), stamping `--allow-unapproved` previews `verified: false`.
- **II. The Human Checkpoint is Non-Negotiable**: PASS — What decision is removed from the human? **None** (`query` invokes zero LLMs and enforces the `approve` gate before any draft chapter is reported as verified canon).
- **III. Retrieval and Render are Separated**: PASS — Pure deterministic query & formatting module (`query.py`) with zero render/API calls (`test_retrieve_render_isolation.py` and `test_summary_native_no_llm.py` stay green).
- **IV. Verbatim is Sacred**: PASS — Preserves verbatim `scene` citations and deception `claim` strings from locked chapter JSONs without alteration.
- **V. One Seam per Boundary**: PASS — All Lean/Lake subprocess calls stay centralized inside `pipelines/summary_native/epistemic/lean_runner.py`.
- **VI. CLI is the Engine, UI is a Face**: PASS — Pure CLI subcommand under `pipelines/summary_native/epistemic/`.
- **VII. Extract Once, Synthesize Deliberately**: PASS — Queries read already-extracted, human-approved chapter records directly.
- **VIII. State is Discoverable**: PASS — Unapproved draft chapters, lock drift, deceased actors, active vs. superseded lies, and internal faction asymmetries are all surfaced explicitly from disk files.
- **IX. The UI Mechanizes; Claude Converses**: PASS — Human-readable Markdown tables and `--json` envelopes integrate directly into CLI and chat session-prep workflows.
- **X. Selection is Explicit; There is No Silent "All"**: PASS — Requires an explicit query mode flag (`--secret`, `--actor`, `--faction`, or `--matrix`); zero or multiple mode flags are refused with exit `2`.
- **XI. Parity is Bidirectional; Every CLI Capability Has a Face**: PASS (Explicit GM Exemption Recorded) — Carries forward the GM's (**kostadis**, **2026-12-27**) Option A CLI-only 1-week trial ruling for `#824` (`#825`–`#827`).
- **XII. One Spelling per Option; No Configuration Drift Across CLIs**: PASS — Reuses canonical `--campaign-dir`, `--config`, `--json`, and the `#827`-specified query flags (`--secret`, `--actor`, `--faction`, `--matrix`, `--allow-unapproved`).
- **XIII. Breaking State Changes Migrate Out of Band and Ship a Migration Document**: PASS — Keeps `lean_assets.py` (`RULES_LEAN`) and all existing `docs/epistemic/` file schemas 100% unchanged; existing Slice 1 & 2 ledgers work out of the box.
- **XIV. Every CLI Command Is Discoverable Through `cg`**: PASS — Exposed under `cg summary_native epistemic query`, verified by `tests/test_cg_cli.py`.
- **XV. The Architecture Map Moves With the Code**: PASS — Updates `docs/core/architecture.md` (`epistemic/` section) and `docs/README.md` to link `docs/cli/summary_native_epistemic.md`, verified by `tests/test_architecture_doc.py` (relative links checked).
- **XVI. Consistent UI and Reachable Controls**: PASS — N/A (CLI-only per Principle XI GM exemption).

## Project Structure

### Documentation (this feature)

```text
specs/075-epistemic-prep-queries/
├── spec.md              # Feature specification (#827)
├── plan.md              # This implementation plan
├── research.md          # Phase 0 design decisions
├── data-model.md        # Structured query & rollup models
├── quickstart.md        # Runnable validation scenarios
├── contracts/
│   └── cli.md           # CLI subcommand, flag, exit-code & output contract
└── tasks.md             # Phase 2 dependency-ordered task list ($speckit-tasks)
```

### Source Code (repository root)

```text
pipelines/summary_native/epistemic/
├── __init__.py          # Export `query_epistemic_ledger` & query models
├── errors.py            # Add `EPISTEMIC_UNAPPROVED_CHAPTERS` (default exit 1)
├── models.py            # Add `KnowEntry`, `ClassifiedDeception`, `EvaluatedLedgerState`, `FactionSecretRollup`, `QueryResult`
├── lean_assets.py       # Unchanged (byte-identical to Slices 1 & 2)
├── lean_runner.py       # Add `eval_epistemic_snapshot` + `eval_ephemeral_preview_snapshot` (temp Lean dir for `--allow-unapproved`)
├── query.py             # NEW: verified vs. `--allow-unapproved` loader, `--secret`/`--actor`/`--faction`/`--matrix` rollups & formatters
└── cli.py               # Register `epistemic query` subparser & exit-code `0`/`1`/`2` handling

docs/
├── README.md                        # Link `cli/summary_native_epistemic.md` under CLI tools and workflows
├── core/architecture.md             # Update `epistemic/` entry to cover all 5 subcommands & link operator guide
└── cli/summary_native_epistemic.md  # NEW: Complete operator guide for the 1-week trial & full command family

tests/
├── test_summary_native_no_llm.py            # Register `epistemic/query.py` under deterministic no-LLM guardrails
└── test_summary_native_epistemic_query.py   # NEW: unit + real Lean 4 integration tests for US1, US2, US3 + Phandalin temp-copy smoke test
```

**Structure Decision**: Keeping all query rollup and Markdown/JSON formatting logic inside a dedicated deterministic `pipelines/summary_native/epistemic/query.py` module (protected by `tests/test_summary_native_no_llm.py`) while centralizing Lean subprocess execution in `lean_runner.py` preserves Principle V seam discipline and zero-mutation read-only guarantees.

## Complexity Tracking

No Constitution violations; table omitted.
