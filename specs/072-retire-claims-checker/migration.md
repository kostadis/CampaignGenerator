# Migration Guide: Retirement of the Pairwise Claims Ontology Checker (`072-retire-claims-checker`)

**Issue**: #813 | **Date**: 2026-12-24

## What Changed
The pairwise claims ontology checker (`pipelines/summary_native/claims/`, `summary_native claims ...`, `/api/grounding/summary-native/claims/*`, and `GroundingClaims.vue`) has been retired and removed from the active grounding-promotion workflow.

Grounding-bundle promotion now relies on:
- Exact-bytes GM document sign-offs (`world_state`, `campaign_state`, `party`, `planning`),
- Outline checks,
- Pointer checks, and
- Source custody verification.

No claim selection, claim extraction, claim-mapping ratification, or `--check-report` is required or accepted.

## Which Workspaces Are Affected
Any campaign workspace that previously ran the grounding claims checker—specifically `Hillsfar`, `ToEE`, `Out of the Abyss`, and `Phandalin`—contains historical directories under `<out_root>/chNNN-MMM/state/promotion/claims/` and `<out_root>/chNNN-MMM/state/promotion/checks/`, as well as historical promotion receipts and review events referencing past claim mappings or findings.

## Action Required
**None.** No one-shot migration command is required.

- Existing historical files (`claims/`, `checks/`, past promotion receipts, `authority.yaml`, and past review histories) are **left untouched on disk** and remain read-only inspectable.
- Routine commands (`summary_native promote`, `summary_native review`, `summary_native delta`) ignore leftover `claims/` and `checks/` directories and never modify or delete them.
- Any old script or command invocation that still passes `--check-report` (or `--claims-report`) will fail explicitly with `PROMOTION_CLAIMS_RETIRED`—simply remove the flag.

## How to Verify Your Workspace
1. Inspect historical promotion records read-only:
   ```bash
   summary_native promotion history --campaign-dir <campaign-dir>
   ```
2. Verify no historical files were modified:
   ```bash
   git -C <campaign-dir> status
   ```
3. On your next chapter update, run a promotion dry-run without `--check-report`:
   ```bash
   summary_native promote --since <N> --until <M> --review <REVIEW_ID> --dry-run
   ```
   Confirm the preview reports only the document checks and `document-signoffs` gates.
