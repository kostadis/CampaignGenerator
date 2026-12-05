# `#613` — Narrow Rebase `reject` to Uncited Chapters and Refuse Early

**Date:** 2026-12-05  
**Issue:** `#613` (`P1`, `needs-design`)  
**Size:** Small change (short design — approved 2026-12-05)

---

## Intent & Why

In spec 040 (`delta rebase decide`), a GM can currently mark any selected chapter `reject` ("keep the old pin; do not adopt this correction"). `delta grounding check` passes because `rejected_custody_resolver` reads the retained old snapshot from `docs/summaries/delta/custody/objects/<sha>`. However, after staging, `claims/selection.py:_discovered_rows` hashes the live summary file on disk (which still holds the corrected bytes) and raises `CLAIMS_SOURCE_STALE`. As a result, a rebase that rejects any chapter cited by any baseline line can never publish — failing late and surprisingly after passing `grounding check`.

---

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Make `reject`'s true contract honest and discoverable up front in CLI, UI, and operator docs: `reject` is valid only when no baseline grounding document line cites that chapter.
  - Fail early at `delta rebase decide` (and in `check_rulings` / `require_decided`) with the exact citing lines and concrete next actions (`adopt-with-repairs` with `hold`, or revert the summary file on disk first).
- **Non-Goals:**
  - Changing the claims gate (`pipelines/summary_native/claims/selection.py`) to verify claims against archived bytes that disagree with live files on disk.
- **Anti-Goals:**
  - Publishing a new grounding generation whose claims were checked against `custody/objects/<sha>` while the live `docs/summaries/NNN-*.md` holds different bytes (creates a permanent disk-vs-custody Split-Brain that immediately breaks the next delta).

---

## Approaches Considered

1. **Snapshot-backed claims reads for rejected chapters** — rejected: violates the spirit of Principle I (*Disk is Truth*) by validating claims against archived dead bytes that disagree with the live authored summary, and creates a cascading Split-Brain where the next normal delta immediately trips `CLAIMS_SOURCE_STALE` on that chapter unless snapshot fallback is propagated permanently.
2. **Narrow `reject` to uncited chapters and refuse early at `decide` (Picked)** — keeps claims verification strictly bound to live files on disk, surfaces the constraint at `decide` and in `SourceRebase.vue`, and directs the GM to `adopt-with-repairs` (`hold`) or reverting the summary on disk.

---

## Design Decisions

1. **Early refusal in `pipelines/summary_native/delta/rebase.py:check_rulings`:**
   - Scan all bound baseline documents (`baseline_docs(state)`) for citations into any chapter ruled `reject` (not just affected lines — *any* citation into that chapter causes `claims/selection.py:_discovered_rows` to hash the file).
   - If any baseline line cites a rejected chapter, refuse with a clear error code (e.g. `REBASE_REJECTED_CITED_CHAPTER`, exit code `EXIT_REFUSAL`) naming:
     - the rejected chapter number(s),
     - sample citing document + line numbers, and
     - the two valid recovery paths: choose `adopt-with-repairs` (using `hold` for lines you are not ready to rewrite) or revert the summary file on disk to its pinned bytes before rebasing.
   - Because `require_decided()` also calls `check_rulings()`, this guards both `decide` and `build_candidate` uniformly.

2. **Discoverability in `rebase show` & UI (`SourceRebase.vue`):**
   - Include a per-source boolean/count (`baseline_citations_count`) in `rebase.show()` output (`sources[]`) and render it in `frontend/src/views/grounding/SourceRebase.vue` (disabling or annotating `reject` for baseline-cited chapters with the same explanation, while keeping server/CLI enforcement authoritative).

3. **Docs:**
   - Update `docs/cli/source_custody_rebase_howto.md:155` (and `specs/040-source-custody-rebase/research.md` R5 note if appropriate) so `reject` accurately states "Uncited chapters only; requires `--reason`. For chapters cited by the baseline, use `adopt-with-repairs` (with `hold`) or revert the summary on disk."

---

## Constitution Check (All 13 Principles)

- **I. Disk is Truth:** Pass — claims gate continues to verify strictly against live authored summaries on disk.
- **II. Human Checkpoint:** Pass — deterministic rule check; GM chooses between `adopt-with-repairs` (`hold`) or reverting on disk.
- **III, IV, V, VII, X, XII:** N/A / Pass.
- **VI. CLI is the Engine, UI is a Face:** Pass — refusal enforced in `rebase.py:check_rulings`, surfaced through existing CLI/router endpoints.
- **VIII. State is Discoverable:** Pass — fails up front at `decide` with exact citing lines and surfaces `baseline_citations_count` in `rebase show` / UI.
- **IX. UI Mechanizes; Files are Interchange:** Pass.
- **XI. Parity is Bidirectional:** Pass — `SourceRebase.vue` updated alongside CLI in the same feature.
- **XIII. Breaking State Changes:** Pass — no on-disk state schema change; existing un-published decisions that rejected a cited chapter are cleanly refused by `require_decided()` with recovery guidance.

---

## Left to the Builder

- Check whether `rejected_custody_resolver` in `rebase.py:751-770` is still needed once cited chapters cannot be rejected (keep only if referenced by uncited-chapter edge cases or remove cleanly if dead — verify callers & tests).
- Add regression tests in `tests/test_rebase_*.py` verifying: (a) `reject` on a chapter cited by an affected *or* unaffected baseline line refuses at `decide` with citing lines named; (b) `reject` on an uncited chapter still succeeds through `decide` → `grounding check` → `claims select` → `apply`.
