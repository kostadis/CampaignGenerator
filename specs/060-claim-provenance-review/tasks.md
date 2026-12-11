---
description: "Task list for spec 060: provenance-only extraction gate and a reviewer for what notes mean"
---

# Tasks: Provenance-only extraction gate and a reviewer for what notes mean

**Input**: Design documents from `specs/060-claim-provenance-review/`

**Prerequisites**:

- [plan.md](plan.md) and [spec.md](spec.md);
- [research.md](research.md) (R1–R17);
- [data-model.md](data-model.md);
- [contracts/cli.md](contracts/cli.md) and [contracts/http.md](contracts/http.md);
- [quickstart.md](quickstart.md), [migration.md](migration.md) and [spike-review-store.md](spike-review-store.md).

**Tests**: included. The quickstart names the test files, and the repo's rule is that a behaviour change ships with its tests.

**Organization**: by user story. Delivery is two PRs on one branch and worktree:

- **PR 1**: Phases 1–3 (US1, stage 1, #748). Ships alone. **Shipped in PR #752.**
- **PR 2**: Phases 4–8 (US2–US4, stage 2, #749). **Dropped on 2026-12-11; will not be built.** See the spec's [Outcome](spec.md#outcome-2026-12-11). Tasks T026–T061 stay unticked as a record. Nobody should pick them up.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel: a different file, with no dependency on an incomplete task.
- **[Story]**: the user story the task belongs to (US1–US4).

## Standing rules for every task

- Work only in the feature worktree, on branch `060-claim-provenance-review`. **Never on `main`.**
- The editable install points at the main checkout. Run tests as `PYTHONPATH=<worktree> ~/.venv/bin/python -m pytest …` and confirm `pipelines.summary_native.__file__` resolves inside the worktree.
- **Never touch the live campaign** `~/out-of-the-abyss/out-of-the-abyss`. Validation uses a scratch copy of its `docs/` and `config/`.
- Every model call goes through `campaignlib` and the existing backends. `note_verdicts.py` and `excerpt_misses.py` are no-LLM modules (AST-guarded).

---

## Phase 1: Setup

**Purpose**: an isolated branch, a known baseline, and a safe copy of the validation data.

- [x] T001 Create the worktree and branch.
  - `git worktree add ../CampaignGenerator-060 -b 060-claim-provenance-review main`.
  - Copy the untracked `specs/060-claim-provenance-review/` and the gitignored `.claude/skills/` into it.
  - Install with `uv pip install -e ../CampaignGenerator-060 --python ~/.venv/bin/python` only if the server is not needed against main meanwhile. Otherwise rely on `PYTHONPATH` (see the standing rules).
- [x] T002 Record the baseline.
  - Run `pytest tests/test_summary_native_*.py tests/test_summary_native_no_llm.py` in the worktree.
  - Save the pass/fail counts and any pre-existing failures to `specs/060-claim-provenance-review/baseline.txt`, so later failures can be attributed.
- [x] T003 [P] Make the validation copy.
  - `cp -a ~/out-of-the-abyss/out-of-the-abyss/{docs,config}` into `$SCRATCH/oota`.
  - Record `sha256sum ~/out-of-the-abyss/out-of-the-abyss/docs/authority.yaml` in `$SCRATCH/live_authority.sha`, for a final check that the live campaign was untouched.

---

## Phase 2: Foundational (blocks US1 and US4)

**Purpose**: preserve every case the retired rules decided (FR-009) **before** any test that exercises them is deleted.

- [x] T004 Write the one-off generator `tests/fixtures/note_review/build_eval_cases.py`.
  - **Collect** pytest items in-process (`pytest.main(["--collect-only", "-q", …], plugins=[Collector()])`) from:
    - `tests/test_summary_native_claim_support.py`
    - `tests/test_summary_native_quote_boundaries.py`
    - `tests/test_summary_native_notes.py::TestClaimSupport`
    - `tests/test_summary_native_routes.py::test_extract_launcher_exposes_cli_support_drops`
  - **Map parameters.** For every parametrized item, read `item.callspec.params` and map them through one small adapter per parameter signature, five in all, into the evaluation-case schema (data-model.md, "Evaluation case"):
    - `label_source: "derived"`;
    - `derived_expected` and `expected` from whether the retired rule kept or dropped the note;
    - `source_test` set to the pytest node id;
    - `in_bar: false`.
  - **Transcribe** the non-parametrized tests of those files by hand, in a literal list in the script, each with its `source_test`.
  - **Storm Giants.** Read the 14 rows of `tests/fixtures/claim_support/stormgiants/cases.json` once: `label_source: "storm_giants"`, `in_bar: true`, `category: "storm_giants"`.
  - **Outputs:** `pipelines/summary_native/data/note_review_eval.json` and `tests/fixtures/note_review/source_tests.json` (node id → number of cases).
  - **Docstring:** the script can only run before T021 deletes its sources.
- [x] T005 Make `pipelines/summary_native/data/` package data.
  - Add whatever `pyproject.toml` needs so `importlib.resources.files("pipelines.summary_native.data")/"note_review_eval.json"` resolves from an installed console script.
  - Add `__init__.py` if the package layout needs it.
- [x] T006 [P] Add `tests/test_note_review_eval_fixture.py`. It loads the JSON through `importlib.resources` and checks:
  - every field and value set in the data-model schema;
  - case counts per source test equal `source_tests.json`;
  - exactly 14 `storm_giants` rows, none duplicated as `derived`;
  - every non-`gm` case has a `source_test` or is `storm_giants`.
- [x] T007 Run T004 and commit the generator, both JSON files and T006 together.

**Checkpoint**: the evaluation cases exist and are tested; the retired rules' tests may now be removed.

---

## Phase 3: User Story 1 — Extraction keeps located notes again (Priority: P1) 🎯 MVP, PR 1

**Goal**: extraction keeps every note whose excerpts are located at their cited targets, drops with stated reasons otherwise, and fails a chunk that keeps nothing. Cached OOTA output is re-checked with zero model calls.

**Independent Test**: on the OOTA copy, `summary_native extract --since 2 --until 80 --dump-only` keeps at least 3,600 notes with no model call (SC-001), and `excerpt_misses` reports `quote-only: 0` (SC-002).

### Tests for User Story 1

- [x] T008 [P] [US1] Create `tests/test_summary_native_extract_gate.py`.
  - **`notes.locate_excerpt`:**
    - an exact match;
    - a curly/straight quotation-mark or apostrophe difference is found, and the stored excerpt is the source's own slice with its offset;
    - an offset that matches, and one that does not;
    - an exact match is preferred over a folded one;
    - ambiguous exact, and ambiguous only after folding (the two messages in contracts/cli.md);
    - case, whitespace, `*emphasis*` and `...` elisions are still not found.
  - **`_check_support`:**
    - a note whose wording differs from its excerpt is kept;
    - a note with no support line is dropped;
    - an excerpt present only in another target is dropped with `; found at [ch NNN / target]` (at most 3);
    - "no material assertion" and the status-row naming check are unchanged.
  - **Nothing kept** (quickstart step 5): fresh chunk retry and fail; an all-`(none)` chunk is fine; a cached chunk under `--dump-only` exits 3 with zero calls; a normal run makes one call for that chunk only. Use a fake backend, as existing extract tests do.
  - **Check revision:**
    - `check_revision: 4` is stamped in `checked.json` and the manifest;
    - `notes.load_checked` refuses a missing or old `check_revision` with a message naming `summary_native extract --since N --until M --dump-only`;
    - a legacy chunk with no `support_revision` is still accepted.
- [x] T009 [P] [US1] Rewrite `TestClaimSupport` in `tests/test_summary_native_notes.py` (about line 604) to assert the provenance reasons, not meaning reasons.
- [x] T010 [P] [US1] Rewrite `test_extract_launcher_exposes_cli_support_drops` in `tests/test_summary_native_routes.py` (about line 634) for the new drop reasons and the "kept (located, not reviewed)" label.
- [x] T011 [P] [US1] In `tests/test_summary_native_claim_support_replay.py`:
  - add one test that extraction now **keeps** all 14 Storm Giants notes;
  - mark the existing assertions that the 7 bad notes are dropped `pytest.mark.xfail(reason="stage 2 reviewer (#749)", strict=True)`.

### Implementation for User Story 1

- [x] T012 [US1] In `pipelines/summary_native/notes.py`, add `CHECK_REVISION = 4` beside `SUPPORT_REVISION = 3` (about line 264).
  - Rewrite both docstrings per research R1: `SUPPORT_REVISION` is the output grammar and stays in `cache_key`; `CHECK_REVISION` is the checker rules and is never in the key.
  - Add `check_revision` to `CheckedChunk` and its JSON round trip (about lines 441–455), and to each manifest chunk entry.
- [x] T013 [US1] In `pipelines/summary_native/notes.py`, add `locate_excerpt(context, excerpt, offset) -> Located | str` per research R2.
  - Use `npc_check.fold_typography`, which is length-preserving, so a folded position is an original position.
  - Return start, end and the source slice, or a problem string.
- [x] T014 [US1] Rewrite `notes._check_support` (about lines 627–709) to be provenance-only (research R3, R4):
  - replace the raw `context.find` (about line 667) with `locate_excerpt`, and store the located slice and offset in `SupportRef`;
  - require at least one attachment;
  - delete the `check_claim_support` calls (about lines 695 and 706), `later_contexts` (about line 684) and the closure-tag check;
  - keep the no-material-assertion drop (about line 636) and the status-row naming check (about line 676);
  - add the `found at` search over the chunk's other targets.
- [x] T015 [US1] Remove the `claim_support` dependency.
  - Trim `notes._note_assertions` (about line 545) to what drop messages need, and remove its use of `claim_support.starts_with_predicate`.
  - Delete `pipelines/summary_native/claim_support.py`.
  - Confirm `grep -rn claim_support pipelines/` finds nothing.
- [x] T016 [US1] In `pipelines/summary_native/notes.py`:
  - add `CheckedChunk.nothing_kept()` (research R5: one or more candidates and zero kept; the three most common drop reasons with counts);
  - make `load_checked` (about lines 972–1003) refuse a non-current `check_revision` unless the chunk is legacy;
  - make `render_drops_md` (about line 908) list a failed chunk's reasons and **every** candidate.
- [x] T017 [US1] In `pipelines/summary_native/extract.py`:
  - `_extract_one` (about lines 258–298) treats `nothing_kept()` as a `retry_problem`. The retry appends exactly: "Retry: none of the previous output's notes could be kept. Each support excerpt must be copied exactly from the scene or section the note cites, and every note needs one."
  - On a second failure, the chunk writes no `checked.json` and the run exits `EXIT_INCOMPLETE`.
  - Stdout reads `kept K (located, not reviewed), dropped D`.
- [x] T018 [US1] In `pipelines/summary_native/extract.py`:
  - `_read_cached` (about lines 156–204) stamps `check_revision` on every rewritten `checked.json`;
  - a cached nothing-kept chunk follows the incomplete-cached path (about lines 708–718 and 736–749): reported, never reused, `--dump-only` exits 3 with no call, and a normal run re-extracts only that chunk;
  - the manifest's top-level `check_revision` is set only when every chunk is current.
- [x] T019 [US1] In `pipelines/summary_native/extraction_carry.py` (about lines 95–160):
  - stamp `check_revision` on carried, re-checked chunks;
  - never carry a nothing-kept chunk.
- [x] T020 [P] [US1] Add `pipelines/summary_native/excerpt_misses.py`, run as `python -m pipelines.summary_native.excerpt_misses --range DIR`. No LLM.
  - For every "does not occur at the cited target" drop, classify the excerpt against its target as `quote-only`, `case`, `emphasis`, `whitespace`, `other-target`, `near-copy` (similarity ≥ 0.8) or `absent`, and print counts.
  - Port the logic from the session scratch scripts `residue748.py` and `norm748.py`.
  - Add the module to `GUARDED` in `tests/test_summary_native_no_llm.py`.
- [x] T021 [US1] Delete `tests/test_summary_native_claim_support.py` and `tests/test_summary_native_quote_boundaries.py`. This depends on T007 being committed.
- [x] T022 [P] [US1] Show the "kept (located, not reviewed)" wording in the UI.
  - In `server/routers/summary_native.py` `_extract_block` (about line 932), label `kept` that way.
  - Mirror the label in `frontend/src/views/grounding/SummaryNative.vue`.
  - Print nothing about `note-review`.
- [x] T023 [P] [US1] Update `docs/cli/summary_native_howto.md`:
  - the provenance-only gate and its drop reasons;
  - the nothing-kept failure;
  - the `check_revision` migration (copy `migration.md` §1).
- [x] T024 [US1] Validate on the OOTA copy.
  - Run quickstart steps 1–9, with `PYTHONPATH` set to the worktree.
  - Write `specs/060-claim-provenance-review/validation-stage1.md`: the kept count, the `excerpt_misses` table, drop-reason counts and the zero-call evidence.
  - Run `sha256sum -c $SCRATCH/live_authority.sha`.
- [x] T025 [US1] File follow-up issues with `gh`; the GitHub MCP token is currently rejected. Each is a sub-issue of #748:
  - (a) #750: `aliases_digest` is in the model cache key, so an alias edit forces re-extraction (research R1);
  - (b) #751: the gitignored `grounding-refresh` skill needs a note-review step before its tables are useful.

**Checkpoint**: US1 complete. Open **PR 1** for #748 with T024's numbers, and wait for the GM's go-ahead before merging.

---

## Phase 4: Stage-2 foundation (blocks US2, US3 and US4)

**Purpose**: the reviewer's configuration, prompt, evidence identity and files on disk, all deterministic.

- [ ] T026 Add the reviewer's configuration.
  - In `pipelines/summary_native/schema.py`, declare `DEFAULT_NOTE_REVIEW_BACKEND`, `DEFAULT_NOTE_REVIEW_MODEL` and `DEFAULT_NOTE_REVIEW_MAX_TOKENS`. The defaults are `claude-code` and `sonnet` (**GM decision, 2026-12-11**). They must differ from `DEFAULT_DRAFT_BACKEND`/`DEFAULT_DRAFT_MODEL`.
  - In `server/grounding_config_shared.py`, add a strict `NoteReviewBlock` (pattern: `ExtractBlock`, about line 166), plus `note_review: NoteReviewBlock` on `SummaryNativeRun`.
  - In `pipelines/summary_native/resolve.py`, add a resolver, flag > `summary_native.note_review` > schema, mirroring the extract resolver (about line 162).
- [ ] T027 [P] Write `pipelines/summary_native/prompts/state.note_review.system.md` (FR-011, research R6).
  - It asks one question: does the cited evidence, read in context, support the full claim as written?
  - It covers actor, object, count, qualification, rumour versus fact, and, for a status row or thread tag, whether the evidence establishes that status or closure as of that scene.
  - The answer grammar is a first line of exactly `SUPPORTED`, `NOT SUPPORTED` or `UNCLEAR`, then one sentence.
  - It never mentions other notes.
- [ ] T028 Create `pipelines/summary_native/note_verdicts.py` (no LLM) with:
  - `evidence_id(note, shown)` per data-model.md "Evidence identity";
  - `verdict_key(evidence_id, config)`;
  - `build_user(note, targets)`: cited target texts with their citations first, then the note, its kind and fields, and its excerpts;
  - `parse_answer(text) -> (verdict, reason) | None`.
- [ ] T029 Add the stores to `pipelines/summary_native/note_verdicts.py`.
  - **Verdict store** `verdicts.json`, schema per data-model.md: `adopted` and `adoption_history`. Writes are locked and use `atomic_write_text`; a concurrent run is refused.
  - **Rulings file** `rulings.yaml`, schema per data-model.md.
  - **Eligibility** reader and writer for `eval_passes.json`.
  - **Refusals** per research R16: an unreadable or unknown-schema file refuses, naming it.
  - **Paths:** add `freshness.note_review_dir(root, audience)`, which returns `docs/summary_native/note_review[/audiences/<slug>]` using the slug rule of `freshness.audience_state_dir` (about line 426).
- [ ] T030 [P] Add `tests/test_note_verdicts.py`. It checks:
  - `evidence_id` changes when the note text, fields, an excerpt or the **cited** scene text change;
  - it does **not** change when another scene of the same chapter changes;
  - `verdict_key` changes with backend, model, `max_tokens` and prompt digest;
  - `parse_answer` accepts the three verdicts and rejects anything else;
  - store and rulings round trips;
  - refusal on unreadable files;
  - a second writer is refused while the lock is held.
- [ ] T031 Add `note_verdicts` to `GUARDED` in `tests/test_summary_native_no_llm.py`.

**Checkpoint**: the foundation is ready; US2, US3 and US4 can proceed (US3 and US4 in parallel with US2's UI work).

---

## Phase 5: User Story 2 — A reviewer judges whether evidence supports each note (Priority: P2)

**Goal**: `note-review` judges each located note, reuses verdicts campaign-wide, queues everything not supported or not judged, and lets the GM rule from the CLI and the page.

**Independent Test**: with a fake backend, review a fixture range, rule on two notes, extend the range by one chapter, and review again. Only the new notes are judged and both rulings still apply (SC-006, SC-009).

### Tests for User Story 2

- [ ] T032 [P] [US2] Create `tests/test_note_review.py`, using a fake backend that monkeypatches the shared model call. It covers:
  - verdicts are recorded;
  - a re-run makes zero calls (SC-006);
  - extending ch002–079 to ch002–080 calls only for new evidence ids;
  - an answer unreadable twice becomes `not_judged`, exits 3, sits in the queue and can be ruled;
  - the same-model refusal and `--allow-same-model`;
  - the no-evaluation refusal and `--allow-unevaluated` (both recorded in the run record);
  - adoption at first run start, switching on a completed range, and `--adopt`;
  - a restricted audience judges against authorized slices and writes under `audiences/<slug>/`;
  - `--dump-only` makes zero calls;
  - `--resume` continues from the journal.
- [ ] T033 [P] [US2] Create `tests/test_note_review_rulings.py`. It covers:
  - `note-review-rule` accept and reject;
  - a ruling survives `--force` with reworded reasons, and survives `--adopt` of a new configuration;
  - editing the **cited** scene voids the ruling and returns the note to the queue;
  - editing another scene does not;
  - an orphaned ruling is reported, never deleted;
  - an id not in the queue is refused without `--force`;
  - `--from` batches are all or nothing.
- [ ] T034 [P] [US2] Create `tests/test_note_review_accounting.py` (SC-007). Candidates equal kept plus dropped, including failed chunks' candidates, and every kept note has exactly one queue status.

### Implementation for User Story 2

- [ ] T035 [US2] Create `pipelines/summary_native/note_review.py` with the `note-review` command (contracts/cli.md, research R6, R7, R9, R15).
  - **Inputs:** load the range with `notes.load_checked`. Refuse when the resolved backend and model equal the manifest's, without `--allow-same-model`, or when the configuration has no pass record for the current prompt digest, without `--allow-unevaluated`.
  - **Adoption:** set it at the start of the run.
  - **Shown text:** compute it per note, as `notes.target_text` for the GM or the authorized slice for an audience, reusing the logic at `extract.py` about lines 470–492.
  - **Judging:** reuse cached verdicts by key. Dispatch the rest through `extract._run_pool`, ordered by cited target. Retry an unreadable answer once, then record it `not_judged`.
  - **Writes:** verdicts, then `<range>/state[/audiences/<slug>]/note_review/runs/<stamp>/record.json`, plus per-note `.user.md` and `.out.md` files.
  - **Completed-range adoption:** adopt this configuration when the run left zero notes `not_judged`.
  - **Output:** print counts and the queue by kind (SC-011). Exit 0, 3 or 4.
- [ ] T036 [US2] Add the queue and report.
  - In `pipelines/summary_native/note_verdicts.py`, build the queue (data-model.md "GM queue") and render `report.md`: counts by verdict and kind, queue by kind, not judged, orphaned rulings.
  - Add the `note-review-report` command to `note_review.py`.
- [ ] T037 [US2] Add the `note-review-rule` command to `pipelines/summary_native/note_review.py`: `--evidence-id`, `--accept` or `--reject`, `--note`, `--from FILE`, `--force`, `--audience`. It writes through `note_verdicts`.
- [ ] T038 [US2] In `pipelines/summary_native/cli.py`, register `note-review`, `note-review-report` and `note-review-rule` in `SUBCOMMANDS` (about line 35).
  - Reuse extract's flag definitions (about lines 64–122) for backend, model, endpoints, parallel, max-tokens, force, dump-only, resume and audience.
  - Add the new booleans `--adopt`, `--allow-same-model` and `--allow-unevaluated`.
  - Dispatch to `note_review`.
- [ ] T039 [US2] In `server/routers/summary_native.py`:
  - add `GET /run/note-review` and `GET /run/note-review-report` (SSE, built with `_base_cmd`, with the parameters in contracts/http.md), resolving through `per_run_service(run.note_review, …)`;
  - add `POST /note-review/rule`, which runs `note-review-rule --from <tempfile>`;
  - make `/status/{operation}` accept `note-review` (about line 1347);
  - add `_note_review_block` to the run status (about line 1067), shaped as in contracts/http.md.
- [ ] T040 [P] [US2] In `tests/test_summary_native_routes.py`, cover:
  - argv for every new route, with no defaults spelled in the router;
  - 400s for endpoints without dgx, `parallel < 1`, and `resume` combined with `force` or `dump_only`;
  - the shape of the status block;
  - the `POST` rule route's exit status.
- [ ] T041 [US2] In `frontend/src/views/grounding/SummaryNative.vue`, add the "Review notes" step between Extract and the synth steps (contracts/http.md):
  - counts, the adopted reviewer and an eligibility badge;
  - run controls with backend, model, endpoints, parallel and the three labelled override checkboxes;
  - a report link and a Rebuild button;
  - the GM queue table with **Accept the note** and **Reject the note**, single or for selected rows.
  - Add a Vitest component test beside the existing ones.
- [ ] T042 [US2] Add `frontend/e2e/summary-native-note-review.spec.ts`, modelled on `summary-native-claims.spec.ts`: run the review (stubbed), rule one note, see the counts change.

**Checkpoint**: US2 works on its own with `--allow-unevaluated`. Consumers still read unreviewed notes until US3.

---

## Phase 6: User Story 3 — Status rows and thread closures need a supporting judgment (Priority: P2)

**Goal**: every consumer reads the reviewed view. Unsupported prose is withheld, and status-bearing notes are held in place as `Unknown` or open with neutral text. Drafts record which view they used and go stale after a ruling.

**Independent Test**: quickstart step 20's table passes in `tests/test_note_review_view.py`, and no held or withheld note's text appears in any captured prompt (SC-008).

### Tests for User Story 3

- [ ] T043 [P] [US3] Create `tests/test_note_review_view.py`. It covers:
  - every row of quickstart step 20, building the NPC status section via `state_sections`, thread attachment via `thread_attach`, and capturing every synth prompt;
  - "later, status not stated" appears for a held row;
  - `view_sha256` changes exactly when a treatment changes;
  - unreadable verdicts refuse;
  - missing verdicts hold every status row.
- [ ] T044 [P] [US3] Create `tests/test_note_review_seam.py`, an AST test: `synth.py`, `annotate.py`, `thread_propose.py` and `delta/managed_grounding.py` never call `notes.load_checked`.

### Implementation for User Story 3

- [ ] T045 [US3] In `pipelines/summary_native/note_verdicts.py`, add `load_reviewed(range_dir, *, root, audience) -> Reviewed` (data-model.md "Reviewed", research R10, R11).
  - It applies the treatment table: rulings first, then the adopted configuration's verdict.
  - It substitutes the neutral copies with `dataclasses.replace`:
    - a status row becomes `Unknown`, `—`, `—`, with text `- <subject> | Unknown | — | — <citations>`;
    - a thread note becomes `ADVANCED`, with text `- [ADVANCED] **<thread>** — no reviewed detail <citations>`.
  - It computes `counts` and `view_sha256` (research R14).
- [ ] T046 [US3] Switch the consumers to `note_verdicts.load_reviewed`:
  - `pipelines/summary_native/synth.py` (about line 787);
  - `annotate.py` (about line 539);
  - `thread_propose.py` (about line 239);
  - `delta/managed_grounding.py` (about line 58).

  Each prints the counts line from contracts/cli.md and, when needed, the `review:` hint.
- [ ] T047 [US3] Record and check `view_sha256` (FR-023, research R14).
  - **Record it in:**
    - synth's run record and the draft input manifest (`synth.py` about line 1096);
    - `thread_propose` inputs (about line 295);
    - annotate's record;
    - managed-grounding inputs (`delta/managed_grounding.py` about lines 84–86);
    - the promotion manifest (`promotion/manifest.py` about line 152).
  - **Freshness:** add `freshness.check_review_fresh(range_dir, recorded, *, root, audience)`, and call it wherever notes freshness is reported today.
  - **Refusal:** `annotate` refuses a draft built from a different view.
- [ ] T048 [P] [US3] Replace "VERIFIED NOTES … every one already checked by code" with "CHECKED NOTES: bullets located in the session summaries; a note's citation shows where to verify it" in:
  - `pipelines/summary_native/prompts/state.prose_world.system.md`, `state.arc.system.md`, `state.campaign_threads.system.md`, `state.party.system.md`, `state.planning.system.md` and `state.prose.system.md`;
  - `synth.py` (about lines 290, 586 and 650).

  Leave `npc_dossier.*` and `npc_chunked.py` alone. Update any prompt golden tests that pin these strings, noting each in the PR.
- [ ] T049 [US3] Rewrite `tests/test_summary_native_claim_support_replay.py` for stage 2.
  - A recorded reviewer marks the 7 bad notes `NOT SUPPORTED`.
  - The `campaign_state` draft contains the 7 good claims and none of the 7 bad ones, by text and by prompt capture.
  - Remove T011's `xfail` marks.
- [ ] T050 [US3] Show the view on the synth steps.
  - In `server/routers/summary_native.py`, expose the view counts and review staleness per draft.
  - In `frontend/src/views/grounding/SummaryNative.vue`, show the view line and a stale badge on the synth steps. Building is never blocked.

**Checkpoint**: reviewed state now governs every draft; a ruling makes earlier drafts stale (SC-010).

---

## Phase 7: User Story 4 — Measure the reviewer before trusting it (Priority: P3)

**Goal**: `note-review-eval` scores any configuration offline or live, settles disputed labels with the GM, and records eligibility.

**Independent Test**: `note-review-eval --replay tests/fixtures/note_review/recorded_answers.json` gives identical reports twice with zero calls, and reports whether the bar was met.

### Tests for User Story 4

- [ ] T051 [P] [US4] Create `tests/test_note_review_eval.py`. It covers:
  - a replay is deterministic and makes zero calls;
  - per-category and per-`label_source` totals;
  - the bar computed over `in_bar` cases only;
  - `UNCLEAR` counts correct for an expected `NOT SUPPORTED` and wrong for an expected `SUPPORTED`;
  - `--disputed` writes exactly the derived cases where the run disagreed;
  - a pass record is written only by a live run from a campaign root;
  - exit codes 0, 1 and 4.

### Implementation for User Story 4

- [ ] T052 [US4] Add the `note-review-eval` command to `pipelines/summary_native/note_review.py` (contracts/cli.md).
  - It uses the same prompt assembly as `note-review`.
  - `--cases builtin|FILE`, `--record`, `--replay`, `--out`, `--disputed`.
  - It appends a pass record to `eval_passes.json`.
  - Register it in `pipelines/summary_native/cli.py`.
- [ ] T053 [US4] Add `GET /run/note-review-eval` to `server/routers/summary_native.py`. The report path is `docs/summary_native/note_review/eval/<stamp>-<backend>-<model-slug>.md`, with the slug rule in contracts/http.md.
  - Add the "Evaluate reviewer" panel to `frontend/src/views/grounding/SummaryNative.vue`.
  - Add the route tests to `tests/test_summary_native_routes.py`.
- [ ] T054 [US4] Draft the GM bar cases in `pipelines/summary_native/data/note_review_eval.json`: `label_source: "gm"`, `in_bar: true`, taken from the OOTA replay (`kept_provenance.json`) with their cited scene text. They are:
  - the Sarith Kzekarit row;
  - one `[RESOLVED]` the evidence does not establish;
  - one status inferred from silence;
  - a supported control for each.

  **The GM confirms each label** on a review page (the `review-pages` skill) before commit.
- [ ] T055 [US4] Settle the disputed labels (decision 2).
  - Run `note-review-eval` live on the Spark's `qwen4-35b-a3b-basalt` (`--backend dgx`; GM decision, 2026-12-11) and on `claude-code` `sonnet`, each with `--record` and `--disputed`.
  - Merge both disputed files into one review page. The GM rules on each case.
  - Write the answers back as `gm_ruled`, keeping `derived_expected`.
  - Re-score both recordings with `--replay`.
  - Commit `tests/fixtures/note_review/recorded_answers.json` and attach both reports to PR 2.
- [ ] T056 [US4] On the OOTA copy, run `note-review-eval` for the configuration to adopt. Confirm "bar met" and a record in `docs/summary_native/note_review/eval_passes.json`. Then show the GM the report and **ask before** writing the record to the live campaign's `docs/summary_native/note_review/eval_passes.json` (GM decision, 2026-12-11).

**Checkpoint**: an eligible reviewer configuration exists; `note-review` runs without overrides.

---

## Phase 8: Polish & cross-cutting

- [ ] T057 [P] Update `docs/cli/summary_native_howto.md` with:
  - a "Review notes" step between extract and synth;
  - the counts line;
  - ruling from the queue and the CLI;
  - evaluation and eligibility;
  - `migration.md` §2.

  Add a sentence to `CLAUDE.md` under "Grounding docs are an index": a draft's status rows and closures come only from reviewed notes, and rulings live in `rulings.yaml`.
- [ ] T058 On the OOTA copy, run quickstart steps 10–27.
  - Record the first full review's queue size by kind (SC-011), the extension re-run's call count (SC-009) and the stale-after-ruling check (SC-010) in `specs/060-claim-provenance-review/validation-stage2.md`.
  - Re-check `live_authority.sha`.
- [ ] T059 Run the full suites:
  - `pytest tests/`;
  - in `frontend/`: `npm test`, `npm run build`, and `PLAYWRIGHT_CHROME_EXECUTABLE_PATH=/usr/bin/google-chrome npm run test:e2e`.

  Compare against `baseline.txt`.
- [ ] T060 Make one `/code-review` pass over PR 2's diff. Every finding not fixed becomes a sub-issue of #749.
- [ ] T061 Open **PR 2** for #749 with the validation numbers and the evaluation reports. Wait for the GM's go-ahead before merging. Afterwards, remove the worktree and scratch copy.

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: after Setup. **Blocks** T021, the test deletion in US1, and all of US4.
- **US1 (Phase 3)**: after Phase 2. Produces PR 1.
- **Stage-2 foundation (Phase 4)**: after US1, whose located notes and `check_revision` it builds on. Blocks US2, US3 and US4.
- **US2 (Phase 5)**: after Phase 4.
- **US3 (Phase 6)**: after Phase 4. T049 needs US2's `note-review` (T035) to produce recorded verdicts; everything else is independent of US2.
- **US4 (Phase 7)**: after Phase 4 and Phase 2. T055 and T056 need GM time and model runs. US2 can be exercised with `--allow-unevaluated` until T056.
- **Polish (Phase 8)**: after US2–US4.

### Within each story

Tests are written first and fail; then implementation. In US1: T012 → T013 → T014 → T015 → T016, then T017–T019; T021 only after T007 is committed.

### Parallel opportunities

- T003 runs alongside T001 and T002.
- T006 runs alongside T004 and T005.
- T008–T011 (US1 tests) run in parallel; T020, T022 and T023 run alongside the `notes.py` work.
- T027 and T030 run alongside T028 and T029.
- US2's T032–T034, US3's T043–T044 and US4's T051 run in parallel once Phase 4 is done.
- T048 (prompt wording) runs alongside T045–T047.

## Parallel examples

```text
# US1 tests together:
T008 tests/test_summary_native_extract_gate.py
T009 tests/test_summary_native_notes.py::TestClaimSupport
T010 tests/test_summary_native_routes.py (support drops test)
T011 tests/test_summary_native_claim_support_replay.py

# After Phase 4, three stories' tests together:
T032 tests/test_note_review.py
T043 tests/test_note_review_view.py
T051 tests/test_note_review_eval.py
```

## Implementation strategy

1. **MVP = US1 (PR 1).** Extraction is usable again: about 3,600 kept instead of 7 on OOTA, at the exposure published documents had before spec 053. Stop, validate (T024), open PR 1, and wait for the go-ahead.
2. **Stage 2 in one PR**, built in this order:
   - foundation;
   - US2 (judging and ruling);
   - US3 (the view governs drafts);
   - US4 (evaluation and eligibility; GM time for T054 and T055).

   US3 is what makes the reviewer matter to drafts. Do not open PR 2 without it.
3. **GM checkpoints inside the tasks:**
   - T026, the default reviewer model;
   - T054, the bar labels;
   - T055, the disputed labels;
   - T056, copying the pass record to the live campaign;
   - both PR merges.
