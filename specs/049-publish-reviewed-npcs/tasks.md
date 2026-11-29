# Tasks — Publish reviewed NPC dossiers from another checkout

Inputs: [specification](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [publication contract](contracts/publication.md) and [validation guide](quickstart.md). All paths below are relative to the repository root. Each story uses a disposable campaign.

## Phase 1 — Setup

- [X] T001 Build reusable fixtures in `tests/test_npc_remote_publication.py` with a bare Git remote, two independent clones, one published baseline, seven reviewed NPCs and an eighth unselected dossier. Support an unreachable original checkout and a previously bound clone.

## Phase 2 — Foundation

- [X] T002 Implement explicit campaign destination configuration and validation in `pipelines/summary_native/delta/publication_remote.py`: bind the campaign UUID to a remote and full branch ref, show the resolved destination, check fetch and push identify one destination, and refuse absent or conflicting configuration. Require explicit setup against the existing identity and receipt lineage.
- [X] T003 Add immutable-head fetch, identity and baseline reads, isolated child-commit preparation and a conditional single-ref push to `pipelines/summary_native/delta/publication_remote.py`. Pin the expected OID and require it as the candidate's sole parent. Test stale-head refusal, divergent push URLs and read-only access in `tests/test_npc_remote_publication.py`.
- [X] T004 [P] Define durable request and attempt records in `pipelines/summary_native/delta/publication_attempt.py`. Bind request identity to destination, campaign, plan, preview and explicit selection. Serialize local transitions, pin candidate objects before submission and preserve existing member receipt formats.

## Phase 3 — US1: Publish from the table machine (P1)

**Independent acceptance:** With A offline, B completes native review and publishes all seven exact dossiers in one commit. Repeat with and without a prior binding. Check all ordinary receipts, the parent revision and the eighth dossier.

- [X] T005 [P] [US1] Add the two acceptance cases and whole-selection refusal for one held member to `tests/test_npc_remote_publication.py`. Cover wrong campaign UUID, stale baseline and no native sign-off.
- [X] T006 [P] [US1] Extend `tests/test_delta_transfer.py` and `pipelines/summary_native/delta/transfer.py` to distinguish inaccessible root from accessible checkout missing its identity file; preserve existing transfer checks for unrelated workflows.
- [X] T007 [US1] Consume fetched identity and baseline proof in `pipelines/summary_native/review/store.py` and `pipelines/summary_native/delta/cli_plan.py` so the GM can list, review and sign off in either recovery case using the existing campaign UUID.
- [X] T008 [US1] Refactor `pipelines/summary_native/npc_publish.py` and `pipelines/summary_native/delta/npc_update.py` to prepare immutable outputs away from live files. Recompute verification, member decisions, dependency freshness and preview digests. Validate authoritative inputs against the fetched snapshot and reject the full selection if any member fails.
- [X] T009 [US1] Assemble the candidate from the fetched tree in `pipelines/summary_native/delta/publication_remote.py`. Allowlist selected dossier bytes, log updates, ordinary receipts, required evidence and a request manifest. Preserve unrelated remote content and exclude unrelated working-tree or staged changes. Journal before push and confirm acceptance before exposing success.
- [X] T010 [US1] Route direct publication, delta confirmation and resume through the shared publication service in `pipelines/summary_native/cli.py`, `pipelines/summary_native/delta/cli_npc_publish.py` and `pipelines/summary_native/delta/run.py`. Preserve member result fields, require the saved explicit preview for resume, and prevent path, missing configuration or force options from bypassing review or remote authority.
- [X] T011 [US1] Expose explicit destination setup, preview, confirmation and receipt through the CLI in `pipelines/summary_native/delta/cli.py`, then wire the same commands into `server/routers/summary_native_delta.py`, `frontend/src/api/delta.ts` and `frontend/src/views/grounding/DeltaRun.vue`. Display destination and baseline before confirmation.

## Phase 4 — US2: Detect competing publications (P1)

**Independent acceptance:** A returning with the old baseline identifies B's receipt. Two publishers racing at one validated revision produce exactly one accepted update against that revision.

- [X] T012 [P] [US2] Add a barrier before the conditional push in `tests/test_npc_remote_publication.py` to exercise two distinct concurrent requests. Test a returning original checkout and unrelated remote edits separately from changed draft, approved selection, baseline or source.
- [X] T013 [US2] Classify rejected pushes in `pipelines/summary_native/delta/publication_remote.py` by fetching the new head and comparing affected inputs and receipts. Identify the winning receipt; rebuild on a new parent only after revalidation. Preserve unrelated edits and approvals with unchanged inputs.
- [X] T014 [US2] Surface conflict, affected inputs and receipt consistently in `pipelines/summary_native/delta/cli_npc_publish.py` and `frontend/src/views/grounding/DeltaRun.vue`. Verify that the direct and resume paths honor stale results in `tests/test_delta_npc_e2e.py`.

## Phase 5 — US3: Recover an uncertain publication (P2)

**Independent acceptance:** After remote acceptance, drop the response, advance the branch, and restart B. Retry returns the original receipts. While the remote is unavailable, status remains unconfirmed.

- [X] T015 [P] [US3] Add restart, lost-acknowledgment, unavailable remote, rejected write and dirty-local-target scenarios in `tests/test_npc_remote_publication.py`. Exercise duplicate retries and a shallow clone with incomplete history.
- [X] T016 [US3] Recover journaled requests in `pipelines/summary_native/delta/publication_attempt.py` using remote ancestry and the exact request manifest and receipt digests. Deepen shallow history as needed. Reconcile acceptance before fresh validation or another push; keep uncertain attempts discoverable across restarts.
- [X] T017 [US3] Reconcile confirmed output in `pipelines/summary_native/delta/npc_update.py`. Update local published files only against matching preimages, preserve dirty files, and allow reconciliation retry without another publication.
- [X] T018 [US3] Add status and retry via `pipelines/summary_native/delta/cli.py`, `server/routers/summary_native_delta.py`, `frontend/src/api/delta.ts` and `frontend/src/views/grounding/DeltaRun.vue`. Distinguish remote confirmation from local reconciliation pending. Verify recovery messages and retry controls in `frontend/src/views/grounding/DeltaRun.test.ts`.

## Phase 6 — Rollout and verification

- [X] T019 [P] Document designating the destination for existing campaigns, remote permissions and branch protection, retaining prior receipts, and handling conflicts or uncertain outcomes in `docs/cli/delta_howto.md`.
- [X] T020 Execute every scenario in `specs/049-publish-reviewed-npcs/quickstart.md`. Run the transfer, NPC end-to-end and remote-publication pytest suites and the DeltaRun frontend tests. Verify CLI/web equivalence, legacy receipt readability and no local partial writes on refusal. Record commands and results in the quickstart.

## Dependencies and delivery

Setup → foundation → US1 → US2 and US3 → rollout verification. T004 can run alongside T002–T003 after setup. US1 is the MVP demonstration; use a disposable campaign until conflict and recovery acceptance also pass. US2 and US3 share the integration test file and portions of CLI/UI wiring; sequence edits to those files.

Parallel examples: T005 and T006 cover separate US1 paths. T012 can develop race fixtures alongside T013 after US1. T015 can develop failure injection alongside T016 after the journal and US1 publication path exist. T019 can proceed once the user-facing contract is stable. Within each story, run its acceptance cases before declaring the checkpoint complete.
