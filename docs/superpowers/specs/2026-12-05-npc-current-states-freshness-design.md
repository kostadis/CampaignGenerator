# `#637` — Cross-Section Freshness, `Dead → Alive` Ordering, and `party.yaml` PC Authority for `NPC Current States`

**Date:** 2026-12-05  
**Issue:** `#637` (`P1`, `needs-design`)  
**Size:** Medium change / project-level design (approved 2026-12-05)

---

## Intent & Why

On the `stormgiants` ch 1–86 grounding build, `## NPC Current States` in `campaign_state` froze at early-chapter rows even when later chapters narrated deaths, captures, dismissals, or deals that the same draft's `## Completed Encounters & Quests` section captured correctly (11 stale rows out of 65 sampled, persisting across both Spark and Sonnet extractors). PCs (`Thistle`, `Orsik`) also leaked into NPC rows.

Root causes in the live code:
1. `pipelines/summary_native/state_sections.py:327-361` (`npc_status_table`) reads **only** `r.kept("status_row")` and appends `; later, status not stated:` only when a later `status_row` has `Unknown`. Meanwhile `pipelines/summary_native/annotate.py:45-53` places `"## NPC Current States"` in `SKIP_SECTIONS`, assuming the table handles later evidence itself. Any later death, imprisonment, deal, dismissal, or re-summoning narrated in `## Concluded`, `## Events`, or `## World [NPC]` without a fresh `## NPC Status` row is invisible to the table.
2. `state_sections.py:351` sorts `status_row` entries by `n.first_chapter` only, ignoring multi-chapter citations and scene-ID ordering within a chapter.
3. `state_sections.py:228-257` (`load_identity_with_npc_exclusions`) derives `pcs` from `players.yaml` (`[n for p in players.players for n in p.plays]`), ignoring both `config/party.yaml` AND `p.active`. That causes two opposite bugs: active PCs in `party.yaml` (missing from `players.yaml`) leak into NPC rows, while dropped/retired players' former PCs who became NPCs remain permanently excluded because `players.yaml` intentionally retains inactive players (`active: false`) for archived transcript speaker resolution.

---

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Keep `## NPC Current States` 100% deterministic, zero-LLM, and byte-identical across rebuilds from cached notes (Spec 033 FR-007..FR-010, `tests/test_summary_native_no_llm.py`).
  - Order NPC status transitions chronologically by `(max_chapter, max_scene_id)`, explicitly supporting **`Dead → Alive`** transitions (resurrection, re-summoning a dispelled summoned creature like Thuul or Bob, returning as a ghost/undead).
  - Surface later `concluded`, `world` (`[NPC]` subject or unambiguous mention), and `event` notes directly in the 5-column table's `Established` column (`; ⚠ later: ...`) and in full chronological detail in `npc_status_report.md` — working immediately on already-extracted corpora like `stormgiants` ch 1–86 without re-extracting.
  - Make `config/party.yaml` the **sole authority** for who is currently a PC (so active PCs are never listed as NPCs, and former PCs removed from `party.yaml` automatically become eligible as NPCs).
  - Reinforce `pipelines/summary_native/prompts/state.extract.system.md` so future extractions emit `## NPC Status` rows on every state change ("write twice") and handle `Dead → Alive` transitions explicitly.
- **Non-Goals:**
  - Adding an LLM call inside `state_sections.py` to rewrite or re-classify `Status` cells from later notes.
  - Fixing intra-chunk claim-support bugs (`#705` reported speech masking death, `#707` later scene within one chunk — tracked separately on `053-check-claim-support`).
  - Adding a 6th column to `## NPC Current States` (breaks `TABLE_WIDTH` invariance across Spec 039/040 delta baselines).
- **Anti-Goals:**
  - Regex-inferring `Alive` → `Dead` (or `Dead` → `Alive`) to silently mutate the `Status` cell from prose (violates Principles I & II; e.g., `"dispelled"` vs `"dead"`, `"believed dead"`, `"if X dies"`).
  - Making `Dead` sticky/terminal (breaks summoned creatures and resurrections).
  - Dual-location fallback probing between `party.yaml` and `players.yaml` for PC exclusion (violates Principle XIII).

---

## Approaches Considered

