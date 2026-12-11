# Research decisions

Each decision records what was chosen, why, and what was rejected. File and line references are to `main` at `8e809aa`.

This revision follows an independent plan review, which found five design holes in stage 2 and several factual errors. It also follows the GM's three decisions taken after that review (spec, Clarifications).

## R1. Split the support revision into an output grammar and a check revision

**Decision.**

- **`notes.SUPPORT_REVISION` keeps its value, 3.** Its meaning narrows to *the output grammar the model was asked to produce* (indented `@support` JSON lines). It stays in `notes.cache_key`, so a model call is still keyed by what the model was asked for.
- **A new `notes.CHECK_REVISION = 4`** names *the rules the code applied*. It is written to every `*.checked.json`, to each manifest chunk entry and to the run record. It is never part of the cache key.

How existing paths behave under the split:

- **`extract._read_cached`** already re-runs `notes.check_chunk` on cached raw output and rewrites `checked.json` (`extract.py:185`, `:200-201`). A revision-3 raw output is a cache hit for its model inputs and is re-checked under revision 4 with no model call.
- **`extract --dump-only`** runs that same path and then `_finish`, with no model call (`extract.py:690`, `:740-749`). It is the recommended zero-call re-check (migration.md), because it does not depend on the GM reproducing the original flags exactly.
- **`notes.load_checked`** (`notes.py:988`) refuses a chunk whose `check_revision` is not current. The refusal names `summary_native extract --dump-only`.
- **`extraction_carry.verify`** compares `support_revision` against the grammar, which is unchanged, and re-runs `check_chunk` on the carried raw output (`extraction_carry.py:157`). Carried chunks are therefore re-checked too.
- **Legacy chunks** (no `@support` grammar, `support_revision` absent) are never re-checked. `_carry_historical` carries them only under `--rechunk`, without calling `check_chunk` (`extract.py:214-233`). `load_checked` keeps accepting them because their `support_revision` is absent. They have no `check_revision`.

Only two ranges on this machine are revision 3: OOTA ch002–080 and Hillsfar ch061–063.

**Known wart, out of scope.** `aliases_digest` is in the model cache key (`notes.py:858-860`), although aliases feed only the checker. A registry alias edit therefore forces full re-extraction. Removing it would change every existing key and force the re-extraction this decision avoids, so it is filed as a follow-up issue.

**Rejected.** Bumping `SUPPORT_REVISION` to 4 would re-extract both ranges for output already on disk. Keeping revision 3 for the new rules would violate FR-008.

## R2. Locating an excerpt

**Decision.** A new `notes.locate_excerpt(context, excerpt, offset) -> Located | Problem`:

- It compares exactly first, then after `npc_check.fold_typography`. That function is a one-to-one character translation (`npc_check.py:42-44`), so a position in the folded text is a position in the original.
- **With `offset`:** the excerpt must match at that position, exactly or folded.
- **Without `offset`:** if it occurs exactly once, that occurrence is used; more than one exact occurrence is ambiguous. With no exact occurrence, the same rule applies to folded occurrences.
- The stored `SupportRef.excerpt` and `offset` are the **summary's own slice** at the located span. They are never the model's string. This keeps `SupportRef`'s documented contract, "a resolved, verbatim excerpt at a zero-based character position" (`notes.py:365`). It also gives the review queue a byte-exact passage of the source file.

Quoted spans in a bullet keep their existing, looser presence check (`notes.bad_span` → `npc_check._contains`, whitespace-tolerant and forgiving of a trailing comma or period). Checking that a quotation is present and locating evidence at a position are different jobs; FR-004 keeps the first unchanged.

**Rationale.** The replay found 429 support lines differing only in quote marks. The review found that `_contains` returns only `ok`, `typography-normalised` or `None`: no position and no count (`npc_check.py:293-306`). It also tolerates whitespace and punctuation that FR-002 keeps strict. None of the 6,212 OOTA support lines carries an `offset`, so the offset branch is covered by unit tests only.

**Rejected.** Reusing `_contains`: no position. Also folding case, whitespace or emphasis: those are edits, and Principle IV forbids tidying inside an exact span.

## R3. What leaves the extraction check

**Decision.** Delete `pipelines/summary_native/claim_support.py`. `notes._check_support` keeps:

