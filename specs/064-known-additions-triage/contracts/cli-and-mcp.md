# CLI & MCP Interface Contracts: Known-Additions Registry Triage

**Feature**: `064-known-additions-triage` | **Date**: 2026-12-15 | **Spec**: [spec.md](./spec.md)

## 1. Existing CLI Command (Extended Input): `registry triage-candidates`

**Invocation (unchanged — zero new flags):**
```bash
registry triage-candidates <campaign_dir> [--out PATH] [--bible PATH] [--min-len N] [--min-count N] [--source auto|ensemble|summary-native]
```

**Behavioral Contract:**
- Reads `<campaign_dir>/notes/vtt_known_additions.md` when present, across all `--source` modes.
- Adds `"notes/vtt_known_additions.md"` to top-level `generated_from` iff at least one bold bullet entry is parsed from the file.
- Suppresses any term whose `norm_subject` matches a `vtt_only` entry in `notes/vtt_known_additions.md` across **all** candidate sources (both known-additions and session outputs), unless that known-additions entry contradicts a glossary wrong-form.
- Emits stale glossary wrong-forms found in `notes/vtt_known_additions.md` with:
  ```json
  {
    "surface": "Callan Strongbench",
    "norm": "callanstrongbench",
    "count": 1,
    "sources": ["notes/vtt_known_additions.md:12"],
    "near_miss": {"name": "Kalan Strongbranch", "ratio": 0.889},
    "kind": "fix_at_source",
    "glossary_canonical": "Kalan Strongbranch",
    "glossary_source": "notes/vtt_transcription_corrections.md:45"
  }
  ```
  regardless of `--min-count` or whether `Kalan Strongbranch` is already registered.
- Strictly read-only: never modifies `notes/vtt_known_additions.md`, `notes/vtt_transcription_corrections.md`, or `docs/entity_registry.yaml`.

**MCP Surface (unchanged signature, inherits updated payload):**
- `registry_triage_candidates_tool(bible=None, min_len=None, min_count=None)` in `entity_registry/registry_mcp.py`.

---

## 2. New CLI Subcommand: `registry mark-vtt-only`

**Invocation:**
```bash
registry mark-vtt-only <campaign_dir> <name> [<name> ...]
```

**Locking:** Runs under `_campaign_locked(exclusive=True)` (same as `mark-not-entity`, `mark-distinct`, `mark-rejected`).

**Arguments:**
- `campaign_dir`: Path to campaign root directory.
- `names`: One or more surface names (`nargs="+"`) to mark VTT-only in `<campaign_dir>/notes/vtt_known_additions.md`.

**Exit Codes & Outcomes:**
- **`0` (success):**
  - Every requested name matched at least one bold bullet entry in `notes/vtt_known_additions.md` and none matched a glossary wrong-form.
  - Each matched bullet line not already `vtt_only` (inline `[vtt-only]` or inside `## VTT-only`) has ` [vtt-only]` appended atomically; all other lines and line endings are preserved verbatim.
  - Already-marked entries are left untouched (idempotent; no duplicate `[vtt-only]` tag; no unnecessary file rewrite when nothing changed).
  - `docs/entity_registry.yaml` is never read or written.
  - Prints human-readable confirmation to `stdout` listing marked and/or already-marked names and the target path.
- **`1` (refusal / error — zero files modified):**
  - `notes/vtt_known_additions.md` does not exist.
  - Any requested name is blank or matches no bold bullet entry in `notes/vtt_known_additions.md` (all-or-nothing validation: if 1 of 3 requested names is missing, none are modified).
  - Any requested name matches a wrong-form in `notes/vtt_transcription_corrections.md` (error message names the glossary canonical form and line and instructs the GM to remove the stale entry instead).
  - Prints clear error message to `stderr`.

---

## 3. New MCP Tool: `registry_mark_vtt_only_tool`

**Wrapper function (`entity_registry/registry_mcp.py`):**
```python
def registry_mark_vtt_only(campaign_dir: Path, names: list[str]) -> str
```
Delegates to `_run_main(["mark-vtt-only", str(campaign_dir), *names])` and formats via `_format(...)`.

**Registered MCP tool (`build_server`):**
```python
@mcp.tool()
def registry_mark_vtt_only_tool(names: list[str]) -> str
```
- Docstring states clearly that it is an explicit GM ruling action (only call after GM confirmation) that marks entries `[vtt-only]` inside `notes/vtt_known_additions.md` without modifying `docs/entity_registry.yaml`.

---

## 4. Library Parser Contract: `entity_registry/resolve.py:parse_known_additions`

```python
def parse_known_additions(path: Path) -> list[dict]
```
- Backward-compatible return shape: each dict contains `names`, `note`, `line`, `evidence`, plus additive `vtt_only: bool`.
- `resolve_name()` Tier 5 (`_t5_known_additions`) and `canonical_catalog()` continue returning all parsed entries (including `vtt_only=True`) so VTT-only terms remain active known vocabulary for name lookup and transcript cleanup.
