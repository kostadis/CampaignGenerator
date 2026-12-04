# Tasks: Managed incremental grounding coverage

## Preflight

- [x] T001 [US1] Reproduce custody gaps and branch byte mismatch in tests/test_delta_grounding_e2e.py.
- [x] T002 [US1] Add a managed plan target and report in pipelines/summary_native/delta/managed_grounding.py and the delta CLI.
- [x] T003 [US1] Wire the preflight before drafting, check and staging in pipelines/summary_native/delta/cli_grounding.py and pipelines/summary_native/delta/grounding_candidates.py.

## Whole generation

- [x] T004 [US2] Cover managed incremental publication and historical reuse in tests/test_delta_grounding_e2e.py.
- [x] T005 [US2] Validate the supplied checked ranges and build timeline and complete reference files in pipelines/summary_native/delta/managed_grounding.py.
- [x] T006 [US2] Bind artifact and source identities into native promotion and report inherited-member coverage accurately in pipelines/summary_native/delta/lineage.py, pipelines/summary_native/delta/grounding_candidates.py and pipelines/summary_native/delta/baseline.py.
- [x] T007 Verify the delta, promotion and claims regressions.
