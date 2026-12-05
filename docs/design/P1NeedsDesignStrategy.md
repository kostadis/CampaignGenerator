# P1 `needs-design` Bug Triage & Fix Strategy

**Date:** 2026-12-05  
**Codebase snapshot:** `main` @ `6b081e4` (`HEAD` @ `7f0394f`), indexed in `codebase-memory-mcp` (`home-kostadis-src-CampaignGenerator`: 59,501 nodes / 238,538 edges)  
**Scope:** All 6 open GitHub issues labeled both `P1` and `needs-design`: `#370`, `#598`, `#597`, `#613`, `#637`, `#344`.

> **Key finding from live code inspection:** Three of the six issues have already partially landed or been superseded in `summary_native` (`#370`, `#598`, `#344`). Verify current code state below before scoping work.

---

## Executive Triage & Recommended Execution Order

| Tier | Issue | Current Code Status | Core Design Decision |
|---|---|---|---|
| **1. Finish half-done cleanups** | **#370** (`knobs.json`) | CLI writer **already landed** (#454); schema Split-Brain + no freshness binding remain | Unify key names, stop server overwriting identity fields, bind sidecar to `narration_sha256` |
| | **#598** (worktree transfer) | Part 1 (review-store lookup) **already landed**; only Part 2 (unkeyed digest) remains | Store a canonical counter-record so worktrees cannot self-forge `binding-N.json` |
| **2. Delta / custody integrity** | **#597** (non-scene custody) | Open; 3 resolvers disagree on valid target vocabulary | Share one target parser (`notes.targets_of` + explicit policy on `entry`) across all 3 sites |
| | **#613** (rebase `reject`) | Open; `grounding check` uses snapshot, `claims select` hashes live disk | Narrow `reject` to uncited chapters (recommended) vs snapshot-backed claims reads |
| **3. Extraction / synthesis semantics** | **#637** (stale NPC table) | Open; `npc_status_table` ignores `concluded`/`event`/`world` notes & `party.yaml` | Deterministic `⚠ later` cross-section surface + `party.yaml` PC merge + extract "write twice" |
| | **#344** (`thread` subject) | `summary_native thread-propose` **already solves this**; bug is on legacy `ensemble` path | Retire `ensemble` thread harvest vs retrofit `thread-propose` grouping over `merged.json` |

---

## Tier 1 — Nearly Done Cleanups

### `#370` — `knobs.json` is not a run record

