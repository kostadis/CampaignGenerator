# Tasks for Apply Approved Story Decisions

**Input** [Spec](spec.md), [plan](plan.md), [research](research.md), [model](data-model.md), and [contract](contracts/story-decisions.md).

## Phase 1 — Setup

- [X] T001 Bring in the reviewed #679 commit and verify `specs/047-apply-story-decisions/plan.md` and the specification checklist.

## Phase 2 — Shared transaction foundation

- [X] T002 Add golden-replay and interruption tests in `tests/test_story_decisions.py` before implementing writes.
- [X] T003 Extend `campaignlib/story/snapshots.py` with compatible reading of old generations and explicitly versioned receipt-bearing generations.
- [X] T004 Implement campaign-scoped proposal, exact scope and revision validation, verdict persistence and committed receipt matching in `campaignlib/story/decisions.py` and `pipelines/story/decision_workflow.py`.

## Phase 3 — User Story 1, one heist ruling

- [X] T005 [P] [US1] Prepare the bounded skill-facing Ch. 62 replay and independent measurement artifact in `tests/fixtures/story_decisions/`.
- [X] T006 [US1] Apply the A7 decision through one publication. Rebuild six declared uses, exact prose and one open review item in `pipelines/story/decision_workflow.py`.
- [X] T007 [US1] Verify unanswered, Discuss, decline, repeated identical approval and conflicting reuse in `tests/test_story_decisions.py`.

## Phase 4 — User Story 2, dated answer and played evidence

- [X] T008 [US2] Add A4 and reviewed-summary tests in `tests/test_story_decisions.py` for later dates, separate firing state and stale evidence.
- [X] T009 [US2] Implement the dated answer and outcome operations in `campaignlib/story/decisions.py` and `pipelines/story/decision_workflow.py`. Validate independent evidence custody.

## Phase 5 — User Story 3, recovery

- [X] T010 [US3] Verify stale dependency and competing writers, failure on both publication sides, and rendering recovery in `tests/test_story_decisions.py`.
- [X] T011 [US3] Implement generation-aware rebuild and stale-output reporting in `pipelines/story/decision_workflow.py`. Preserve the committed verdict after rendering failure.

## Phase 6 — Interface and verification

- [X] T012 [P] Expose the operations through `pipelines/story/decision_cli.py`, `server/routers/story.py` and `frontend/src/views/setup/StoryMigration.vue`, with parity tests in `tests/test_story_decision_routes.py`.
- [X] T013 Verify the bounded interaction from question through delivery and restart, recording results in `tests/fixtures/story_decisions/`. Update `specs/047-apply-story-decisions/quickstart.md` with runnable instructions and limitations.
- [X] T014 Run the focused decision, migration and #678 suites plus frontend checks. Verify the worktree scope and update `specs/047-apply-story-decisions/tasks.md`.

## Dependencies

Setup precedes foundation. The public interface and replay preparation can proceed alongside the core once its contract is fixed. A7 is the first end-to-end check. The A4 and outcome cases reuse the transaction. Recovery tests use the same application and read model. Final verification follows interface and fixture integration.
