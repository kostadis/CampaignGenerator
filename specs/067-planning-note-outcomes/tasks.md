---
description: "Dependency-ordered implementation tasks for Planning Note Outcomes"
---

# Tasks: Planning Note Outcomes

**Input** [Specification](spec.md), [implementation plan](plan.md), [research](research.md), [data model](data-model.md), [synthesis contract](contracts/planning-synthesis.md), and [validation quickstart](quickstart.md)

**Format** `[Task ID] [P?] [Story?] Description`. `[P]` identifies work that can run concurrently with the stated prerequisites in place. Paths are relative to the repository root.

## Phase 1: Setup

- [X] T001 Run the pre-change focused suite in `tests/test_summary_native_planning.py`, `tests/test_summary_native_authority_freshness.py`, `tests/test_summary_native_authority_routes.py`, and `tests/test_planning_note_selector_routes.py`. Record commands, environment constraints, and baseline results in `specs/067-planning-note-outcomes/validation.md`.
- [X] T002 Prepare a disposable Phandalin-style fixture from `tests/fixtures/summary_native/party_planning/` in the stubbed CLI harness in `tests/test_summary_native_authority_freshness.py`, with three eligible plots and exact-file and scoped-glob selectors. Extend the disposable mixed-audience fixture in `tests/test_summary_native_authority_leaks.py`.

## Phase 2: Foundational Inputs and Freshness

- [X] T003 [P] Add regressions in `tests/test_summary_native_authority_audience.py` and `tests/test_summary_native_authority_selection.py` for a selected file with public and private anchors, a restricted selector with sufficient authorized coverage, and a restricted selector with missing required coverage. Inspect persisted selector data and diagnostics for private record IDs and source details.
- [X] T004 [P] Extend `tests/test_summary_native_authority_freshness.py` to cover selected note byte edits, addition or removal of glob members, reviewed record revisions, dependency changes during synthesis, and selected-note drafts created before the new run provenance. Include a control for planning without configured notes.
- [X] T005 Implement the selected, effective, audience-filtered note snapshot in `pipelines/summary_native/authority_inputs.py` and connect it in `pipelines/summary_native/synth.py`. Reuse approved anchor bytes, capture whole-file and anchor digests, retain provenance for selected records displaced by precedence, and sanitize restricted manifests and errors. Preserve generic refusal for missing required authorization.
- [X] T006 Bind reviewed note metadata, selection membership, and the existing corpus and thread-registry inputs to planning draft reuse and pre-publication verification in `pipelines/summary_native/freshness.py` and `pipelines/summary_native/synth.py`. Require regeneration for older selected-note runs missing the new outcomes. Preserve ordinary reuse for planning without configured notes.

**Checkpoint** The existing review flow delivers authorized note sections and detects stale inputs before any story consumes them.

## Phase 3: User Story 1 - See the GM's Intended Plot Order (P1, MVP)

**Goal** Put eligible active plots in the order the GM approved and explain which instructions were applied or set aside.

**Independent test** Regenerate a representative draft twice with a reviewed pair that reverses recency and confirm identical order and provenance. Exercise a cycle, an ineligible plot, an unaffected pair, and a restricted target.

- [X] T007 [P] [US1] Add staging and preview contract coverage in `tests/test_summary_native_authority_routes.py` for optional `plot_order.before` and `plot_order.after` and the approved note's returned metadata. Verify legacy canonical digests and malformed pairs against `pipelines/summary_native/authority.py`.
- [X] T008 [P] [US1] Add planning run regressions in `tests/test_summary_native_planning.py` for recency reversal, unconstrained plots, repeated compatible pairs, cyclic edges, ineligible endpoints, withdrawn or superseded records, fallback diagnostics, and a GM-only order with no ordering effect for player or character targets.
- [X] T009 [US1] Extend the reviewed planning `OVERLAY` note in `pipelines/summary_native/authority.py` and expose the pair through the existing approval and selection preview in `pipelines/summary_native/authority_cli.py`. Preserve existing source correction and record identity rules. Keep unpopulated fields out of canonical digests.
- [X] T010 [US1] Resolve ordering in `pipelines/summary_native/planning_outcomes.py` from the original eligible plot IDs supplied by `pipelines/summary_native/thread_attach.py`. Deduplicate pairs while keeping source records, remove cyclic internal edges and ineligible instructions with authorized diagnostics, and select the earliest available original recency rank at each step. Keep the original attachment intact for Campaign State.
- [X] T011 [US1] Apply the resolved order consistently to planning prompts, final Active Plots, and run records in `pipelines/summary_native/synth.py` and `pipelines/summary_native/state_sections.py`. Show source references and explain fallback where it applies. Retain latest checked notes when model text is missing. Emit pre-synthesis order diagnostics through the existing run output.
- [X] T012 [US1] Display the reviewed plot pair in the note selection preview in `frontend/src/views/grounding/SummaryNative.vue` and exercise that preview in `frontend/e2e/summary-native-state.spec.ts`. Continue to stage and approve the revised record through the existing `frontend/src/components/AuthorityLedgerPanel.vue` workflow.

## Phase 4: User Story 2 - See Open Questions and Future Prep in the Draft (P2)

**Goal** Keep unresolved and prospective material visible with sources, including when prose is omitted or no active plot is eligible.

**Independent test** Run planning with selected OPEN, PREP, and OVERLAY anchors, omit them from the model stub, and verify labels, sources, authority precedence, and their absence from history-facing model inputs.

