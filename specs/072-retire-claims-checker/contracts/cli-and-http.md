# Interface Contracts: Retire Pairwise Claims Ontology Checker

**Feature**: `072-retire-claims-checker` | **Date**: 2026-12-24

## 1. CLI Contract (`summary_native`)

### Removed Subcommands
- `summary_native claims ...` (all subcommands: `select`, `selection save`, `selection chunks`, `selection resolve-scope`, `extract`, `import`, `review`, `check`, `show`, `disposition`) — removed from `pipelines/summary_native/cli.py`.

### Updated Subcommands
- `summary_native promote --since N --until N --review REVIEW [--dry-run] [--out-root PATH] [--config PATH]`
  - `--check-report` is **no longer required** and is **retired**.
  - Passing `--check-report <VALUE>` MUST fail cleanly with exit code non-zero and error code `PROMOTION_CLAIMS_RETIRED`:
    > `PROMOTION_CLAIMS_RETIRED: --check-report was retired with the pairwise claims checker (#813). Omit --check-report and promote using reviewed exact-document sign-offs.`
  - Preview and promotion succeed when all four documents pass outline checks, pointer checks, custody checks, and exact-bytes GM document sign-offs.
- `summary_native delta grounding-publish`
  - `--claims-report` (if passed) is retired and refused with the same `PROMOTION_CLAIMS_RETIRED` guidance; publishing proceeds using reviewed document sign-offs.
- `summary_native promotion history` / `summary_native review history`
  - Unchanged CLI surface; continues to display historical receipts and review events (including pre-retirement records) read-only.

### Discovery Hub (`cg`)
- `cg --help` and `tests/test_cg_cli.py` continue to pass with no retired claims commands registered.

---

## 2. HTTP / FastAPI Contract (`server/routers/`)

### Removed Routes (`server/routers/summary_native.py`)
All 10 `/api/grounding/summary-native/claims/*` endpoints are removed (returning HTTP 404):
- `POST /api/grounding/summary-native/claims/select`
- `POST /api/grounding/summary-native/claims/selection/save`
- `POST /api/grounding/summary-native/claims/selection/chunks`
- `POST /api/grounding/summary-native/claims/selection/resolve-scope`
- `POST /api/grounding/summary-native/claims/extract`
- `POST /api/grounding/summary-native/claims/import`
- `POST /api/grounding/summary-native/claims/review`
- `POST /api/grounding/summary-native/claims/check`
- `POST /api/grounding/summary-native/claims/show`
- `POST /api/grounding/summary-native/claims/disposition`

### Updated Routes
- `POST /api/grounding/summary-native/promote/preview` and `POST /api/grounding/summary-native/promote`
  - Request payload no longer requires `check_report`.
  - If a client supplies a non-empty `check_report`, return HTTP 400 with `code: "PROMOTION_CLAIMS_RETIRED"`.
  - Response `gates` array contains only the document checks and `document-signoffs` (no `claims` gate entry).
- `POST /api/grounding/summary-native/delta/grounding-publish` (`server/routers/summary_native_delta.py`)
  - Removes `claims_report` from request/forwarding contract (refuses if supplied).

---

## 3. Frontend & Review Viewer Contract (`frontend/` & `review/web/`)

### Removed Components & E2E Specs
- `frontend/src/components/GroundingClaims.vue` (deleted)
- `frontend/src/components/GroundingClaims.test.ts` (deleted)
- `frontend/e2e/summary-native-claims.spec.ts` (deleted)

### Updated Components
- `frontend/src/views/grounding/GroundingPromote.vue`:
  - Removes `<GroundingClaims>` and `sharedClaimsSelection` / `sharedClaimsReport` state.
  - Presents `<GroundingPromotion>` directly under "Grounding promotion".
- `frontend/src/components/GroundingPromotion.vue`:
  - Removes `checkReportPath` prop, `Check report ID or path` input, and `data-test="promotion-claims"` gate banner.
  - Enables Preview / Promote when `since <= until` and `review` is non-empty.
- `frontend/src/views/grounding/SharedReview.vue`:
  - Updates link label from `Claims & promotion` to `Grounding promotion`.
- `pipelines/summary_native/review/web/viewer.js`:
  - Removes dead claim-mapping/finding branches (`confirm_claim_mapping`, `resolve_claim_finding`, `dismiss_claim_finding`, `accept_claim_uncertainty`) while preserving `signoff_document` rendering and approval.
