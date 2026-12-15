# Data Model: Unify Campaign Reference Scope Across Retrieval, Catalog, and Ingest

**Feature**: `063-unify-refs-scope` | **Date**: 2026-12-14

## Entities & Extensions

### 1. `ResolvedScope` (existing in `pipelines/rlm/resolve_refs.py`, extended helpers)

Represents the single authoritative resolved reference scope for a campaign workspace, derived from `<campaign>/config/refs.yaml` + optional `<campaign>/config/refs.local.yaml`.

| Field | Type | Description |
|---|---|---|
| `canonical_mode` | `"all" \| "whitelist"` | Whether canonical 5etools sources start from all sources minus excludes, or an explicit whitelist. |
| `canonical_sources` | `list[str]` | Canonical 5etools source codes allowed in scope. Empty list when whitelist is empty or all sources are excluded. |
| `canonical_excluded` | `list[str]` | Canonical source codes excluded in `"all"` mode. |
| `refs` | `list[ResolvedRef]` | Declared non-canonical reference files (`rpglib`, `homebrew_private`, `path`), each resolved to an absolute `json_path: Path` and optional `book_id: int \| None`. |
| `roots` | `dict[str, ResolvedRoot]` | Resolved root directories (`fivetools_data`, `rpg_library*`, `homebrew_private`). |
| `refs_path` | `Path` | Absolute path to `<campaign>/config/refs.yaml`. |
| `local_path` | `Path \| None` | Absolute path to `<campaign>/config/refs.local.yaml`, if present. |
| `playbooks` | `dict[str, Path]` | Module playbooks in scope (unchanged). |

**New helper derivations on `resolve_refs.py`:**
- `in_scope_source_codes(scope) -> set[str] | None`: Returns `None` iff `canonical_mode == "all"` and `not canonical_excluded`; otherwise `set(canonical_sources)` (empty `set()` is distinct from `None` and matches zero canonical entities).
- `in_scope_ref_paths(scope) -> tuple[Path, ...]`: Sorted, deduplicated resolved `json_path` values from `scope.refs`.
- `scope_file_signature(campaign_dir) -> tuple[tuple[int, int] | None, tuple[int, int] | None]`: `(mtime_ns, size)` stat pairs for `config/refs.yaml` and `config/refs.local.yaml` (`None` if file does not exist).
- `resolve_campaign_scope(campaign_dir, *, required: bool = False) -> ResolvedScope | None`:
  - Absent `config/refs.yaml`: returns `None` when `required=False`, raises `SystemExit` when `required=True`.
  - Present `config/refs.yaml`: calls `resolve(campaign_dir)`; any parse, schema, unknown-source, missing-root, or missing-ref error raises `SystemExit` (never silently returns `None`).
  - Empty canonical whitelist (`canonical: []`): `_required_roots()` does NOT require `fivetools_data` and `resolve_canonical()` returns `("whitelist", [], [])` without inspecting `data_root` indexes (still rejecting `canonical_exclude` if present), so pure-homebrew campaigns resolve cleanly without a canonical 5etools checkout.

### 2. `CatalogIndex` (existing in `pipelines/rlm/fivetools_catalog.py`, extended)

Rebuildable, pickle-cached name index over 5etools entities on disk.

| Field | Type | Description |
|---|---|---|
| `entities` | `list[Candidate]` | Indexed catalog and adventure chapter/section records. |
| `data_root` | `str` | Resolved canonical 5etools data root (or `""` when built over `extra_files` alone). |
| `deepest_mtime` | `float` | Maximum `st_mtime` across all walked canonical JSON files (when canonical sources are indexed) and all `extra_files`. |
| `built_at` | `float` | Unix timestamp when the index was constructed. |
| `version` | `int` | Cache format version (`_CACHE_VERSION`). |
| `in_scope` | `frozenset[str] \| None` | Canonical source filter applied during build (`None` = unrestricted; `frozenset()` = zero canonical entities). |
| `extra_files` | `tuple[str, ...]` | **NEW** (default `()` for pickle compatibility). Sorted absolute paths of non-canonical `refs:` JSON files included in this catalog. |

**Cache Keying & Freshness Rules:**
- `cache_path(data_root, in_scope=None, extra_files=None)`:
  - When `in_scope is None` and `not extra_files` → `<data_root>/.fivetools_catalog.pkl` (byte-identical to existing unscoped cache).
  - Otherwise → `<data_root>/.fivetools_catalog.<digest12>.pkl`, where `digest12` is the first 12 hex characters of SHA-256 over the canonical payload:
    - Canonical part: `"*"` when `in_scope is None`, else `",".join(sorted(s.lower() for s in in_scope))`
    - Separator: `"\n"`
    - Extra-files part: `"\n".join(sorted(str(Path(p).expanduser().resolve()) for p in (extra_files or ())))`
    - *Note*: When `extra_files` is empty/None, digest keeps the exact pre-existing formula (`",".join(sorted(s.lower() for s in in_scope))`) so existing PR #325 scoped canonical-only cache filenames remain 100% stable!
- Freshness check in `load_or_build`:
  - Computes `current = _deepest_mtime(data_root, extra_files, walk_canonical=(in_scope is None or len(in_scope) > 0))`.
  - If any file in `extra_files` is missing or `current > payload.deepest_mtime + 0.001` or `tuple(payload.extra_files) != normalized_extra_files` → rebuild.

