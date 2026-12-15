# Implementation Plan: Unify Campaign Reference Scope Across Retrieval, Catalog, and Ingest

**Branch**: `063-unify-refs-scope` | **Date**: 2026-12-14 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/063-unify-refs-scope/spec.md` (completing GitHub issue `#114` after PR `#325`).

## Summary

Complete Issue `#114`'s single-authority `refs.yaml` scope unification across the entire 5etools retrieval, catalog, and ingest stack:

1. **Shared scope resolution & live reload (`resolve_refs.py`, `mcp_server.py`)**: Add `resolve_campaign_scope(campaign_dir, required=...)`, `in_scope_ref_paths(scope)`, and `scope_file_signature(campaign_dir)`. Replace `mcp_server.py`'s frozen import-time scope with signature-checked live reload that keeps module import safe on absent/malformed `refs.yaml` while failing loudly (never silently widening to `"all"`) on malformed `refs.yaml` during scoped tool calls.
2. **Unified canonical + non-canonical catalog (`fivetools_catalog.py`, `rpg_retriever.py`)**: Extend `fivetools_catalog` (`build_catalog`, `cache_path`, `load_or_build`, `_deepest_mtime`) with `extra_files` so declared `refs:` JSONs (`rpglib:`, `homebrew_private:`, `path:`) are indexed alongside in-scope canonical sources with isolated, mtime-tracked caches and empty-canonical support. Thread `extra_files` through `rpg_retriever.retrieve_scoped()`.
3. **CLI ↔ MCP parity (`rpg_retriever.py`, `dossier_proposer.py`, `fivetools_catalog.py`)**: Wire consistent `--campaign-dir` and `--full-library` options across all three CLIs, auto-resolving `<campaign>/config/refs.yaml` and `refs.local.yaml` `fivetools_data` roots by default.
4. **Scope-guarded & batch ingestion (`fivetools_ingest.py`)**: Enforce `refs.yaml` scope on single-file ingestion when `--campaign-dir` is passed (permitting declared `refs:` files, filtering multi-source canonical files with scope-keyed idempotence sidecars, refusing wholly out-of-scope files with exit 2 unless `--full-library` is set), and add explicit, previewable `--from-refs` campaign batch ingestion over declared `refs:` plus optional repeatable `--canonical-source CODE` (never silently bulk-ingesting all canonical books).

## Technical Context

**Language/Version**: Python 3.12+ (repo runs Python 3.14.4 in `/home/kostadis/.venv`)
**Primary Dependencies**: Stdlib (`argparse`, `hashlib`, `json`, `pathlib`, `pickle`, `logging`), `PyYAML`, existing `campaignlib`, `pipelines.rlm.resolve_refs`, `pipelines.rlm.mempalace_client`
**Storage**: Filesystem only — `<campaign>/config/refs.yaml`, `<campaign>/config/refs.local.yaml`, rebuildable pickle caches `<data_root>/.fivetools_catalog[.<digest12>].pkl`, per-file JSON ingest state sidecars under `.fivetools_ingest/`, and MemPalace via `MempalaceClient`
**Testing**: `pytest` (`/home/kostadis/.venv/bin/pytest`) across unit, CLI subprocess, MCP, layering, retrieval/render isolation, and `cg` discovery guardrail suites
**Target Platform**: Linux CLI + stdio MCP server (local workspace)
**Project Type**: Python CLI / library + stdio MCP server (explicitly CLI + MCP-only per Principle XI ruling)
**Performance Goals**: Sub-100ms catalog cache hits; two `stat()` calls per MCP query for live scope signature check; single shared `MempalaceClient` session per `--from-refs` batch run
**Constraints**: Zero LLM calls; zero imports of `server/` from engine packages (`tests/test_layering.py`); zero mixing of retrieval and render (`tests/test_retrieve_render_isolation.py`); 100% byte-compatible cache path and API defaults for existing unscoped callers
**Scale/Scope**: 6 production modules modified (`resolve_refs.py`, `fivetools_catalog.py`, `rpg_retriever.py`, `dossier_proposer.py`, `mcp_server.py`, `fivetools_ingest.py`, plus `pipelines/cli.py` description tweak), 7 test modules updated/expanded

## Constitution Check

*GATE: Evaluated against all fourteen principles of CampaignGenerator Constitution v2.1.0 (pre-Phase 0 and re-checked post-Phase 1).*

