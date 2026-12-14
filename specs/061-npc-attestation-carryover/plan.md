# Implementation Plan: Honor Unchanged Attestations for Key NPC Dossier Carryover

**Branch**: `061-npc-attestation-carryover` | **Date**: 2026-12-14 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/061-npc-attestation-carryover/spec.md` (Issue #754)

## Summary

Resolve the deadlock in `summary_native synth world_state` and `summary_native synth planning` where a previously published, verified Key NPC mentioned incidentally in newly added chapters cannot be drafted by the incremental `delta` workflow (zero direct evidence), cannot be re-published locally under the remote-publication latch, and is rejected by `key_npcs.published_dossiers()` even after the GM records a valid `delta npc attest` unchanged attestation.

Technical approach (see [research.md](research.md), [data-model.md](data-model.md), [contracts/carryover-contract.md](contracts/carryover-contract.md)):
1. Track per-chapter mentions via `_touched_chapters(...) -> set[int]` in `pipelines/summary_native/key_npcs.py` (retaining the conservative whole-note mention check per GM ruling Q1 / Option A).
2. Compute and check the published dossier's body digest via `npc_publish.published_body_sha` (requiring header/body agreement and publish-log consistency when logged).
3. Pass freshness-verified `chapter_sources` (`{chapter: (rel_path, sha256)}`) from `synth.py`'s loaded corpus `manifest["files"]` into `plan_key_npcs()` / `plan_planning_npcs()` / `published_dossiers()`.
4. Validate unchanged attestations (`scope == "unchanged_through_added_sources"`) bound to the current published dossier digest and current chapter summary digest(s), supporting cumulative multi-chapter coverage and failing closed on missing, incomplete, stale, malformed, or unauthorized (non-GM) attestations.
5. Emit distinct diagnostic reasons in `KeyNpc.missing` / `missing_dossiers.json`, include `delta npc attest` guidance in `refusal_message()`, and record covering attestation ID(s) on `KeyNpc.carried_attestations`, in `key_npcs_report.md` / `planning_npcs_report.md`, and in `synth` run `record.json`.

## Technical Context

**Language/Version**: Python 3.12  
**Primary Dependencies**: Standard library (`hashlib`, `json`, `pathlib`, `re`, `dataclasses`), existing internal modules (`pipelines.summary_native.key_npcs`, `synth`, `npc_publish`, `npc_slug`, `notes`, `schema`, `delta.npc_baseline`)  
**Storage**: On-disk Markdown and JSON files only (`docs/npcs/<slug>.md`, `docs/npcs/summary_native/publish_log.json`, `docs/npcs/summary_native/delta/attestations/*.json`, `<range_dir>/manifest.json`, `<range_dir>/state/missing_dossiers.json`, `<range_dir>/state/drafts/*_report.md`, `<range_dir>/state/runs/*/record.json`)  
**Testing**: `pytest` (unit + CLI integration tests; guarded by `tests/test_summary_native_no_llm.py`)  
**Target Platform**: Linux CLI + FastAPI/Vue web UI (subprocess-backed via `server/routers/summary_native.py`)  
**Project Type**: CLI pipeline + web UI face (monorepo)  
**Performance Goals**: Pure deterministic local file/JSON checks (<50 ms overhead per `synth` invocation for ~50–200 NPCs and their attestations; zero LLM calls added)  
**Constraints**: Zero LLM calls in `key_npcs.py` (enforced by `tests/test_summary_native_no_llm.py`); fail-closed on digest mismatch, malformed JSON, or unauthorized non-GM access; zero modification of published dossier files; no new CLI flags or on-disk schema migrations  
**Scale/Scope**: Single-campaign grounding builds (~10–200 persistent NPCs, ~1–200 chapters, ~0–100 attestation JSON files per campaign)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Every principle in `.specify/memory/constitution.md` (v2.0.0) checked by name:

| # | Principle | Pre-Research Gate | Post-Design Re-Check | Evidence / Concrete Clause |
| --- | --- | --- | --- | --- |
| I | **Disk is Truth, the Model is a Draft** | PASS | PASS | Attestations, published dossiers, and corpus manifests are all read directly from disk files and verified by SHA-256 content digests. No database or cache holds carryover truth. |
| II | **The Human Checkpoint is Non-Negotiable** | PASS | PASS | GM ruling Q1 (Option A) preserves the conservative mention check across all checked notes; carryover over a mentioned added chapter is granted ONLY when a GM-signed unchanged attestation matches the exact published dossier bytes and exact added summary bytes. Zero new LLM calls are added. |
| III | **Retrieval and Render are Separated** | PASS | PASS | All attestation checks live in the deterministic `key_npcs.py` gate before any prompt or render call. No retrieval/render mixing (`tests/test_retrieve_render_isolation.py`, `tests/test_summary_native_no_llm.py`). |
| IV | **Verbatim is Sacred** | PASS | PASS | Carried-over dossiers are read verbatim without modifying their bytes, header range, or citations (FR-010); existing quote/citation verification in `verify_line` / `verify_planning_block` is untouched. |
| V | **One Seam per Boundary** | PASS | PASS | No external dependency seam is touched; attestation path constants are reused from `pipelines/summary_native/delta/npc_baseline.py` (`ATTESTATIONS_REL`) and dossier hashing from `npc_publish.published_body_sha`. |
| VI | **CLI is the Engine, UI is a Face** | PASS | PASS | All logic lives in `pipelines/summary_native/key_npcs.py` and `synth.py`. `server/routers/summary_native.py` shells out to `summary_native synth` and serves `missing_dossiers.json` and `*_report.md` directly — no duplicated router logic. |
| VII | **Extract Once, Synthesize Deliberately** | PASS | PASS | Does not merge or collapse any extraction or synthesis pass; reuses already-extracted checked notes and already-built corpus `manifest.json`. |
| VIII | **State is Discoverable** | PASS | PASS | Attested carryover is written to `key_npcs_report.md`, `planning_npcs_report.md`, and `record.json` with prior range and attestation ID(s); refusals distinguish missing/stale/incomplete attestations in stderr and `missing_dossiers.json` and show the exact `delta npc attest` command. |
| IX | **The UI Mechanizes; Claude Converses** | PASS | PASS | Judgment (deciding whether an NPC is unchanged and authoring the attestation reason) remains with the GM via `delta npc attest` (CLI, chat, or `DeltaRun.vue`); `synth` only mechanically validates the recorded disk artifact. |
| X | **Selection is Explicit; There is No Silent "All"** | PASS | PASS | Attestations bind explicitly to one NPC's exact `publication_sha256` and explicit `added_sources` digests; no wildcard or implicit-all attestation is accepted. |
| XI | **Parity is Bidirectional; Every CLI Capability Has a Face** | PASS | PASS | No new CLI flag is introduced. Both `SummaryNative.vue` (via `server/routers/summary_native.py` subprocess + `missing_dossiers` / report display) and `DeltaRun.vue` (`POST /plans/{plan_id}/npc/{subject}/attest`) already expose the complete workflow with full parity. |
| XII | **One Spelling per Option; No Configuration Drift Across CLIs** | PASS | PASS | Zero new flags or config keys added; refusal guidance reuses the canonical `summary_native delta npc attest --plan <plan-id> "<name>" --publication <sha> --reason "<why>"` spelling from `delta/cli.py`. |
| XIII | **Breaking State Changes Migrate Out of Band and Ship a Migration Document** | PASS | PASS | No breaking state change: reads existing unchanged-attestation JSON files (`ATTESTATIONS_REL`), published dossiers, and corpus manifests unchanged; adds only backwards-compatible optional fields to `record.json` and human-readable lines to reports. |

**Gate Result**: **PASS** (13/13 principles satisfied both pre-research and post-design; no violations).

## Project Structure

### Documentation (this feature)

```text
specs/061-npc-attestation-carryover/
├── plan.md                         # This file (/speckit-plan output)
├── research.md                     # Phase 0 research decisions (R1–R7)
├── data-model.md                   # Phase 1 entity, validation & state-transition model
├── quickstart.md                   # Phase 1 runnable validation scenarios
├── contracts/
│   └── carryover-contract.md       # Phase 1 CLI, module, report & UI contracts
└── checklists/
    └── requirements.md             # Spec quality validation checklist (16/16 pass)
