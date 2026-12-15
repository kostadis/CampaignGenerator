# Implementation Plan: Known-Additions Registry Triage

**Branch**: `064-known-additions-triage` | **Date**: 2026-12-15 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/064-known-additions-triage/spec.md`

## Summary

Bridge `notes/vtt_known_additions.md` into the entity triage pipeline without forcing non-entity spoken terms into `docs/entity_registry.yaml` (GitHub issue #141):

1. Harden the shared parser `entity_registry/resolve.py:parse_known_additions()` to split slash-delimited variants inside a single bold span (`**A / B**`), unescape `\'` → `'`, strictly ignore un-bolded bullets/prose, and detect in-file VTT-only dispositions (`## VTT-only` section heading or inline `[vtt-only]` bullet tag, both case-insensitive).
2. Feed `notes/vtt_known_additions.md` into `entity_registry/registry.py:cmd_triage_candidates()` across all corpus modes (`auto`, `summary-native`, `ensemble`, legacy summaries), merging matching surfaces by normalized key, suppressing `vtt-only` terms across all triage sources (alongside registered entities, aliases, PCs, and registry `not_entities`), and flagging stale glossary wrong-forms with `kind: "fix_at_source"`, `glossary_canonical`, and `glossary_source`.
3. Add a deterministic, validated write subcommand `registry mark-vtt-only <campaign_dir> <names...>` (and MCP tool `registry_mark_vtt_only_tool`) that atomically appends `[vtt-only]` to matching bold bullets in `notes/vtt_known_additions.md` without modifying `docs/entity_registry.yaml`, refusing missing entries or glossary wrong-form contradictions.

## Technical Context

**Language/Version**: Python 3.10+ (tested on Python 3.14 in `~/.venv`)

**Primary Dependencies**: Python standard library (`re`, `json`, `os`, `tempfile`, `pathlib`, `argparse`), `PyYAML`, `mcp` (optional, existing `registry_mcp.py` dependency), internal `campaignlib.textproc.norm_subject`, `campaignlib.registry`, `campaignlib.party`, `entity_registry.resolve`, `pipelines.summary_native.authority_apply.campaign_lock_if_enabled`

**Storage**: Plain Markdown and YAML files on disk (`notes/vtt_known_additions.md`, `notes/vtt_transcription_corrections.md`, `docs/entity_registry.yaml`, `config/party.yaml`)

**Testing**: `pytest` (`~/.venv/bin/pytest`)

**Target Platform**: Linux (local CLI + stdio MCP server)

**Project Type**: CLI tool + stdio MCP server package (`entity_registry/`)

**Performance Goals**: Sub-second triage queue generation and VTT-only tagging on campaigns with hundreds of known-additions entries and glossary rows (SC-004)

**Constraints**: Zero LLM calls; read-only `triage-candidates`; atomic temp-file + `os.replace` writes for `mark-vtt-only`; exclusive campaign lock on `mark-vtt-only` when authority locking is enabled; strictly CLI + MCP only (explicit GM ruling: no Web UI)

**Scale/Scope**: Single-campaign Markdown/YAML files (typically tens to hundreds of entries per campaign); localized changes across 3 source files and 4 test files

## Constitution Check

*GATE: Evaluated against CampaignGenerator Constitution v2.1.0 (all 14 principles) before Phase 0 research and re-checked post Phase 1 design.*