### 3. `CampaignScopeCache` (internal state in `pipelines/rlm/mcp_server.py`)

Replaces frozen module-level `_campaign_scope` lookup for live tool execution while preserving safe non-crashing module import.

| Field | Type | Description |
|---|---|---|
| `signature` | `tuple[tuple[int, int] \| None, tuple[int, int] \| None] \| None` | Last observed `scope_file_signature(campaign_dir)`. |
| `scope` | `ResolvedScope \| None` | Cached resolved scope for `signature` (when resolution succeeded). |
| `error` | `str \| None` | Cached diagnostic message when `config/refs.yaml` exists for `signature` and failed to resolve. |

**State Transitions:**
1. On every `rpg_search` / `propose_dossier` call with `full_library=False`:
   - Stat `current_sig = scope_file_signature(campaign_dir)`.
   - If `current_sig != cached.signature`: re-run `resolve_campaign_scope(campaign_dir, required=False)`, updating `(signature, scope, error)`.
   - If `cached.error` is set → return `"Error: invalid refs.yaml scope: <error>"` immediately (no fallback to unrestricted retrieval).
   - If `cached.scope` is `None` (`refs.yaml` absent) → run unscoped and surface `"scope_status": "undeclared"` in the retrieval output (plus a warning log) so callers see explicitly that no campaign scope file is present.
   - If `cached.scope` is present → pass `scope=cached.scope` to `retrieve_scoped`, which surfaces `"scope_status": "scoped"`.
2. On `full_library=True`: bypasses campaign scope (`scope=None`, `"scope_status": "full_library"`) without failing on a missing `refs.yaml`.

### 4. `ScopeRefusalError` & `CampaignIngestPlan` (`pipelines/content_ingest/fivetools_ingest.py`)

#### Single-File Scope Report Extensions
Existing `ingest_file()` return dict gains optional scope-filtering metadata when `scope` is active:
- `skipped_out_of_scope`: `int` (number of entities excluded by `refs.yaml` scope on a multi-source catalog file)
- `skipped_sources`: `list[str]` (sorted distinct source codes skipped)
- `scope_applied`: `bool` (`True` when campaign scope was enforced)

**Single-File Scope Validation Rules:**
1. `full_library=True` or `scope is None` → existing unscoped behavior.
2. `json_path.resolve()` in `in_scope_ref_paths(scope)` → permitted as declared non-canonical reference; inherits `ref.book_id` if caller omitted `book_id`.
3. Otherwise check canonical `in_scope = in_scope_source_codes(scope)`:
   - `in_scope is None` → permitted.
   - `kind == "adventure"`: source = `adventure_source_code(raw)`; if `not source` or `source.lower() not in in_scope_lower` → raise `ScopeRefusalError` (exit 2, zero writes).
   - `kind == "catalog"`: retain only entities whose `source.lower() in in_scope_lower`; if entities existed (after `--filter`) before scope filtering and 0 remain after scope filtering → raise `ScopeRefusalError` (exit 2, zero writes). Otherwise ingest kept entities and key the idempotence sidecar on `(filters, scope_digest)` so expanding `refs.yaml` later re-ingests newly permitted entities.

#### `CampaignIngestTarget` & `CampaignIngestPlan` (for `--from-refs`)

| Field | Type | Description |
|---|---|---|
| `kind` | `"ref" \| "canonical_source"` | Whether this target comes from `scope.refs` or an explicit `--canonical-source CODE`. |
| `doc_kind` | `"adventure" \| "catalog"` | Detected document shape of `json_path`. Determines filter passing: `"adventure"` targets pass `filters=None` (avoiding spurious filter warnings in `_build_drawers_adventure`), while `"catalog"` targets for `canonical_source` pass `filters={"source": source_code}`. |
| `json_path` | `Path` | Resolved JSON file path to ingest. |
| `source_code` | `str \| None` | Explicit canonical source code for `canonical_source` targets; `None` for declared `refs:`. |
| `book_id` | `int \| None` | Optional `book_id` carried from `ResolvedRef.book_id`. |
| `abstract` | `str` | Human-readable origin (ref abstract path or canonical source code + relative path). |

**Batch Plan Discovery & Validation Rules (Constitution Principle X):**
- Every `--canonical-source CODE` MUST be in `scope.canonical_sources` (case-insensitive check); any unknown or excluded code fails loudly with exit 2 and zero writes.
- Canonical files for each validated `--canonical-source CODE` are discovered by scanning canonical JSON files under `scope.roots["fivetools_data"].path` (reusing `fivetools_catalog` / `detect_doc_kind` + `adventure_source_code` / `iter_catalog_entities`) to collect distinct files that contain an adventure or catalog entity matching `CODE`, tagged with `doc_kind` (`"adventure"` → `filters=None`, `"catalog"` → `filters={"source": CODE}`).
- If `scope.refs` is empty AND `canonical_sources` is empty → refuse with exit 2 ("nothing selected to ingest; declare `refs:` in `config/refs.yaml` or pass `--canonical-source CODE`") — never silently expand to all canonical books.
- `--dry-run` evaluates every target in `dry_run=True` mode without opening MemPalace or writing sidecar state and emits a JSON summary `{status: "dry-run", campaign_dir, palace, target_count, total_drawers, targets: [...]}`.
