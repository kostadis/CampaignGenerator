# Implementation Plan: Provenance-only extraction gate and a reviewer for what notes mean

**Branch**: `060-claim-provenance-review` | **Date**: 2026-12-11 (revised after plan review) | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/060-claim-provenance-review/spec.md`

> **Status (2026-12-11):** Stage 1 shipped in PR #752. Stage 2 (#749) was dropped and will not be built; see the spec's [Outcome](spec.md#outcome-2026-12-11). Sections about `note-review`, verdicts, rulings and held notes are kept as a record of the design.

## Summary

**Stage 1 (#748)** makes extraction check provenance only:

- each note has at least one support excerpt;
- each excerpt is located, exactly or after folding quotation marks, at the target it names, and is stored as the summary's own text there;
- citations, quotes and row formats are checked as before.

It also:

- deletes `claim_support.py`;
- makes a chunk that keeps nothing a failed chunk;
- splits the revision so `extract --dump-only` re-checks cached raw output with zero model calls (OOTA: 7 kept becomes about 3,985).

**Stage 2 (#749)** adds `summary_native note-review`:

- **Judging.** A model judges each located note against the cited target text its audience may see. It runs on its own configuration, which must differ from the extractor's and must have passed the evaluation bar.
- **Storage.** Verdicts and GM rulings are kept campaign-wide and keyed by the note's *evidence identity*. They survive range extension, re-extraction and a change of reviewer.
- **Reviewed view.** One loader, `note_verdicts.load_reviewed`, gives every consumer the same view:
  - unsupported prose is withheld;
  - status rows and thread notes not supported, or unreviewed closures and status rows, are *held*: kept in place as `Unknown` or open, with neutral text, so no latest-note decision changes;
  - unreviewed prose is usable.
- **Staleness.** Every output records a view digest, so a ruling makes older drafts stale.
- **Evaluation.** `note-review-eval` scores configurations on the preserved cases. The GM settles only the labels the models dispute.
- **GM rulings** live in a campaign rulings file, `docs/summary_native/note_review/rulings.yaml`. They are written by `note-review-rule` or the page's queue table, and never touch the authority ledger. The shared review store was spiked and rejected (research R8, [spike-review-store.md](spike-review-store.md)).

## Technical Context

**Language/Version**: Python 3.10+ (pipeline, FastAPI server); TypeScript and Vue 3 (frontend)

**Primary Dependencies**:

- the existing `summary_native` package;
- `campaignlib` as the model seam;
- `extract._run_pool` and the scheduler;
- the `dgxlib` backends.

The shared review store is deliberately not used (R8).

**Storage**: Files on disk.

- **Per range:** `<range>/state/notes/*.checked.json` (one new field) and `<range>/state/note_review/` (run records, report).
- **Campaign-wide:** `docs/summary_native/note_review/` (verdicts, eligibility, rulings), with a parallel `audiences/<slug>/` tree for restricted audiences.

**Testing**: pytest; Vitest and Playwright for the UI step.

**Target Platform**: The GM's Linux workstation. Models are reached through `dgx` (Spark), `claude-code`, `anthropic` or `openrouter`.

**Project Type**: CLI pipeline with a FastAPI and Vue face

**Performance Goals**:

- The stage-1 re-check makes zero calls.
- A review of an unchanged range makes zero calls.
- Extending a range by one chapter judges only new evidence identities.
- A first OOTA review is about 3,985 short calls. Calls are ordered by cited target, so a prefix-caching server reuses each scene's text.

**Constraints**:

- No model call in the extraction check or in the reviewed view (enforced by the AST guard).
- Verdicts never change stored text.
- A transport failure is never a verdict.
- Restricted audiences see only authorized evidence.
- An unreadable verdict or ruling state refuses; it never readmits notes.

**Scale/Scope**: Ranges of up to about 80 chapters and 5,000 candidates. Every one of the 407 status rows and 23 closure notes in the OOTA replay is held until judged. The GM queue size is measured on the first OOTA review (SC-011), not assumed.

## Constitution Check

*GATE: checked before Phase 0 and again after the plan review. Result: **pass**, with three justified entries in Complexity Tracking.*

| Principle | Assessment |
|---|---|
| I. Disk is Truth | Pass. Verdicts, rulings, eligibility and the view are derived from files. Summaries stay the authority: an evidence identity binds the exact target text shown (R7), so a corrected summary voids its verdicts and rulings. |
| II. Human Checkpoint | **Justified (Complexity Tracking).** A model verdict decides whether a status row's values take effect and whether a prose note reaches a draft. The GM ruled on this split (Q1–Q3). After review the design is safe in both directions: a non-supported verdict only holds or withholds, never changes a latest-note answer (R11), and every non-supported or not-judged note reaches the GM queue. A SUPPORTED verdict has no per-note gate, which is the residual risk. It is bounded by the evaluation bar and the different-model rule (FR-020, FR-025). |
| III. Retrieval and Render | Pass. The reviewer reads cited targets through `notes.target_text` or audience slices, not a retrieval call, and renders nothing. |
| IV. Verbatim is Sacred | Pass. Stage 1 enforces traceability: every excerpt is located at its cited target and stored as the source's own slice (R2). Held notes get neutral text, so a model never sees an unsupported claim presented as fact. Re-attribution is judged by the reviewer and ruled by the GM. |
| V. One Seam per Boundary | Pass. Model calls go through `campaignlib` via the shared backends. One loader, `load_reviewed`, defines the view for all four consumers (R10, with an AST guard). |
| VI. CLI is the Engine | Pass. Every capability is a `summary_native` subcommand. The router builds argv, and the ruling route shells out to `note-review-rule`. |
| VII. Extract Once, Synthesize Deliberately | **Justified (Complexity Tracking).** Adds a model pass that spec 053 declined. The cached extraction is reused unchanged (R1), and the judgment is a separate, narrower pass. |
| VIII. State is Discoverable | Pass. Verdict store, eligibility, run records, report, queue, the status block, the counts line every consumer prints, and view digests on every output (R14). |
| IX. UI Mechanizes, Claude Converses | Pass. The UI runs reviews and shows counts. Rulings are GM acts in the viewer, the queue table or the CLI, all backed by the same files. |
| X. Explicit Selection | Pass. `note-review` requires an explicit range; an empty one is refused. |
| XI. Bidirectional Parity | Pass. `note-review`, `note-review-report`, `note-review-eval` and `note-review-rule` each have a route and a UI control in this feature (R13). |
| XII. One Spelling per Option | Pass. Shared flag definitions. Reviewer defaults are declared once in `schema` under a new `note_review` service. "Located" has one function (R2); bullet-quote presence keeps its existing function, a deliberately different job. |
| XIII. Breaking State Changes | Pass. `check_revision` refuses old chunks, naming the zero-call `--dump-only` re-check. Held status-bearing notes are announced by every consumer. Both are in [migration.md](migration.md) and the howto. Nothing is rewritten lazily: `load_checked` and `load_reviewed` never write. |

**Post-design re-check:** no further violations. The design adds additive campaign-wide files, plus either a review-store action or a rulings file. The view is computed in memory and never written.

## Project Structure

### Documentation (this feature)

```text
specs/060-claim-provenance-review/
├── spec.md
├── plan.md                  # this file
├── research.md              # R1–R17
├── data-model.md
├── quickstart.md
├── migration.md
├── spike-review-store.md    # the R8 spike: why rulings are a file
├── contracts/{cli.md, http.md}
├── checklists/requirements.md
└── tasks.md                 # /speckit-tasks
```

### Source Code (repository root)

```text
pipelines/summary_native/
├── claim_support.py              # DELETE (stage 1)
├── notes.py                      # stage 1: CHECK_REVISION, locate_excerpt, provenance-only
│                                 #   _check_support, "found at", nothing_kept()
├── extract.py                    # stage 1: nothing_kept on fresh and cached paths; check_revision stamped
├── extraction_carry.py           # stage 1: nothing_kept; check_revision on carried chunks
├── excerpt_misses.py             # NEW stage 1, no-LLM diagnostic (quickstart step 2)
├── data/note_review_eval.json    # NEW stage 1 (cases), labels finalised in stage 2
├── note_verdicts.py              # NEW stage 2, no-LLM: evidence identity, prompt assembly, parsing,
│                                 #   verdict store, adoption, eligibility, load_reviewed, view digest,
│                                 #   queue, report, rulings file
├── note_review.py                # NEW stage 2, model step: note-review, -report, -eval, -rule
├── prompts/state.note_review.system.md       # NEW
├── prompts/state.*.system.md     # stage 2: "VERIFIED NOTES" becomes "CHECKED NOTES" (R11)
├── schema.py                     # stage 2: note_review defaults
├── cli.py                        # stage 2: subcommands (shared flag definitions)
├── freshness.py                  # stage 2: note_review_dir(), check_review_fresh()
├── synth.py, annotate.py, thread_propose.py, delta/managed_grounding.py, promotion/manifest.py
│                                 # stage 2: load_reviewed; record view_sha256; counts line

server/routers/summary_native.py  # stage 2: four routes, /status, note_review block, service entry
frontend/src/views/grounding/SummaryNative.vue  # stage 2: Review notes step, GM queue table, Evaluate panel

tests/
├── test_summary_native_claim_support.py         # DELETE after generating eval cases
├── test_summary_native_quote_boundaries.py      # DELETE after generating eval cases
├── test_summary_native_notes.py                 # rewrite TestClaimSupport for provenance reasons
├── test_summary_native_routes.py                # rewrite the support-drops test; add stage-2 routes
├── test_summary_native_extract_gate.py          # NEW stage 1
├── fixtures/note_review/build_eval_cases.py     # NEW stage 1, one-off generator (pytest collection)
├── test_note_review_eval_fixture.py             # NEW stage 1 (case-count manifest)
├── fixtures/note_review/recorded_answers.json   # NEW stage 2
├── test_summary_native_claim_support_replay.py  # stage 1: xfail("stage 2"); stage 2: rewrite
├── test_note_review.py, test_note_review_view.py, test_note_review_eval.py,
│   test_note_review_accounting.py               # NEW stage 2
└── test_summary_native_no_llm.py                # add note_verdicts and excerpt_misses
frontend/e2e/summary-native-note-review.spec.ts  # NEW stage 2
docs/cli/summary_native_howto.md                 # both stages
```

**Structure Decision.** Stay in the existing `pipelines/summary_native/` package. `note_review.py` is the model step and `note_verdicts.py` its pure half, as `audit.py` and `audit_select.py` are. No new package.

### Delivery sequence

One worktree for the effort; a sonnet implementer and an Opus review, per the GM's standing rule. Three units of work:

1. **PR 1: stage 1, the provenance gate** (US1; FR-001–009). Ships alone, because it only *adds* notes to drafts, back to pre-053 behaviour. It must not mention `note-review`.
   1. Generate `note_review_eval.json` from the four test sources and the Storm Giants file (R12). Commit the generator, the JSON and a case-count manifest test.
   2. `notes.py`: R1, R2, R3, R4, R5. `extract.py` and `extraction_carry.py`: the R5 paths.
   3. Add `excerpt_misses.py`. Delete `claim_support.py` and the two test files. Rewrite `TestClaimSupport` and the routes test. Mark the Storm Giants replay `xfail("stage 2")`.
   4. Run quickstart steps 1–9 on an OOTA copy. Put the numbers in the PR, and update the howto and `migration.md` §1.
   5. File the follow-up issues: `aliases_digest` in the model key (R1); the `grounding-refresh` skill's review step.
2. **Spike: rulings storage** (R8). **Done 2026-12-11**; the GM chose the rulings file.
   - A throwaway script in scratch stages about 50 OOTA review items, drawn from a sample of notes with hand-written verdicts, into the shared store on a copy, and drives decisions through the viewer and the batch path.
   - The R8 questions are answered in `spike-review-store.md`.
3. **PR 2: stage 2, the reviewer** (US2–US4; FR-010–026). It can start after PR 1.
   1. `note_verdicts.py` (evidence identity, store, adoption, eligibility, view, digest, queue, report), the prompt and `note_review.py`.
   2. The evaluation pass on a Spark model and on Claude, the disputed-label review page, and the GM's rulings written back. Record answers for CI.
   3. `rulings.yaml`, `note-review-rule`, and the queue table with its `POST` route.
   4. `load_reviewed` in the four consumers, view digests in records and freshness, and the prompt wording change.
   5. Routes, the status block, the UI step and the e2e test. Rewrite the Storm Giants replay.
   6. Quickstart steps 10–27. Attach both evaluation reports and the SC-011 queue size to the PR. Update the howto and `migration.md` §2.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| II: a SUPPORTED model verdict lets a status row's values, or a closing tag, take effect with no per-note human gate | Thousands of notes per range. The GM chose this split explicitly (Q1, Q2). Mitigations: the evaluation bar must be met for the exact prompt and model (FR-025); the reviewer must differ from the extractor (FR-020); every non-supported or not-judged note is in the GM's queue. | GM-only review, rejected by the GM (Q1). Code rules for meaning: measured at 7 of 4,747 kept. |
| II and IV: unlike `audit`, whose SUPPORTED is code-verified by a verbatim span (`audit_select.py:376-409`), the reviewer's SUPPORTED has no code check | Entailment is the one judgment code cannot make (spec 053's own replay) | Requiring the reviewer to quote a span. A located excerpt already exists for every note (stage 1), so quoting again proves location, not meaning. |
| VII: a new model pass after extraction, which spec 053 declined | The judgment cannot be made by code, and must not be made by the extractor about its own output | Keeping the code comparison blocks extraction. Folding the judgment into the extraction prompt makes the extractor its own judge. |