| # | Principle | Pre-Design | Post-Design | Notes / Justification |
|---|-----------|------------|-------------|-----------------------|
| I | Disk is Truth, the Model is a Draft | PASS | PASS | All truth stays in `notes/vtt_known_additions.md`, `notes/vtt_transcription_corrections.md`, and `docs/entity_registry.yaml`. Zero databases, zero LLM calls. |
| II | The Human Checkpoint is Non-Negotiable | PASS | PASS | `triage-candidates` only surfaces candidates and `fix_at_source` contradictions; it never auto-promotes or auto-edits. `mark-vtt-only` executes only explicit GM rulings. |
| III | Retrieval and Render are Separated | PASS | PASS | Pure deterministic file parsing/diffing; no retrieval or LLM render calls. |
| IV | Verbatim is Sacred | PASS | PASS | `mark-vtt-only` preserves all untouched lines and line endings verbatim; provenance cites exact `notes/vtt_known_additions.md:<line>` and `notes/vtt_transcription_corrections.md:<line>`. |
| V | One Seam per Boundary | PASS | PASS | `entity_registry/resolve.py:parse_known_additions()` is the single parser for `notes/vtt_known_additions.md`; `registry_mcp.py` delegates exclusively through `registry.main()`. |
| VI | CLI is the Engine, UI is a Face | PASS | PASS | `entity_registry/registry.py` owns all logic; `entity_registry/registry_mcp.py` wraps `registry.main()` without reimplementing validation or parsing. |
| VII | Extract Once, Synthesize Deliberately | N/A | N/A | No extraction or synthesis LLM passes. |
| VIII | State is Discoverable | PASS | PASS | VTT-only rulings are visibly co-located on disk (`## VTT-only` / `[vtt-only]`), `generated_from` names `notes/vtt_known_additions.md`, and glossary conflicts surface explicitly. |
| IX | The UI Mechanizes; Claude Converses | PASS | PASS | Interactive identity judgment stays with the GM / `/entity-triage` conversation; Markdown/YAML files remain the interchange. |
| X | Selection is Explicit; There is No Silent "All" | PASS | PASS | `mark-vtt-only` requires explicit `<names...>` and fails cleanly on empty/missing targets; `triage-candidates` is read-only with zero token spend. |
| XI | Parity is Bidirectional; Every CLI Capability Has a Face | PASS (Exempt) | PASS (Exempt) | **Recorded GM ruling (2026-12-15, `/speckit-clarify` Q5):** The GM explicitly decided that this feature is **CLI + MCP only (no Web UI)**, matching existing `registry` triage verbs (`triage-candidates`, `mark-not-entity`, `mark-distinct`, `mark-rejected`), because entity triage runs through CLI / MCP / `/entity-triage` chat rather than a Web UI page. |
| XII | One Spelling per Option; No Configuration Drift Across CLIs | PASS | PASS | `registry mark-vtt-only <campaign_dir> <names...>` mirrors sibling verbs (`mark-not-entity`, `mark-distinct`, `mark-rejected`). `triage-candidates` adds zero new flags. |
| XIII | Breaking State Changes Migrate Out of Band and Ship a Migration Document | PASS | PASS | Non-breaking additive syntax (`## VTT-only` / `[vtt-only]`); existing `notes/vtt_known_additions.md` files work immediately with zero migration required. |
| XIV | Every CLI Command Is Discoverable Through `cg` | PASS | PASS | `mark-vtt-only` is a subcommand of the already-registered `registry` entrypoint (`pyproject.toml` + `pipelines/cli.py`); `registry_mcp` is already registered. Verified via `tests/test_cg_cli.py`. |

**Gate Result:** ALL GATES PASS (pre-design and post-design). Zero unjustified violations.

## Project Structure

### Documentation (this feature)

```text
specs/064-known-additions-triage/
├── spec.md                  # Feature specification + clarifications
├── plan.md                  # This file (/speckit-plan output)
├── research.md              # Phase 0 design decisions
├── data-model.md            # Phase 1 entity shapes & state transitions
├── quickstart.md            # Phase 1 end-to-end validation scenarios
├── checklists/
│   └── requirements.md      # Spec quality validation checklist
├── contracts/
│   └── cli-and-mcp.md       # CLI, MCP, and parser contracts
└── tasks.md                 # Phase 2 output (/speckit-tasks — not created here)
```

### Source Code (repository root)

```text
entity_registry/
├── resolve.py               # Harden parse_known_additions() + glossary wrong-form helper
├── registry.py              # Integrate known-additions into cmd_triage_candidates(); add cmd_mark_vtt_only()
└── registry_mcp.py          # Add registry_mark_vtt_only() wrapper & registry_mark_vtt_only_tool

tests/
├── test_resolve_name.py                  # Slash-inside-bold, escaped apostrophes, vtt_only parsing + Tier 5 retention
├── test_triage_candidates.py             # Known-additions surfacing, merging, vtt-only global suppression, glossary fix_at_source, mark-vtt-only CLI
├── test_registry_summary_native_sources.py # Summary-native mode + known-additions coexistence
├── test_registry_mcp.py                  # registry_mark_vtt_only_tool registration & behavior
└── test_cg_cli.py                        # Existing cg discovery hub regression check
```

**Structure Decision**: Existing `entity_registry/` single-package layout is preserved untouched. All parsing lives in `entity_registry/resolve.py`, all CLI commands live in `entity_registry/registry.py`, and MCP wrapping lives in `entity_registry/registry_mcp.py`, matching the established architecture of the repository.

## Complexity Tracking

No Constitution violations require justification.
