---
description: "Dependency-ordered implementation tasks for publishing signed NPC dossier corrections"
---

# Tasks: Publish Signed NPC Dossier Corrections

**Input** [Spec](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [CLI and web contract](contracts/dossier-correction.md), and [quickstart](quickstart.md)

**Format** Each task names a repository-relative file. `[P]` marks work that can proceed concurrently after its listed prerequisites. `[US1]`, `[US2]`, and `[US3]` refer to the stories in the spec.

## Phase 1: Setup

- [X] T001 Establish the disposable Git and review fixture in `tests/_npc_correction_support.py` using `tests/_lineage_support.py` and `tests/test_npc_remote_publication.py`. Create three selected published dossiers with real current native sign-offs, one untouched dossier, different selected draft ranges, and at least one draft range distinct from publication coverage. Keep the three NPCs out of the current chapter. Capture remote head, file and log identities, approval events, coverage, and ordered history before each case.
- [X] T002 [P] Record baseline results for `tests/test_npc_remote_publication.py`, `tests/test_npc_lineage_remote.py`, `tests/test_npc_lineage_republish.py`, `tests/test_delta_npc_baseline.py`, `tests/test_delta_npc_e2e.py`, `tests/test_rebase_rebind.py`, and `tests/test_summary_native_lineage_routes.py` in `specs/069-publish-dossier-corrections/validation.md`.

## Phase 2: Foundational

- [X] T003 Define canonical correction member/draft selection, cause, publication scope, and strict persisted preview and receipt records in `pipelines/summary_native/npc_correction.py`. Bind a managed path and explicit slug, enforce canonical scope and storage paths, and identify correction requests distinctly through the existing request model.
- [X] T004 [P] Add focused review fixtures and failing tests in `tests/test_npc_correction_custody.py` for prepared and legacy approvals, missing or mismatched proof, changed destination blobs, wrong campaign or review, and withdrawn decisions. Instrument local and Git chapter-content reads independently of chapter parsing.
- [X] T005 Expose the exact accepted sign-off event, approved item, current custody generation and dependency set using one review-state snapshot in `pipelines/summary_native/npc_publish.py`, reusing `pipelines/summary_native/review/store.py` and `pipelines/summary_native/review/custody.py`. Keep the existing ordinary publish and delta sign-off behavior and require applicable richer approval fields.
- [X] T006 Implement explicit legacy custody preparation and retained proof validation in `pipelines/summary_native/delta/correction_custody.py`, using the native review digest and existing Git adapter in `pipelines/summary_native/delta/publication_remote.py`. Bind trusted evidence to campaign, review/item, repository and regular blob path and identity. When possible use an exact retained snapshot from `pipelines/summary_native/delta/custody_store.py`. During correction, chapter dependencies use fetched tree metadata exclusively. No preparation updates a review decision.

**Checkpoint** A current proof can satisfy chapter freshness without chapter bytes being read during correction. Missing or stale proof fails closed.

## Phase 3: User Story 1 - Publish the signed corrections (P1)

**Goal** Preview and publish the three signed corrections together to their existing destinations with no chapter delta.

**Independent test** Run the fixture from the CLI and through the campaign workflow with the same saved preview. Verify one destination commit, three corrected dossiers, unchanged coverage and ordered events, original approval IDs, and an unchanged fourth dossier. Count zero model, chapter parsing, and chapter-content reads during correction preflight, preview and confirmation.

- [X] T007 [P] [US1] Write the three-member positive acceptance test in `tests/test_npc_correction_remote.py`. Assert exact reviewed content, approval reuse, one commit, unchanged chapter coverage and ordered history, and zero unintended reads or writes.
- [X] T008 [P] [US1] Write the CLI contract tests in `tests/test_npc_correction_cli.py` for repeatable member choices, cause, explicit custody preparation, saved preview lookup and confirmation by digest, and existing status and retry commands.
- [X] T009 [P] [US1] Write CLI-forwarding tests in `tests/test_summary_native_lineage_routes.py` for the correction selection, custody preparation, preview/show, confirm and status/retry. Check argument boundaries, campaign context and structured results.
- [X] T010 [P] [US1] Write browser acceptance in `frontend/e2e/npc-correction.spec.ts` for the correction controls, CLI-created preview lookup, web-created preview digest, explicit confirmation, and request outcomes. Exercise keyboard, pointer and simultaneous scrolling in wide previews at 1280×720 and 1024×600.
- [X] T011 [US1] Resolve explicit members against the designated published baseline in `pipelines/summary_native/npc_correction.py`. Validate exact native draft and evidence, complete passing verification, current review proof, deterministic GM composition, existing subject and path, and stable ordered history against the previous dossier. Reuse existing section and citation parsing. Keep chapter coverage independent of the selected range.
- [X] T012 [US1] Implement all-member preflight, readable diff, canonical saved preview/show, and exact confirmation in `pipelines/summary_native/delta/publication_correction.py`. Bind the fetched head, destination identity, complete log, selected preimages, cause, artifact and approval identities. Rerun every gate for a new submission.
- [X] T013 [US1] Build and submit one change through `pipelines/summary_native/delta/publication_correction.py`, `pipelines/summary_native/delta/publication_attempt.py`, and `pipelines/summary_native/delta/publication_remote.py`. Include bodies, matching log entries, append-only per-member receipts, retained artifacts and request manifest. Reuse the fast-forward lease and atomic local reconciliation. Establish the same-slug predecessor links at initial publication.
- [X] T014 [US1] Wire custody preparation, preflight, preview, show and confirm into `pipelines/summary_native/cli_correction.py` and `pipelines/summary_native/cli.py`. Wire request type routing into existing `pipelines/summary_native/delta/publication_service.py` status and retry entry points. Keep all other command families unchanged.
- [X] T015 [US1] Forward selection and the shared saved preview operations from `server/routers/summary_native_lineage.py`, using the existing CLI subprocess seam and existing status/retry endpoints in `server/routers/summary_native_delta.py`.
- [X] T016 [US1] Add correction controls to `frontend/src/views/grounding/NpcLineage.vue` and `frontend/src/api/npcLineage.ts`. Show selection, cause, proof preparation, preflight, branch, diff, explicit confirmation and request status. Allow a CLI preview to be loaded by digest and a UI preview to be confirmed through the CLI.
- [X] T017 [US1] Prove the accepted three-member CLI-to-remote and CLI/web parity flows in `tests/test_npc_correction_remote.py`, `tests/test_summary_native_lineage_routes.py`, and `frontend/e2e/npc-correction.spec.ts`.

## Phase 4: User Story 2 - Refuse a stale or incomplete correction (P1)

**Goal** Hold the full selection if any member gate or exact-preview check fails, with an actionable reason.

**Independent test** Prepare two signed members. Separately invalidate one approval, artifact, selection, or destination. Verify the affected gate and unchanged published branch, log, and selected dossiers. Correct one issue and verify that a newly confirmed preview works.

- [X] T018 [P] [US2] Add negative selection and custody cases in `tests/test_npc_correction_preflight.py` for empty or duplicate membership, wrong campaign or target, authored/retired/hand-edited targets, missing or changed draft or approval, failed verification, changed composition, and stale source proof.
- [X] T019 [P] [US2] Add remote refusal and race cases in `tests/test_npc_correction_confirmation.py` for stale or missing preview, branch or designation drift, changed cause, draft, verification or approval, and a competing branch update at submission. Assert unchanged remote head and records on all pre-submission refusals and no correction commit after lease loss.
- [X] T020 [P] [US2] Add UI tests in `frontend/src/views/grounding/NpcLineage.test.ts` for per-member failure and remedy, changed form selection invalidating confirmation, stale preview, and a CLI-loaded preview with the same final status.
- [X] T021 [US2] Complete per-member diagnostic mapping and batch hold behavior in `pipelines/summary_native/npc_correction.py` and `pipelines/summary_native/delta/publication_correction.py`. Distinguish draft, verification, approval, composition, custody and baseline refusals. Keep branch advance stale and ensure no new submission retries a changed preview.
- [X] T022 [US2] Expose the matching structured refusal and remedy in `pipelines/summary_native/cli_correction.py`, `server/routers/summary_native_lineage.py`, and `frontend/src/views/grounding/NpcLineage.vue`. Clear stale confirmation when inputs change and allow the GM to explicitly preview again.

## Phase 5: User Story 3 - Follow the correction into later work (P2)

**Goal** Make the corrected dossier the durable baseline and preserve publication lineage across retries and subsequent work.

**Independent test** Publish a correction from a different artifact range, lose the remote acknowledgement, and recover the single result by request ID. Rebind a pending plan and run a later delta. Check that it uses corrected artifacts at the old horizon, carries history once, and preserves the correction record after an ordinary republish or rename.

- [X] T023 [P] [US3] Write baseline, rebind, and later delta scenarios in `tests/test_npc_correction_baseline.py`. Cover preserved horizon with different artifact range, sparse retained evidence, missing or corrupt artifact refusal, repeated correction, ordinary republish, and rename lineage.
- [X] T024 [P] [US3] Write recovery tests in `tests/test_npc_correction_recovery.py` for lost acknowledgement, repeat confirmation, changed inputs after remote acceptance, interrupted and already-applied local reconciliation, newer remote publication and divergent local state. Expect one durable outcome per request and no overwrite of newer state.
- [X] T025 [US3] Resolve active correction artifact locators separately from log range in `pipelines/summary_native/delta/npc_baseline.py`. Update `pipelines/summary_native/delta/npc_update.py` to reuse the same locators for draft and inherited evidence while keeping the old horizon and legacy path behavior. Prove the existing `pipelines/summary_native/delta/rebind.py` path handles the corrected baseline and continues to flag stale bindings.
- [X] T026 [US3] Carry correction lineage through ordinary publication and rename and surface the receipt and cause in `pipelines/summary_native/npc_publish.py`, `pipelines/summary_native/npc_lineage.py`, and `pipelines/summary_native/cli_lineage.py`. Keep rename `supersedes` separate and keep legacy records readable.
- [X] T027 [US3] Complete receipt-first recovery and status reporting in `pipelines/summary_native/delta/publication_correction.py` and `pipelines/summary_native/delta/publication_service.py`. Verify remote candidate ancestry, exact manifest and member receipts, and reconcile locally only against recorded preimages and the current remote state. Preserve an unresolved local reconciliation signal.
- [X] T028 [US3] Check visible correction lineage and recovery in `frontend/src/views/grounding/NpcLineage.vue` and `frontend/src/views/grounding/NpcLineage.test.ts`. Enable explicit request-ID recovery when delivery is uncertain and distinguish confirmed remote publication from pending local reconciliation.

## Phase 6: Cross-cutting validation

- [ ] T029 [P] Update the operator workflow and architecture in `docs/cli/npc_dossiers_howto.md`, `docs/cli/delta_howto.md`, and `docs/core/architecture.md`. Document the correction-to-baseline invariant, explicit legacy proof preparation, preview and recovery, and sync the corresponding architecture decision record if present.
- [X] T030 Execute `specs/069-publish-dossier-corrections/quickstart.md` against disposable campaigns and run the new and existing Python, frontend, build and browser checks. Record results, real scrolling and shared-style visual review at both sizes, and any verification limits in `specs/069-publish-dossier-corrections/validation.md`.

The local documentation in T029 is complete. The external architecture record update remains pending after automatic approval rejection. See [validation](validation.md).

## Dependencies & Execution Order

```text
Setup T001–T002
  → Foundation T003–T006 (T004 before T005–T006)
  → US1 T007–T017 (tests T007–T010, then T011 → T012 → T013 → T014 → T015 → T016 → T017)
  → US2 T018–T022 (tests T018–T020, then T021 → T022)
  → US3 T023–T028 (tests T023–T024, then T025 → T026 → T027 → T028)
  → Documentation and validation T029–T030
```

- US1 starts after the foundation. Its publish path includes the normal verification and atomic submission gates.
- US2 tests the refusal matrix against the same path, without needing lineage from a successful later delta.
- US3 tests using a corrected baseline after a successful US1 scenario. Run it independently from the US2 refusal fixtures. Changes to the shared publication coordinator in T021 and T027 are sequential.
- Finish documentation and cross-surface acceptance before release.

## Parallel Examples

| Story | Independent work after prerequisites |
|---|---|
| US1 | T007 remote workflow, T008 CLI contract, T009 router parity, and T010 browser reachability use distinct test files. |
| US2 | T018 member gates, T019 remote confirmation faults, and T020 UI refusals use distinct test files. |
| US3 | T023 baseline inheritance and T024 recovery use distinct tests and the same completed publication fixture. |

## Implementation Strategy

Validate US1 first with the three-dossier fixture and both command-line and web entry points. Treat that as the first demonstration, then complete US2 and US3 before release. Keep the correction path on the existing designated branch and reuse the native verification, approval and recovery gates throughout.

| Requirement | Tasks | Acceptance |
|---|---|---|
| FR-001 | T001, T003, T008, T011–T012, T014–T016, T018 | SC-001 and SC-002 |
| FR-002 | T004–T007, T011, T013, T025 | SC-001 and SC-003 |
| FR-003 | T004–T006, T011–T012, T018–T022 | SC-001 and SC-002 |
| FR-004 | T008–T010, T012–T016, T019–T022 | SC-002 and SC-004 |
| FR-005 | T007, T013, T019, T021, T024, T027 | SC-001, SC-002 and SC-003 |
| FR-006 | T013, T023, T025–T028 | SC-003 |
| FR-007 | T008–T010, T014–T017, T020, T022, T028–T030 | SC-004 |