- the attachment grammar;
- at least one attachment per note (`_MISSING_SUPPORT`, as today);
- each attachment names a cited target that is unambiguous in the chunk;
- the excerpt is located there (R2);
- the "no material assertion" drop (`notes.py:636`);
- a status row with no values names its NPC, or an admitted alias, in the excerpt (`notes.py:676`).

What goes:

- the `check_claim_support` calls (`notes.py:695`, `:706`);
- `later_contexts` (`:684`) and the closure-tag check;
- `_note_assertions` (`notes.py:545`), apart from what the drop messages need. Its use of `claim_support.starts_with_predicate` goes with it.

The `assertion` field stays in the grammar and in `SupportRef`; nothing compares it.

**Rationale.** The replay measured 3,623 notes dropped by the meaning comparison alone. Keeping `assertion` avoids a prompt change, which would change the system digest and force re-extraction (R1).

**Rejected.** Keeping `claim_support.py` as an advisory signal for the reviewer: its output on real notes is almost all false positives, and it would anchor the judgment the reviewer exists to make.

## R4. Name the scene where a misplaced excerpt does occur

**Decision.** When an excerpt is not found at its cited target, run `locate_excerpt` against the chunk's other targets. If it is found, the reason ends with `; found at [ch NNN / target]`, listing up to three targets.

**Rationale.** 165 of the 931 misses in the replay are verbatim in a different scene. These are #641's "right fact, wrong scene" errors.

## R5. A chunk that keeps nothing is a failed chunk

**Decision.** Add `CheckedChunk.nothing_kept()`. It returns a problem when the chunk has one or more candidates (kept notes plus drops other than orphan attachments) and none kept, naming the three most common drop reasons with counts. A chunk that wrote `- (none)` under every heading has no candidates and does not trip it.

What each path does with it:

- **Fresh extraction** (`extract._extract_one`, `extract.py:279`): it is a `retry_problem`. The one retry appends: "Retry: none of the previous output's notes could be kept. Each support excerpt must be copied exactly from the scene or section the note cites, and every note needs one." After that the chunk fails with no `checked.json`, and the run exits `EXIT_INCOMPLETE`.
- **Cached output** (`_read_cached`): it is handled like the existing incomplete-cached case (`extract.py:708-718`, `:736-749`). It is reported, never silently reused, and **no call is made by the re-check**. `--dump-only` reports it and exits 3. A normal run re-extracts only that chunk, as it already does for an incomplete cached chunk.
- **`extraction_carry.verify`**: it is not carried.
- **`drops.md`**: a failed chunk is listed with its reasons and **every candidate** from `o.rejected` (SC-007).

**Rationale.** Hillsfar ch061–063 kept 0 of 229 on Dec 6 and reported success. The review pointed out that "treat it like the other two" would have made the cached path call a model; copying the incomplete-cached path avoids that.

**Rejected.** A percentage threshold: any number would be arbitrary, and `gaps()` already flags 25% or more dropped.

## R6. The reviewer is a model step

**Decision.** `pipelines/summary_native/note_review.py` is the model step. Its deterministic half lives in `pipelines/summary_native/note_verdicts.py` (no LLM, guarded): evidence identity, prompt assembly, answer parsing, the verdict store, the reviewed view, the queue and the report.

**Subcommands** sit in the flat list `cli.py` already uses (`SUBCOMMANDS`, `cli.py:35`):

| Subcommand | What it does |
|---|---|
| `note-review` | Judges a range |
| `note-review-report` | Regenerates the report and queue |
| `note-review-eval` | Scores a configuration |
| `note-review-rule` | Records GM rulings in `rulings.yaml` (R8) |

**Per note, the model receives:**

1. the system prompt `prompts/state.note_review.system.md`;
2. the text of every cited target as the audience may see it, each labelled with its citation (R7);
3. the note as written, with its kind and, for a status row, its fields, plus its located support excerpts.

**The answer** is a first line of exactly `SUPPORTED`, `NOT SUPPORTED` or `UNCLEAR`, then a one-sentence reason. Anything else is unreadable and is retried once; this is new behaviour, since `audit._judge_one` does not retry (`audit.py:111-124`). If it is still unreadable, the note is `not_judged` (R9).

