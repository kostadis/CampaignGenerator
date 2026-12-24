# Quickstart Validation Guide: Retire Pairwise Claims Ontology Checker

**Feature**: `072-retire-claims-checker` | **Date**: 2026-12-24

Use these validation scenarios after implementation to verify every acceptance criterion in [spec.md](spec.md).

## Prerequisites
- Shared CampaignGenerator environment: `~/.venvs/main/bin/pytest`
- Frontend toolchain: `cd frontend && npm test`
- Optional live read-only smoke test against an existing workspace (`~/toee` or `~/hillsfar`, never modifying files).

## Scenario 1 — Grounding Promotion Without Claims Checker (US1)
1. Run the promotion unit & sign-off test suite:
   ```bash
   ~/.venvs/main/bin/pytest \
     tests/test_summary_native_promotion.py \
     tests/test_summary_native_promotion_gates.py \
     tests/test_summary_native_promotion_preview.py \
     tests/test_summary_native_promotion_signoffs.py \
     tests/test_summary_native_promotion_routes.py \
     tests/test_summary_native_promotion_recovery.py
   ```
2. **Expected**:
   - Dry-run preview and atomic promotion succeed with exact-bytes document sign-offs and zero claim reports.
   - Unsigned or modified drafts still block promotion.
   - Passing `--check-report` fails with `PROMOTION_CLAIMS_RETIRED`.

## Scenario 2 — Historical Workspace Read-Only Preservation (US2)
1. Run review history, custody, and legacy receipt tests:
   ```bash
   ~/.venvs/main/bin/pytest \
     tests/test_summary_native_review_documents.py \
     tests/test_summary_native_review_custody.py \
     tests/test_summary_native_review_decisions.py \
     tests/test_delta_grounding_e2e.py
   ```
2. Read-only smoke check against an existing campaign containing historical `state/promotion/claims/` and `state/promotion/checks/` directories (e.g., `~/toee`):
   - Run `summary_native promotion history` and `summary_native review history` read-only.
   - Verify `git status` in the campaign directory shows zero modified or deleted files.
3. **Expected**: All historical receipts, sign-offs, and review events remain readable and untouched on disk.

## Scenario 3 — Clean Surface Removal, Parity & Architecture Guardrails (US3)
1. Verify zero remaining imports of `pipelines.summary_native.claims`:
   ```bash
   rg "summary_native\.claims" pipelines/ server/ frontend/ tests/
   ```
   **Expected**: Zero matches.
2. Run discovery hub, no-LLM, and architecture map guard tests:
   ```bash
   ~/.venvs/main/bin/pytest \
     tests/test_cg_cli.py \
     tests/test_architecture_doc.py \
     tests/test_summary_native_no_llm.py
   ```
3. Run frontend component unit tests:
   ```bash
   cd frontend && npx vitest run src/components/GroundingPromotion.test.ts
   ```
4. **Expected**: All suites pass; `GroundingPromotion.vue` renders cleanly without any check-report input or claims gate block.