1. **Approach 2 — Deterministic flagging + targeted LLM status-refresh pass:** Rejected — breaks Spec 033's zero-LLM / byte-deterministic `npc_status_table` guarantee and introduces an LLM state-classification call requiring a new human checkpoint under Principle II.
2. **Approach 3 — Extraction-only fix (prompt + `check_chunk` omission warning):** Rejected — leaves existing cached extractions (e.g. `stormgiants` 86 chapters) broken unless fully re-extracted, and leaves `npc_status_table` blind whenever extraction still omits a row.
3. **Approach 1 — Deterministic cross-section `⚠ later` surfacing + `(max_chapter, max_scene_id)` ordering + `party.yaml` sole PC authority + prompt "write twice" (Picked):** Immediate fix on cached notes, zero LLM calls in `state_sections.py`, respects `Dead → Alive` and PC→NPC transitions, and improves future extractions upstream.

---

## Design Decisions

### 1. Chronological Position Helper (`(max_chapter, max_scene_id)`)

Add a pure deterministic helper in `pipelines/summary_native/state_sections.py` (or `notes.py`) computing a note's latest chronological position from `notes.cites(note.text)`:
- `max_chapter`: maximum valid chapter number cited in the note (fallback `note.first_chapter`).
- `max_scene_id`: within `max_chapter`, maximum numeric scene number `SS` from `NNN.SS` citations (`0` for non-scene section targets like `npcs`/`moment`, `999` for `end` / Session-End State so end-of-chapter state orders after scenes in that chapter).
- Order an NPC's `status_row` entries by `(max_chapter, max_scene_id)` (Python's stable sort preserves extraction order on ties).
- `Dead` is never sticky: `known = [n for n in ordered if n.status != "Unknown"]`; `kept = known[-1] if known else ordered[-1]`. A later `Alive` row (resurrection, re-summoning, ghost/undead return) always replaces an earlier `Dead` row, including within the same chapter.

### 2. Cross-Section `⚠ later` Surfacing (5 Columns Preserved)

Inside `npc_status_table(...)` (zero LLM calls, reusing `results`, `forms`, and `ambiguous` already passed in):
1. Build an unambiguous whole-word mention regex from `(forms, ambiguous)` matching the exact rules of `annotate.py:187-197` (length > 3, case-sensitive or exact registered forms, excluding any form in `ambiguous` or claimed by >1 entity; never fuzzy matching).
2. Index kept notes from `r.kept("concluded")`, `r.kept("world")` (`n.tag == "NPC"` subject match OR unambiguous mention), and `r.kept("event")` (unambiguous mention) by canonical NPC name, deduplicated by `(kind, text)`.
3. For each NPC table row, find all indexed later notes whose `(max_chapter, max_scene_id)` is **strictly greater** than `kept`'s `(max_chapter, max_scene_id)`.
4. **Chronological-first selection for the inline row marker:**
   - Sort later notes by `(max_chapter, max_scene_id, kind_priority)` where `kind_priority` breaks **same-scene ties only**: `event` (0) < `world` (1) < `concluded` (2), so `later_notes[-1]` is the chronologically latest note (preferring `concluded` > `world [NPC]` > `event` only when tied at the exact same chapter & scene).
   - Thus if Thuul is killed/dispelled in `concluded [ch 084 / 084.01]` and re-summoned in `event [ch 085 / 085.02]`, the table surfaces `085.02` rather than hiding it behind the older `concluded` bullet.
5. **Rendering in the `Established` column (keeps 5 columns intact):**
   ```markdown
   | NPC | Status | Last Known Location | Disposition toward Party | Established |
   |---|---|---|---|---|
   | Thuul | Alive | Yartar | Friendly | [ch 080 / 080.03]; ⚠ later: The party defeats the hybrid with Thuul dead [ch 084 / 084.01] |
   ```
   Strip leading `- ` and `[NPC] ` tag from the bullet text, escape any `|` via `_cell()`, keep the note text verbatim (never rewriting or mutating the `Status` column).
6. **Full chronological trail in `npc_status_report.md`:**
   Add a `## Rows with later notes (<N>)` section listing each flagged canonical NPC, its table `Status` + `Established` citation, and **all** later notes in chronological order (e.g., showing both `084.01` dispelled/"dead" and `085.02` re-summoned) so the GM can review contradictions or fix wording like `"dead"` vs `"dispelled"` at source.

### 3. `config/party.yaml` as Sole PC-Exclusion Authority (Supports PC → NPC)

