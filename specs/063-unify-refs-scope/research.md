# Phase 0 Research: Unify Campaign Reference Scope Across Retrieval, Catalog, and Ingest

**Feature**: `063-unify-refs-scope` | **Date**: 2026-12-14 | **Issue**: `#114`

## Research Findings & Architectural Decisions

### 1. Shared Scope Resolution & Live Reload Without Silent Degradation

- **Decision**: Add `resolve_campaign_scope(campaign_dir: Path, *, required: bool = False) -> ResolvedScope | None` and `scope_file_signature(campaign_dir: Path)` in `pipelines/rlm/resolve_refs.py`. Update `pipelines/rlm/mcp_server.py` to resolve campaign scope lazily per call using a `(campaign_dir, signature)` cache rather than freezing `_campaign_scope` once at module import.
- **Rationale**:
  - Currently `mcp_server.py:57-71` resolves `_campaign_scope` once at import time and catches `SystemExit`/`Exception` to return `None`, which silently widens a broken `refs.yaml` into unrestricted `"all"` retrieval and ignores edits until restart.
  - Separating *absent* `config/refs.yaml` (normal for campaigns not using 5etools — returns `None` when `required=False` so `mcp_server` boots cleanly for world_state/notes/MemPalace) from *present-but-invalid* `config/refs.yaml` (raises `SystemExit` / surfaces explicit error) satisfies both FR-009 (fail loudly, never silently expand to "all" under Constitution Principle X) and FR-010 (live reload on file edit via `(mtime_ns, size)` signature over `config/refs.yaml` + `config/refs.local.yaml`).
  - Note: Existing unit tests `tests/test_mcp_server.py:161-184` (`test_malformed_refs_yaml_top_level_list_returns_none` and `test_unparseable_refs_yaml_returns_none`) pinned PR #325's old silent-fallback behavior and will be updated to verify non-crashing module import + explicit error surfacing on scoped retrieval calls.
- **Alternatives considered**:
  - *File watcher thread (watchdog/inotify)*: Rejected — adds a background thread/dependency for a problem solved deterministically in two `stat()` calls per query.
  - *Crash `mcp_server` at import time on malformed `refs.yaml`*: Rejected — would take down unrelated campaign MCP tools (`read_document`, `notes`, MemPalace) when only `refs.yaml` has a typo.

### 2. Indexing Declared Non-Canonical `refs:` Files in `fivetools_catalog`

- **Decision**: Extend `fivetools_catalog.build_catalog()`, `cache_path()`, and `load_or_build()` with an optional `extra_files: Sequence[Path] | None = None` parameter (default `None`) and `CatalogIndex.extra_files: tuple[str, ...] = ()`.
- **Rationale**:
  - `ResolvedScope.refs` already resolves every `rpglib:`, `homebrew_private:`, and `path:` entry in `refs.yaml` to an absolute `json_path: Path`.
  - Keeping `in_scope` strictly for canonical source filtering while indexing `extra_files` unconditionally (without filtering them against canonical source codes) preserves exact semantics: canonical files are entity-filtered by `in_scope`, while explicitly declared non-canonical files are always included in that campaign's catalog.
  - Including sorted, resolved `extra_files` paths alongside sorted lowercased `in_scope` in `cache_path()`'s sha256 digest guarantees:
    1. Unscoped callers (`in_scope=None, extra_files=None`) still hit `<data_root>/.fivetools_catalog.pkl` byte-identically.
    2. Distinct campaigns sharing a 5etools data root never collide even if they share the same canonical whitelist but declare different homebrew/rpglib `refs:`.
    3. `_deepest_mtime(data_root, extra_files)` checks mtimes across both canonical files (when `in_scope` is non-empty) and all `extra_files`, automatically invalidating the cache when any non-canonical JSON is edited.
  - For empty canonical scope (`in_scope == set()`): skip walking canonical JSONs entirely (zero canonical entities) and index only `extra_files`. In `resolve_refs.py`, `_required_roots()` skips requiring `fivetools_data` when `canonical == []` (explicit empty whitelist) and `resolve_canonical()` returns `("whitelist", [], [])` without reading `data_root` indexes (still rejecting non-empty `canonical_exclude`), so a pure-homebrew campaign works even without a canonical 5etools checkout. When `data_root` is `None` and `extra_files` is non-empty, `fivetools_catalog` builds in memory without requiring a canonical data root.
  - Fallback source attribution for non-canonical files: if a catalog entity lacks `source` or an adventure lacks `_meta.sources`, derive source from `_adventure_source_code(raw)` → filename stem helper (`resolve_refs._source_id_from_filename` or `json_path.stem`) so every candidate has a readable, non-empty `source`.
