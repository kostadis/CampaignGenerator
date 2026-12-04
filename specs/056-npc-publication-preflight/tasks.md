# Tasks

## User Story 1 — Inspect and sign the final NPC dossier

- [x] T001 [US1] Cover read-only preflight and multiline quote assembly in tests/test_npc_remote_publication.py.
- [x] T002 [US1] Preserve attributed quote blocks and detect orphaned attributions in pipelines/summary_native/delta/npc_update.py and pipelines/summary_native/npc_check.py.
- [x] T003 [US1] Share eligibility checks and expose the preflight in pipelines/summary_native/delta/publication_service.py and pipelines/summary_native/delta/cli_npc_publish.py.
- [x] T004 [US1] Compose the repaired draft before handoff and bind its eligible publication identity in pipelines/summary_native/delta/cli_review.py.
- [x] T005 [US1] Run isolated NPC review and publication regressions in tests/test_delta_fix_round.py and tests/test_npc_remote_publication.py.