**Configuration** (FR-020): `grounding.yaml summary_native.note_review: {backend, model, max_tokens}`, with defaults declared once in `schema`. The flags reuse extract's definitions (`add_backend_args`, `--endpoints`, `--parallel`, `--resume`, `--force`, `--dump-only`, `--max-tokens`, `--audience`). The command refuses (exit 2) when the resolved backend and model equal the notes manifest's `backend` and `model`, unless `--allow-same-model` is given. The override is recorded in the run record.

**Dispatch** reuses `extract._run_pool` and the scheduler. Calls are ordered by cited target, with the target text before the note, so a serving stack with prefix caching (vLLM on the Spark) reuses each scene's prefix.

**Difference from `audit`, stated honestly.** `audit`'s SUPPORTED is accepted only with a code-verified verbatim span (`audit_select.py:376-409`). The reviewer's SUPPORTED has no code check, and it is the verdict that admits a status-bearing note without a ruling. Complexity Tracking records this; FR-025 (R15) is the mitigation.

**Rejected.**

- One call per scene judging all of its notes: the model would see other notes (FR-012).
- Folding the judgment into extraction: the extractor would be checking itself.

## R7. Evidence identity, verdict key, campaign-wide store

**Decision.** Two keys, replacing the single "verdict key" of the first draft.

- **Evidence identity** is sha256 over the canonical JSON of:
  - `note_id`, the note's `text`, `kind`, `tag`, `status`, `location` and `disposition`;
  - every located support ref (chapter, target, offset, excerpt);
  - for each cited target, the sha256 of **the exact target text shown to the reviewer**.

  For the GM that text is `notes.target_text`. For a restricted audience it is the authorized evidence slice `extract` builds (`extract.py:470-492`).
- **Verdict key** is sha256 of (evidence identity, backend, model, `max_tokens`, review system-prompt digest).

**Storage is campaign-wide**, not per range:

- `<campaign>/docs/summary_native/note_review/verdicts.json` for the GM;
- `<campaign>/docs/summary_native/note_review/audiences/<slug>/verdicts.json` for a restricted audience. `<slug>` is the same one `freshness.audience_state_dir` uses (`freshness.py:426-429`).

**Lookup is by evidence identity**, so a note reproduced in a longer range (ch002–079 to ch002–080), or by a re-extraction, finds its verdict with no call (SC-009). The range directory holds only run records and the per-range report (`<range>/state/note_review/`).

**A corrected summary** changes the shown target text, so the evidence identity changes and the note needs a new verdict. A ledger change that withholds a section from an audience changes that audience's shown text in the same way.

**Rationale.** The review found ranges are extended every session (`docs/cli/summary_native_howto.md:770-774`; `extract._range_cache`, `extract.py:136`). Per-range verdicts would re-judge about 4,000 notes per extension. Binding the shown text, not the whole chapter file's digest, is both more precise and correct for audiences.

**Rejected.** Indexing sibling ranges' verdict files the way `_range_cache` indexes chunks. It works, but it is a search heuristic where a campaign-wide map keyed by evidence is exact.

## R8. GM rulings: a campaign rulings file

**Decision (GM, 2026-12-11, after the spike): Option B.** Rulings live in `<campaign>/docs/summary_native/note_review/rulings.yaml`, or `…/audiences/<slug>/rulings.yaml` for a restricted audience. They are written by `note-review-rule` and by the queue table on the Summary-native page. The measurements are in [spike-review-store.md](spike-review-store.md). In short, the shared store failed the decision rule below on question 2: every ruling rewrote the authority ledger, added 3.4 MB of permanent snapshots and made synth drafts authority-stale. It also:

- counts a reject as pending;
- refuses a copied campaign;
- has no way to retire an item;
- cannot hold a restricted audience;
- stales every ruling in a chapter when any scene of it is edited.

The rest of this section is the record of how the choice was made.

The GM chose to spike before deciding. Both candidates bind a ruling to the **evidence identity only** (FR-015). Neither binds the reviewer, its configuration or its reason text, which was the first draft's defect: the reason was in the review item's semantic payload, so any rewording voided the ruling.

**Option A: shared review store.**