**What already landed since filing:**
- `session_doc/sd_narrate.py:127-166` (`_write_render_record`) now writes `.knobs.json` on both single-scene (`sd_narrate.py:1386`) and bundle (`sd_narrate.py:1556`) CLI renders (#454).
- `server/routers/scene_editor.py:419-455` (`_write_knobs_sidecar`) now merges into the CLI-written sidecar rather than being the sole writer.

**What is still broken:**
1. **Schema Split-Brain:** `sd_narrate.py:156` writes `narration_genre_sha256` (no line count), whereas `scene_editor.py:376-379` (`_narrate_knobs_snapshot`) writes `narration_genre_sha` and `narration_genre_lines`. Worse, `scene_editor.py:2303-2319` and `scene_editor.py:2393-2398` merge the full server config snapshot *over* the CLI record in `_done()`, letting server config overwrite CLI-owned identity fields.
2. **No staleness binding:** Neither writer records `rendered_at` or the SHA-256 of the `.md` artifact written. Both wrap writes in `except Exception: pass`, so a failed write leaves an older `.knobs.json` on disk beside a newer `.md`.
3. **Consumer freshness gap:** `voice-critic/SKILL.md:68` still instructs preferring `.knobs.json` over config without verifying that the sidecar matches the `.md` beside it.

**Proposed fix strategy:**
1. **Single schema & single owner of identity fields:**
   - Standardize on `narration_genre_sha256` + `narration_genre_lines` in one shared helper (migrate-and-delete `narration_genre_sha`; update `scene_editor.py` and tests).
   - Restrict `scene_editor.py:_write_knobs_sidecar` to merge **outcome-only** keys (`status`, `mode`, `exchange_count`, `written_count`, `missing_count`, `rejected_count`, `provider_batch`, `bundle_ceiling`, `requested_count`), never identity/config keys.
2. **Bind sidecar to artifact bytes:**
   - Stamp `rendered_at` (UTC ISO-8601) and `narration_sha256` (SHA-256 of the exact `.md` bytes just written) inside `_write_render_record`.
   - Write atomically (`atomic_write_text`); if writing fails, best-effort `unlink()` any existing sidecar so a stale record never survives.
3. **Consumer freshness check:**
   - Update `_read_knobs_sidecar` (`scene_editor.py:2755-2765`), `session_doc/sd_review.py:185`, `session_doc/review/status.py:59-76`, and `voice-critic/SKILL.md` to verify `narration_sha256 == sha256(md)` (falling back to sidecar mtime ≥ `.md` mtime for legacy sidecars lacking `narration_sha256`). Treat mismatched sidecars as stale/absent rather than trusting them over config.

---

### `#598` — Worktree transfer binding coverage & unkeyed digest

**What already landed since filing:**
- **Part 1 is fixed.** `pipelines/summary_native/review/store.py:207-237` (`load_campaign_identity`) now delegates moved roots to `transfer.npc_review_identity(root)` → `transfer.bound_identity(root)`.
- `pipelines/summary_native/delta/cli_plan.py:65-74` (`campaign_identity`) delegates directly to `load_campaign_identity(root)`.
- `tests/test_delta_transfer.py:168` (`test_bound_worktree_can_handoff_and_read_native_review`) already covers worktree handoff and native review.

**What is still broken:**
- **Part 2 remains open:** In `pipelines/summary_native/delta/transfer.py:129-186`, `record_sha256` is an unkeyed SHA-256 over the JSON body (`_record_digest`). Because `bound_identity()` only checks that `worktree`'s `campaign.json` matches `canonical`'s `campaign.json` and that `record_sha256 == _record_digest(rec)`, any unbound copy of the canonical repo can edit `worktree_root` and recompute `record_sha256` to self-authorize without ever running `delta transfer bind` against the canonical root.

**Proposed fix strategy:**
1. **Canonical counter-record:** During `transfer.bind(canonical_dir, worktree_dir)`, write a matching counter-record in the canonical checkout (e.g. `<canonical>/docs/summaries/delta/transfer/authorized/<worktree_hash>.json` storing `worktree_root`, `identity_sha256`, and `record_sha256`).
2. **Cross-check on verification:** In `bound_identity(worktree_dir)`, verify not only `verify(canonical, worktree)` but also that the canonical root holds a matching counter-record for `(worktree_root, identity_sha256, record_sha256)`.
3. **Preserve offline fallback:** Keep `npc_review_identity()`'s offline fallback to the designated remote publication branch (`transfer.py:199-213`) intact.
4. **Open design decision:** Confirm whether `transfer bind` may write an untracked/gitignored counter-record inside the canonical root (currently `transfer bind` treats canonical as read-only).

---

## Tier 2 — Delta & Source Custody Integrity (Spec 039 / 040)

### `#597` — Grounding custody resolver accepts any non-scene citation whose chapter is held

**Root cause (three-way vocabulary mismatch):**
1. **Full-mode authoritative parser (`pipelines/summary_native/notes.py:79-85` + `schema.py:190-206`):** `notes.targets_of(text)` extracts `### NNN.SS` scene headings plus only the `## <Section>` keys actually present in that chapter (`moment`, `npcs`, `locations`, `items`, `spells`, `abilities`, `end`, normalized via `HEADING_KEYS`). NPC dossiers (`schema.py:130`) also use `entry` and `moment`.
2. **Delta new sources (`pipelines/summary_native/delta/grounding_check.py:123-129`, `new_targets_for_sources`):** Unconditionally grants `(chapter, "entry")` and `(chapter, "moment")` plus `^#{2,4}\s+\d{3}\.\d{2}`, without verifying that `## Memorable Moments` exists and omitting `npcs`, `locations`, `items`, `spells`, `abilities`, and `end`.
3. **Delta inherited custody (`pipelines/summary_native/delta/baseline.py:553-577`, `custody_resolver_for_generation`) and rebase rejected custody (`pipelines/summary_native/delta/rebase.py:751-770`, `rejected_custody_resolver`):** Only check `_SCENE_ENTRY` — and via raw substring check (`entry.encode("utf-8") not in data`) instead of heading match. Any non-scene target (`[ch 001 / forge]`, `[ch 001 / no-such-target]`, `[ch 001 / spells]` when no `## Spells` exists) silently resolves as long as chapter 1 is held.

**Proposed fix strategy:**
1. **Audit existing published baselines (read-only) first:** Scan published grounding bundles across campaigns to see every non-scene target actually emitted in the wild (in particular whether `[ch NNN / entry]` appears in grounding docs).
2. **One shared deterministic target resolver (Principle XII):** Extract a shared helper (e.g., `notes.target_exists(text: str, chapter: int, entry: str, *, allow_entry: bool = ...)`) built on `notes.targets_of` + `notes.HEADING_KEYS`:
   - Scene IDs (`NNN.SS`): require chapter prefix `== NNN` AND an actual `### NNN.SS` heading (no raw byte substring check).
   - Section targets: must normalize via `HEADING_KEYS` to a `SECTION_TARGETS` key whose `##` heading actually exists in the chapter bytes.
   - `"entry"`: allow only if the baseline audit confirms grounding docs legitimately use it; reject all arbitrary/unknown target strings as `CITATION_CUSTODY`.
3. **Wire everywhere:** Use this single helper in `baseline.py:custody_resolver_for_generation`, `rebase.py:rejected_custody_resolver`, and `grounding_check.py:new_targets_for_sources`.

---

### `#613` — Rebase `reject` cannot reach `apply` while baseline lines cite the rejected chapter

**Root cause:**
- `delta grounding check` wraps the baseline resolver in `rejected_custody_resolver()` (`pipelines/summary_native/delta/rebase.py:751-770`), which resolves rejected chapters against `docs/summaries/delta/custody/objects/<sha256>`.
- After staging, `pipelines/summary_native/claims/selection.py:35-53` (`delta_inherited_custody`) does not wrap rejected chapters, and `selection.py:124-127` (`_discovered_rows`) unconditionally hashes the **live file on disk** at the old pin's path, raising `CLAIMS_SOURCE_STALE`.

**Design options (see `specs/040-source-custody-rebase/research.md` R5):**
- **Option A — Narrow `reject` to uncited chapters (Recommended):**
  - In `check_rulings()` (`delta rebase decide`), refuse `reject` up front if any baseline document line cites that chapter, listing the citing lines and instructing the GM to `hold`/`adopt-with-repairs` or revert the summary file on disk.
  - *Rationale:* Prevents a persistent Split-Brain between authored summaries on disk and published grounding custody. Even if Option B published this rebase against archived bytes in `custody/objects/<sha>`, the live summary on disk would still disagree with the retained pin and immediately trip `CLAIMS_SOURCE_STALE` on the very next delta.
- **Option B — Snapshot-backed claims custody (only if staggered multi-session rebases on dirty summaries are required):**
  - Record `rejected_sources` in `RebaseBlock`, wire `delta_inherited_custody` + `_discovered_rows` to verify rejected chapters against `custody/objects/<sha>` with an explicit `custody_snapshot_read` receipt marker, AND define how subsequent deltas handle the still-dirty file on disk.

---

## Tier 3 — Extraction & Synthesis Semantics

### `#637` — `NPC Current States` freezes at an early chapter and contradicts `Completed`

**Root cause:**
1. `pipelines/summary_native/state_sections.py:269-361` (`npc_status_table`) **only** reads `r.kept("status_row")`, keeps `known[-1]`, and appends `; later, status not stated:` only if a later `status_row` has `Unknown`.
2. `pipelines/summary_native/annotate.py:45-53` places `"## NPC Current States"` in `SKIP_SECTIONS`, assuming the table already handles later evidence. Consequently, any later death, imprisonment, dismissal, or deal narrated in `## Concluded`, `## Events`, or `## World [NPC]` without a fresh `## NPC Status` row is invisible to the table.
3. `state_sections.py:351` sorts rows by `n.first_chapter` only, without scene-id tie-breaking within a chapter.
4. `state_sections.py:228-257` (`load_identity_with_npc_exclusions`) loads `pcs` exclusively from `players.yaml`, ignoring `config/party.yaml` — allowing PCs (e.g., Thistle, Orsik) to leak into NPC rows when `players.yaml` is missing or omits a name/alias.

**Proposed fix strategy (deterministic-first, zero heuristic status inference):**
1. **Cross-section freshness surface in `npc_status_table()`:**
   - Do **not** regex-infer `Dead`/`Imprisoned` to mutate the `Status` cell automatically (state transitions are precision decisions).
   - Build the same exact canonical/alias whole-word mention index used by `annotate.py:132-137` over kept `concluded`, `world [NPC]`, and `event` notes.
   - For any NPC whose `kept` status row precedes a kept `concluded`, `world [NPC]`, or `event` note mentioning that canonical NPC (strictly later chapter, or later scene within the same chapter):
     - Append an explicit `; ⚠ later: <verbatim note> [cite]` marker inside the existing 5-column row (preserving `TABLE_WIDTH` compatibility with delta baselines).
     - Add a dedicated **"Rows with later contradicting/subsequent notes"** section to `npc_status_report.md` so the GM can review all flagged rows in one place.
   - Sort `status_row` entries by `(first_chapter, scene_id)` rather than `first_chapter` alone.
2. **Unify PC exclusion:** Merge character names (and aliases once `#722` lands) from `config/party.yaml` into `pcs` alongside `config/players.yaml` inside `load_identity_with_npc_exclusions()`.
3. **Extraction prompt reinforcement (secondary):** Add the "state changes write twice" rule to `pipelines/summary_native/prompts/state.extract.system.md:23-26`: any NPC killed, captured, dismissed, departed, or shifted in disposition/location in `## Events` or `## Concluded` must also emit a `## NPC Status` row.
4. **Coordination with `053-check-claim-support`:** Open P1 bugs `#705` (reported speech masking death in same sentence) and `#707` (end-of-chunk status ignoring later scene in same chunk) are the *intra-chunk* halves of this invariant; `#637` closes the *cross-chunk / cross-section* half.

---

### `#344` — `thread` lens `subject` does double duty (986 candidates from 62 chapters)

**Architectural context:**
- The `summary_native` pipeline **already solved this problem** in `pipelines/summary_native/thread_propose.py` (`thread_attach` exact match → batched LLM grouping proposals → deterministic `thread_check` → GM ratification on `/grounding/threads`; documented in `docs/core/architecture.md:318-323`).
- `#344` targets the older `pipelines/ensemble/extract_facts.py` (`campaignlib/resources/agents/extract_facts.md:60`) → `merged.json` → `pipelines/grounding/thread_registry.py:122-149` (`harvest()`/`propose()`) pipeline.

**Proposed fix strategy (depends on lifecycle decision):**
- **Path A — Retire `ensemble` thread harvest (Recommended if `summary_native` is now the active grounding pipeline):**
  - Remove/deprecate `thread_registry propose --corpus` (migrate-and-delete per single-user no-back-compat) and close `#344` as superseded by `summary_native thread-propose`.
- **Path B — Keep `ensemble/extract_facts` active:**
  - Tighten `extract_facts.md`'s definition of `thread` to multi-scene unresolved obligations, mysteries, or pursuits (excluding single-scene tactical observations like `ajar third-floor door`).
  - Adapt the `summary_native thread-propose` pattern to run over unattached `merged.json` thread facts: exact-match against `thread_registry.yaml` first, then run a proposal-grouping pass whose verified group suggestions go to `/grounding/threads` for GM ratification (preserving FR-031's prohibition on silent similarity merging).

---

## Open Decisions to Serialize (One at a Time)

1. ~~**`#344`:** Is `ensemble/extract_facts` → `thread_registry propose --corpus` still active, or superseded by `summary_native thread-propose`?~~ **Decided (2026-12-05):** `summary_native` replaced it. Closed `#344` as superseded and filed `#723` (P2 tech-debt) to remove the legacy harvest CLI/route/UI surface.
2. ~~**`#370`:** Confirm migrating `narration_genre_sha` → `narration_genre_sha256` + `narration_sha256` artifact binding.~~ **Approved (2026-12-05):** Short design saved at `docs/superpowers/specs/2026-12-05-knobs-run-record-design.md` (single writer in `sd_narrate.py`, remove `_write_knobs_sidecar` from `scene_editor.py`, explicit `fresh`/`stale`/`legacy`/`absent` reader state, unified `narration_genre_sha256`).
3. ~~**`#598`:** Confirm writing a gitignored canonical counter-record under `<canonical>/docs/summaries/delta/transfer/authorized/`.~~ **Approved (2026-12-05):** Short design saved at `docs/superpowers/specs/2026-12-05-transfer-binding-counter-record-design.md` (canonical grant file under `<canonical>/docs/summaries/delta/transfer/grants/`, strict refusal on legacy worktree bindings asking to re-run `delta transfer bind`, no new CLI subcommands).
4. ~~**`#597`:** Confirm running a baseline audit on `[ch NNN / entry]` and unifying all three resolvers on `notes.targets_of`.~~ **Approved (2026-12-05):** Short design saved at `docs/superpowers/specs/2026-12-05-grounding-custody-targets-design.md` (shared `notes.chapter_target_exists` across `baseline.py`, `rebase.py`, `grounding_check.py`; read-only baseline audit on `entry`).
5. ~~**`#613`:** Choose Option A (refuse `reject` up front when baseline lines cite the chapter — recommended) vs Option B (snapshot-backed claims custody).~~ **Approved (2026-12-05):** Approach 1 short design saved at `docs/superpowers/specs/2026-12-05-rebase-reject-narrowing-design.md` (refuse `reject` early in `check_rulings()` when any baseline line cites that chapter, expose `baseline_citations_count` in `rebase show` & `SourceRebase.vue`, update howto).
6. ~~**`#637`:** Confirm keeping the 5-column NPC table with inline `⚠ later` notes + `npc_status_report.md` section (vs adding a 6th column).~~ **Approved (2026-12-05):** Full design saved at `docs/superpowers/specs/2026-12-05-npc-current-states-freshness-design.md` (scene-level `(max_chapter, max_scene_id)` ordering supporting `Dead → Alive`, chronological-first `⚠ later` in `Established` keeping 5 columns + full log in `npc_status_report.md`, `config/party.yaml` as sole PC-exclusion authority so former PCs can become NPCs, plus `state.extract.system.md` "write twice" + `Dead → Alive` rules). *(Note: `#724` was also prioritized, implemented, and merged in PR `#726`.)*
