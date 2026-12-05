# `#637` Cross-Section Freshness, `Dead -> Alive` Ordering & `party.yaml` PC Authority Plan

**Goal:** Eliminate stale `## NPC Current States` rows by ordering status transitions on `(max_chapter, max_scene_id)` (allowing `Dead -> Alive`), surfacing later `concluded`/`world`/`event` notes deterministically in `Established` (`; ⚠ later: ...`) and `npc_status_report.md` (preserving 5 columns, zero LLM), making `config/party.yaml` the sole PC-exclusion authority (supporting PC -> NPC), and reinforcing `state.extract.system.md`.

**Spec:** `docs/superpowers/specs/2026-12-05-npc-current-states-freshness-design.md`

## Files
- Modify: `pipelines/summary_native/state_sections.py`
  - Add `note_position(note)` returning `(max_chapter, max_scene_id)` (`end` -> `999`, other non-scene targets -> `0`).
  - Switch `load_identity` and `load_identity_with_npc_exclusions` from `players.yaml` (`load_players_config`) to `config/party.yaml` (`load_party_config`), with no fallback probe to `players.yaml`.
  - Update `npc_status_table`:
    - Sort `status_row` by `note_position` (`Dead` never sticky; `Dead -> Alive` works intra- and cross-chapter).
    - Index kept `concluded` (prio 2), `world` (`[NPC]` subject + unambiguous mention, prio 1), and `event` (unambiguous mention, prio 0) notes by canonical NPC using whole-word length > 3 matching (capitalized/canonical to avoid lowercase common-noun false positives), deduplicated by `(kind, text)`.
    - Select later notes strictly greater than `note_position(kept)`, ordered by `(pos, prio)`, append `; ⚠ later: <verbatim note>` to the `Established` cell (5 columns preserved), and emit `## Rows with later notes (N)` with full chronological trail in `npc_status_report.md`.
    - Accept `party_loaded: bool = True` and note explicitly in `npc_status_report.md` when `party.yaml` was not loaded.
- Modify: `pipelines/summary_native/synth.py`, `pipelines/summary_native/annotate.py`, `pipelines/summary_native/cli.py`, `pipelines/summary_native/audit.py`, `pipelines/summary_native/delta/managed_grounding.py`, `pipelines/summary_native/party_notes.py`
  - Resolve `party_path` (`<config_dir>/party.yaml`) for all docs in `synth.py` and `cli.py` (`annotate`), pass to `load_identity_with_npc_exclusions` / `load_evidence`, pass `party_loaded=party_path is not None` to `npc_status_table`, and record `"party_sha256"` in non-`party` run record inputs.
  - Keep `party_report.md`'s `"no party.yaml entry"` diagnostic working for `doc == "party"` by passing `players.yaml` plays only to `party_notes.attribute`.
- Modify: `pipelines/summary_native/promotion/manifest.py`, `pipelines/summary_native/review/documents.py`
  - Bind `"party_sha256"` when present in run-record `inputs` so editing `config/party.yaml` invalidates stale drafts cleanly.
- Modify: `pipelines/summary_native/prompts/state.extract.system.md`
  - Add "state changes write twice" and `Dead -> Alive` (resurrection / re-summoned dispelled creature) rules under `## NPC Status`.
- Add: `tests/fixtures/summary_native/state/config/party.yaml`
- Modify: `tests/test_summary_native_state_sections.py`, `tests/test_summary_native_annotate.py`, `tests/test_annotate_never_rewrites.py`, `tests/test_summary_native_review_registry_consumers.py`, `tests/test_summary_native_audit.py`
  - Update identity fixtures to `party.yaml` and add comprehensive `#637` regression tests.
