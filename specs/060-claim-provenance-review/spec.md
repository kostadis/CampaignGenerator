# Feature Specification: Provenance-only extraction gate and a reviewer for what notes mean

**Feature Branch**: `060-claim-provenance-review`

**Created**: 2026-12-11

**Status**: Stage 1 shipped (PR #752, closes #748). **Stage 2 dropped** (#749 closed as not planned, 2026-12-11); see [Outcome](#outcome-2026-12-11). Everything below about a reviewer, verdicts, rulings or held notes (US2–US4, FR-010 onward) is a record of the design that was not built.

**Input**: Issues [#748](https://github.com/kostadis/CampaignGenerator/issues/748) (stage 1, with [the measurements comment](https://github.com/kostadis/CampaignGenerator/issues/748#issuecomment-7624344703)) and [#749](https://github.com/kostadis/CampaignGenerator/issues/749) (stage 2). Supersedes the extraction half of spec `053-check-claim-support`.

## Background

Spec 053 made code decide whether a note's wording is supported by its cited excerpt. Since it landed on 2026-11-30, that check has kept almost nothing from real model output:

| Run | Date | Kept |
|---|---|---|
| 20 earlier runs across four campaigns, no meaning check | Oct 9 – Dec 4 | 71–100%, most above 96% |
| Hillsfar ch061–063 | Dec 6 | 0 of 229 |
| Out of the Abyss ch002–080 | Dec 11 | 7 of 4,747 |

A replay of the cached Out of the Abyss output, with the meaning check removed and only the provenance checks left, keeps 3,630 of 4,747 notes. The same replay shows the cost: all seven unsupported Storm Giants claims from #641 carry verbatim excerpts and pass a provenance-only check.

The boundary decided in #748: **code verifies where the evidence came from; a reviewer judges what it means.**

## Outcome (2026-12-11)

Stage 1 shipped. Stage 2 was dropped by the GM after a trial, so no reviewer judges what a note means, and none is planned.

**Why.** A grounding-document line is a search key, not a fact. The GM uses it to find the scene in mempalace, and the summary that comes back is the authority. What a line must get right is its pointer: the scene it cites. The provenance-only gate guarantees that, because a kept note's excerpt really is in the scene it cites. A wrong claim with a right pointer, such as "raising Orsik", still leads the GM to the summary that says Unla Key. Errors in the grounding documents are acceptable. A GM workload that grows with the number of notes is not.

**What the trial showed.** The trial ran throwaway scripts outside the repository, with a draft reviewer prompt:

| Judge | Storm Giants bar (14) | Derived labels agreed (229) |
|---|---|---|
| Claude Code Sonnet | 14 | 192 |
| Codex CLI (default model) | 12 | 201 |
| Basalt `qwen4-35b-a3b-basalt` (Spark) | 11 | 165 |
| Clef, stock head, cut at 50% | 9 | 148 |
| Clef, tuned head, cut at 50% | 10 | 124 |

- **Real notes:** on a random 300 of the 3,985 kept Out of the Abyss ch002–080 notes, Codex rejected 93 (31%). By kind, it rejected 58% of status rows, 42% of party notes, 39% of world notes, 38% of thread notes, 33% of concluded notes and 14% of event notes. Across the range that is about 1,200 notes for the GM to rule on, plus every new chapter.
- **Clef as a bulk filter:** Clef's high scores could not be trusted. Stock Clef scored three of the seven #641 errors above 80%. Its low scores were reliable on the evaluation set, but none of Codex's 93 rejections on real notes scored below 20%.

The evaluation set (`pipelines/summary_native/data/note_review_eval.json`) and its fixture test remain. They are the starting point for any later design. Such a design would need a GM cost bounded per session, not per note.

## Clarifications

### Session 2026-12-11

- Q: Who gives the verdict on whether a note's cited evidence supports it? → A: A model judges every note; the GM rules on every note not judged supported. Supported verdicts are not individually reviewed.
- Q: What happens to a status row or a resolved/abandoned tag with no verdict? → A: It fails closed. The status renders Unknown and the thread stays open until a verdict or GM ruling supports it. A model's supported verdict is enough; a GM ruling is not required.
- Q: Can drafting use a prose note with no verdict? → A: Yes, as before spec 053. The reviewer removes a prose note only once it has judged it.

### Session 2026-12-11 (after plan review)

- Q: Where do the GM's rulings live, the shared review store or a campaign rulings file? → A: Spike first. Stage about 50 Out of the Abyss items into the shared review store, rule on them, and decide with the measured cost. Until then the plan carries both options.
- Q: After the spike, which? → A: A campaign rulings file (`spike-review-store.md`). In the shared store, every ruling rewrote the authority ledger and made drafts stale, a reject counted as pending, a copied campaign was refused, and restricted audiences could not be held.
- Q: How are the evaluation set's expected verdicts settled, given that about 199 are derived from rules that judged only the excerpt? → A: Review only disputed. A Spark model and Claude judge every derived case; the GM rules only on cases where either model disagrees with the derived label. The 14 hand-checked Storm Giants rows are labelled as they stand.
- Q: Which model reviews by default? → A: Its own configuration (`grounding.yaml summary_native.note_review`). The review refuses when its resolved backend and model equal those of the extraction run that produced the notes, unless the GM passes an explicit override for a deliberate experiment.

### Session 2026-12-11 (plan review findings adopted)

These follow from the plan review. They do not reopen Q1–Q3; each applies one of them to a case the first draft got wrong.

- A verdict and a ruling are about a note and its evidence, not about a range. Ranges are extended every session, so both are kept campaign-wide and survive range extension, re-extraction and a change of reviewer.
- "Latest note wins" decides thread and NPC status. Removing a note from that ordering can therefore close a thread or revive an old status on a verdict nobody reviewed. A status-bearing note that is not supported keeps its place in the ordering, treated as `Unknown` or open, and only its text is withheld.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Extraction keeps located notes again (Priority: P1)

A GM extracting notes for a campaign's grounding documents gets back the notes whose evidence demonstrably exists at the cited place. A note is not dropped because its wording differs from its excerpt. A note is dropped, with a stated reason, when:

- its citation is bad;
- it has no support excerpt;
- an excerpt is not in the cited place;
- a quotation is not verbatim.

**Why this priority**: Extraction is unusable today (0.15% kept on Out of the Abyss, 0% on Hillsfar). Nothing downstream can be built or refreshed until this is fixed.

**Independent Test**: Re-check the cached Out of the Abyss ch002–080 extraction output under the new rules without calling a model. Compare the kept count and the drop reasons with today's.

**Acceptance Scenarios**:

1. **Given** the note "Thorin, Ront, and Prince Derendil are assigned to haul water barrels from the waterfall" with the excerpt "Thorin, Ront, and Prince Derendil were marched to the waterfall to haul small barrels of water", found verbatim in the cited scene, **When** the chunk is checked, **Then** the note is kept and recorded as located but not reviewed.
2. **Given** an excerpt that differs from the cited scene only in curly versus straight quotation marks or apostrophes, **When** the chunk is checked, **Then** the excerpt counts as found, and the stored excerpt is the summary's own text at that position.
3. **Given** an excerpt that appears verbatim in a different scene of the same chunk but not in the cited one, **When** the chunk is checked, **Then** the note is dropped, and the drop reason names the scene where the excerpt does occur.
4. **Given** an excerpt that has been edited, elided with "...", or is absent from the source, **When** the chunk is checked, **Then** the note is dropped as not found at the cited target.
5. **Given** a chunk whose model output contains candidate notes but where every candidate is dropped, **When** extraction finishes, **Then** the run is reported as failed for that chunk, naming its most common drop reasons and listing every candidate. It is not reported as a success. A cached chunk in this state is reported the same way without a new model call.

---

### User Story 2 - A reviewer judges whether evidence supports each note (Priority: P2)

After extraction, the GM runs a review over a chosen range. Each kept note gets a verdict, supported, not supported or unclear, with a one-sentence reason. The GM sees every note that was not judged supported, with its citation, excerpt and reason, and rules on it. Notes judged supported continue without individual attention. Verdicts and rulings carry over when the range is later extended or the notes are re-extracted unchanged.

**Why this priority**: Stage 1 alone returns extraction to the exposure every published document had before spec 053: actor swaps, dropped hedges and rumour stated as fact all pass. This story restores that protection without code rules about meaning.

**Independent Test**: Run the review over the Storm Giants evaluation set (seven unsupported claims from #641 and their seven corrected controls). Then run it over a real range, rule on a few notes, extend the range by one chapter, and run it again.

**Acceptance Scenarios**:

1. **Given** the note "Vardis casts forcecage against her" with a verbatim excerpt from a scene where Unla Key casts it, **When** the note is reviewed, **Then** the verdict is not supported, and the reason names the actor.
2. **Given** the note "They are allies of Everlund" citing a scene where the party poses as Everlund diplomats, **When** the note is reviewed, **Then** the verdict is not supported or unclear, and the note appears in the GM's queue.
3. **Given** a faithful paraphrase that uses different words from its source, **When** it is reviewed, **Then** the verdict is supported.
4. **Given** a note the GM has accepted or rejected, **When** the review is run again, with the same reviewer or a different one, **Then** the GM's ruling stands for as long as the note and its evidence are unchanged.
5. **Given** a range whose notes and evidence are unchanged since the last review, **When** the review is run again, **Then** no model call is made.
6. **Given** a reviewed range ch002–079, **When** the GM extends it to ch002–080 and reviews it, **Then** model calls are made only for notes whose note or evidence is new, and every earlier ruling still applies.
7. **Given** a note whose review call failed or produced an unreadable answer twice, **When** the run ends, **Then** the note is listed as not judged, and the GM can rule on it directly.

---

### User Story 3 - Status rows and thread closures need a supporting judgment (Priority: P2)

Code acts directly on an NPC's status, location and disposition, and on a thread note's tag: it builds tables and decides whether threads are open by taking the latest note. These values take effect only when the evidence supporting them has been judged. A note that has not been judged supported can never change the answer by disappearing from the order.

**Why this priority**: Prose notes are read by a person and checked against their citations. A status value goes into a table with no reader in between. The replay kept `Sarith Kzekarit | Alive | … | Allied with party` on the excerpt "A drow prisoner with a deeply personal grievance against his former captors."

**Independent Test**: Build the NPC status section and the thread sections from a fixture containing status rows and thread notes in every verdict and ruling state. Inspect each row, each thread's open or closed state, and what text reaches each prompt.

**Acceptance Scenarios**:

1. **Given** a status row judged supported, **When** the NPC status section is built, **Then** the row's values appear as today.
2. **Given** a status row that is not supported or unclear, not ruled, or rejected by the GM, **When** the section is built, **Then** the row keeps its place in the NPC's order but shows `Unknown`, `—`, `—`. An older row's values do not become current because of it, and its text reaches no prompt or reference file.
3. **Given** a status row with no verdict, including one carried from a range extracted before this feature, **When** the section is built, **Then** it fails closed in the same way: `Unknown`, its place kept, its text withheld.
4. **Given** a thread whose latest note is not supported, **When** threads are attached, **Then** the thread stays open. An earlier `[RESOLVED]` note does not close it.
5. **Given** a `[RESOLVED]` or `[ABANDONED]` note that is not supported or has no verdict, **When** threads are attached, **Then** it does not close the thread.
6. **Given** a status row or thread note that is not supported and is then accepted by the GM, **When** the sections are rebuilt, **Then** it takes effect as written.

---

### User Story 4 - Measure the reviewer before trusting it (Priority: P3)

The GM can score any backend and model against a fixed evaluation set before letting it judge real notes, and compare a local model with a hosted one on the same cases. A configuration that has not met the bar for the current review prompt is not used on real notes unless the GM explicitly says so.

**Why this priority**: The reviewer replaces 868 lines of rules whose every case is now an evaluation case. Without a score, there is no way to know whether the replacement is better.

**Independent Test**: Run the evaluation offline against recorded verdicts, then live against two different models, and compare the two reports. Then try a review with a configuration that has not met the bar.

**Acceptance Scenarios**:

1. **Given** the evaluation set, **When** it is run against a chosen backend and model, **Then** a report lists each case, its expected verdict, the verdict given and where the label came from, with totals per category.
2. **Given** recorded verdicts, **When** the evaluation runs offline, **Then** it makes no model call and gives the same result every time.
3. **Given** a new phrasing that the reviewer misjudges, **When** the GM adds it, **Then** it becomes a new evaluation case, not a new rule in the extraction check.
4. **Given** derived cases on which a Spark model or Claude disagrees with the derived label, **When** the GM rules on each disputed case, **Then** the label becomes the GM's. Cases where both models agree with the derived label keep it.
5. **Given** a configuration with no passing evaluation for the current review prompt, **When** the GM runs a review with it, **Then** the review refuses and names the missing evaluation, unless the GM passes the explicit override.

---

### Edge Cases

- **Several cited targets**: a note citing two scenes is reviewed against both, and each support excerpt must be found in the target it names.
- **Repeated excerpt**: an excerpt that occurs more than once in its target, without a position, is dropped as ambiguous, as today. An exact occurrence takes precedence over one found only after folding quotation marks.
- **Legacy notes with no support excerpts** (carried from runs before spec 053): they are reviewed against their cited targets like any other note.
- **A later status in the same chunk**: the reviewer judges only whether the cited evidence supports the row. Ordering several rows for the same NPC by chapter and scene stays a code decision, as today.
- **Range extension**: verdicts and rulings for unchanged notes carry over to the longer range.
- **Summary corrected after a verdict**: the evidence has changed, so the verdict and any ruling no longer apply. The note needs a new verdict and, if one is required, a new ruling.
- **Change of reviewer**: verdicts from a different reviewer configuration do not count until that configuration is adopted (FR-024). Rulings are unaffected.
- **Reviewer failure**: a backend error or an unreadable answer records no verdict. It is a run failure, reported as such, and never recorded as not supported.
- **Unreadable verdicts or rulings**: building a draft refuses, naming the file. It does not treat the notes as never reviewed, because that would readmit notes judged not supported.
- **Restricted audience**: a review run for a restricted audience sees only the evidence that audience may see. Its verdicts are bound to that evidence and contain nothing withheld from it.
- **Empty selection**: a review with no range or notes selected refuses to run.
- **Same model as the extractor**: the review refuses unless the GM passes the explicit override.

## Requirements *(mandatory)*

### Functional Requirements

**Stage 1: provenance-only extraction gate (#748)**

- **FR-001**: A candidate note MUST be kept when all of these hold:
  - its citation is well formed and inside the chunk;
  - it has at least one support excerpt;
  - each support excerpt is found in the target it names, at its stated position or uniquely;
  - every double-quoted span is found verbatim in the chunk.
- **FR-002**: "Found" MUST mean exact, or equal after folding typographic quotation marks and apostrophes, character for character. Letter case, whitespace, punctuation, wording and markup stay strict. The stored excerpt and its position MUST be the summary's own text at the located span.
- **FR-003**: The extraction check MUST NOT drop a note because its wording, actor, object, count, qualification, later status or closure tag is judged unsupported by its excerpt. Rules that decide those questions MUST be removed from the extraction check.
- **FR-004**: Existing structural checks MUST keep their current behaviour:
  - nested bullets;
  - missing or invalid citations;
  - a note with no material assertion;
  - section tags and status-row format;
  - level rows stated in the cited text;
  - a status row with no values naming its NPC in the excerpt.
- **FR-005**: When an excerpt is not found at its cited target but occurs in another target of the chunk, the drop reason MUST name that target.
- **FR-006**: A kept note MUST be recorded as located and not reviewed. No output or prompt may describe an unreviewed note as verified or supported.
- **FR-007**: A chunk with at least one candidate note and none kept MUST be reported as failed, with its most common drop reasons and every candidate listed. A run with such a chunk MUST NOT report success. Re-checking a cached chunk that keeps nothing MUST NOT make a model call by itself.
- **FR-008**: Notes checked under the retired rules MUST NOT be reused as if checked under the new ones. Extraction output whose model inputs are unchanged MUST be re-checkable under the new rules without a new model call.
- **FR-009**: Every case the retired rules rejected or accepted MUST be preserved as an evaluation case, with its derived expected verdict and a record of where the label came from. This covers every test that exercised them, together with the seven Storm Giants pairs.

**Stage 2: reviewer (#749)**

- **FR-010**: The GM MUST be able to run a review over an explicitly chosen range. Each kept note in it receives one verdict, supported, not supported or unclear, with a one-sentence reason. The verdict is given by a model; the GM rules on every note not judged supported or not judged at all (FR-015). A supported verdict is not individually reviewed.
- **FR-011**: The question asked of every note, whatever its kind, MUST be the same: does the cited evidence, read in context, support the full claim as written?
- **FR-012**: A verdict MUST be based only on the note, its support excerpts and the full text of its cited targets, as the run's audience may see them. The reviewer MUST NOT see other notes.
- **FR-013**: Verdicts MUST be stored apart from the checked notes and kept campaign-wide. A verdict MUST be reused without a model call whenever the note, the evidence shown and the review configuration are unchanged, whichever range or extraction run the note came from.
- **FR-014**: Every note not judged supported, and every note not judged at all, MUST appear in a GM-readable queue with its text, citation, excerpts and reason. No note may disappear without a record.
- **FR-015**: The GM MUST be able to accept or reject any queued note, including one not judged at all. A GM ruling MUST:
  - outrank a verdict;
  - be kept campaign-wide;
  - be bound only to the note and the evidence it was made on, never to the reviewer, its configuration or the wording of its reason.
- **FR-016**: A prose note (event, concluded, world, party, or a thread note that sets no status) MUST be handled as follows:
  - **No verdict yet:** it remains usable by drafting, as every note was before spec 053, and is not described as verified.
  - **Not supported, or rejected:** its text MUST NOT reach any draft, prompt or reference file.
- **FR-017**: A status-bearing note (a status row, or a thread note that a code decision orders) MUST take effect as written only when supported by a verdict or accepted by the GM. Otherwise, whether it has no verdict, is not supported, is unclear or is rejected, it MUST keep its place in every latest-note decision, treated as:
  - `Unknown` (status row);
  - an open, non-closing note (thread note).

  Its text MUST NOT reach any draft, prompt or reference file.
- **FR-018**: A verdict or ruling MUST NOT change a note's stored text.
- **FR-019**: The reviewer MUST respect the audience of the run it belongs to, as extraction does.
- **FR-020**: A review MUST use the same backend and model option names and meanings as extraction and audit. Its defaults MUST come from its own configuration, not extraction's. It MUST refuse when its resolved backend and model equal those of the extraction run that produced the notes, unless the GM passes an explicit override.
- **FR-021**: Running a review, following its progress, opening its queue and report, and ruling MUST be reachable from the web UI and from the command line.
- **FR-022**: The evaluation set MUST run offline against recorded verdicts and live against a chosen backend and model, reporting a score per category and per model, and recording whether the bar (SC-004) was met for the current review prompt.
- **FR-023**: Every output built from the reviewed notes (drafts, thread proposals, annotations, managed-grounding inputs) MUST record which reviewed state it was built from. It MUST be reported stale when a verdict or ruling that changes that state is recorded later.
- **FR-024**: The review configuration whose verdicts count MUST be fixed for the campaign and audience when the first review starts. A different configuration's verdicts MUST count only after it has completed a review of a range, judging every note in it, or when the GM explicitly adopts it. A partly completed review MUST NOT make the verdicts already recorded stop counting.
- **FR-025**: A review MUST refuse a configuration with no passing evaluation for the current review prompt, unless the GM passes an explicit override. The override is recorded in the run.
- **FR-026**: When verdicts or rulings cannot be read, building any output from the reviewed notes MUST refuse, naming the file. It MUST NOT proceed as if the notes had never been reviewed.

### Key Entities

- **Candidate note**: one bullet or row the extractor wrote, with its citations and support excerpts.
- **Support excerpt**: a short passage the extractor claims is copied from a named target, optionally with its position. Once located, it is stored as the summary's own text at that position.
- **Located note**: a candidate whose citations and excerpts were all found where it says. It carries no judgment about meaning.
- **Evidence identity**: the note's identity and text, its support excerpts, and the exact text of each cited target shown to the reviewer.
- **Verdict**: supported, not supported or unclear, with a reason. It is bound to one evidence identity and one review configuration.
- **GM ruling**: accept or reject, bound to one evidence identity only. It outranks a verdict.
- **Status-bearing note**: a status row, or a thread note whose tag code uses to decide whether a thread is open.
- **Reviewed state**: the effective treatment of every note in a range: as written, withheld, or treated as `Unknown` or open. Each output built from it records an identity for it.
- **Evaluation case**: a note, its evidence, the expected verdict and where that label came from (derived, GM-ruled, or hand-checked). Used only to score reviewers.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Re-checking the cached Out of the Abyss ch002–080 output keeps at least 3,600 of its 4,747 notes, against 7 today, with zero model calls.
- **SC-002**: In that re-check, zero support excerpts are dropped whose only difference from the cited target is quotation marks or apostrophes.
- **SC-003**: A chunk in which every candidate is dropped is never reported as a successful run (0 of the seeded cases).
- **SC-004**: On the Storm Giants evaluation set, extended with GM-labelled status-row and closure cases (at least the Sarith row and one false closure), a configuration eligible for use judges every unsupported case not supported or unclear, and every supported control supported.
- **SC-005**: The evaluation report gives a score per category for each backend and model run against the full set of preserved cases.
- **SC-006**: Re-running a review over an unchanged range makes zero model calls.
- **SC-007**: Every candidate note in a run is accounted for exactly once: kept, in the drop report, or in the GM's queue.
- **SC-008**: In a replay containing status rows and thread notes in every verdict and ruling state, zero values that are not supported or not accepted appear in the NPC status section or close a thread. Zero earlier values become current because a later note was not supported.
- **SC-009**: Extending a reviewed range by one chapter makes model calls only for notes whose evidence identity is new, and 100% of earlier rulings still apply.
- **SC-010**: After a ruling changes the reviewed state of a range, 100% of drafts built from that range before the ruling are reported stale.
- **SC-011**: The first full review of Out of the Abyss ch002–080 reports the size of the GM's queue by note kind, so the cost of Q1 is measured rather than assumed.

## Assumptions

- This reverses spec 053's research decision that "a second generative judge introduces another precision decision and another model call". The reversal is recorded here because the measured keep rate is 0.15%, and the rule set grew from 329 to 868 lines in a week without improving it.
- Grounding documents remain an index, and the session summaries remain the authority. The reviewer narrows what reaches a draft; it does not make a draft canon.
- Dossier drafting and verification from spec 053 (#506: counts, ordinals, same-citation contradictions) are unchanged and out of scope.
- The feature changes state on disk in two ways and ships a migration document for both (`migration.md`):
  - checked notes gain a check revision; old ones are refused until re-checked with no model call;
  - status-bearing notes fail closed until a range is reviewed.
- The 70% and 65% figures quoted in #748 for the #747 stopgap could not be reproduced: that code is not on any branch. The baseline is current `main`.
- The extraction prompt does not change in stage 1. The unit the reviewer judges is the note as written; the support line's `assertion` field is kept in the grammar but never compared.
- The reviewer runs per note, which makes it a good workload for a local model. Comparing a local model and a hosted one on the evaluation set is an expected use, not an optimisation target.
- The `grounding-refresh` skill, which lives outside this repository, must gain a review step before its tables are useful again. That change is tracked separately.
