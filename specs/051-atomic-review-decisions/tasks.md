# Tasks: Atomic review-card decisions

**Feature** [#657](https://github.com/kostadis/CampaignGenerator/issues/657) · [Specification](spec.md) · [Implementation plan](plan.md) · [CLI and launcher contract](contracts/cards-decide.md)

Paths are relative to the repository root. Each story starts with its acceptance tests. A parallel marker applies once the dependencies listed below are complete.

## Phase 1 — Setup

- [X] T001 Run the current partial-save, changed-reviewer and 802-item scale cases in `tests/test_summary_native_review_cards.py` and `tests/test_summary_native_review_cards_review_fixes.py`. Capture the committed prefix and elapsed time for comparison using `specs/051-atomic-review-decisions/quickstart.md`.

## Phase 2 — Shared prerequisites

- [X] T002 [P] Extract plan computation over an already loaded review state in `pipelines/summary_native/review/cards.py`. Keep public preview read-only and preserve sign-off evidence and bind the digest to campaign, review, packet, generation, reviewer and cards. Run the existing one-snapshot and changed-reviewer tests.
- [X] T003 [P] Factor locked decision validation and target construction in `pipelines/summary_native/review/store.py`. Retain the single-request entry point, receipt replay and conflict detection, custody checks, and the grant recheck inside the write lock. Preserve event identity, supersession and audit records for existing callers.
- [X] T004 Isolate the existing deterministic group request construction in `pipelines/summary_native/review/delegated.py` so the card path can reuse IDs and receipt structure. Exercise `tests/test_summary_native_review_delegated.py` to verify ordinary delegated commands still enforce their caps and retain their partial-failure behavior.

## Phase 3 — US1: Record exactly the plan I confirmed (P1)

**Independent test.** Compare preview, decisions, authority records and receipts after confirming a mixed plan. A refusal before preparation writes zero members even when the error occurs in the last group.

- [X] T005 [P] [US1] In `tests/test_summary_native_review_cards.py`, replace the old injected partial-save expectation with a late validation failure. Add 99/100/101/120-member cases, an oversized card, and a mixed selection with refusals, no-ops and unmarked cards. Assert zero writes for empty selections and exact group receipts on success.
- [X] T006 [P] [US1] In `tests/test_summary_native_review_cards_review_fixes.py`, verify reviewer, note, prior event reference and authority supersession for a mixed confirm. Include a sign-off whose note names a rejected finding in another group.
- [X] T007 [US1] In `pipelines/summary_native/review/store.py`, prepare all groups from one locked snapshot and history. Validate every member, including duplicate IDs across groups, before creating a journal. Collect unique event and receipt paths, aggregate authority effects, and produce one ledger revision, tip update and audit event.
- [X] T008 [US1] In `pipelines/summary_native/review/cards.py`, route confirmed writes through the single campaign lock and the store preparation from T007. Check for pending work, rebuild and compare the plan under lock, then prepare and recover one journal. Return grouped receipts after completion and an empty saved list for a matching no-op plan.

## Phase 4 — US2: Resolve a competing decision (P1)

**Independent test.** Stage two processes at item 120 using synchronization barriers. In either order the history must match a serial execution; a losing stale confirmation contributes zero events.

- [X] T009 [P] [US2] Add deterministic two-process tests in `tests/test_summary_native_review_cards_concurrency.py` for a per-item writer winning before confirmation, a card confirmation winning before the competing writer, and an unrelated edit that leaves the plan valid. Check history and the ledger as well as the command results.
- [X] T010 [P] [US2] In `tests/test_summary_native_review_cards_review_fixes.py`, change a sign-off prerequisite after preview and assert that the prior confirmation cannot authorize the revised plan. Verify that a changed-plan response makes the difference available for a fresh confirmation.
- [X] T011 [US2] Trace competing card, per-item and reader paths in `pipelines/summary_native/review/cards.py` and `pipelines/summary_native/review/store.py`. Close any gaps exposed by T009–T010. Add a synchronized reader assertion in `tests/test_summary_native_review_cards_concurrency.py` proving a reader paused during publication cannot observe a prefix.

## Phase 5 — US3: Determine the outcome after interruption (P2)

**Independent test.** Stop the writer at known publication points, reopen the disposable campaign, and drive recovery and retry through the supported commands. Verify only zero or the full eligible set can become the authoritative result.

- [X] T012 [P] [US3] Add interruption tests in `tests/test_summary_native_review_cards_recovery.py` for failure before preparation, process exit after a prefix of target writes, and a lost response after commit. Recover twice and compare event IDs, receipts, ledger, audit and tip. Include unexpected bytes in a pending target and verify attention-required handling preserves them.
- [X] T013 [P] [US3] In `frontend/src/components/ReviewLauncher.test.ts`, exercise pending-recovery and stale-confirmation envelopes. Assert that the operator sees the recovery action or updated plan respectively and that retrying never silently confirms changed decisions.
- [X] T014 [US3] In `pipelines/summary_native/review/cards.py` and `pipelines/summary_native/review/cli.py`, propagate the pending transaction ID and recovery action when a prepared write is interrupted. Use the existing recovery behavior in `pipelines/summary_native/authority_apply.py`. Verify the launcher displays the same outcome in `frontend/src/components/ReviewLauncher.vue`; adjust presentation only if the contract tests expose a gap.
- [X] T015 [US3] In `tests/test_summary_native_review_cards_recovery.py`, reopen a historical partially saved review. Confirm that a fresh preview treats identical members as no-ops, preserves later supersessions and records only the newly authorized members. Repeat after a lost success response.

## Phase 6 — Compatibility and final verification

- [X] T016 [P] Update the partial-save description in `specs/043-review-card-contract/contracts/cards-cli.md` to point to `specs/051-atomic-review-decisions/contracts/cards-decide.md`. Document stale refusal, grouped success and pending recovery for operators in `docs/cli/summary_native_howto.md`.
- [X] T017 Run the suites and 802-item scale check in `specs/051-atomic-review-decisions/quickstart.md`, plus the new concurrency and recovery modules, delegated suite, and launcher tests. Compare scale timing with T001, verify the existing threshold, and record results in the implementation handoff.

## Dependencies and parallel execution

| Phase | Starts after | Work that can overlap |
| --- | --- | --- |
| Foundation | T001 | T002 and T003 touch separate modules. Complete T004 before integrating the card path. |
| US1 | Foundation | T005 and T006 cover separate files. Complete T007 before T008. |
| US2 | US1 integrated | T009 and T010 use separate fixtures and test modules. T011 uses both results. |
| US3 | US1 integrated | T012 and T013 can run alongside each other and US2 test authoring. Coordinate T014 with T011 before editing the shared card path. T015 follows T012 and T014. |
| Final verification | All three story checkpoints | T016 can begin once the public behavior is settled. T017 runs on the integrated result. |

## Implementation strategy

US1 is the first reviewable increment. US2 proves that competing operators cannot split a confirmation. US3 proves that recovery preserves the same guarantee when a writer stops. Complete all three before treating #657 as fixed.

## Implementation verification

The final Python run passed 10,621 tests with 436 skips. All 79 frontend unit tests and the production build passed. The 802-item fixture took 35.84 seconds on the baseline and 21.45 seconds in the integrated acceptance run (whole test, including setup). The process-level tests reproduced partial writes and partial reader visibility on the baseline.

One independent review found two defects. Regression tests now prove that presenting one review’s hash to another leaves the second review untouched, and that both recovery commands preserve the transaction ID and recovery guidance after another I/O failure. Both findings were fixed. No outstanding findings were identified for the backlog.
