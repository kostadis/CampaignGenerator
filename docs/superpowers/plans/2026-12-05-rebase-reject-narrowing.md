# `#613` Narrow Rebase `reject` to Uncited Chapters & Refuse Early Plan

**Goal:** Refuse `delta rebase decide ... CH=reject` early when any line in the bound baseline bundle (`world_state`, `campaign_state`, `party`, `planning`, `canon_events_timeline.md`, `reference/**`) cites that chapter, surface `baseline_citations_count` in `rebase show` and `SourceRebase.vue`, and document the narrowed contract.

**Spec:** `docs/superpowers/specs/2026-12-05-rebase-reject-narrowing-design.md`

## Files
- Modify: `pipelines/summary_native/delta/rebase.py`
  - Add `_baseline_citations(state, chapters)` scanning `baseline_docs(state)` plus bound `canon_events_timeline.md` and `reference/**/*.md`.
  - In `check_rulings()`, refuse any `reject` chapter with >= 1 baseline citation with `REBASE_REJECTED_CITED_CHAPTER` (`EXIT_REFUSAL`), naming sample citing locations and both recovery paths (`adopt-with-repairs` with `hold`, or revert on disk).
  - Simplify `rejected_custody_resolver()` to return `None` for rejected chapters so newly introduced citations into a rejected chapter also fail early at `grounding check` (`CITATION_CUSTODY`).
  - Include `baseline_citations_count` on each source in `show()` and render it in `render_review()`.
- Modify: `frontend/src/views/grounding/SourceRebase.vue` & `frontend/src/views/grounding/SourceRebase.test.ts`
  - Disable `reject` radio and show inline hint when `s.baseline_citations_count > 0`.
- Modify: `docs/cli/source_custody_rebase_howto.md`
  - Update the `reject` row in step 6 to document the uncited-chapters-only contract and recovery options.
- Modify: `tests/test_rebase_us1.py`, `tests/test_rebase_review_fixes.py`
  - Add `#613` regression tests for: (a) rejecting a chapter cited by an affected line, (b) rejecting a chapter cited only by an unaffected baseline line, (c) rejecting an uncited chapter succeeding through `decide` -> `grounding check` -> `claims select` -> `apply`, and (d) `show` reporting `baseline_citations_count`.
