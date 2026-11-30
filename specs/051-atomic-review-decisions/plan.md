# Implementation Plan: Atomic review-card decisions

**Branch** `051-atomic-review-decisions` · **Date** 2026-11-30 · [Feature specification](spec.md)

## Summary

Make one GM confirmation one recoverable write. Acquire the campaign’s exclusive authority lock before rebuilding the preview, compare its digest, validate every eligible decision and prepare one authority transaction. Release the lock after the journal has completed or a recoverable interruption has been identified. Keep the existing card-aligned receipt groups so clients can still associate events with requests.

## Technical Context

Python 3.10+, Pydantic review models, campaign filesystem storage, existing authority journal, CLI and launcher. Verification uses pytest on the supported local filesystem with separate processes for contention. The 802-item fixture supplies the scale check. Record elapsed time and keep the existing scale-test threshold; the issue’s historical 26 seconds is a comparison point.

## Constitution Check

| Principle | Design gate and outcome |
| --- | --- |
| I. Disk is Truth, the Model is a Draft | Events, receipts and authority records share a durable commit. Pass. |
| II. The Human Checkpoint is Non-Negotiable | A matching preview and reviewer authorize the exact write. Pass. |
| III. Retrieval and Render are Separated | Apply consumes stored packet evidence through the review engine. Pass. |
| IV. Verbatim is Sacred | Preserve notes, evidence references and attribution through recovery. Pass. |
| V. One Seam per Boundary | Share decision validation and target construction with the existing store. Pass. |
| VI. CLI is the Engine, UI is a Face | Launcher invokes the same decision command. Pass. |
| VII. Extract Once, Synthesize Deliberately | The change requires no extraction or model calls. Pass. |
| VIII. State is Discoverable | Pending writes identify the transaction and recovery action. Pass. |
| IX. The UI Mechanizes; Claude Converses | Confirmation stays explicit in the existing launcher. Pass. |
| X. Selection is Explicit | Only eligible members of marked cards enter the write. Pass. |
| XI. Parity is Bidirectional | CLI and launcher share outcomes and recovery guidance. Pass. |
| XII. One Spelling per Option | Reuse the existing preview, write and recovery commands. Pass. |
| XIII. Breaking State Changes Migrate Out of Band | The design retains the existing on-disk formats and reads historical partial saves. Pass. |

Pre-research and post-design checks pass. No exception or migration is required.

## Project Structure

- `pipelines/summary_native/review/cards.py` owns the confirmed operation. Separate plan computation over supplied review state from the public read-only preview. Within apply, use lock-aware reads throughout and keep the digest comparison before all mutation.
- `pipelines/summary_native/review/store.py` owns decision validation, event construction, receipt creation and authority effects. Extract the shared locked preparation logic. Build one final ledger revision, one audit event and one ledger-tip update for the confirmed operation.
- `pipelines/summary_native/review/delegated.py` supplies the existing deterministic request grouping conventions. Preserve the independent save and grant-check behavior of other callers.
- `pipelines/summary_native/authority_apply.py` supplies the existing transaction and recovery boundary. Use its pending-journal gate for readers and writers. Review each operator-visible reader of the affected files for shared-lock coverage.
- Update the operator-facing cards contract and the tests listed in the [validation guide](quickstart.md). Run the launcher and CLI contract tests together.

### Delivery sequence

1. Characterize preview, grouped receipts, single-request authorization and old partial histories. Replace the card-specific partial-save expectation with the acceptance cases from #657.
2. Factor locked planning and shared store preparation. Reject duplicate members across groups, validate revisions, custody, sign-off prerequisites and proposal evidence across the entire selection, then materialize the target set.
3. Integrate a single prepare/recover cycle and surface its outcome through both entry points. Verify atomic visibility, recovery, compatibility and scale.

[Research decisions](research.md) · [Data model](data-model.md) · [Interface contract](contracts/cards-decide.md)
