# `#370` Single-Writer, Content-Bound `.knobs.json` Run Record Plan

**Goal:** Make `session_doc/sd_narrate.py` the sole writer of `*.knobs.json`, unify the genre digest key on `narration_genre_sha256` + `narration_genre_lines`, bind every record to `narration_sha256` + `rendered_at`, and surface explicit `fresh` / `stale` / `legacy` / `absent` status across CLI and UI consumers.

**Spec:** `docs/superpowers/specs/2026-12-05-knobs-run-record-design.md`

## Files
- Create: `session_doc/render_record.py` (shared `write_render_record`, `read_render_record`, `RenderRecordStatus`, `digest_text`, `digest_bytes`, `sidecar_path`)
- Modify: `session_doc/sd_narrate.py` (delegate `_write_render_record` / `_digest` to `render_record.py`; pass `mode="single"` and bundle metadata on bundle renders)
- Modify: `server/routers/scene_editor.py` (delete `_write_knobs_sidecar` and its two call sites; rename `narration_genre_sha` → `narration_genre_sha256` in `_narrate_knobs_snapshot`; use `read_render_record` in `_read_knobs_sidecar` and expose `knobs_status` in `api_scene_roster`)
- Modify: `session_doc/review/status.py`, `session_doc/sd_review.py` (use `read_render_record`; expose `knobs_status`; surface `KNOBS STALE`)
- Modify: `frontend/src/views/session/ReviewAssemble.vue` (read `narration_genre_sha256`, display `knobs_status` chips for `stale` / `legacy`)
- Modify: `tests/test_render_record.py`, `tests/test_review_status.py`, `tests/test_editor_config_genre_multiline.py`, `tests/test_narrate_genre_file.py`, `tests/test_editor_service_integration.py`

## Tasks
- [x] Create `session_doc/render_record.py` with atomic write, stale-unlink on write failure, and `fresh`/`stale`/`legacy`/`absent` reader.
- [x] Wire `sd_narrate.py` single & bundle paths through `write_render_record`.
- [x] Remove `_write_knobs_sidecar` from `server/routers/scene_editor.py` and unify `narration_genre_sha256` + `knobs_status`.
- [x] Wire `session_doc/review/status.py`, `sd_review.py`, and `ReviewAssemble.vue`.
- [x] Update & expand tests and verify both Python (`pytest`) and frontend (`npm run build` / `vitest`).
