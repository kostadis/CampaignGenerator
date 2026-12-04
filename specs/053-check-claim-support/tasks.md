# Tasks — Check claims against their cited evidence

[Specification](spec.md) · [Plan](plan.md) · [Research](research.md) · [Data model](data-model.md) · [Evidence and findings contract](contracts/evidence-and-findings.md) · [Validation guide](quickstart.md)

All paths are relative to the repository root. Use disposable campaigns for replays. Each story has a separate acceptance check so that extraction, drafting and verification can be evaluated independently.

## Phase 1 — Setup

- [X] T001 Run the existing extraction, dossier and review suites listed in `specs/053-check-claim-support/quickstart.md`. Record the baseline in that guide, including which existing numeric findings already appear in the review interface and which appear in the CLI.

## Phase 2 — Reference cases

- [X] T002 [P] Assemble the seven Storm Giants bad/corrected claim pairs from SC-001 in `tests/fixtures/claim_support/stormgiants/`. Store the reviewed excerpts, original scene IDs, speakers and expected drop reason for each pair. Include the case where the correct and incorrect casters both appear in the excerpt.
- [X] T003 [P] Assemble the Manshoon evidence from 068.05, 069.05 and 070.02 in `tests/fixtures/claim_support/manshoon/`. Preserve the checked History and seed the two erroneous prose sentences in a separate draft. Label invented controls for a genuinely distinct third individual and an unresolved identity.

## Phase 3 — US1 · Keep unsupported notes out of prep (P1)

**Independent acceptance.** An offline build, extraction and synthesis drops all seven incorrect notes, retains all seven corrected notes and produces no false Everlund alliance claim. Covers FR-001–004 and FR-008, SC-001–002 and the audience portion of SC-004.

- [X] T004 [P] [US1] In `tests/test_summary_native_notes.py`, test support attachments on each note kind, malformed and orphan attachments, quoted dialogue, repeated excerpts and multi-target support. Assert stable note IDs and distinguish legacy checked notes from newly supported notes.
- [X] T005 [P] [US1] Add source-comparison tests in `tests/test_summary_native_claim_support.py` using T002. Include subject/object reversal, reported speech, pretense, ambiguity, an admitted alias, a resolvable pronoun, a faithful paraphrase, the right fact at the wrong anchor, and a compound note with one invented clause.
- [X] T006 [P] [US1] In `tests/test_summary_native_extract.py` cover fresh extraction, sibling-cache reuse, legacy raw/checked data, explicit rechunk, interrupted resume and unusable backend output. Assert content drops and failed runs remain distinguishable.
- [X] T007 [US1] Implement the attachment grammar in `pipelines/summary_native/notes.py` and `pipelines/summary_native/prompts/state.extract.system.md`. Bind each attachment only to its candidate, resolve its exact excerpt in the cited target and store accepted evidence outside the note text. Preserve structural and direct-quotation error precedence.
- [X] T008 [US1] Implement material-assertion comparison in `pipelines/summary_native/claim_support.py` and invoke it from `pipelines/summary_native/notes.py` for all note kinds. Independently check clause coverage, participant roles, count and qualifications against the authorized source context. Drop a whole candidate if any material assertion lacks support. Give the affected assertion, target and specific discrepancy in the existing drop report.
- [X] T009 [US1] In `pipelines/summary_native/extract.py` and `pipelines/summary_native/notes.py`, bind the support contract revision to fresh, cached and resumed chunks. Preserve per-chunk provenance for mixed legacy ranges and existing audience staging and retry behavior. Re-extract incompatible raw output when modern support is requested.
- [X] T010 [US1] In `tests/test_summary_native_synth.py` and `tests/test_summary_native_authority_leaks.py`, replay the sole-source Everlund error through synthesis and repeat with decisive evidence withheld from a player. Inspect checked inputs, prompts, drafts, report excerpts and counts. Verify failed regeneration preserves prior published outputs.

## Phase 4 — US2 · Preserve counts across NPC encounters (P1)

**Independent acceptance.** Identity and Last Observed State both preserve the supported count across the three Manshoon chapters. Explicit evidence of another individual permits a larger count. Covers FR-005 and the drafting portion of SC-003.