- One `grounding_documents` review per campaign and audience (not per range), id `note-support[-<audience>]`.
- One item per evidence identity, `item_id = note-<evidence identity[:16]>`.
- The semantic payload carries the note, its evidence and the evidence identity. The reviewer's verdict and reason are shown from `verdicts.json`, outside the payload.
- Reuses the existing action `review_claim_against_evidence`, which already has the three decision pairs (`store.py:520-525`), if its card mapping and viewer text fit. Otherwise a new action, with a card mapping in `review/cards.py` and viewer wording that says "Accept the note" and "Reject the note".

**Option B: campaign rulings file.**

- `<campaign>/docs/summary_native/note_review/rulings.yaml`, GM-authored. One entry per evidence identity, recording the ruling (accept or reject), the note text for the human eye, the date and an optional note.
- Written by `note-review-rule` or the UI queue page, and hand-editable.
- No ledger writes.

**Spike questions** (results go in `spike-review-store.md`):

1. **Preconditions.** Does staging need `docs/reviews/campaign.json`, and deciding need `docs/authority.yaml` (`store.py:207-221`, `authority.py:417-421`)? What does a campaign without them (Hillsfar) need first?
2. **Ledger side effects.** Does an approval append a `ReviewDecisionRecord` (`store.py:649-666`) that changes `ledger_sha256`, which invalidates restricted-audience extraction keys (`cli.py:1152-1154`) and makes GM drafts authority-stale (`freshness.py:316-328`)?
3. **Decision path.** Can about 50 items be decided through the batch path (`review cards`, `cards.py:439-441`) and the viewer without hand-built digests?
4. **Wording.** Does "approve" read as "keep the note" in the viewer?
5. **Copy.** Does a `cp -a` copy of the campaign trip `REVIEW_CAMPAIGN_MOVED` (`store.py:222-235`)?
6. **Re-staging.** Can re-staging an unchanged set be a no-op rather than `CLAIMS_REVIEW_EMPTY` (`claims/review.py:243-244`), and can an item whose note became SUPPORTED, or disappeared, be retired?
7. **Cost.** Wall-clock and the code needed for 50 items. Projected for the SC-011 queue size.

**Decision rule.** Option A, if questions 1–6 have workable answers without ledger side effects that invalidate extraction or drafts on every ruling. Otherwise Option B.

## R9. Run failures are not verdicts; they reach the GM

**Decision.** A backend error, a timeout, or an answer unreadable twice records no verdict:

- the note is `not_judged` in the run record and the report;
- the run exits `EXIT_INCOMPLETE`;
- `--resume` continues from the journal;
- not-judged notes are placed in the GM's queue (FR-014), so the GM can rule directly (FR-015).

In the reviewed view a not-judged note has **no verdict**: prose stays usable (Q3) and a status-bearing note is held (R11).

## R10. One seam for the reviewed view

**Decision.** `note_verdicts.load_reviewed(range_dir, *, root, audience) -> Reviewed` wraps the unchanged `notes.load_checked`. It returns:

- the manifest;
- the reviewed `CheckedChunk` list;
- the treatment counts;
- the view digest (R14).

The four consumers switch from `notes.load_checked` to `load_reviewed`:

- `synth.py:787`
- `annotate.py:539`
- `thread_propose.py:239`
- `delta/managed_grounding.py:58`

An AST test fails if any of those modules calls `notes.load_checked` directly. `note_review` itself reads unreviewed notes through `notes.load_checked`.

**Rationale.** Principle V: one place decides what "the notes" are. Wrapping, rather than adding `root=` and `reviewed=` to `load_checked`, avoids an import cycle (`notes` → `note_verdicts` → `review.store`). It also avoids breaking the 18 test call sites of `load_checked`.

## R11. The reviewed view

**Decision.** Each kept note gets one of three treatments:

- **as written**: the note is used unchanged;
- **withheld**: the note is removed from the view. Used only for prose notes, which no latest-note decision reads;
- **held**: the note stays in the view at its position, so every latest-note decision still sees it, but in a neutral form:
  - a status row becomes status `Unknown`, location and disposition `—`, with text `- <subject> | Unknown | — | — <citations>`;
  - a thread note becomes tag `ADVANCED`, with text `- [ADVANCED] **<thread name>** — no reviewed detail <citations>`.

  The stored note and its text are untouched (FR-018). The view substitutes a neutral copy (`dataclasses.replace`), so the original text cannot reach any prompt or reference file by any path.

