# Tasks: Keep transcription garbles out of identity drift

**Input** [Specification](spec.md), [implementation plan](plan.md), [research](research.md), [data model](data-model.md), and [interface contract](contracts/registry-check-project.md)
**Validation** [Quickstart](quickstart.md)

## Phase 1 — Setup

- [x] T001 Run and record the baseline registry import, MCP, ensemble endpoint, and consistency checks listed in `specs/054-identity-grouping-drift/quickstart.md`. Inspect the frontend test command in `frontend/package.json`.

## Phase 2 — Foundational checks

- [x] T002 Trace the admitted identity sources and the grouping and presence accumulators in `entity_registry/registry.py`. Confirm the current applicability of reviewed dedup state, dossier frontmatter, and approved or rejected alias decisions in ensemble and Summary Native modes before changing the collector.

## Phase 3 — US1 — Check identity without promoting spelling mistakes (P1)

**Goal** Only independently established identity groupings contribute to identity drift and associated missing-identity findings.

**Independent test** Add a glossary-derived alias map to a fixture containing a conflicting reviewed merge and an incorrect merge of two names ruled distinct. The check continues to report both genuine disagreements and adds zero findings from the garbles.

- [x] T003 [US1] Replace the untyped-map identity expectation and add the #216 regression in `tests/test_registry_import.py`. Cover mixed or ambiguous alias content, grouping and presence counts, read-only inputs, approved and rejected identity conflicts, and campaign modes.
- [x] T004 [P] [US1] Update `tests/test_ensemble_registry_endpoint.py` to use an independent reviewed source for its positive drift fixture and assert the untyped map does not affect grouping, presence or clean status.
- [x] T005 [US1] Update `collect_check_findings` in `entity_registry/registry.py` to exclude the untyped ensemble map from grouping and presence accumulation. Keep the registry projection excluded and preserve all applicable independent findings, including source and conflicting entity names.
- [x] T006 [US1] Verify CLI, MCP and ensemble status using `tests/test_registry_import.py`, `tests/test_registry_mcp.py`, and `tests/test_ensemble_registry_endpoint.py`. Confirm that both registry and glossary remain byte-for-byte unchanged.

**Checkpoint** The false identity findings are gone and the genuine conflicts still surface.

## Phase 4 — US2 — Understand which alias file is being used (P2)

**Goal** The report explains excluded alias sources and projection refresh refuses a known transcription collision before writing.

**Independent test** Check with an ambiguous map and verify a source notice. Refresh a stale identity projection beside a separate glossary map, then put a known transcription map in the projection destination and verify that the refusal preserves both outputs and the glossary.

- [x] T007 [US2] Define regression cases in `tests/test_registry_import.py` for absent, present, and unreadable excluded inputs, text notices, healthy stale-projection refresh, and refusal before either output changes for a transcription collision or malformed destination.
- [x] T008 [P] [US2] Add tests in `tests/test_ensemble_registry_endpoint.py` and `tests/test_registry_mcp.py` for the additive notice field, its independence from cleanliness, and shared projection refusal.
- [x] T009 [P] [US2] Add `frontend/src/views/ensemble/EnsembleBundle.test.ts` to verify source notice rendering with and without actionable findings, following the existing ensemble component tests.
- [x] T010 [US2] Add campaign-relative source notices to the collector and CLI report in `entity_registry/registry.py`. Keep actionable counts and exit behavior independent of notices.
- [x] T011 [US2] Guard `cmd_project` in `entity_registry/registry.py` before writing either output. Reuse recorded wrong-to-right data from `entity_registry/resolve.py`, preserve the existing map shape, and name the conflicting or unreadable destination on refusal.
- [x] T012 [P] [US2] Forward the additive notice through the existing result in `server/routers/ensemble.py` as needed and update the tool descriptions in `entity_registry/registry_mcp.py` to match the shared behavior.
- [x] T013 [US2] Update the status type in `frontend/src/views/ensemble/useEnsembleRun.ts` and the notice list and clean wording in `frontend/src/views/ensemble/EnsembleBundle.vue`. Preserve existing findings and controls.
- [x] T014 [US2] Verify the stale refresh and refusal cases across CLI and MCP in `tests/test_registry_import.py` and `tests/test_registry_mcp.py`, and the notice contract in `tests/test_ensemble_registry_endpoint.py` and `frontend/src/views/ensemble/EnsembleBundle.test.ts`.

**Checkpoint** The same ignored sources are visible wherever the check is presented. Normal refresh succeeds and a known transcription collision preserves the before-state.

## Final Phase — Cross-cutting validation

- [x] T015 Exercise a legitimate alias and an unregistered garble in `tests/test_consistency_canonical.py`. Confirm the registry check preserves downstream canonical context and that a glossary-only garble does not become an alias.
- [x] T016 Run the backend and frontend checks and record outcomes in `specs/054-identity-grouping-drift/quickstart.md`. Verify SC-001 through SC-004 with disposable fixtures and run `git diff --check`.

## Dependencies and Execution Order

- Complete T001 and T002 before both stories.
- For US1, T003 and T004 cover separate test files and can proceed in parallel. Apply T005 after the regressions are in place, then run T006.
- For US2, T007 through T009 cover three separate test surfaces and can proceed in parallel. T010 extends the collector after US1 establishes its source policy. T011 touches the same engine file and follows T010. After the backend contract is defined, T012 can run alongside the projection guard and T013 can use the same response shape. Run T014 after the implementations land.
- Finish T015 and T016 after both stories.

## Implementation Strategy

Deliver US1 first to stop garble-derived identity findings while preserving reviewed conflicts. Then deliver US2 to make excluded sources visible and protect projection refresh. Compare the final result with the #216 cases and downstream consistency behavior.