- [X] T011 [P] [US2] In `tests/test_summary_native_npc_chunked.py`, exercise T003 through map and reduce. Verify the reducer receives the checked chronology and the instruction for counting individuals. Include an unresolved identity and a supported third individual.
- [X] T012 [P] [US2] Trace non-chunked drafting and authored corrections in `pipelines/summary_native/npc_draft.py` and cover the active prompt and preservation of manual evidence in `tests/test_summary_native_npc_draft.py`.
- [X] T013 [US2] Update `pipelines/summary_native/prompts/npc_dossier.reduce.system.md` and the active single-pass equivalent in `pipelines/summary_native/prompts/npc_dossier.system.md`. Require a cited basis for a distinct individual, preserve uncertainty when identity is unresolved, and apply the rule to both prose sections.
- [X] T014 [US2] Run a representative dossier drafting replay using `tests/fixtures/claim_support/manshoon/` and record the actual Identity and Last Observed State outcomes, backend and range in `specs/053-check-claim-support/quickstart.md`. Distinguish generated wording from seeded offline results.

## Phase 5 — US3 · Review a disputed dossier sentence (P2)

**Independent acceptance.** Verifying the seeded dossier locates both erroneous sentences and the checked History evidence. Correcting them clears both advisories. An advisory-only dossier is eligible for publication, while a separate blocking error still prevents publication. Covers FR-006–008 and SC-003–004.

- [X] T015 [P] [US3] In `tests/test_summary_native_noise.py` and `tests/test_summary_native_npc_verify.py`, cover both disputed prose sentences, equivalent ordinals, a number attached to another group, chapter numbers and a disagreement about the victim. Include distinct events in one scene as a negative control.
- [X] T016 [P] [US3] In `tests/test_summary_native_review_verification_adapter.py` and `tests/test_summary_native_npc_publish.py`, specify CLI/review parity, unique findings per affected sentence, advisory-only publication and blocking citation/quote failures. Include edits to History alone and to the cited evidence.
- [X] T017 [US3] Extend `pipelines/summary_native/noise.py` to compare the counted referent and check same-event roles against cited material and checked bullets. Reuse existing token normalization, citation binding and idiom exclusions. Return both comparison details for a single discrepancy.
- [X] T018 [US3] Expose the shared comparisons through full and scoped verification in `pipelines/summary_native/npc_verify.py` and `pipelines/summary_native/review/verification.py`. Display the section, line, sentence, target, permitted excerpt and conflicting checked bullet where applicable. Deduplicate overlapping checks and preserve blocking verdict rules.
- [X] T019 [US3] Exercise correction and reverification through `tests/test_summary_native_review_verification.py` and `tests/test_summary_native_review_routes.py`. Verify affected advisories clear or update after prose, History and evidence edits. Verify restricted reports contain no findings or counts derived from withheld material.

## Phase 6 — Operator documentation and verification

- [X] T020 [P] Document the support metadata, `unsupported-claim` report, legacy/re-extraction behavior and advisory correction workflow in `docs/cli/summary_native_howto.md`.
- [X] T021 Run the acceptance matrix in `specs/053-check-claim-support/quickstart.md`. Verify the extraction launcher and dossier review show the same findings as the CLI through `tests/test_summary_native_routes.py` and `tests/test_summary_native_review_routes.py`. Record kept/dropped counts by note kind, faithful controls lost, reason distribution, model call counts and elapsed time. Compare identical canned output through the two backend routes and run adjacent regression suites.

## Dependencies and delivery

- After T001, T002 and T003 can run together. US1 uses T002. US2 and US3 use T003 and can proceed independently of each other because verification uses a seeded draft. Join the three stories for T021.
- **US1 parallel work:** T004, T005 and T006 own separate test files. Run those cases before T007–T009, then demonstrate T010 as the first deliverable.
- **US2 parallel work:** T011 and T012 cover separate drafting paths. T013 applies the prompt change to both. T014 checks actual wording.
- **US3 parallel work:** T015 covers detection while T016 covers publication and presentation. T017 supplies the comparison used by T018 and T019.
- **First increment:** Deliver US1 through downstream synthesis, including audience and legacy handling. Add the dossier drafting and verification increments against the same Manshoon evidence. T020 can proceed once both report formats are settled.
