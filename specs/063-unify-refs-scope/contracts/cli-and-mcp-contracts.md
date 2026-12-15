# CLI & MCP Interface Contracts: Campaign Reference Scope Unification

**Feature**: `063-unify-refs-scope` | **Date**: 2026-12-14

All user-facing commands are registered in `pyproject.toml` `[project.scripts]` and discoverable via `cg <command> --help` (Constitution Principle XIV). Option names and semantics are shared across the family (Constitution Principle XII).

---

## Shared Option Vocabulary

| Option | Commands | Semantics |
|---|---|---|
| `--campaign-dir PATH` | `cg rpg_retriever`, `cg dossier_proposer`, `cg fivetools_catalog` (`build`, `search`), `cg fivetools_ingest` | Target campaign workspace containing `config/refs.yaml` (and optional `config/refs.local.yaml`). |
| `--full-library` | `cg rpg_retriever`, `cg dossier_proposer`, `cg fivetools_catalog` (`build`, `search`), `cg fivetools_ingest` | Explicitly opt out of campaign `refs.yaml` scope and operate against the full canonical 5etools corpus. |

### Missing vs. Invalid `config/refs.yaml` Contract

| Invocation | `config/refs.yaml` Absent | `config/refs.yaml` Present & Invalid |
|---|---|---|
| `mcp_server` import | Succeeds (`scope=None`) | Succeeds (non-5etools tools keep working; error recorded) |
| `mcp_server` `rpg_search` / `propose_dossier` (`full_library=False`) | Runs unscoped with `"scope_status": "undeclared"` | **Returns `"Error: invalid refs.yaml scope: ..."`** (never falls back to all) |
| `mcp_server` `rpg_search` / `propose_dossier` (`full_library=True`) | Runs unscoped with `"scope_status": "full_library"` | Runs unscoped with `"scope_status": "full_library"` (explicit override) |
| `cg rpg_retriever` / `cg dossier_proposer` (auto CWD, no `--campaign-dir`) | Runs unscoped | **Exits non-zero** with explicit error |
| `cg rpg_retriever` / `cg dossier_proposer` (explicit `--campaign-dir`, no `--full-library`) | Runs unscoped if `refs.yaml` absent (warn to stderr) | **Exits non-zero** with explicit error |
| `cg fivetools_catalog build\|search --campaign-dir DIR` (no `--full-library`) | **Exits non-zero** (`refs.yaml` required when `--campaign-dir` is given) | **Exits non-zero** with explicit error |
| `cg fivetools_ingest <file> --campaign-dir DIR` (no `--full-library`) | **Exits non-zero** (`refs.yaml` required for campaign scope guard) | **Exits non-zero** with explicit error |
| `cg fivetools_ingest --from-refs --campaign-dir DIR` | **Exits non-zero** (`refs.yaml` required for batch ingest) | **Exits non-zero** with explicit error |

---

## 1. `cg rpg_retriever` (`pipelines/rlm/rpg_retriever.py`)

```text
cg rpg_retriever [QUERY] [--campaign-dir DIR] [--full-library] [--source CODE] [--fivetools-data-root DIR] ...
```

- Resolves `campaign_dir`: `--campaign-dir` → `$CAMPAIGN_DIR` → CWD.
- Unless `--full-library` is set, resolves `scope = resolve_campaign_scope(campaign_dir, required=False)`.
- `fivetools_data_root` precedence: explicit `--fivetools-data-root` CLI flag wins → else `scope.roots["fivetools_data"].path` when present (which already enforces `refs.local.yaml > FIVETOOLS_DATA_ROOT > wiring`) → else ambient env / wiring fallback.
- Dispatches `retrieve_scoped(..., scope=scope, scope_status=...)` where `scope_status` is `"full_library"` (when `--full-library` is set), `"scoped"` (when `scope` is resolved), or `"undeclared"` (when no `config/refs.yaml` exists).
- Inside `retrieve_scoped`: extracts both `in_scope = in_scope_source_codes(scope)` and `extra_files = in_scope_ref_paths(scope)`, passing both into `_load_catalog_silently(fivetools_data_root, in_scope=in_scope, extra_files=extra_files)`.
- Output JSON remains backward-compatible and adds `"scope_status": "scoped" | "undeclared" | "full_library"`; cheap candidates include matching entities from both in-scope canonical files and declared `scope.refs` files.

---

## 2. `cg dossier_proposer` (`pipelines/rlm/dossier_proposer.py`)

```text
cg dossier_proposer QUERY [--campaign-dir DIR] [--full-library] [--output PATH] ...
```

- Already resolves `campaign_dir` via `--campaign-dir` → `$CAMPAIGN_DIR` → CWD.
- Unless `--full-library` is set, resolves `scope = resolve_campaign_scope(campaign_dir, required=False)` and passes `scope=scope, retriever=retrieve_scoped` into `propose(...)`.
- `fivetools_data_root` precedence: explicit `--fivetools-data-root` CLI flag wins → else `scope.roots["fivetools_data"].path` when present (honoring `refs.local.yaml > env > wiring`) → else ambient env / wiring fallback.

---

## 3. `cg fivetools_catalog` (`pipelines/rlm/fivetools_catalog.py`)

