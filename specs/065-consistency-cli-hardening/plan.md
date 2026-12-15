# Implementation Plan: Consistency Check CLI Hardening

**Branch**: `065-consistency-cli-hardening` | **Date**: 2026-12-15 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/065-consistency-cli-hardening/spec.md`

## Summary

Harden `check_consistency` (and shared finding parsing used by `sd_consistency` and grouped consistency audits) to resolve the remaining real problems from GitHub issue #217 directly in the existing CLI + shared library — without adding a standalone MCP server and without duplicating Mneme's declared corpus discovery:

1. **Colon-resilient finding parser & unparsed guard** (`campaignlib/consistency.py`, wired into `session_doc/check_consistency.py` and `session_doc/sd_consistency.py`): recognize both `**Location**:` and `**Location:**` (and all required finding fields) across single-doc and grouped audits; support deterministic fallback counting (`heading_fallback`, `numbered_fallback`, `bullet_fallback`) and explicit `unparsed` warnings so non-clean reports never emit a false `"No issues found."`.
2. **Explicit loaded-context listing & deduplication** (`session_doc/check_consistency.py`): print every loaded `[auto]` and `[context]` source (label, path, exact character count) in the run header before waiting on the model, skipping duplicate paths with a single stderr note.
3. **Atomic `.sources.yaml` provenance manifest & structured `--json` summary** (`campaignlib/consistency.py`, `session_doc/check_consistency.py`, `server/routers/scene_editor.py`): add `--write-manifest [PATH]` and `--json` to `check_consistency`, and append `--write-manifest` in `scene_editor._build_check_consistency_cmd` so every Session Doc Editor run automatically writes a paired `consistency_report.sources.yaml` alongside `consistency_report.md`.

## Technical Context

**Language/Version**: Python 3.12+ (CampaignGenerator runtime in `/home/kostadis/.venv`)
**Primary Dependencies**: Python stdlib (`re`, `hashlib`, `json`, `argparse`, `dataclasses`, `datetime`, `pathlib`), `pyyaml` (already a core dependency), existing `campaignlib.util.atomic_write_text`
**Storage**: Flat Markdown & YAML files on disk (`<report-stem>.sources.yaml` written atomically only on success)
**Testing**: `pytest` (`/home/kostadis/.venv/bin/pytest`)
**Target Platform**: Linux CLI + FastAPI Web UI subprocess runner
**Project Type**: CLI library (`campaignlib/`, `session_doc/`) + FastAPI router integration (`server/routers/scene_editor.py`)
**Performance Goals**: Pure deterministic parsing, SHA-256 hashing, and manifest writing add <20 ms overhead per run; zero extra LLM calls
**Constraints**: Read-only with respect to audited session documents; never auto-fix or populate human adjudication rulings; fail-closed (no manifest written on backend or grouped-protocol error); Mneme remains sole authority for corpus/prep discovery
**Scale/Scope**: 4 source files modified (`campaignlib/consistency.py`, `session_doc/check_consistency.py`, `session_doc/sd_consistency.py`, `server/routers/scene_editor.py`), 1 new test file (`tests/test_consistency_parser.py`) + targeted test additions in existing consistency/editor suites

## Constitution Check

*Assessed against CampaignGenerator Constitution v2.2.0 (all 15 principles, pre- and post-Phase 1 design):*

| Principle | Status | Assessment |
|---|---|---|
| **I. Disk is Truth, the Model is a Draft** | PASS | Provenance manifests are plain YAML files on disk written atomically; no database introduced. |
| **II. The Human Checkpoint is Non-Negotiable** | PASS | Tool never edits audited documents and leaves `adjudication: {status: pending, rulings: []}` strictly unpopulated for human GM review. |
| **III. Retrieval and Render are Separated** | PASS | Zero retrieval calls introduced; no new render/retrieval coupling (`tests/test_retrieve_render_isolation.py` unaffected). |
| **IV. Verbatim is Sacred** | PASS | Grouped-mode verbatim `**Target text**` verification against exact target bytes remains strict; manifest records exact `chars` and `sha256` of loaded inputs. |
| **V. One Seam per Boundary** | PASS | One shared finding parser & provenance helper in `campaignlib/consistency.py` serves single-doc, grouped, `sd_consistency`, and Web UI runs; no new MCP boundary added. |
| **VI. CLI is the Engine, UI is a Face** | PASS | All logic lives in `campaignlib/consistency.py` + `session_doc/check_consistency.py`; `server/routers/scene_editor.py` merely appends `--write-manifest` to its existing subprocess invocation. |
| **VII. Extract Once, Synthesize Deliberately** | PASS | Zero extra LLM calls; pure deterministic parsing and provenance recording. |
| **VIII. State is Discoverable** | PASS | Every audit explicitly prints all loaded `[auto]` and `[context]` sources with paths and character counts, and pairs reports with `.sources.yaml`. |
| **IX. The UI Mechanizes; Claude Converses** | PASS | Web UI Editor mechanizes running `check_consistency --write-manifest`; conversational adjudication and Mneme corpus selection remain in `/consistency-check`. |
| **X. Selection is Explicit; There is No Silent "All"** | PASS | No silent auto-loading or `notes/` globbing; only required baseline sources + explicitly passed `--context` files are loaded (with duplicates skipped cleanly). |
| **XI. Parity is Bidirectional; Every CLI Capability Has a Face** | PASS (with explicit ruling) | Web UI Session Doc Editor automatically receives accurate finding counts, explicit loaded-context listing (via SSE stream), and paired `consistency_report.sources.yaml` (`--write-manifest`). `--json` is explicitly ruled CLI/skill-automation-only (recorded in spec `FR-006` and Complexity Tracking below). |
| **XII. One Spelling per Option; No Configuration Drift Across CLIs** | PASS | Additive flags `--write-manifest` and `--json` match existing CampaignGenerator CLI conventions (`--json` across `thread_registry`, `cg`, etc.); no new config keys or dialect drift. |
| **XIII. Breaking State Changes Migrate Out of Band** | PASS | Purely additive; no breaking state or schema changes. |
| **XIV. Every CLI Command Is Discoverable Through `cg`** | PASS | `check_consistency` and `sd_consistency` are already registered in `pyproject.toml` and `pipelines/cli.py`; no new unregistered scripts introduced. |
| **XV. The Architecture Map Moves With the Code** | PASS | No new FastAPI routers, `pipelines/` subpackages, core packages, or top-level frontend routes added; `tests/test_architecture_doc.py` stays green. |

**Gate Result**: PASS (zero unjustified violations; Principle XI CLI-only exemption for `--json` is explicitly documented below per GM ruling).

## Project Structure

### Documentation (this feature)

```text
specs/065-consistency-cli-hardening/
├── plan.md                        # This file
├── research.md                    # Phase 0 findings & design decisions
├── data-model.md                  # ParsedFindingSummary, LoadedContextSource, manifest schema
├── quickstart.md                  # End-to-end validation scenarios
├── contracts/
│   └── cli-and-manifest.md        # CLI flags, header format, JSON schema, Web UI contract
└── checklists/
    └── requirements.md            # Spec quality validation checklist