```

### Source Code (repository root)

```text
pipelines/
└── summary_native/
    ├── key_npcs.py                 # Primary change: _touched_chapters, attestation validation,
    │                               #   published_dossiers, KeyNpc.carried_attestations,
    │                               #   refusal_message, report_md, planning_report_md
    ├── synth.py                    # Pass chapter_sources from manifest["files"] & restricted-audience
    │                               #   attestation isolation; record carried_from/carried_attestations
    ├── npc_publish.py              # Reused read-only (published_body_sha, read_publish_log)
    └── delta/
        └── npc_baseline.py         # Reused read-only (ATTESTATIONS_REL constant)

tests/
├── test_summary_native_key_npcs.py             # Extended with world_state CLI integration tests
│                                               #   (attestation carryover, staleness, refusal guidance, reports)
├── test_summary_native_planning.py             # Extended with planning CLI integration tests & verified green
├── test_summary_native_routes.py               # Server route regression suite for missing_dossiers (verified green)
├── test_summary_native_followups.py            # Existing carryover regression suite (verified green)
├── test_summary_native_no_llm.py               # Deterministic AST guard on key_npcs.py (verified green)
└── test_summary_native_key_npcs_attestation.py # Dedicated unit & edge-case tests for FR-001..FR-012
```

**Structure Decision**: Existing single-monorepo layout (`pipelines/summary_native/` + `tests/`). All logic stays in the deterministic `key_npcs.py` module with minimal wiring in `synth.py`. No new server routers, frontend components, CLI entry points, or migration scripts are needed because the existing CLI-backed server and Vue views already consume `synth` exit codes, `missing_dossiers.json`, and `*_report.md`.

## Complexity Tracking

No Constitution violations; no extra complexity to justify.