```text
cg fivetools_catalog build [DATA_ROOT] [--campaign-dir DIR] [--full-library] [--force]
cg fivetools_catalog search QUERY [--data-root DIR] [--campaign-dir DIR] [--full-library] [--limit N]
```

- When `--campaign-dir DIR` is passed and `--full-library` is NOT set:
  - Calls `scope = resolve_refs.resolve(campaign_dir)` (fails loudly if `refs.yaml` is missing or invalid).
  - Derives `in_scope = resolve_refs.in_scope_source_codes(scope)` and `extra_files = resolve_refs.in_scope_ref_paths(scope)`.
  - Uses `scope.roots["fivetools_data"].path` as `data_root` unless `DATA_ROOT` / `--data-root` was explicitly passed.
  - Passes `in_scope=in_scope, extra_files=extra_files` to `load_or_build(...)`.
  - `build` JSON output includes `"cache"` (actual scope-keyed cache path), `"in_scope"` (sorted list or `null`), and `"extra_files"` (list of resolved paths).
- When `--campaign-dir` is omitted (or `--full-library` is passed): existing unscoped behavior (`in_scope=None, extra_files=None`).

---

## 4. `cg fivetools_ingest` (`pipelines/content_ingest/fivetools_ingest.py`)

### Mode A — Single-File Ingest (with optional Campaign Scope Guard)

```text
cg fivetools_ingest JSON_PATH --palace PALACE [--campaign-dir DIR] [--full-library] [--filter SPEC] [--dry-run] [--force] ...
```

- Without `--campaign-dir` (or with `--full-library`): unchanged existing behavior.
- With `--campaign-dir DIR` (and without `--full-library`):
  - Resolves `scope = resolve_refs.resolve(campaign_dir)`.
  - If `JSON_PATH.resolve()` matches a declared `ref.json_path` in `scope.refs`: permitted; defaults `book_id = ref.book_id` if `--book-id` omitted.
  - Else enforces `in_scope = resolve_refs.in_scope_source_codes(scope)`:
    - Wholly out-of-scope adventure or catalog file → exits with code `2`, prints diagnostic naming the out-of-scope source(s) and `--full-library`, writes zero drawers and zero sidecar state.
    - Multi-source catalog file with mix of in-scope and out-of-scope entities → ingests only in-scope entities, reports `"skipped_out_of_scope"` and `"skipped_sources"` in JSON output, and scopes the idempotence sidecar key by `in_scope` digest.

### Mode B — Campaign-Scoped Batch Ingest (`--from-refs`)

```text
cg fivetools_ingest --from-refs --campaign-dir DIR --palace PALACE [--canonical-source CODE ...] [--dry-run] [--force] [--strict]
```

- Mutually exclusive with positional `JSON_PATH`; requires `--campaign-dir` and `--palace`.
- `--full-library` is rejected when combined with `--from-refs` (batch ingest is explicitly campaign-scoped).
- Resolves `scope = resolve_refs.resolve(campaign_dir)`.
- Target selection (Principle X — explicit selection, no silent "all"):
  - Includes every declared non-canonical entry in `scope.refs`.
  - Includes canonical files matching each repeatable `--canonical-source CODE` (each validated against `scope.canonical_sources`; unknown or excluded codes exit `2` before any writes). Adventure files matching `CODE` are ingested with `filters=None`; catalog files matching `CODE` are ingested with `filters={"source": CODE}`.
  - If neither `scope.refs` nor `--canonical-source` yields any target → exits `2` with remediation message.
- On `--dry-run`: writes zero drawers and zero sidecar state; prints JSON plan `{status: "dry-run", campaign_dir, palace, target_count, total_drawers, targets: [...]}`.
- On live run: opens one shared `MempalaceClient(palace=palace)` session, runs `ingest_file()` per target (respecting idempotence sidecars unless `--force`), and prints JSON summary `{status: "ingested", campaign_dir, palace, target_count, ingested_count, unchanged_count, total_drawers, targets: [...]}`.

---

## 5. Campaign MCP Server (`pipelines/rlm/mcp_server.py`)

Tools `rpg_search(...)` and `propose_dossier(...)` keep their existing tool signatures (`full_library: bool = False`).

- On every call with `full_library=False`, checks `scope_file_signature(campaign_dir)`:
  - Unchanged signature → reuses cached `(scope, error)`.
  - Changed signature → reloads via `resolve_campaign_scope(campaign_dir, required=False)`.
  - If `error` is present → returns `"Error: invalid refs.yaml scope: <error>"` immediately (never falls back to unscoped retrieval).
  - If `scope` is valid → passes `scope` (including both `canonical_sources` and `refs`) and `scope_status="scoped"` to `retrieve_scoped`, preferring `scope.roots["fivetools_data"].path` when present (so `refs.local.yaml` overrides ambient env/wiring identically to `launch_5etools_mcp`).
  - If `scope` is `None` (`refs.yaml` absent) → calls `retrieve_scoped(..., scope=None, scope_status="undeclared")` so callers see explicitly that no campaign scope file is declared.
  - On `full_library=True` → calls `retrieve_scoped(..., scope=None, scope_status="full_library")`.
