# Phase 0 Research: Retire Pairwise Claims Ontology Checker

**Feature**: `072-retire-claims-checker` | **Date**: 2026-12-24 | **Issue**: #813

## Research Findings & Decisions

### D1 — Removal Boundary: What Is Deleted vs. What Survives
- **Decision**: Delete the entire `pipelines/summary_native/claims/` package (`check.py`, `cli.py`, `extract.py`, `imports.py`, `models.py`, `packets.py`, `report.py`, `review.py`, `selection.py`, `__init__.py`), the `summary_native claims` CLI subcommand, all 10 `/api/grounding/summary-native/claims/*` FastAPI routes in `server/routers/summary_native.py`, the `GroundingClaims.vue` component (and its unit/e2e tests), and all claim-report gate wiring in `promotion/` and `delta/`. Keep `pipelines/summary_native/review/`, `pipelines/summary_native/promotion/`, `pipelines/summary_native/authority.py`, and `pipelines/summary_native/delta/` intact.
- **Rationale**: The `#813` audit and `dgx-fun/experiments/semantica` benchmarks demonstrated 0 mechanical contradictions caught across 2,864 production claims and 1,868 GM approvals. Per Constitution Principle XIII (single-user system → migrate and delete, no dual-mode shims), retired live code paths should be removed cleanly rather than disabled behind flags.
- **Alternatives considered**:
  - *Keep `claims/` as dormant/optional CLI*: Rejected — creates dead code, violates Principle XIV/XV (no half-retired tools in `pipelines/`), and keeps maintenance tax on models/tests.
  - *Replace immediately with an LLM contradiction-candidate pass*: Rejected by user in Q1 — pure removal first unblocks routine promotion with minimal blast radius.

### D2 — V2 Document Sign-Off Context Without Claims Digests
- **Decision**: Relocate `validate_signoff_context` (and a small claims-free `build_signoff_context` helper) out of `pipelines/summary_native/claims/review.py` into `pipelines/summary_native/review/documents.py` (or a shared helper imported by `review/documents.py` and `promotion/review_bindings.py`). New v2 document sign-offs bind only the claims-free fields already supported by the `legacy` v2 shape (`support_digest`, `authority_digest`, `authority_record_ids`, `audience_digest`, `rule_digest`), while `validate_signoff_context` continues to accept previously signed historical `transitional` and `claims-bound` contexts read-only so historical promotion receipts and review items never fail validation.
- **Rationale**: `promotion/review_bindings.py` and `review/documents.py` already recognize the claims-free `legacy` v2 context shape (`{"support_digest", "authority_digest", "authority_record_ids", "audience_digest", "rule_digest"}`). Reusing that shape keeps exact-bytes document sign-off, support/authority freshness binding, and historical read-only verification intact with zero schema invention.
- **Alternatives considered**:
  - *Drop v2 sign-off context entirely and revert to v1*: Rejected — v2 sign-off context still provides real value by binding `support_digest`, `authority_digest`, `audience_digest`, and `rule_digest` so stale drafts cannot be promoted after support/authority changes.
  - *Invent a brand-new v3 sign-off schema*: Rejected — unnecessary complexity when the claims-free v2 shape already exists and is tested.

### D3 — Refusal Behavior for Retired Flags & Commands (FR-007)
- **Decision**:
  - Passing `--check-report` to `summary_native promote` (or `--claims-report` to `summary_native delta grounding-publish`) fails with a clear error (`PROMOTION_CLAIMS_RETIRED`: the pairwise claims checker was retired per #813; omit `--check-report` and promote using reviewed document sign-offs).
  - Removing `claims` from `summary_native`'s subparser means `summary_native claims ...` fails with standard argparse error (or an explicit refusal message if desired); removing `/api/grounding/summary-native/claims/*` returns HTTP 404.
- **Rationale**: Per Principle XIII, retired options must refuse loudly with operator guidance rather than silently ignoring arguments or accepting dead parameters.
- **Alternatives considered**:
  - *Silently ignore `--check-report`*: Rejected — violates Principle XIII and FR-007.

### D4 — Decoupling `delta/rebase_impact.py`, `delta/grounding_candidates.py`, and `delta/receipt.py`
- **Decision**:
  - Move the `_CITATION` regex currently imported from `pipelines/summary_native/claims/selection.py` into `pipelines/summary_native/delta/rebase_impact.py` (or `pipelines/summary_native/pointers.py`), and remove the retained-claim-annotation impact branch from `rebase_impact.py`.
  - Remove `claims_report` / `check_report` parameters from `delta/cli_grounding_publish.py`, `delta/grounding_candidates.py`, `server/routers/summary_native_delta.py`, and `delta/receipt.py` (while allowing historical receipt JSON files that contain a `"check_report"` key to remain readable).
- **Rationale**: Eliminates the last cross-package imports into `claims/` so deleting `pipelines/summary_native/claims/` leaves zero dangling imports.
- **Alternatives considered**:
  - *Keep `claims/selection.py` just for `_CITATION`*: Rejected — `_CITATION` is a single regex; keeping a retired package for one constant violates clean deletion.

### D5 — Historical Review Events & Leftover Workspace Files (FR-005, Q2)
- **Decision**:
  - Leave pre-existing `state/promotion/claims/` and `state/promotion/checks/` directories in existing campaigns (`Hillsfar`, `ToEE`, etc.) untouched on disk; routine promotion and review commands never read, validate, or delete them.
  - Keep `read_review_state` / `history` in `pipelines/summary_native/review/store.py` able to deserialize historical `ReviewItem`s and `DecisionEvent`s that carry retired action names (`confirm_claim_mapping`, `resolve_claim_finding`, `dismiss_claim_finding`, `accept_claim_uncertainty`, `prepare_claim_source_correction`), while removing those actions from new-write / UI / CLI creation paths and from `docs/cli/summary_native_review.md` active action tables.
  - Keep optional historical fields (`claims_report_id`, `analysis_digest`, `resolution_digest`) nullable (`None`) on `PromotionReceipt` / `PromotionPreview` models only if required to deserialize existing saved `receipt.json` files on disk, never populated by new promotions.
- **Rationale**: Directly satisfies Q2 and #813's non-negotiable invariant that historical GM decisions and receipts remain intact and readable after upgrade without silent mutation.
- **Alternatives considered**:
  - *Ship a one-shot archive/delete migrator*: Rejected by user in Q2 — leaving historical files untouched on disk avoids any risk of losing historical evidence.

### D6 — Frontend & Review Web Viewer Updates (Principle XI & XVI)
- **Decision**:
  - Delete `frontend/src/components/GroundingClaims.vue`, `frontend/src/components/GroundingClaims.test.ts`, and `frontend/e2e/summary-native-claims.spec.ts`.
  - Update `frontend/src/views/grounding/GroundingPromote.vue` (rename heading/copy from "Claims & promotion" to "Grounding promotion", remove `<GroundingClaims>`, remove `sharedClaimsSelection` / `sharedClaimsReport` state).
  - Update `frontend/src/components/GroundingPromotion.vue` (remove the "Check report ID or path" input, remove `claims` gate banner, enable preview/promote once `since`, `until`, and `review` are filled).
  - Update `frontend/src/views/grounding/SharedReview.vue` link text (`Claims & promotion` → `Grounding promotion`).
  - Clean retired claim-mapping/finding branches from `pipelines/summary_native/review/web/viewer.js` while keeping `signoff_document` rendering and approval intact.
- **Rationale**: Maintains bidirectional CLI/UI parity (Principle XI) and preserves shared styling and reachability (Principle XVI) with zero orphaned controls.
