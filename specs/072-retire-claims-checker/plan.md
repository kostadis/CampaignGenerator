# Implementation Plan: Retire Pairwise Claims Ontology Checker

**Branch**: `072-retire-claims-checker` | **Date**: 2026-12-24 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/072-retire-claims-checker/spec.md` (Issue #813)

## Summary

Retire and remove the pairwise claims ontology checker (`pipelines/summary_native/claims/`, `summary_native claims`, `/api/grounding/summary-native/claims/*`, and `GroundingClaims.vue`) from the active grounding-promotion pipeline while keeping the evidence-check notary, exact-bytes document sign-offs, pointer/outline checks, and read-only historical inspection of existing campaign workspaces (`Hillsfar`, `ToEE`, `Out of the Abyss`, `Phandalin`, `Storm Giants`) intact.

## Technical Context

**Language/Version**: Python 3.12+ (backend/CLI), TypeScript + Vue 3 (frontend)
**Primary Dependencies**: Pydantic v2, FastAPI, Vitest, Playwright, pytest (`~/.venvs/main`)
**Storage**: Disk-only Markdown, JSON, and YAML campaign artifacts (`authority.yaml`, `state/promotion/`, `state/reviews/`)
**Testing**: `~/.venvs/main/bin/pytest` (backend/CLI/architecture/cg-hub), `cd frontend && npx vitest run` (frontend unit)
**Target Platform**: Linux local CLI + FastAPI web server + Vue 3 frontend
**Project Type**: Local CLI + web application (CampaignGenerator)
**Performance Goals**: Grounding promotion dry-run and publish complete deterministically in <2 s with zero LLM calls and zero claim-mapping reviews
**Constraints**: Zero silent mutation of historical campaign workspaces; clean refusal (`PROMOTION_CLAIMS_RETIRED`) on retired flags; bidirectional CLI/UI parity
**Scale/Scope**: Deletion of 10 modules under `pipelines/summary_native/claims/`, 10 FastAPI routes, 1 Vue component + 2 test files, plus decoupling edits across ~12 backend/frontend/doc files and test cleanup.

## Constitution Check

*Evaluated against CampaignGenerator Constitution v2.3.0 (all 16 principles) — pre-design and re-verified post-design:*

| Principle | Status | Assessment |
|---|---|---|
| **I. Disk is Truth, Model is a Draft** | PASS | Removes an LLM-populated ontology layer that drifted from disk truth; preserves all disk artifacts and historical receipts untouched. |
| **II. Human Checkpoint is Non-Negotiable** | PASS | Keeps exact-bytes GM document sign-offs, evidence-check reviews, and authority rulings intact. |
| **III. Retrieval and Render Separated** | PASS | No new LLM or retrieval calls introduced; `test_retrieve_render_isolation.py` unaffected. |
| **IV. Verbatim is Sacred** | PASS | Preserves verbatim excerpt custody in `review/`; removes only ontology tuple checking. |
| **V. One Seam per Boundary** | PASS | Removes unused model-call seam in `claims/extract.py`; no new external boundaries. |
| **VI. CLI is the Engine, UI is a Face** | PASS | Removes retired CLI subcommands and their thin FastAPI router adapters together. |
| **VII. Extract Once, Synthesize Deliberately** | PASS | Unaffected; summary/grounding extract-synthesize pipelines remain untouched. |
| **VIII. State is Discoverable** | PASS | Promotion preview/status reports only active document + sign-off gates; no phantom `claims` gate. |
| **IX. UI Mechanizes; Claude Converses** | PASS | `GroundingPromote.vue` simplifies to mechanizing preview/promote of signed drafts. |
| **X. Selection is Explicit** | PASS | Promotion continues to require explicit `--since`, `--until`, and `--review` inputs. |
| **XI. Parity is Bidirectional** | PASS | Removes CLI `claims`/`--check-report`, FastAPI `/claims/*`, and Vue `GroundingClaims.vue` / report input in the same feature. |
| **XII. One Spelling per Option** | PASS | Retires `--check-report` / `--claims-report` consistently across `promote` and `delta grounding-publish` with one error code (`PROMOTION_CLAIMS_RETIRED`). |
| **XIII. Breaking State Changes Migrate Out of Band** | PASS | Ships [migration.md](migration.md); refuses retired `--check-report` loudly; never silently rewrites or deletes historical `claims/`/`checks/` files on disk. |
| **XIV. Every CLI Command Discoverable Through `cg`** | PASS | `tests/test_cg_cli.py` stays green with no orphaned claims entries. |
| **XV. Architecture Map Moves With the Code** | PASS | Updates `docs/core/architecture.md` and `docs/cli/` in the same feature; verified by `tests/test_architecture_doc.py`. |
| **XVI. Consistent UI and Reachable Controls** | PASS | Removing `GroundingClaims.vue` and the check-report input leaves `GroundingPromotion.vue` using existing shared styles and controls with simpler layout and full keyboard/scroll reachability. |

**Gate result**: ALL 16 PRINCIPLES PASS (zero unjustified violations).

## Project Structure

### Documentation (this feature)

```text
specs/072-retire-claims-checker/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── migration.md
├── contracts/
│   └── cli-and-http.md
└── checklists/
    └── requirements.md
```

### Source Code Impact Map

```text
DELETE:
  pipelines/summary_native/claims/             # entire package (10 files)
  frontend/src/components/GroundingClaims.vue
  frontend/src/components/GroundingClaims.test.ts
  frontend/e2e/summary-native-claims.spec.ts
  tests/test_summary_native_claims*.py         # claims-only test modules
  tests/test_summary_native_findings_548_claims.py
  tests/test_delta_claims_custody.py           # claims-custody-only tests

MODIFY (Backend — Decouple & Preserve Historical Readability):
  pipelines/summary_native/review/documents.py        # host validate_signoff_context + claims-free v2 builder; remove claims import
  pipelines/summary_native/promotion/review_bindings.py  # validate claims-free v2 signoff_context; drop analysis/resolution digest requirement
  pipelines/summary_native/promotion/preview.py       # remove claims gate evaluation
  pipelines/summary_native/promotion/publish.py       # remove load_current_report / claims_blocking; keep exact sign-off & custody gates
  pipelines/summary_native/promotion/models.py        # keep historical optional receipt fields nullable for read-only compat
  pipelines/summary_native/promotion/cli.py           # refuse --check-report with PROMOTION_CLAIMS_RETIRED; remove claims loading
  pipelines/summary_native/cli.py                     # remove `claims` subparser
  pipelines/summary_native/delta/rebase_impact.py     # inline/relocate _CITATION regex; remove retained claim annotation branch
  pipelines/summary_native/delta/cli_grounding_publish.py
  pipelines/summary_native/delta/grounding_candidates.py
  pipelines/summary_native/delta/receipt.py           # preserve read-only compat for historical check_report field
  pipelines/summary_native/review/web/viewer.js       # remove retired claim-mapping/finding branches; keep signoff_document
  server/routers/summary_native.py                    # remove 10 /claims/* routes & check_report forwarding
  server/routers/summary_native_delta.py              # remove claims_report parameter

MODIFY (Frontend):
  frontend/src/views/grounding/GroundingPromote.vue   # remove GroundingClaims & shared claims state
  frontend/src/components/GroundingPromotion.vue      # remove checkReport input & claims gate banner
  frontend/src/components/GroundingPromotion.test.ts  # update assertions for claims-free promotion
  frontend/src/views/grounding/SharedReview.vue       # update link text
  frontend/e2e/summary-native-promotion.spec.ts       # update promotion e2e fixture
  frontend/e2e/summary-native-review.spec.ts          # remove confirm_claim_mapping assertion

MODIFY (Docs & Remaining Tests):
  docs/core/architecture.md                           # remove claims subsystem references
  docs/cli/summary_native_review.md                   # remove retired claim actions from active table
  docs/cli/summary_native_howto.md                    # update promotion workflow examples
  tests/test_summary_native_promotion*.py             # update fixtures to promote without check_report
  tests/test_summary_native_findings_548_promotion.py
  tests/test_summary_native_no_llm.py                 # remove deleted claims modules from AST scan list
  tests/test_cg_cli.py                                # update if claims subcommand listed
  tests/_rebase_fixture.py, tests/test_rebase_*.py, tests/test_delta_grounding_e2e.py
```

## Phased Execution Strategy (Feeds `/speckit-tasks`)

1. **Phase 1 — Relocate Sign-Off Context & Decouple Promotion Core**: Move `validate_signoff_context` into `review/documents.py`, add claims-free v2 context support, decouple `promotion/review_bindings.py`, `promotion/preview.py`, `promotion/publish.py`, and `promotion/cli.py` (with `PROMOTION_CLAIMS_RETIRED` refusal on `--check-report`).
2. **Phase 2 — Decouple `delta/`, CLI, and Delete `pipelines/summary_native/claims/`**: Move `_CITATION` out of `claims/selection.py`, decouple `delta/rebase_impact.py`, `delta/grounding_candidates.py`, `delta/cli_grounding_publish.py`, `delta/receipt.py`, remove `claims` subparser in `pipelines/summary_native/cli.py`, and delete `pipelines/summary_native/claims/`.
3. **Phase 3 — Remove FastAPI Routes, Frontend Claims UI, and Viewer Branches**: Clean `server/routers/summary_native.py`, `server/routers/summary_native_delta.py`, `review/web/viewer.js`, `GroundingPromote.vue`, `GroundingPromotion.vue`, `SharedReview.vue`, and delete `GroundingClaims.vue` + its tests.
4. **Phase 4 — Update Tests, Docs, Architecture Map, and Verify Historical Workspaces**: Remove claims-only tests, update promotion/delta/no-LLM/frontend tests, update `docs/core/architecture.md` and `docs/cli/`, and execute all quickstart validation scenarios including read-only verification against existing campaign history.

## Complexity Tracking

No constitution violations to justify; this feature *reduces* system complexity by deleting an unused 10-module subsystem and 10 HTTP routes.
