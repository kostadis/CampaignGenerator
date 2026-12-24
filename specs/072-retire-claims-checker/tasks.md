# Tasks: Retire Pairwise Claims Ontology Checker

**Input**: Design documents from `/specs/072-retire-claims-checker/`
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/cli-and-http.md`, `quickstart.md`, `migration.md`

**Organization**: Tasks are grouped by user story so each story can be implemented and validated independently. Every task follows `- [X] TXXX [P?] [US?] Description with exact file path`.

---

## Phase 1: Setup

**Purpose**: Establish an isolated feature branch/worktree and verify baseline test health before deleting code.

- [X] T001 Create isolated feature branch `072-retire-claims-checker` from `main` (without mixing uncommitted `kanka-day-count-calendars` edits) and verify `~/.venvs/main/bin/pytest` runs cleanly on `tests/test_cg_cli.py` and `tests/test_architecture_doc.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Move the two tiny shared utilities out of `pipelines/summary_native/claims/` so `review/`, `promotion/`, and `delta/` no longer depend on the retired package.

**⚠️ CRITICAL**: Complete this phase before deleting `pipelines/summary_native/claims/`.

- [X] T002 Relocate `validate_signoff_context` (supporting active claims-free v2 `legacy` shape plus read-only historical `transitional` and `claims-bound` shapes) and add a claims-free `build_signoff_context` helper in `pipelines/summary_native/review/documents.py`
- [X] T003 [P] Relocate the `_CITATION` regex out of `pipelines/summary_native/claims/selection.py` into `pipelines/summary_native/delta/rebase_impact.py` and remove the retired retained-claim-annotation impact branch in `pipelines/summary_native/delta/rebase_impact.py`

**Checkpoint**: Zero non-claims modules need to import helpers from `pipelines/summary_native/claims/review.py` or `pipelines/summary_native/claims/selection.py`.

---

## Phase 3: User Story 1 — Promote Reviewed Grounding Bundles Without Claims Ontology Overhead (Priority: P1) 🎯 MVP

**Goal**: Enable dry-run preview and atomic grounding promotion using exact-bytes document sign-offs, pointer checks, outline checks, and custody checks—with zero claims report or claim-mapping requirement, and loud `PROMOTION_CLAIMS_RETIRED` refusal if retired flags are supplied.

**Independent Test**: Preview and promote a signed-off grounding bundle with no claim selection, claim extraction, claim mapping approval, or `--check-report`; confirm unsigned/modified drafts still block and `--check-report` fails with `PROMOTION_CLAIMS_RETIRED`.

### Implementation for User Story 1

- [X] T004 [US1] Update `pipelines/summary_native/promotion/review_bindings.py` to import `validate_signoff_context` from `pipelines/summary_native/review/documents.py` and validate v2 sign-offs against `support_digest`, `authority_digest`, `authority_record_ids`, `audience_digest`, and `rule_digest` without requiring `analysis_digest` or `resolution_digest`
- [X] T005 [US1] Remove the `claims` gate and `claims_complete`/`claims_blocking` inputs from `pipelines/summary_native/promotion/preview.py` so preview evaluates only document checks and `document-signoffs`
- [X] T006 [US1] Remove `load_current_report`, `check_report`, and `claims_blocking` gating from `pipelines/summary_native/promotion/publish.py` while keeping exact-bytes sign-off, pointer, outline, and custody checks intact
- [X] T007 [US1] Update `pipelines/summary_native/promotion/cli.py` to make `summary_native promote` work without `--check-report` and explicitly refuse `--check-report` with error code `PROMOTION_CLAIMS_RETIRED`
- [X] T008 [US1] Remove `claims_report` / `check_report` gating from `pipelines/summary_native/delta/grounding_candidates.py` and refuse retired `--claims-report` with `PROMOTION_CLAIMS_RETIRED` in `pipelines/summary_native/delta/cli_grounding_publish.py`
- [X] T009 [P] [US1] Update `server/routers/summary_native.py` promotion preview/publish endpoints to stop requiring `check_report` and return HTTP 400 (`PROMOTION_CLAIMS_RETIRED`) if `check_report` is supplied
- [X] T010 [P] [US1] Remove `claims_report` forwarding from `server/routers/summary_native_delta.py` (refuse with HTTP 400 `PROMOTION_CLAIMS_RETIRED` if supplied)
- [X] T011 [US1] Update promotion test fixtures and add `PROMOTION_CLAIMS_RETIRED` refusal assertions across `tests/test_summary_native_promotion.py`, `tests/test_summary_native_promotion_gates.py`, `tests/test_summary_native_promotion_preview.py`, `tests/test_summary_native_promotion_signoffs.py`, `tests/test_summary_native_promotion_config.py`, `tests/test_summary_native_promotion_wheel.py`, `tests/test_summary_native_promotion_routes.py`, and `tests/test_summary_native_findings_548_promotion.py`
- [X] T012 [P] [US1] Update delta and rebase test fixtures in `tests/_rebase_fixture.py`, `tests/test_rebase_fixture.py`, `tests/test_rebase_stale_message.py`, and `tests/test_delta_grounding_e2e.py` to remove claims-checker dependencies