```

### Source Code (repository root)

```text
campaignlib/
└── consistency.py                 # Shared finding parser, colon-resilient grouped validator,
                                   # LoadedContextSource, provenance manifest & JSON builders

session_doc/
├── check_consistency.py           # Use shared parser, print loaded Sources header, dedup --context,
│                                  # add --write-manifest [PATH] and --json
└── sd_consistency.py              # Use shared parse_consistency_findings() in Pass 1 summary

server/
└── routers/
    └── scene_editor.py            # Append --write-manifest in _build_check_consistency_cmd()

tests/
├── test_consistency_parser.py     # New: unit + CLI integration tests for parser, header, manifest, --json
├── test_consistency_grouped.py    # Extend: colon-inside-bold grouped protocol tests + no-manifest-on-reject
├── test_consistency_canonical.py  # Extend: duplicate --context dedup & Sources header checks
└── test_editor_pipeline.py        # Extend: assert _build_check_consistency_cmd includes --write-manifest
```

**Structure Decision**: Reuse the existing `campaignlib/consistency.py` + `session_doc/check_consistency.py` + `server/routers/scene_editor.py` seam with zero new packages, routers, or MCP servers.

## Complexity Tracking

| Principle / Exemption | Why Needed | Simpler / Alternative Rejected Because |
|---|---|---|
| **Principle XI exemption (`--json` CLI-only)** | `--json` produces machine-readable stdout for skills and shell pipelines (`jq`, subprocess callers). The Session Doc Editor Web UI already consumes the live SSE stream and saved `consistency_report.md` + `consistency_report.sources.yaml` files directly. | Adding a "Download JSON" or raw-JSON toggle in the Vue UI would add redundant UI chrome with no human workflow behind it; GM explicitly ruled `--json` CLI/skill-automation-only (`Q2: B`). |
