# `#370` — Make `.knobs.json` a Single-Writer, Content-Bound Run Record

**Date:** 2026-12-05  
**Issue:** `#370` (`P1`, `needs-design`)  
**Size:** Small change (short design — approved 2026-12-05)

---

## Intent & Why

`session_doc_scene_NN_<slug>.knobs.json` is the per-scene narration provenance sidecar consumed by three places:
1. `sd_review status` / `session_doc/review/status.py` (gap-marking readiness gate)
2. `/workflow/editor/review` (`frontend/src/views/session/ReviewAssemble.vue` via `server/routers/scene_editor.py`)
3. The `voice-critic` skill (`~/.gemini/config/skills/voice-critic/SKILL.md`)

`#454` moved identity writing into `session_doc/sd_narrate.py` (`_write_render_record`), but three defects remain:
- **Key Split-Brain:** `sd_narrate.py` writes `narration_genre_sha256` (no line count); `scene_editor.py` writes `narration_genre_sha` + `narration_genre_lines`; `ReviewAssemble.vue` only reads `narration_genre_sha`, so CLI-rendered and UI-rendered scenes using the exact same rulebook appear to diverge.
- **Two-Writer Clobbering:** `scene_editor.py`'s `api_narrate` and `api_narrate_bundle` still merge the entire `_narrate_knobs_snapshot(cfg)` over the CLI record, overwriting CLI-owned identity fields.
- **No Staleness Binding:** Neither writer records `narration_sha256` or `rendered_at`; write failures leave an older sidecar on disk; consumers trust any sidecar unconditionally.

---

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Single writer (`sd_narrate.py`) owns `.knobs.json` end-to-end for both CLI and UI renders.
  - One spelling for genre identity (`narration_genre_sha256` + `narration_genre_lines`).
  - Content-addressed freshness binding (`narration_sha256` + `rendered_at`) with atomic writes and stale-unlink on failure.
  - Explicit freshness state (`fresh` | `stale` | `legacy` | `absent`) surfaced across CLI, UI, and `voice-critic`.
- **Non-Goals:**
  - Migrating or rewriting historical `.knobs.json` files from past sessions (cannot retroactively prove `narration_sha256`).
  - Changing `.cg/activity.jsonl` (`_record_activity` in `scene_editor.py` stays as server activity log).
- **Anti-Goals:**
  - Keeping dual keys (`narration_genre_sha` and `narration_genre_sha256`) or dual-key fallback probes.
  - Using filesystem `mtime` to certify a sidecar as fresh.
  - Silently collapsing a `stale` sidecar into `None` so it looks identical to `absent`.

---

## Approaches Considered

1. **Delete `.knobs.json` on CLI runs** — rejected: destroys the provenance `#454` already wired for `sd_review` and `voice-critic`.
2. **Split ownership (CLI writes identity, server merges outcome-only)** — rejected on Constitutional Principle VI audit: `sd_narrate.py` already computes bundle `exchange_count`, `written`/`missing`/`rejected`, `mode`, and receives backend/effort flags. Keeping a second writer in `scene_editor.py` preserves an unnecessary Split-Brain.
3. **Single writer in `sd_narrate.py` + content-bound reader (Picked)** — deletes `_write_knobs_sidecar` from `scene_editor.py`, unifies schema on `narration_genre_sha256` + `narration_genre_lines`, stamps `narration_sha256` + `rendered_at`, and exposes explicit freshness state through a shared reader.

---

## Design Decisions

1. **Single Writer (`session_doc/sd_narrate.py`):**
   - `_write_render_record` writes `.knobs.json` atomically (`atomic_write_text`) immediately after writing the `.md` output, for both single-scene and bundle runs.
   - Schema fields:
     - Identity: `model`, `backend`, `prose_mode`, `gap_marking`, `reflections`, `narrate_tokens`, `narration_genre_file`, `narration_genre_sha256` (`"sha256:<64-hex>"` or `None`), `narration_genre_lines` (`int` or `None`), optional `gap_contract` + `gap_contract_sha256`, optional `claude_code_effort` + `claude_code_thinking` when `backend == "claude-code"`.
     - Run metadata: `mode` (`"single"` | `"bundle"`), and for bundle runs: `provider_batch`, `bundle_ceiling`, `requested_count`, `exchange_count`, `written_count`, `missing_count`, `rejected_count`, `status`.
     - Freshness binding: `rendered_at` (UTC ISO-8601), `narration_sha256` (`"sha256:<64-hex>"` of the written `.md` bytes).
   - If writing `.knobs.json` fails, best-effort `unlink()` any pre-existing sidecar so a stale record cannot survive beside a fresh `.md`.
   - Delete `_write_knobs_sidecar` from `server/routers/scene_editor.py` (keep `_record_activity` for `.cg/activity.jsonl`).

