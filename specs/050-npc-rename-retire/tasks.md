---

description: "Task list for 050-npc-rename-retire"
---

# Tasks: Rename or Retire a Published NPC Dossier with Lineage

**Input**: `/specs/050-npc-rename-retire/` (spec.md, plan.md)

**Tests**: Required (TDD). Each story's tests are written first and must fail before implementation.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: parallelizable (different files, no dependency on an incomplete task)

## Phase 1: Setup

- [~] T001 Resolve plan.md Open Questions Q1, Q2, Q5 with the GM before Phase 3 (record answers in specs/050-npc-rename-retire/plan.md)  <!-- skipped: resolved by the GM (recorded in plan.md) -->
- [x] T002 [P] Add `published_campaign(tmp, slugs, live_patch=..., signed_new=...)` and a `khalessa_khelessa` fixture to tests/_delta_npc_support.py (log, rendered dossiers, authored dir, signed draft for the new name, authority ledger)
- [x] T003 [P] Add lineage fault boundaries (`lineage_prepare`, `lineage_target_write`) with an i-th-call raiser to tests/support/delta_faults.py

## Phase 2: Foundational (blocks all stories)

- [x] T004 [P] Add `npc_lineage`, `npc_lineage_apply` to the module list in tests/test_summary_native_no_llm.py (fails until modules exist)
- [x] T005 [P] Extend tests/test_no_writes_to_authored.py to scan pipelines/summary_native/npc_lineage.py, npc_lineage_apply.py and the lineage path of delta/publication_service.py
- [x] T006 Write tests/test_npc_lineage_plan.py: plan JSON shape, deterministic `plan_id`, `live_patched` derivation, and one parametrized case per refusal code (NOT_PUBLISHED, TARGET_MISSING, AUTHORED_SLUG, HAND_BUILT, RENAME_SAME_SLUG, RENAME_TARGET_OCCUPIED, RENAME_SLUG_COLLISION, RENAME_DRAFT_NOT_READY, RETIRE_NO_REASON, PLAN_INVALID, OLD_BYTES_CHANGED, LIVE_PATCH_UNRECORDED, LOG_CHANGED), each asserting a byte-identical campaign snapshot
- [x] T007 Create pipelines/summary_native/npc_lineage.py: `LineagePlan` dataclass, `build_rename_plan`, `build_retire_plan`, `load_plan`, `validate(plan, root)` (FR-004/005/008), `change_set(plan, log, stamp) -> dict[str, bytes | None]`, `supersedes_record(old_entry, observed_sha, plan_id)`, refusal codes as constants; writes only the plan file under docs/npcs/summary_native/lineage/
- [x] T008 In pipelines/summary_native/npc_publish.py: `publication_entry(item, stamp, *, supersedes=None)` and `publication_receipt(..., supersedes=...)`; amend the module docstring's "never deletes" to name the lineage exception
- [x] T009 Write tests in tests/test_publication_remote_adapter.py for `_verify_baseline`: valid `supersedes` passes; malformed `supersedes` refuses; a retired slug present as key or file refuses; `lineage_exempt` accepts only exact file bytes + entry
- [x] T010 Implement `_verify_baseline(read, label, *, lineage_exempt=None)` and pass-through in `baseline_at` / `verify_local_baseline` in pipelines/summary_native/delta/publication_remote.py
- [x] T011 Write tests for lineage signoff items in tests/test_npc_lineage_plan.py: item bound to plan file sha and old file sha; a draft-only signoff does not satisfy a rename (FR-003)
- [x] T012 Add `_npc_lineage_signoff_item(plan)` (`signoff_npc_rename` / `signoff_npc_retire`) and a review-creation entry point in pipelines/summary_native/review/cli.py; add `lineage_signoff_current(root, plan)` in npc_lineage.py reading `document_signoff` ledger records the way `npc_publish.signoff_freshness` does
- [~] T013 Recognize lineage signoff actions as bound decisions in pipelines/summary_native/delta/review_binding.py (`member` = new slug for rename, old slug for retire)  <!-- skipped: not needed: lineage plans are not delta plans, so review_binding (plan-bound) is not involved; the lineage sign-off is read directly from the ledger by npc_lineage.lineage_signoff_current -->

**Checkpoint**: planner, signoff and baseline lineage exist; no apply yet.

## Phase 3: User Story 1 - Local rename (P1) MVP

### Tests (write first)

- [x] T014 [P] [US1] tests/test_npc_lineage_local.py: clean rename leaves one file and one log entry with `supersedes` (AS1, SC-001); live-patched old with recorded bytes succeeds and `_verify_baseline` passes after (AS2, SC-002); old bytes changed after planning refuses with zero changes (AS3); missing draft signoff and missing rename signoff refuse; destination configured refuses with NPC_LINEAGE_DESTINATION_CONFIGURED; re-running a committed plan is a no-op
- [x] T015 [P] [US1] tests/test_npc_lineage_local.py: chain A→B→C nests both predecessors (edge case: history not flattened)
- [x] T016 [P] [US1] tests/test_npc_lineage_faults.py: for every i-th write/unlink in the transaction, inject `InjectedFault`; assert pre-state byte-identical when the fault precedes the journal, otherwise a pending journal that makes `npc_publish.publish` refuse and that `authority recover` brings to the committed outcome (AS4, SC-005; per Q2 answer)
- [x] T017 [P] [US1] tests/test_npc_lineage_local.py: `docs/npcs/authored/` bytes and mtimes unchanged across every success and refusal (FR-009)

### Implementation

