# `#597` — Unify Grounding Custody Citation Target Resolution on `notes.targets_of`

**Date:** 2026-12-05  
**Issue:** `#597` (`P1`, `needs-design`)  
**Size:** Small change (short design — approved 2026-12-05)

---

## Intent & Why

Spec 039 (G3, FR-016, SC-009) requires inherited grounding citations to resolve against genuine baseline custody. Today, four places disagree on valid `[ch NNN / target]` targets:
- Full-mode (`pipelines/summary_native/notes.py:79-85` + `schema.py:190-206`) accepts `### NNN.SS` (with `NNN == chapter`) plus only the `schema.SECTION_TARGETS` keys whose `##` heading exists in that chapter (`moment`, `npcs`, `locations`, `items`, `spells`, `abilities`, `end`, normalized via `HEADING_KEYS`).
- `delta/grounding_check.py:123-129` (`new_targets_for_sources`) unconditionally grants `("entry", "moment")` + `^#{2,4}\s+\d{3}\.\d{2}`, omitting `npcs`/`locations`/`items`/`spells`/`abilities`/`end` and not verifying `## Memorable Moments` exists.
- `delta/baseline.py:553-577` (`custody_resolver_for_generation`) and `delta/rebase.py:751-770` (`rejected_custody_resolver`) only check `_SCENE_ENTRY` via raw substring search (`b"001.02" in data`), and unconditionally accept **any** non-scene target (`[ch 001 / forge]`, `[ch 001 / no-such-target]`) whenever that chapter is held.

---

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Single deterministic target-resolution predicate shared by full-mode and all delta/rebase grounding checks.
  - Block nonexistent non-scene targets (and mismatched/non-heading scene IDs) with `CITATION_CUSTODY` (inherited) or `CITATION_UNRESOLVED` (new sources).
- **Non-Goals:**
  - Changing NPC dossier citation grammar (`[ch NNN / entry]` in `schema.py:130` for dossiers remains separate).
  - Changing `rebase_impact.parse_entries` diff-span granularity for `###` subsections.
- **Anti-Goals:**
  - Raw byte substring matching for scene IDs (`entry.encode("utf-8") in data`).
  - Treating nonexistent citation targets as non-blocking `unexamined_scope` warnings (weakens Principle IV traceability).

---

## Approaches Considered

1. **Use `rebase_impact.parse_entries` across delta/rebase resolvers** — rejected: accepts `### <Entity Name>` headings that full-mode `notes.cite_problem()` rejects, creating a Principle XII vocabulary split between full-mode and delta.
2. **Report non-scene targets as non-blocking `unexamined_scope`** — rejected: allows fabricated targets past the blocking custody gate, weakening Principle IV (*Traceability is Universal*).
3. **Unify on `notes.targets_of` (Picked)** — extract one shared predicate in `notes.py` and call it from `baseline.py`, `rebase.py`, and `grounding_check.py`.

---

## Design Decisions

1. **Shared target predicate (`pipelines/summary_native/notes.py`):**
   - Add `chapter_target_exists(text: str, chapter: int, raw_target: str) -> bool` built directly on `targets_of(text)` and `HEADING_KEYS`:
     - Trim `raw_target`.
     - If it matches `^\d{3}\.\d{2}$`: require `int(target[:3]) == chapter` AND `target in targets_of(text)` (which checks `^### (\d{3}\.\d{2})\b`, killing the raw substring bug).
     - Otherwise: normalize via `HEADING_KEYS.get(target.casefold(), target)` and require that normalized key to be in `targets_of(text)` (meaning it is a recognized `schema.SECTION_TARGETS` key AND that `##` heading actually exists in `text`).
     - Any other string (e.g., `forge`, `no-such-target`, `spells` on a chapter without `## Spells`) returns `False`.
   - **`entry` policy:** Before implementation, run a read-only scan of published campaign grounding baselines; unless a real published grounding baseline legitimately contains `[ch NNN / entry]`, reject `entry` in grounding docs and update the synthetic delta test fixtures (`tests/test_delta_grounding_edits.py:19`, `tests/test_rebase_stale_message.py:22`) to use valid grounding targets.

2. **Wire into all three delta/rebase sites:**
   - `pipelines/summary_native/delta/baseline.py:custody_resolver_for_generation`: decode held chapter bytes (`utf-8`, `replace`) and check `notes.chapter_target_exists(text, chapter, entry)`; return `None` when `False`.
   - `pipelines/summary_native/delta/rebase.py:rejected_custody_resolver`: check `notes.chapter_target_exists(text, chapter, entry)` against the retained old snapshot bytes; return `None` when `False`.
   - `pipelines/summary_native/delta/grounding_check.py:new_targets_for_sources`: compute `{(chapter, t) for t in notes.targets_of(text)}` (and normalize citation targets in `citations()` / `check_citations()` via `HEADING_KEYS` so heading aliases like `[ch 001 / Memorable Moments]` and `[ch 001 / moment]` behave identically to full-mode).

---

## Constitution Check (All 13 Principles)

- **I. Disk is Truth:** Pass — verifies targets directly against actual headings in the chapter bytes on disk/custody snapshot.
- **II. Human Checkpoint:** Pass — deterministic code gate, zero LLM calls.
- **III. Retrieval/Render Separated:** N/A.
- **IV. Verbatim is Sacred (Traceability is Universal):** Pass — closes a traceability loophole where nonexistent targets passed custody.
- **V, VI, VII, IX, X, XI:** N/A / Pass — pure engine verification shared by CLI and UI routes.
- **VIII. State is Discoverable:** Pass — produces clear blocking `CITATION_CUSTODY` / `CITATION_UNRESOLVED` findings naming the bad target.
- **XII. One Spelling per Option / Vocabulary:** Pass — collapses three divergent target parsers onto one `notes.targets_of` vocabulary.
- **XIII. Breaking State Changes:** Pass — no on-disk state schema change; pre-implementation read-only baseline scan verifies no valid published baseline breaks unexpectedly.

---

## Left to the Builder

- Run read-only scan over published grounding baselines for `[ch NNN / entry]` before finalizing whether `entry` is rejected in grounding.
- Add the regression test from `#597` (`[ch 001 / no-such-target]` produces blocking `CITATION_CUSTODY`), plus tests for non-heading scene-id substring rejection, missing `## Spells` section rejection, and heading-alias parity (`[ch 001 / NPCs]` == `[ch 001 / npcs]`).