**Checkpoint**: User Story 1 is independently functional and all promotion/delta tests pass with zero claims-checker overhead.

---

## Phase 4: User Story 2 — Preserve Historical Review Evidence and Prior Sign-Offs Read-Only (Priority: P1)

**Goal**: Guarantee that existing campaign workspaces (`Hillsfar`, `ToEE`, `Out of the Abyss`, `Phandalin`, `Storm Giants`) keep all historical promotion receipts, sign-offs, authority records, review histories, and leftover `claims/`/`checks/` directories intact and readable on disk without silent modification.

**Independent Test**: Load synthetic and historical promotion receipts (containing `claims_report_id`, `analysis_digest`, `resolution_digest`), legacy `claims-bound` sign-off contexts, and historical review stores (containing past `confirm_claim_mapping` / `resolve_claim_finding` events) alongside leftover `state/promotion/claims/` directories—confirming read-only inspection and next-chapter promotion succeed with zero mutations to historical files.

### Implementation for User Story 2

- [X] T013 [P] [US2] Verify `pipelines/summary_native/promotion/models.py` keeps historical optional fields (`claims_report_id`, `analysis_digest`, `resolution_digest`, `signoff_context_digest`) nullable (`None` default) so persisted pre-retirement `receipt.json` files deserialize cleanly while new promotions emit `None`
- [X] T014 [P] [US2] Verify `pipelines/summary_native/delta/receipt.py` safely tolerates pre-retirement receipt JSON containing `"check_report"` without reading or requiring files under `state/promotion/checks/`
- [X] T015 [US2] Verify `pipelines/summary_native/review/store.py` continues to deserialize historical `ReviewItem` and `DecisionEvent` records carrying retired claim actions during read-only history/snapshot loads (`read_review_state`, `history`), while disallowing creation of new retired claim review actions
- [X] T016 [US2] Add regression tests in `tests/test_summary_native_review_documents.py` and `tests/test_summary_native_promotion_signoffs.py` covering read-only inspection of pre-retirement `claims-bound` sign-off contexts, historical receipts with `claims_report_id`, historical review events, and leftover `state/promotion/claims/` directories untouched during a new promotion

**Checkpoint**: Historical workspaces remain 100% intact and readable with zero silent file rewrites.

---

## Phase 5: User Story 3 — Clean Removal of Retired Claims Checker Surfaces and Documentation (Priority: P2)

**Goal**: Delete the retired `pipelines/summary_native/claims/` package, its CLI subcommands, its 10 FastAPI endpoints, its frontend Vue component and review-viewer branches, its obsolete tests, and all stale architecture/CLI documentation references.

**Independent Test**: Confirm `rg "summary_native\.claims" pipelines/ server/ frontend/ tests/` returns zero hits, `tests/test_cg_cli.py`, `tests/test_architecture_doc.py`, `tests/test_summary_native_no_llm.py`, and `npx vitest run src/components/GroundingPromotion.test.ts` all pass.

### Backend & Package Deletion

- [X] T017 [US3] Remove the `claims` subparser and dispatch branch from `pipelines/summary_native/cli.py` and update `WHOLE_BUNDLE_INSTRUCTION` in `pipelines/summary_native/review/documents.py` to omit `--check-report`
- [X] T018 [US3] Remove all 10 `/claims/*` routes, request models, and `_claims_command`/`_claims_json` helpers from `server/routers/summary_native.py`
- [X] T019 [US3] Delete the retired `pipelines/summary_native/claims/` package (`__init__.py`, `check.py`, `cli.py`, `extract.py`, `imports.py`, `models.py`, `packets.py`, `report.py`, `review.py`, `selection.py`)

