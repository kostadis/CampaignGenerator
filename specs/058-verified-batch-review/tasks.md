# Tasks for verified batch review

## Setup

- [x] T001 Locate mytools canonical files and isolate its origin/main checkout for implementation.

## User story 1 · Private routes

- [x] T002 [US1] Test two listeners, stale save, degraded service and restart in mytools `dotfiles/shared/skills/review-pages/tests/test_bundle.py`.
- [x] T003 [US1] Implement verified private route startup and shared revision-aware save in mytools `dotfiles/shared/skills/review-pages/scripts/serve_bundle.py`.

## User story 2 · Git replay

- [x] T004 [US2] Test staged Git blobs and exact decisions/provenance in mytools `dotfiles/shared/skills/review-pages/tests/test_bundle.py`.
- [x] T005 [US2] Verify a candidate tree and replay through mytools `dotfiles/shared/skills/review-pages/scripts/read_results.py`.

## Workflow integration

- [x] T006 Document private route handoff and the pre-merge/post-merge gate in the mytools review-pages, batch-chapters, and grounding-refresh skills.
- [x] T007 Run the review kit regression tests and verify the mytools changes contain no runtime artifacts.

The user stories share the frozen bundle and normalization contract. Their test fixtures and implementation can be developed independently after T001. US1 verifies live delivery and US2 verifies Git reconstruction.

## Verification record

The shared review-pages suite passed all 11 tests and the batch-chapters suite passed all 10. A disposable CLI run verified the exact page on the host LAN and Tailscale interfaces, cross-route saves, capability and receipt continuity after restart, and candidate-tree equality with a captured live readback. The skill layout check passed. The broader shared review-artifact suite retained its baseline static test failure for `audio_manifest.json` in the unchanged audio server and skipped five tests.
