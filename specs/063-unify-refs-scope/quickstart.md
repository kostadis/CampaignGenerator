# Quickstart Validation Guide: Campaign Reference Scope Unification

**Feature**: `063-unify-refs-scope` | **Date**: 2026-12-14

This guide lists runnable validation steps proving end-to-end compliance with [spec.md](spec.md), [data-model.md](data-model.md), and [contracts/cli-and-mcp-contracts.md](contracts/cli-and-mcp-contracts.md).

## Prerequisites

- Python virtual environment with CampaignGenerator installed (`uv pip install -e . --no-deps`).
- A campaign directory `<CAMPAIGN>` containing `<CAMPAIGN>/config/refs.yaml` (and optional `config/refs.local.yaml`) or the pytest temporary fixtures in `tests/`.

## 1. Automated Verification Suite

Run all affected unit, integration, and constitutional guardrail tests:

```bash
/home/kostadis/.venv/bin/pytest \
  tests/test_resolve_refs.py \
  tests/test_fivetools_catalog.py \
  tests/test_rpg_retriever.py \
  tests/test_dossier_proposer.py \
  tests/test_fivetools_ingest.py \
  tests/test_launch_5etools_mcp.py \
  tests/test_mcp_server.py \
  tests/test_retrieve_render_isolation.py \
  tests/test_layering.py \
  tests/test_cg_cli.py \
  -q
```

**Expected outcome**: 0 failures across all scope, catalog, retrieval, ingest, MCP, layering, isolation, and `cg` discovery suites.

## 2. CLI ↔ MCP Scope Parity Smoke Check

Against a campaign `<CAMPAIGN>` whose `config/refs.yaml` whitelists canonical sources (e.g. `MM`, `OotA`) and declares a non-canonical reference under `refs:`:

```bash
# 1. Build & search the campaign-scoped catalog (canonical + declared refs:)
cg fivetools_catalog build --campaign-dir <CAMPAIGN>
cg fivetools_catalog search "drow" --campaign-dir <CAMPAIGN>

# 2. Run CLI retrieval (scoped by default) vs full-library override
cg rpg_retriever "drow" --campaign-dir <CAMPAIGN> --no-expensive --no-library
cg rpg_retriever "drow" --campaign-dir <CAMPAIGN> --full-library --no-expensive --no-library

# 3. Run CLI dossier proposal (scoped by default)
cg dossier_proposer "drow" --campaign-dir <CAMPAIGN> --print --no-expensive --no-library
```

**Expected outcome**:
- Default scoped commands return only whitelisted canonical sources plus entities from declared `refs:` JSONs, with zero out-of-scope canonical sources.
- `--full-library` surfaces out-of-scope canonical sources without overwriting the campaign's scoped catalog cache.

## 3. Scope-Guarded Single-File & Batch Ingest Smoke Check

```bash
# 1. Single-file guard refuses an excluded canonical book (exit 2, 0 writes)
cg fivetools_ingest /path/to/bestiary-mpmm.json --palace <PALACE> --campaign-dir <CAMPAIGN> --dry-run

# 2. Explicit override bypasses the guard cleanly
cg fivetools_ingest /path/to/bestiary-mpmm.json --palace <PALACE> --campaign-dir <CAMPAIGN> --full-library --dry-run

# 3. Campaign batch ingest preview over declared refs: (0 writes)
cg fivetools_ingest --from-refs --campaign-dir <CAMPAIGN> --palace <PALACE> --dry-run

# 4. Campaign batch ingest preview including an explicit in-scope canonical source
cg fivetools_ingest --from-refs --campaign-dir <CAMPAIGN> --palace <PALACE> --canonical-source OotA --dry-run
```

**Expected outcome**:
- Out-of-scope single-file ingest exits `2` with a message naming the excluded source and `--full-library`.
- `--from-refs --dry-run` reports every declared `refs:` file (and any explicitly selected in-scope `--canonical-source`) with zero writes, and refuses if an excluded source is passed to `--canonical-source`.

## 4. Fail-Loudly & Live-Reload Check

- Introduce a YAML syntax error or unknown source code in `<CAMPAIGN>/config/refs.yaml`:
  - `cg rpg_retriever "drow" --campaign-dir <CAMPAIGN>` exits non-zero with a clear diagnostic (never falls back to all sources).
  - In an active `mcp_server` session, `rpg_search("drow")` returns `"Error: invalid refs.yaml scope: ..."`.
- Fix `<CAMPAIGN>/config/refs.yaml` and update the whitelist:
  - The very next `rpg_search("drow")` call reflects the new scope without restarting `mcp_server`.