- **Alternatives considered**:
  - *Index the symlink farm built by `launch_5etools_mcp.py`*: Rejected — (1) requires running the launcher before retrieval works, (2) symlink farm only does file-level filtering and leaks out-of-scope entities from multi-source canonical files (`items.json`, `races.json`, `feats.json`), and (3) PR #325 already established entity-level filtering in `fivetools_catalog` as the cleaner authority.
  - *Store catalog caches inside each campaign directory*: Rejected — scatters derived pickle caches into git-tracked campaign workspaces (whereas `<data_root>/.fivetools_catalog.<digest12>.pkl` keeps derived caches alongside the 5etools tree and preserves PR #325's cache layout).

### 3. Unified CLI Flag Vocabulary Across the Retrieval/Catalog/Ingest Family (Principle XII)

- **Decision**: Standardize `--campaign-dir PATH` and `--full-library` across all four CLIs (`cg rpg_retriever`, `cg dossier_proposer`, `cg fivetools_catalog`, `cg fivetools_ingest`):
  - `cg dossier_proposer`: already has `--campaign-dir`; add `--full-library`. Resolve `scope` from `campaign_dir` (when `refs.yaml` exists, unless `--full-library`) and pass `retriever=retrieve_scoped, scope=scope`, plus default `fivetools_data_root` from `scope.roots["fivetools_data"].path` when `--fivetools-data-root` is unset.
  - `cg rpg_retriever`: add `--campaign-dir` and `--full-library`. Resolve `campaign_dir` from `--campaign-dir` → `$CAMPAIGN_DIR` → CWD (only applying scope automatically if `config/refs.yaml` exists, or failing loudly if `--campaign-dir` was explicitly passed with a broken `refs.yaml`); call `retrieve_scoped(..., scope=scope)`.
  - `cg fivetools_catalog` (`build` and `search` subcommands): add `--campaign-dir` and `--full-library` (if `--campaign-dir` is passed without `--full-library`, require and resolve `config/refs.yaml`; pass `in_scope` + `extra_files` + resolved `fivetools_data` root into `load_or_build`).
  - `cg fivetools_ingest`: add `--campaign-dir`, `--full-library`, `--from-refs`, and repeatable `--canonical-source CODE`.
- **Rationale**:
  - Satisfies Constitution Principle XII (one spelling per option across every sibling in a family) and mirrors `--campaign-dir` already established in `dossier_proposer`, `mcp_server`, and `cg migrate`.
  - Threading `scope.roots["fivetools_data"].path` into CLI defaults ensures `refs.local.yaml` root overrides work identically across `launch_5etools_mcp`, `mcp_server`, `rpg_retriever`, `dossier_proposer`, `fivetools_catalog`, and `fivetools_ingest`.
- **Alternatives considered**:
  - *Separate `--scope-file` flag instead of `--campaign-dir`*: Rejected — `resolve_refs.resolve(campaign_dir)` needs the campaign directory to find both `config/refs.yaml` and `config/refs.local.yaml` and to resolve relative `path:` entries.

### 4. Scope-Guarded Single-File Ingest & Explicit Campaign Batch Ingest

- **Decision**:
  - Move `_adventure_source_code(raw)` to `pipelines/content_ingest/fivetools_ingest.py` as `adventure_source_code(raw)` (re-exported/called by `fivetools_catalog.py` — no circular import since `fivetools_catalog` already imports `fivetools_ingest`!).
  - **Single-file guard (`ingest_file(..., scope=..., full_library=False)`)**:
    - When `scope` is provided and `full_library` is `False`:
      1. If `json_path.resolve()` is in `{r.json_path.resolve() for r in scope.refs}` → allowed (declared non-canonical ref; also auto-supply `ref.book_id` if `book_id is None`).
      2. Otherwise check `in_scope = resolve_refs.in_scope_source_codes(scope)`.
         - If `in_scope is None` → unrestricted canonical scope, allowed.
         - If `kind == "adventure"`: check `adventure_source_code(raw).lower() in in_scope_lower`. If not → raise `ScopeRefusalError` / `SystemExit(2)` naming the source and `--full-library`, writing zero drawers and zero sidecar state.
         - If `kind == "catalog"`: filter entities by `entity.get("source", "").lower() in in_scope_lower` (before/alongside `--filter`), tracking `skipped_out_of_scope` count and sorted `skipped_sources`. If zero entities remain due to scope refusal (when the file/filter had entities before scope filtering) → refuse with exit code 2 and zero writes. If some entities pass (multi-source file like `items.json`), ingest only the in-scope entities, report `skipped_out_of_scope` + `skipped_sources`, and include a scope digest in the idempotence `filter_key` so widening `refs.yaml` later does not falsely skip newly enabled sources.
  - **Campaign batch ingest (`ingest_campaign_refs(scope, ..., canonical_sources=(), dry_run=False, force=False)`)**:
    - Exposed via `cg fivetools_ingest --from-refs --campaign-dir DIR --palace PALACE [--canonical-source CODE ...] [--dry-run] [--force]`.
    - Plans targets in deterministic order:
      1. All `scope.refs` (non-canonical declared references: `rpglib`, `homebrew_private`, `path`).
      2. Canonical files matching any explicitly passed `--canonical-source CODE` (each code validated against `in_scope` — refuses with exit 2 if any requested code is excluded by `refs.yaml`).
    - Under Constitution Principle X (*Selection is Explicit; There is No Silent "All"*): if `scope.refs` is empty and no `--canonical-source` is passed, refuse with exit 2 and explain how to declare `refs:` or pass `--canonical-source CODE` — never silently ingest the entire canonical 5etools corpus.
    - Reuses one `MempalaceClient(palace=palace)` session across the whole batch (Principle V: One Seam per Boundary) and skips starting MemPalace altogether on `--dry-run`.
- **Rationale**:
  - Prevents accidental out-of-scope canonical ingestion while keeping single-file ingest and MemPalace bloat under explicit human control.
  - Reuses existing `ingest_file()` idempotence sidecars per `(json_path, palace, filter_key)` so repeated `--from-refs` runs skip unchanged files cleanly.
- **Alternatives considered**:
  - *Auto-ingest all canonical books in `refs.yaml` on `--from-refs`*: Rejected — `canonical: all` or `[PHB, MM, DMG, OotA]` would dump tens of thousands of core rulebook drawers into MemPalace by default, contradicting both MemPalace's on-demand ingest design and Constitution Principle X.
  - *Create a separate new CLI script `cg fivetools_batch_ingest`*: Rejected — keeping `--from-refs` on `cg fivetools_ingest` avoids proliferating overlapping commands while remaining immediately discoverable under `cg fivetools_ingest --help` (Principles XII and XIV).

### 5. Architectural Boundaries & Guardrail Compatibility

- **Decision**: Keep all code strictly inside `pipelines/rlm/` and `pipelines/content_ingest/` with zero `server/` imports and zero LLM/render calls. No new web UI routes or views (explicit Constitution Principle XI ruling by the user on 2026-12-14 deferring MCP/scope management UI to `mneme` and `hypostasis`).
- **Rationale**: Preserves `tests/test_retrieve_render_isolation.py`, `tests/test_layering.py`, `tests/test_backend_seam_guardrails.py`, and `tests/test_cg_cli.py` green with zero waivers needed other than the recorded Principle XI CLI-only ruling.