| # | Principle | Status | Assessment & Concrete Enforcement |
|---|---|---|---|
| I | Disk is Truth, the Model is a Draft | **PASS** | `config/refs.yaml` + `config/refs.local.yaml` on disk are the sole scope authority; scoped catalog pickles remain strictly rebuildable caches derived from disk files; no LLM calls are added. |
| II | The Human Checkpoint is Non-Negotiable | **PASS** | Humans author `refs.yaml`, review dossier proposals before render, and explicitly invoke single-file or `--from-refs` ingestion (with `--dry-run` preview). No autonomous scope decisions. |
| III | Retrieval and Render are Separated | **PASS** | All changes stay within retrieval (`pipelines/rlm/`) and content ingestion (`pipelines/content_ingest/`); zero render calls (`stream_api`/`call_api`). Guarded by `tests/test_retrieve_render_isolation.py`. |
| IV | Verbatim is Sacred | **PASS** | Not applicable to transcript/narration spans; ingested 5etools entities keep exact source JSON attribution and file provenance. |
| V | One Seam per Boundary | **PASS** | All `refs.yaml` resolution flows through `pipelines/rlm/resolve_refs.py`; all adventure source-code parsing is unified into one helper in `fivetools_ingest.py`; all MemPalace writes in `--from-refs` batch mode reuse one `MempalaceClient` session. |
| VI | CLI is the Engine, UI is a Face | **PASS** | All capabilities live in the CLI/engine modules (`rpg_retriever`, `dossier_proposer`, `fivetools_catalog`, `fivetools_ingest`); MCP wraps the exact same `retrieve_scoped` / `propose` engine functions. |
| VII | Extract Once, Synthesize Deliberately | **PASS** | Not an LLM extract/synthesize pipeline; catalog caches and per-file ingest idempotence sidecars prevent redundant work. |
| VIII | State is Discoverable | **PASS** | Scope state is self-describing on disk (`config/refs.yaml`, `config/refs.local.yaml`); `fivetools_catalog build` prints active `in_scope`, `extra_files`, and `cache` path; `fivetools_ingest` reports skipped out-of-scope counts/sources and `--dry-run` plans. |
| IX | The UI Mechanizes; Claude Converses | **PASS** | Files on disk (`refs.yaml`, `docs/dossier_proposal.md`) remain the interchange between CLI and MCP chat sessions. |
| X | Selection is Explicit; There is No Silent "All" | **PASS** | Empty canonical scope (`canonical: []` or all excluded) yields zero canonical entities, never "all". Malformed `refs.yaml` fails loudly instead of falling back to "all". `--from-refs` ingests declared `refs:` + explicit `--canonical-source` selections only and refuses an empty selection rather than bulk-ingesting the full canonical library. |
| XI | Parity is Bidirectional; Every CLI Capability Has a Face | **PASS (Explicit Ruling)** | **Recorded CLI + MCP-only ruling:** On 2026-12-14, the operator explicitly ruled that MCP lifecycle and reference-scope management UI belong to `mneme` and `hypostasis`, not CampaignGenerator's web UI, and directed this feature to ship as CLI + MCP-only. No web UI routes or views are added. |
| XII | One Spelling per Option; No Configuration Drift Across CLIs | **PASS** | `--campaign-dir` and `--full-library` share identical spelling and semantics across all 4 sibling CLIs (`rpg_retriever`, `dossier_proposer`, `fivetools_catalog`, `fivetools_ingest`) and match `mcp_server`'s `full_library` parameter. |
| XIII | Breaking State Changes Migrate Out of Band | **PASS** | No breaking change to on-disk `refs.yaml` or `refs.local.yaml` schema. Scoped catalog cache keys remain backward-compatible for unscoped and canonical-only callers; `CatalogIndex.extra_files` defaults to `()` for old pickles. |
| XIV | Every CLI Command Is Discoverable Through `cg` | **PASS** | No new unregistered standalone CLI scripts are introduced; `--from-refs` lives on existing `cg fivetools_ingest`, and all 4 commands stay registered in `pyproject.toml` and `pipelines/cli.py` under `tests/test_cg_cli.py`. |

**Post-Design Gate Result:** ALL 14 PRINCIPLES PASS (with explicit operator ruling recorded for Principle XI). No unjustified violations.

## Project Structure

### Documentation (this feature)

```text
specs/063-unify-refs-scope/
├── spec.md                              # Feature specification (all clarifications resolved)
├── plan.md                              # This file
├── research.md                          # Phase 0 architectural decisions
├── data-model.md                        # Phase 1 entities, cache keying, ingest plan model
├── quickstart.md                        # Phase 1 runnable validation guide
├── checklists/
│   └── requirements.md                  # Spec quality checklist (16/16 passing)
├── contracts/
│   └── cli-and-mcp-contracts.md         # CLI & MCP option, error, and output contracts
└── tasks.md                             # Phase 2 output (/speckit-tasks — not yet created)
```

### Source Code (repository root)

```text
pipelines/
├── cli.py                               # Update fivetools_catalog _DESCRIPTIONS text
├── rlm/
│   ├── resolve_refs.py                  # Add resolve_campaign_scope, in_scope_ref_paths, scope_file_signature
│   ├── fivetools_catalog.py             # Add extra_files indexing/cache/mtime + --campaign-dir / --full-library CLI
│   ├── rpg_retriever.py                 # Thread extra_files in retrieve_scoped; add --campaign-dir / --full-library CLI
│   ├── dossier_proposer.py              # Wire campaign scope + --full-library into CLI main()
│   └── mcp_server.py                    # Live signature-checked scope reload; fail loudly on malformed refs.yaml
└── content_ingest/
    └── fivetools_ingest.py              # Shared adventure_source_code; single-file scope guard; --from-refs batch ingest

tests/
├── test_resolve_refs.py                 # Tests for resolve_campaign_scope, in_scope_ref_paths, scope_file_signature
├── test_fivetools_catalog.py            # Tests for extra_files indexing/caching/mtime, empty canonical, CLI flags
├── test_rpg_retriever.py                # Tests for non-canonical refs in retrieve_scoped, CLI --campaign-dir/--full-library
├── test_dossier_proposer.py             # Tests for CLI default scoping and --full-library override
├── test_fivetools_ingest.py             # Tests for single-file scope guard, multi-source filtering, --from-refs dry-run/apply
├── test_mcp_server.py                   # Tests for live scope reload on edit and fail-loudly on malformed refs.yaml
└── (guardrails verified unchanged)
    ├── test_retrieve_render_isolation.py
    ├── test_layering.py
    └── test_cg_cli.py
```

**Structure Decision**: Extends the existing `pipelines/rlm/` and `pipelines/content_ingest/` modules directly—no new packages, no new top-level scripts, and no `server/` or `frontend/` files touched.

## Complexity Tracking

No constitutional violations require justification (Principle XI CLI + MCP-only scope is an explicit operator ruling recorded above).
