# Implementation Plan: Publish Signed NPC Dossier Corrections

**Branch** `codex/782-publish-dossier-corrections` | **Date** 2026-12-20 | **Spec** [spec.md](spec.md)

## Summary

Add a chapter-independent, remote publication operation for an explicit batch of same-slug NPC dossier corrections. Use existing native draft approvals, verify the exact prepared content, save a destination-bound preview, and require explicit confirmation. Use existing remote publication and recovery primitives. Preserve coverage and a distinct correction lineage so later chapter deltas inherit the corrected history.

## Technical Context

| Area | Design |
|---|---|
| Runtime | Python 3.10+, Git, FastAPI subprocess bridge, Vue 3 and TypeScript |
| Storage | Existing native review records, campaign Markdown, Git objects, publication log, previews, and publication attempt journal |
| Tests | Pytest with disposable Git remotes and real review records, Vitest for CLI adapter interaction, and Chromium for reduced-window acceptance |
| Target | Local or sparse campaign checkout with the existing designated NPC publication branch |
| Performance | Work is bounded by the selected members, their already-bound verification inputs, and existing destination checks. Zero model invocations and chapter replays. |
| Constraints | Campaign identity, verified baseline, current exact approval, saved preview, and one atomic Git update. An unconfirmed write can be recovered only through its saved request. |
| Scope | Same-slug correction on a designated branch. Chapter-delta authoring, dossier discovery, redrafting, rename, retire, and authored-dossier repair stay with their respective workflows. |

## Constitution Check

Pre-design and post-design checks cover all sixteen principles. No exception is required.

| Principle | Design check |
|---|---|
| I. Disk is Truth, the Model is a Draft | Use exact persisted artifacts and existing campaign authority. |
| II. The Human Checkpoint is Non-Negotiable | GM chooses the batch, signs the draft, and confirms the destination-bound preview. |
| III. Retrieval and Render are Separated | Publication uses prepared artifacts. There is no retrieval-to-model pipeline. |
| IV. Verbatim is Sacred | Validate signed draft and final composition. Preserve the existing history coverage and evidence custody. |
| V. One Seam per Boundary | Reuse the NPC remote adapter, native review authority and publication journal. |
| VI. CLI is the Engine, UI is a Face | Routes forward inputs to the CLI and relay its outcome. |
| VII. Extract Once, Synthesize Deliberately | Reuse stored verification inputs. No extraction, rerendering via a model, or chapter replay. |
| VIII. State is Discoverable | Persist the preview, request, result and correction lineage. |
| IX. The UI Mechanizes; Claude Converses | UI offers selection and exact preview confirmation. Campaign files retain state across tools. |
| X. Selection is Explicit; There is No Silent All | Require one explicit draft per member. Empty or duplicate membership is refused. |
| XI. Parity is Bidirectional | Ship CLI and web invocation, shared previews and outcomes in the same feature. |
| XII. One Spelling per Option | Use existing `--member`, `--preview-sha` and `--request-id` vocabulary for their existing meanings. |
| XIII. Breaking State Changes Migrate Out of Band | Use additive correction records with unchanged legacy readers for ordinary entries. Do not rewrite prior published records or re-sign existing approvals en masse. |
| XIV. Every CLI Command Is Discoverable Through cg | Expose the operation in existing `summary_native` help and usage docs. |
| XV. The Architecture Map Moves With the Code | Extend existing packages and route groups. Update the architecture and operator docs for the correction-to-baseline invariant and sync the ADR if that invariant is recorded there. |
| XVI. Consistent UI and Reachable Controls | Reuse existing NPC lineage controls and scrollable views. Visually review and browser-test at 1280×720 and 1024×600, including combined scroll axes for wide previews. |

## Project Structure

### Documentation (this feature)

- [research.md](research.md)
- [data-model.md](data-model.md)
- [contracts/dossier-correction.md](contracts/dossier-correction.md)
- [quickstart.md](quickstart.md)

### Source Code (repository root)

- `pipelines/summary_native/cli.py` and the new correction command leaves in the same package.
- `pipelines/summary_native/npc_publish.py` and `review/` for native draft, verification, composition and sign-off checks. Adapt narrowly so ordinary publication retains current behavior.
- `pipelines/summary_native/delta/` for correction orchestration, existing remote and journal primitives, status/retry dispatch, and shared baseline artifact resolution. Resolve coverage independently of the stored draft range.
- `server/routers/summary_native_lineage.py` and the existing delta status/retry routes for CLI forwarding.
- `frontend/src/views/grounding/NpcLineage.vue` and `frontend/src/api/npcLineage.ts` for the campaign interface.
- `tests/` and `frontend/e2e/` for correction, regression and browser acceptance coverage.

## Implementation Sequence

1. Add the correction selection and prepared-input checks using a three-member fixture and real native sign-offs. Prove candidate text uses the exact reviewed native draft, current verification and deterministic composition. Reuse retained chapter custody proof. Add a separate preparation action for legacy sign-offs whose recorded content digests lack Git blob bindings. Correction preflight and confirmation read tree metadata only for chapter dependencies.
2. Add read-only preflight and persisted preview with exact campaign, head, target, log, selection, verification and approval identities. Use one publisher submission through the existing destination adapter and attempt journal. Test all-held refusal, branch advance, lost acknowledgement and local reconciliation.
3. Persist same-slug correction receipts and distinguish coverage from artifact lookup. Test correction chains, ordinary republish and rename visibility, pending-plan rebind and a later NPC delta that inherits corrected history exactly once.
4. Expose the CLI workflow and web controls over the same saved preview. Document use and run the disposable acceptance scenarios.

## Complexity Tracking

No new publication transport, review subsystem, model call, or migration. Correction-specific work is limited to input preparation, an exact change set, and additive lineage and artifact references.