Every thread note is status-bearing, because `thread_attach` decides open or closed from the latest attached note's tag (`thread_attach.py:196-205`). Every status row is status-bearing, because `state_sections` takes the latest known row (`state_sections.py:457-458`).

| State (ruling first, then current adopted verdict) | Prose note | Status row | Thread note `[OPENED]` / `[ADVANCED]` | Thread note `[RESOLVED]` / `[ABANDONED]` |
|---|---|---|---|---|
| GM accepted | as written | as written | as written | as written |
| `SUPPORTED`, no ruling | as written | as written | as written | as written |
| No verdict (never judged, stale, not judged, legacy) | as written, counted as awaiting review (Q3) | **held** (Q2) | as written (Q3) | **held** (Q2) |
| `NOT SUPPORTED` or `UNCLEAR`, no ruling | withheld | **held** | **held** | **held** |
| GM rejected | withheld | **held** | **held** | **held** |

**Why "held" and not "excluded".** The review found that excluding a later note changes a latest-note decision rather than narrowing it. Excluding a later `[ADVANCED]` lets an earlier `[RESOLVED]` close the thread (`thread_attach.py:144-147`, `:200-205`). Excluding a later `Alive` row revives an older `Dead` (`state_sections.py:457-458`). A held note keeps its place, so neither happens. A held status row also triggers the existing "later, status not stated" hint (`state_sections.py:460`), which tells the GM the status after that point is unknown.

**Wording of prompts (FR-006).** Seven synth system prompts and `synth.py:290`, `:586` and `:650` call their input "VERIFIED NOTES … every one already checked by code". These become "CHECKED NOTES: bullets located in the session summaries; a note's citation shows where to verify it". This changes the synth system digests, so synth calls are re-made once. Dossier prompts (`npc_dossier.*`, `npc_chunked.py:125`) are out of scope: their notes come from a different checker.

## R12. Evaluation set

**Decision.**

**Generation, once, before deletion.** A script, `tests/fixtures/note_review/build_eval_cases.py`, runs pytest's collection API (`pytest --collect-only` in-process) over the test files that exercise the retired rules:

- `tests/test_summary_native_claim_support.py`
- `tests/test_summary_native_quote_boundaries.py`
- `tests/test_summary_native_notes.py::TestClaimSupport`
- `tests/test_summary_native_routes.py::test_extract_launcher_exposes_cli_support_drops`

It reads each parametrized item's `callspec.params`. The five parameter signatures are mapped by a small per-test adapter. The non-parametrized tests are transcribed by hand into the same JSON, with a `source_test` id.

The Storm Giants rows are read once from `tests/fixtures/claim_support/stormgiants/cases.json`. `test_storm_giants_reviewed_pairs` uses that same file, so they are not counted twice.

The generator and its output are committed in the same change that deletes the tests. The generator cannot be re-run afterwards, and its docstring says so.

**Location.** `pipelines/summary_native/data/note_review_eval.json` is package data, so `--cases builtin` works from an installed console script.

**Labels.** Each case has a `label_source`:

| `label_source` | Meaning |
|---|---|
| `derived` | From a retired rule's accept or reject |
| `storm_giants` | Hand-checked in #641 |
| `gm` | Written by the GM |
| `gm_ruled` | A derived label the GM confirmed or flipped |

**Disputed review (the GM's decision 2).** A Spark model and Claude judge every `derived` case. A case is disputed when either disagrees with its derived label. The disputed cases go to a review page (the repo's `review-pages` skill), and the GM's answers become `gm_ruled` labels. The review found the retired rules judged only the excerpt, while the reviewer sees the whole cited target. Example: "Ren opens the door" against the context "Mira opens the gate and Ren opens the door." is a derived reject that a correct reviewer calls supported (`test_summary_native_claim_support.py:68`).

**The bar (SC-004).** It covers:

- the 14 Storm Giants rows;
- GM-written status-row and closure cases: the Sarith row; one `[RESOLVED]` the evidence does not establish; one status from silence; and a supported control for each.

The bar is met when every unsupported case is `NOT SUPPORTED` or `UNCLEAR` and every supported case is `SUPPORTED`. Derived cases are scored and reported, but are not part of the bar.

**Recording.** `--record FILE` saves the raw answers by case id; `--replay FILE` scores with no call. CI replays `tests/fixtures/note_review/recorded_answers.json`.

