# `#597` Unify Grounding Custody Citation Target Resolution Plan

**Goal:** Eliminate the three-way citation target mismatch across `baseline.py`, `rebase.py`, and `grounding_check.py` by unifying all delta/rebase grounding target resolution onto one shared `notes.chapter_target_exists` / `notes.targets_of` predicate.

**Spec:** `docs/superpowers/specs/2026-12-05-grounding-custody-targets-design.md`

**Baseline Audit Result:** Read-only scan across published grounding docs (`world_state.md`, `campaign_state.md`, `party.md`, `planning.md`) found zero `[ch NNN / entry]` citations, so `entry` is excluded from grounding targets (remains NPC-dossier-only).

## Files
- Modify: `pipelines/summary_native/notes.py` (add `normalize_target(raw_target)` and `chapter_target_exists(text, chapter, raw_target)`)
- Modify: `pipelines/summary_native/delta/baseline.py` (`custody_resolver_for_generation` uses `notes.chapter_target_exists`)
- Modify: `pipelines/summary_native/delta/rebase.py` (`rejected_custody_resolver` uses `notes.chapter_target_exists`)
- Modify: `pipelines/summary_native/delta/grounding_check.py` (`new_targets_for_sources`, `citations`, `check_citations` normalize through `notes.normalize_target` and use `notes.targets_of`)
- Modify: `tests/test_delta_grounding_e2e.py`, `tests/test_delta_grounding_edits.py` (add `#597` regression tests for `[ch 001 / no-such-target]`, non-heading scene substring rejection, missing section rejection, and heading-alias parity)