- [X] T013 [P] [US2] Add a regression in `tests/test_summary_native_state_sections.py` for a deterministic planning-note block that retains the reviewed anchor text and headings safely, preserves the top-level outline, and works without a valid model body.
- [X] T014 [P] [US2] Exercise OPEN questions, speculative possibilities, PREP displaced by an OVERLAY, and restricted sibling anchors in `tests/test_summary_native_authority_freshness.py` and `tests/test_summary_native_authority_leaks.py`. Assert selected, displaced records remain in authorized run provenance and hidden records stay out of prompts, draft, and diagnostics.
- [X] T015 [US2] Build the labeled note block from authorized effective anchors in `pipelines/summary_native/planning_outcomes.py` and include it under DM Notes in `pipelines/summary_native/synth.py`. Protect the outline from authored Markdown and preserve the block when the prose job is absent or its body is discarded.
- [X] T016 [US2] Route labeled planning-only material through the code-assembled draft path in `pipelines/summary_native/synth.py`. Keep prospective material and unresolved possibilities out of history-facing jobs. Preserve established evidence handling, the authority precedence rules, and the selected-input manifest.

## Phase 5: User Story 3 - Notice Prep That May Already Have Played (P3)

**Goal** Show possible already-played prep, or a clear unable-to-check result, before synthesis starts.

**Independent test** Run planning with chapter and ISO dates before, equal to, and after the latest actual included session. Verify missing, ambiguous, and conflicting timing outcomes, then observe the warning before model rendering in the CLI and the browser stream.

- [X] T017 [P] [US3] Add fixtures in `tests/test_summary_native_authority_freshness.py` for a range ending in a gap, older and same-session notes, later notes, invalid ISO dates, duplicate and fenced date headers, and conflicting chapter and calendar comparisons. Verify the date source is captured against the existing corpus digest.
- [X] T018 [P] [US3] Extend the real synth route test in `tests/test_summary_native_authority_routes.py` to assert that a flushed prep warning appears before the synthesis progress event and maps to the existing run stream. Verify restricted runs do not emit GM-only timing details.
- [X] T019 [US3] Add optional `planning_chapter` and expose the reviewed timing fields in `pipelines/summary_native/authority.py`, `pipelines/summary_native/authority_cli.py`, and `frontend/src/views/grounding/SummaryNative.vue`. Keep existing scalar `planning_date` and its reviewed digest compatible when the new field is unset.
- [X] T020 [US3] Resolve the highest actual chapter from the validated corpus manifest and verify the summary bytes against its digest in `pipelines/summary_native/corpus.py`. Use the authored date header rule in `pipelines/summary_native/parse.py` to accept one explicit calendar date outside fenced content in the header. Treat absent, malformed, or ambiguous metadata as unavailable.
- [X] T021 [US3] Compare future-planning notes to the captured session reference in `pipelines/summary_native/planning_outcomes.py` before any model call in `pipelines/summary_native/synth.py`. Distinguish possible already played, future, and unable to check. Flush authorized GM warnings, persist the comparison and diagnostic, and include the date source in the existing pre-publication freshness verification.
- [X] T022 [US3] Exercise the prep diagnostic appearing during the existing run stream in `frontend/e2e/summary-native-state.spec.ts`. Verify the Summary Native planning view can show it before completion using `frontend/src/components/shared/RunPanel.vue` and `server/routers/summary_native.py`.

## Phase 6: Documentation and Acceptance

- [X] T023 [P] Document the approved plot-order fields, future-note labels, timing and fallback behavior, and where to find the results in `docs/cli/summary_native_authority.md`. Keep the CLI and graphical steps aligned.
- [X] T024 Run the targeted Python suite, frontend build and Playwright coverage, then execute the two-minute review exercise in `specs/067-planning-note-outcomes/quickstart.md` using the disposable fixture. Record results, fixture scope, and any remaining deviations in `specs/067-planning-note-outcomes/validation.md`.

## Dependencies and Execution Order

```text
T001 → T002 → T003 / T004 → T005 → T006
                                  ├→ US1 (T007–T012)
                                  ├→ US2 (T013–T016)
                                  └→ US3 (T017–T022)
US1 + US2 + US3 → T023 / T024
```

- **US1** — T007 and T008 cover different test files. Implement metadata before resolving order. Integrate rendering after the resolver and preview after the metadata contract.
- **US2** — T013 and T014 can run together after the shared snapshot. Build the block before integrating it into synthesis.
- **US3** — T017 and T018 can run together after the foundation. Implement timing metadata and verified session reference before comparison and stream verification.
- Coordinate production changes across stories where they touch `pipelines/summary_native/synth.py` or shared metadata. Coordinate browser test changes in `frontend/e2e/summary-native-state.spec.ts`.
- T023 and T024 can run together once the story behavior is stable.

## Implementation Strategy

Deliver the reviewed order and its fallback first. Then add the draft's visible labels and the early timing warnings. Use the existing CLI and browser workflows at every increment, and retain the three-story acceptance exercise as the completion check for #516.

| Requirement | Tasks | Acceptance |
|-------------|-------|------------|
| FR-001, FR-002 | T007–T012 | SC-001 |
| FR-003 | T013–T016 | SC-002 |
| FR-004 | T017–T022 | SC-003 |
| FR-005, FR-006 | T003–T006, T007–T008, T014, T018 | SC-004 |
| FR-007 | T011–T012, T015–T016, T021–T024 | SC-005 |