## R13. UI reach

**Decision.**

- **Routes:**
  - `GET /api/summary-native/run/note-review`, SSE. It takes `/run/extract`'s `audience` parameter plus `/run/audit`'s backend, model, endpoints, parallel, resume, force and dump-only parameters, plus `allow_same_model` and `allow_unevaluated`.
  - `GET /api/summary-native/run/note-review-report`
  - `GET /api/summary-native/run/note-review-eval`

  argv is built by a helper, with no defaults spelled in the router.
- **Status:** `/status/{operation}` accepts `note-review` (it accepts only `extract` and `audit` today, `summary_native.py:1347`). A `note_review` block in the run status reads `docs/summary_native/note_review/`, including `rulings.yaml`.
- **Page:** `SummaryNative.vue` gains a "Review notes" step and an "Evaluate reviewer" panel.
- **Rulings UI:** a queue table on the same step with **Accept the note** and **Reject the note** buttons. They call a `POST` route that runs `note-review-rule` (Principle VI).

## R14. Which reviewed state an output was built from (FR-023)

**Decision.**

- **View digest.** `load_reviewed` returns sha256 over the sorted `(note_id, evidence identity, treatment)` triples of the range, plus the adopted configuration.
- **Who records it:**
  - synth: its run record and the draft's input manifest, beside the notes manifest digest it already binds (`synth.py:1096`);
  - `thread_propose`: its inputs (`thread_propose.py:295`);
  - annotate: its record;
  - managed grounding: `_checked_chunks` inputs (`delta/managed_grounding.py:84-86`);
  - promotion: its manifest (`promotion/manifest.py:152`).
- **Freshness.** `freshness.check_review_fresh(range_dir, recorded, *, root, audience)` recomputes the digest. It reports `review state changed since this draft: N notes changed treatment` and is called wherever a draft's notes freshness is checked today. `annotate` refuses to annotate a draft built from a different view.

**Rationale.** The review found that drafts bind only `notes/manifest.json`. A ruling made after a draft therefore left it reading as fresh. Only approvals were caught, and only by accident, through `docs/authority.yaml`.

## R15. Adoption and eligibility (FR-024, FR-025)

**Decision.**

- **Adopted configuration.** `verdicts.json` carries an `adopted` configuration per campaign and audience: backend, model, `max_tokens` and system digest. It is set **when the first review run starts**, so a run that ends with some notes not judged still has its verdicts count.
- **A different configuration** records its verdicts but is not adopted until it completes a range with every note judged. `--adopt` switches immediately, and the switch is recorded.
- **Lookup.** The view looks up the adopted configuration's verdict for each evidence identity. A note judged only by another configuration counts as having no verdict.
- **Eligibility.** `note-review-eval` writes a pass record to `<campaign>/docs/summary_native/note_review/eval_passes.json`: backend, model, `max_tokens`, system digest, the bar result, the report path and the date. `note-review` refuses (exit 2) a configuration with no passing record for the current system digest, unless `--allow-unevaluated` is given; the override is recorded. Editing the review prompt therefore requires a new evaluation.

**Rationale.** The review found that adopting only on completion means one not-judged note in 4,000 leaves the whole range unreviewed, and a note that never yields a readable answer blocks it permanently. Spec SC-004 already speaks of "a configuration eligible for use"; this makes eligibility a recorded fact rather than an intention.

## R16. Failure modes of the view (FR-026)

| Condition | Behaviour |
|---|---|
| No `verdicts.json` | Never reviewed: every note has no verdict |
| `verdicts.json` unreadable, schema-invalid, or of an unknown schema version | Refuse (exit 2), naming the file |
| No `rulings.yaml` | No rulings |
| `rulings.yaml` unreadable, schema-invalid, or of an unknown schema version | Refuse, naming the file |

Refusing keeps an unreadable state from readmitting notes judged not supported.

## R17. Scale is measured, not assumed

The replay keeps 407 status rows and 23 closure notes, all status-bearing, so all are held until judged. The size of the GM queue (not supported, unclear and not judged) is unknown until the first real review. SC-011 makes the first OOTA review report it by note kind. If the queue is too large to rule on, that is the GM's input to the next decision; the spec does not assume a size.