2. **Shared Reader & Freshness State (`session_doc/render_record.py` or `sd_narrate.py`):**
   - `read_render_record(narration_path: Path) -> RenderRecordStatus`:
     - `absent`: no `.knobs.json` file exists.
     - `stale`: `.knobs.json` has `narration_sha256` and it does not equal `"sha256:" + sha256(narration_path.read_bytes())`, or JSON is unreadable.
     - `legacy`: `.knobs.json` is valid JSON but lacks `narration_sha256` (pre-`#370` receipt; never certified fresh via `mtime`).
     - `fresh`: `narration_sha256` matches `.md` bytes on disk.
   - No dual-key fallback probe for `narration_genre_sha`.

3. **Consumers:**
   - `session_doc/review/status.py` (`_gap_marked`) & `sd_review.py`: trust `gap_marking` only when status is `fresh` (or `legacy` with explicit `gap_marking` key — never `stale`); surface a visible stale-sidecar warning in `sd_review status` when `stale`.
   - `server/routers/scene_editor.py` (`api_scene_roster`) & `frontend/src/views/session/ReviewAssemble.vue`: expose `knobs_status` (`fresh` | `stale` | `legacy` | `absent`); read `narration_genre_sha256` + `narration_genre_lines`; display a visible `stale` / `legacy` indicator when not `fresh` and exclude `stale` records from the "consistent rulebook" rollup.
   - `~/.gemini/config/skills/voice-critic/SKILL.md`: verify `narration_sha256` against the scene `.md`; treat `stale` as not established for the current render and fall back to config with an explicit note.

---

## Constitution Check (All 13 Principles)

- **I. Disk is Truth:** Pass — freshness proven by content `narration_sha256`, never filesystem `mtime`.
- **II. Human Checkpoint:** Pass — deterministic metadata only, no LLM calls.
- **III. Retrieval/Render Separated:** N/A.
- **IV. Verbatim is Sacred:** Pass — narration text untouched.
- **V. One Seam per Boundary:** Pass — no external API boundary touched.
- **VI. CLI is the Engine, UI is a Face:** Pass — `sd_narrate` is sole writer; `_write_knobs_sidecar` removed from FastAPI router.
- **VII. Extract Once, Synthesize Deliberately:** N/A.
- **VIII. State is Discoverable:** Pass — `fresh` / `stale` / `legacy` / `absent` surfaced visibly in CLI and UI.
- **IX. UI Mechanizes; Files are Interchange:** Pass — CLI and UI produce byte-identical `.knobs.json` files.
- **X. Selection is Explicit:** N/A.
- **XI. Parity is Bidirectional:** Pass — both CLI (`sd_review`) and UI (`ReviewAssemble.vue`) read and display the same freshness status.
- **XII. One Spelling per Option:** Pass — retires `narration_genre_sha` everywhere in favor of `narration_genre_sha256`.
- **XIII. Breaking State Changes Migrate Out of Band:** Pass — no dual-key probe, no lazy in-place upgrade; historical receipts lacking `narration_sha256` are surfaced explicitly as `legacy`.

---

## Left to the Builder

- Exact helper module location (`session_doc/render_record.py` vs inside `session_doc/sd_narrate.py`).
- Exact UI chip styling for `stale` / `legacy` in `ReviewAssemble.vue`.
- Updating `tests/test_render_record.py`, `tests/test_editor_config_genre_multiline.py`, `tests/test_editor_service_integration.py`, and `tests/test_review_status.py`.