- `config/party.yaml` is the **sole authority** for who is currently a PC (excluded from `## NPC Current States` and from `annotate.py`'s `PC_IN_NPC` removal).
- `players.yaml` stays purely for speaker attribution (where departed players remain with `active: false` and historical `plays:` entries forever).
- Update `load_identity_with_npc_exclusions` / `load_identity` in `state_sections.py` (and callers in `synth.py` and `annotate.py`) to load `pcs` from `party_path` (`config/party.yaml` character names, plus any registry aliases mapping to those names via `forms` — and per-character aliases once `#722` lands).
- When a player drops out or retires a character and that PC becomes an NPC: removing the character from `config/party.yaml` immediately makes them eligible for `## NPC Current States` (while `players.yaml` keeps their historical transcript mapping untouched).
- If `party_path` is absent / not found, `pcs = set()` and `npc_status_report.md` explicitly records a note (`"No config/party.yaml loaded — PC exclusion skipped"`) so the state is discoverable (Principle VIII), with no silent fallback probe to `players.yaml` (Principle XIII).
- *Note on freshness keys (`synth.py` / `freshness.py`):* Ensure `party.yaml` SHA-256 is included in `campaign_state` / `world_state` freshness checks (or checked via existing support/identity inputs) so editing `party.yaml` (e.g. promoting a former PC to NPC) invalidates stale drafts cleanly.

### 4. Extraction Prompt Update (`pipelines/summary_native/prompts/state.extract.system.md`)

Under `## NPC Status` (lines 23–26), add two concise rules:
- **State changes write twice:** Any NPC who dies, is captured/imprisoned, is dismissed/departs, changes location, or shifts alliance/disposition in `## Events` or `## Concluded` must also receive a `## NPC Status` row reflecting their end-of-chunk state.
- **`Dead → Alive` transitions are valid:** Resurrection, re-summoning a dispelled/summoned creature, or returning as a ghost/undead supersedes an earlier death; report the NPC's state at the end of the chunk (and distinguish dispelling a summoned creature from permanent death when the text does).

---

## Constitution Check (All 13 Principles)

- **I. Disk is Truth:** Pass — all notes, `party.yaml`, and `entity_registry.yaml` read directly from disk; zero heuristic mutation of `Status`.
- **II. Human Checkpoint:** Pass — zero LLM calls in `state_sections.py`; contradictions surfaced via `⚠ later` and `npc_status_report.md` for GM review/source edits.
- **III. Retrieval/Render Separated:** N/A (deterministic table builder).
- **IV. Verbatim is Sacred:** Pass — later notes quoted verbatim with original citations; no paraphrase or invention.
- **V. One Seam per Boundary:** Pass — uses existing `campaignlib.party_config` and `campaignlib.registry`.
- **VI, IX, XI (CLI Engine / File Interchange / UI Parity):** Pass — `summary_native synth` is the single engine used by both CLI and `/grounding/summary-native` UI; `npc_status_report.md` and `campaign_state.draft.md` are plain files on disk.
- **VII. Extract Once, Synthesize Deliberately:** Pass — operates on cached checked notes without forcing re-extraction; prompt tweak improves future extractions.
- **VIII. State is Discoverable:** Pass — `⚠ later` inline in `Established`, full chronological list in `npc_status_report.md`, and explicit report line when `party.yaml` is absent.
- **X. Selection is Explicit:** N/A.
- **XII. One Spelling / One Authority:** Pass — `config/party.yaml` is the single authority for current PCs; `config/players.yaml` owns speaker attribution.
- **XIII. Breaking State Changes Migrate Out of Band (No Dual-Location Probe):** Pass — removes dual-authority ambiguity between `players.yaml` and `party.yaml` with no silent fallback probe; existing campaigns already have `config/party.yaml` (required by `party` doc synthesis); fixtures/tests that previously passed only `players.yaml` to `load_identity` are updated explicitly in the same PR.

---

## Left to the Builder

- Verify whether `freshness.check_notes_fresh` or `synth.py` run records need `party_sha256` alongside `registry_sha256` for `campaign_state`/`world_state` invalidation when a PC is removed from `party.yaml`.
- Verify all callers of `state_sections.load_identity` and `state_sections.load_identity_with_npc_exclusions` (including `annotate.py`, `party_notes.py`, and tests) so none silently drop PC exclusion.
- Add regression tests covering: (a) stale `Alive` row with later `concluded` death surfaces `; ⚠ later:` in `Established` and in `npc_status_report.md`, preserving 5 columns; (b) `Dead` in `084.01` followed by `Alive` / re-summoned in `084.05` or `085.02` picks the later `Alive` status (and when only in `event`, surfaces `085.02` ahead of `084.01` `concluded`); (c) PC in `party.yaml` is dropped from NPC table; (d) former PC removed from `party.yaml` (while still listed in `players.yaml` with `active: false` or historical `plays:`) **is kept** in `## NPC Current States`.