### Frontend & Review Viewer Cleanup

- [X] T020 [P] [US3] Delete `frontend/src/components/GroundingClaims.vue`, `frontend/src/components/GroundingClaims.test.ts`, and `frontend/e2e/summary-native-claims.spec.ts`
- [X] T021 [P] [US3] Update `frontend/src/views/grounding/GroundingPromote.vue` and `frontend/src/views/grounding/SharedReview.vue` to remove `<GroundingClaims>`, `sharedClaimsSelection`/`sharedClaimsReport`, and update "Claims & promotion" copy to "Grounding promotion"
- [X] T022 [P] [US3] Update `frontend/src/components/GroundingPromotion.vue` and `frontend/src/components/GroundingPromotion.test.ts` to remove `checkReportPath`, the check-report input, and the `claims` gate banner
- [X] T023 [P] [US3] Clean retired claim-mapping/finding branches from `pipelines/summary_native/review/web/viewer.js` (keeping `signoff_document` intact) and update `frontend/e2e/summary-native-promotion.spec.ts` and `frontend/e2e/summary-native-review.spec.ts`

### Test Cleanup & Documentation

- [X] T024 [P] [US3] Delete claims-only backend tests (`tests/test_summary_native_claims.py`, `tests/test_summary_native_claims_extract.py`, `tests/test_summary_native_claims_phandalin.py`, `tests/test_summary_native_claims_privacy.py`, `tests/test_summary_native_claims_report.py`, `tests/test_summary_native_claims_review.py`, `tests/test_summary_native_findings_548_claims.py`, `tests/test_delta_claims_custody.py`) and remove deleted claims modules from `tests/test_summary_native_no_llm.py` and `tests/test_cg_cli.py` (if referenced)
- [X] T025 [P] [US3] Update `docs/core/architecture.md`, `docs/cli/summary_native_review.md`, and `docs/cli/summary_native_howto.md` to purge retired claims-checker references and reflect the claims-free promotion workflow (Constitution Principle XV)

**Checkpoint**: Zero retired claims-checker code, routes, UI controls, or stale architecture references remain.

---

## Phase 6: Polish & Cross-Cutting Verification

**Purpose**: End-to-end verification against `quickstart.md` and live read-only workspace sanity checks.

- [X] T026 Run zero-reference audit (`rg "summary_native\.claims" pipelines/ server/ frontend/ tests/`), full summary-native/promotion/review/cg-cli/architecture/no-LLM pytest suites, and `cd frontend && npx vitest run src/components/GroundingPromotion.test.ts`
- [X] T027 Execute read-only live workspace smoke test against `~/toee` (and `~/hillsfar`) per `specs/072-retire-claims-checker/quickstart.md` Scenario 2 and confirm `git status` in the campaign directory shows zero modified or deleted files

---

## Dependencies & Execution Order

### Phase Dependencies
- **Phase 1 (Setup)** → **Phase 2 (Foundational)**: Sequential; T002 and T003 can run in parallel inside Phase 2.
- **Phase 2 (Foundational)** → **Phases 3, 4, 5**: Phase 2 unblocks all three user stories.
- **Phase 3 (US1)** & **Phase 4 (US2)** can proceed in parallel once Phase 2 is complete.
- **Phase 5 (US3)** task `T019` (deleting `pipelines/summary_native/claims/`) depends on `T002`–`T008` and `T017`–`T018` completing first so no live imports break; frontend tasks `T020`–`T023` and doc updates `T025` can run in parallel.
- **Phase 6 (Polish)** runs after Phases 3–5 complete.

### Parallel Opportunities
- **Phase 2**: `T002` (`review/documents.py`) || `T003` (`delta/rebase_impact.py`)
- **Phase 3 (US1)**: `T009` (`server/routers/summary_native.py`) || `T010` (`server/routers/summary_native_delta.py`) || `T012` (rebase/delta tests)
- **Phase 4 (US2)**: `T013` (`promotion/models.py`) || `T014` (`delta/receipt.py`)
- **Phase 5 (US3)**: `T020` || `T021` || `T022` || `T023` || `T024` || `T025`

### Suggested MVP Scope
- **MVP = Phase 1 + Phase 2 + Phase 3 (US1) + Phase 4 (US2)**: Immediately unblocks claims-free grounding promotion while guaranteeing historical workspace preservation; Phase 5 (US3) completes clean code/UI/docs deletion before merge.