- [x] T018 [US1] Create pipelines/summary_native/npc_lineage_apply.py `apply_local(root, plan_id, *, now=None)`: lock, `require_no_pending_transaction`, re-validate, map `change_set` to `TransactionTarget.create/delete/replace`, `_prepare_transaction_locked`, `recover_transaction(..., _already_locked=True)`, write lineage receipt in the same transaction
- [x] T019 [US1] Add `npc-lineage` subcommand (`plan rename|retire`, `review`, `show`, `publish`, `status`) in pipelines/summary_native/cli.py with JSON output and exit codes from delta/errors.py
- [~] T020 [US1] If Q2 requires strict roll-back: add a rollback mode to `recover_transaction` in pipelines/summary_native/authority_apply.py with its own tests in tests/test_npc_lineage_faults.py (skip otherwise, recording the decision)  <!-- skipped: dropped per Q2 (roll-forward recovery accepted) -->

**Checkpoint**: US1 independently testable (khalessa → khelessa locally).

## Phase 4: User Story 2 - Remote-destination rename (P1)

### Tests (write first)

- [x] T021 [P] [US2] tests/test_npc_lineage_remote.py: from a sparse checkout, preview then confirm a rename; destination branch ends with one dossier, one log entry with `supersedes`, old path absent, one commit (AS1); destination baseline passes
- [x] T022 [P] [US2] tests/test_npc_lineage_remote.py: destination old file ≠ plan bytes refuses, remote ref unchanged (AS2); stale preview refuses; candidate touching a path outside the allowlist refuses
- [x] T023 [P] [US2] tests/test_npc_lineage_remote.py: `configure_destination --lineage-plan` succeeds on a branch blocked only by the plan's live-patched old slug and refuses when any other slug is broken (Q5)
- [x] T024 [P] [US2] tests/test_npc_lineage_remote.py: faults at `before_submission`, `accepted_before_ack`, `local_reconciliation` recover to one consistent outcome locally and remotely

### Implementation

- [x] T025 [US2] Add lineage request handling to `_preview`, `store_preview`, `_prepare`, `_submit` in pipelines/summary_native/delta/publication_service.py: reuse `npc_lineage.change_set`, map old target to `None`, extend `allowed_paths`, pass `lineage_exempt` to `baseline_at`, add `supersedes` to member receipt and manifest
- [x] T026 [US2] Add `lineage_plan=None` to `configure_destination` in pipelines/summary_native/delta/publication_remote.py (requires a current lineage signoff; passes `lineage_exempt`)
- [x] T027 [US2] Local reconciliation after remote confirm applies the same change set through `npc_lineage_apply` in pipelines/summary_native/delta/publication_service.py
- [x] T028 [US2] Add `--lineage-plan PLAN_ID` to publish and configure in pipelines/summary_native/delta/cli_npc_publish.py; mutually exclusive with `--name`/`--member`
- [x] T029 [US2] Extend tests/test_cli_npc_publish.py for the new flag (usage errors, JSON output)

## Phase 5: User Story 3 - Retire (P2)

### Tests (write first)

- [x] T030 [P] [US3] tests/test_npc_lineage_local.py: retire removes file and entry, lineage receipt records slug, digest, run, range, reason (AS1); baseline passes; no signoff refuses (AS2); draft signoff does not count
- [x] T031 [P] [US3] tests/test_npc_lineage_remote.py: retire through the remote path, one commit
- [x] T032 [P] [US3] tests/test_npc_lineage_faults.py: retire variant of T016
- [x] T033 [P] [US3] tests/test_publication_remote_adapter.py: retiring the last NPC per Q3 decision

### Implementation

- [x] T034 [US3] Retire branch of `change_set` (no create, no successor entry; retirement record) in pipelines/summary_native/npc_lineage.py
- [x] T035 [US3] Retire wiring in `npc-lineage plan retire` (pipelines/summary_native/cli.py) and in the remote lineage request (pipelines/summary_native/delta/publication_service.py)
- [x] T036 [US3] Apply Q3 decision in `_verify_baseline` (pipelines/summary_native/delta/publication_remote.py)

## Phase 6: Polish

- [x] T037 Update docs/cli/npc_dossiers_howto.md: new "Renaming or retiring a published NPC" section (plan → review → publish, local vs remote, the #846 worked example, every refusal code decoded, `status` for lineage)
- [x] T038 [P] Add `npc-lineage` to the command table in docs/cli/npc_dossiers_howto.md and to docs/cli/cli_tools.md
- [x] T039 [P] Run `python -m pytest tests/` and the no-LLM / authored guards; fix fallout
- [~] T040 File a GitHub issue for the deferred UI face (Constitution XI) via the GitHub MCP tools  <!-- skipped: not filed from this worktree; issue text left for the orchestrator -->
- [x] T041 Amend the `docs/npcs/` section of CLAUDE.md: only `npc-publish` and `npc-lineage` write or delete `docs/npcs/<slug>.md`; deletion only of a logged slug under a signed lineage plan

## Dependencies & Execution Order

- Phase 1 → Phase 2 → US1 → US2 (US2 reuses `change_set` and `apply_local`) → US3 → Polish.
- US3 tests may start once Phase 2 is done; US3 implementation needs T018 (local) and T025 (remote).
- Within a story, tests come before implementation; T007 before T012; T010 before T025/T026.

## Parallel Opportunities

- T002/T003, T004/T005, and each story's [P] test tasks.

## Implementation Strategy

MVP = Phases 1-3 (local rename unblocks a campaign with no destination). Then US2 to unblock campaigns#846's remote path, then US3.

**Task count**: 41
