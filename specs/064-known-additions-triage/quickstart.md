# Quickstart Validation Guide: Known-Additions Registry Triage

**Feature**: `064-known-additions-triage` | **Date**: 2026-12-15 | **Spec**: [spec.md](./spec.md)

## Prerequisites

- Python test environment (`~/.venv/bin/pytest`, installed editable against this repository)
- A temporary or sandbox campaign directory containing `docs/entity_registry.yaml`

## Validation Scenarios

### 1. Unpromoted Known Additions Surface in Triage Across All Modes (US1, US4)

1. Initialize a sandbox campaign (`registry init <dir>`) and create `notes/vtt_known_additions.md` containing:
   - Single bold bullet: `- **Philemon** — possible new NPC — 2026-07-08`
   - Slash-inside-bold bullet: `- **Whistlerites / Miloites** — cult names`
   - Separate bold spans: `- **Name A** / **Name B** — twin titles`
   - Escaped apostrophe: `- **Drow\'s Rest** — tavern`
   - Un-bolded note bullet (must be ignored): `- Remember to verify spelling — note`
2. Run `registry triage-candidates <dir>` (with summary-native evidence, ensemble `merged.json`, or no session outputs).
3. Verify:
   - `generated_from` includes `"notes/vtt_known_additions.md"`.
   - `Philemon`, `Whistlerites`, `Miloites`, `Name A`, `Name B`, and `Drow's Rest` all appear in `candidates` with `"notes/vtt_known_additions.md:<line>"` in `sources`.
   - The un-bolded note bullet does not appear.
   - `registry resolve <dir> "Whistlerites" --json` and `registry resolve <dir> "Drow's Rest" --json` resolve at Tier 5.

### 2. Marking an Entry VTT-Only Suppresses It Across All Triage Sources (US2)

1. Add a session output mentioning `Overbright` and include `- **Overbright** — Underdark slang` in `notes/vtt_known_additions.md`.
2. Run `registry mark-vtt-only <dir> "Overbright"`.
3. Verify:
   - The bullet in `notes/vtt_known_additions.md` now ends with `[vtt-only]`, and no other line changed.
   - `docs/entity_registry.yaml` is completely unchanged.
   - Running `registry mark-vtt-only <dir> "Overbright"` a second time exits 0 and does not duplicate `[vtt-only]`.
   - `registry triage-candidates <dir>` omits `Overbright` completely (even though it appears in the session output).
   - `registry resolve <dir> "Overbright" --json` still resolves `Overbright` at Tier 5.
4. Add a `## VTT-only` section containing `- **Surface Slang** — idiom` and confirm `triage-candidates` omits `Surface Slang` across all sources as well.

### 3. Stale Glossary Wrong-Form Flagged as `fix_at_source` (US3)

1. Add a row `| Callan Strongbench | **Kalan Strongbranch** |` to `notes/vtt_transcription_corrections.md`.
2. Add `- **Callan Strongbench** — ranger` to `notes/vtt_known_additions.md` (and optionally register `Kalan Strongbranch` in `docs/entity_registry.yaml`).
3. Run `registry triage-candidates <dir> --min-count 3`.
4. Verify:
   - `Callan Strongbench` appears with `"kind": "fix_at_source"`, `"glossary_canonical": "Kalan Strongbranch"`, `"glossary_source": "notes/vtt_transcription_corrections.md:<line>"`, and `"notes/vtt_known_additions.md:<line>"` in `sources`.
   - `registry mark-vtt-only <dir> "Callan Strongbench"` exits 1 with a refusal naming `Kalan Strongbranch` and leaves `notes/vtt_known_additions.md` untouched.

### 4. Automated Test Suite Verification

```bash
~/.venv/bin/pytest tests/test_resolve_name.py tests/test_triage_candidates.py tests/test_registry_summary_native_sources.py tests/test_registry_mcp.py tests/test_cg_cli.py -v
```

Expected: all tests pass with zero warnings/regressions on existing registry, MCP, and `cg` discovery contracts.
