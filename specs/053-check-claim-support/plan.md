# Implementation Plan — Check claims against their cited evidence

**Branch** `053-check-claim-support` · **Date** 2026-11-30 · [Specification](spec.md)

## Summary

Check an extracted note while its cited chapter and permitted passages are still available. Preserve the evidence behind each accepted assertion. Send unsupported notes to the existing drop report before any grounding document consumes them. At dossier drafting time, keep counts attached to identifiable individuals across encounters. At dossier verification time, show a questionable sentence beside its sources and checked History. The GM retains the publication decision.

## Technical context

Python 3.10+, the existing summary-native CLI and launcher, Markdown summaries and prompts, checked chunk JSON, and pytest. Use the configured extraction backend to propose short support spans in the same generation as the note. Perform acceptance and dossier comparisons locally. Bound comparisons to each note’s cited targets or dossier sentence’s admitted evidence. Record extraction calls, elapsed time, kept/dropped counts by note kind, and unsupported-claim reasons on the representative replay so the GM can see the coverage and cost trade-off. Existing published campaigns need no conversion.

## Constitution check

| Principle | Design and validation |
| --- | --- |
| I. Disk is Truth | Resolve excerpts in the selected reviewed source. A generated assertion carries no independent authority. |
| II. Human Checkpoint | Keep ambiguous attributions out of checked inputs. Expose evidence for GM correction. Dossier meaning findings remain advisory. |
| III. Retrieval and Render | Resolve evidence before synthesis. Both dossier reports consume the same comparison results. |
| IV. Verbatim is Sacred | Store exact source spans. Evidence metadata never becomes a dialogue quote. |
| V. One Seam per Boundary | Fresh and cached extraction share the checker. Full and scoped verification share the dossier comparison. |
| VI. CLI is the Engine | Exercise existing extract, synth, npc-draft, npc-verify and npc-publish commands. |
| VII. Extract Once | Reuse checked evidence and compatible cache hits. Add no model verification pass. |
| VIII. State is Discoverable | Persist support, drop details, rule version and sentence-level findings in existing run artifacts. |
| IX. UI Mechanizes | Show findings and counts via existing extraction and dossier review surfaces. |
| X. Explicit Selection | Preserve selected chapters, subjects and audiences at every lookup. |
| XI. Bidirectional Parity | Verify CLI and launcher/review show the same result for the same artifact. |
| XII. One Spelling | Use the existing commands and options and one stable extraction reason, `unsupported-claim`. |
| XIII. State Changes | Use additive fields and versioned cache identity. Cover legacy read, regeneration and coexistence in tests. |

Pre-research and post-design checks pass. The coverage risk for conservative paraphrase matching is addressed by the paired replay and retention measurements in [quickstart.md](quickstart.md).

## Project structure and implementation sequence

1. **Extraction evidence contract (FR-001–004, FR-008).** Extend `pipelines/summary_native/prompts/state.extract.system.md` and `notes.py` together. Add a pure comparison component in `pipelines/summary_native/` with tests for scoped excerpts, aliases, grammatical roles, quantities and qualifications. Extend checked-note serialization without changing note IDs or text passed to synthesis.
2. **Extraction lifecycle.** In `extract.py`, apply the checker to newly generated and reusable raw chunks. Carry the contract version through keys, manifests and resume decisions. Verify audience-scoped staging, retries, shared caches and drop reports. Exercise the real synthesis entry point with a rejected note as the sole source of the false alliance.
3. **Dossier generation (FR-005).** Update `prompts/npc_dossier.reduce.system.md` and the active drafting paths that produce the same sections. Trace which prompt is selected in `npc_draft.py` and `npc_chunked.py`. Preserve manual evidence and use the checked History chronology. Exercise the Manshoon sequence and a genuinely distinct third individual.
4. **Dossier comparison and presentation (FR-006–008).** Extend sentence/citation analysis in `noise.py` and the scoped checks in `npc_verify.py`. Consolidate overlapping logic in `review/verification.py`. Update Markdown, structured reports, review display and related test expectations together. Verify that full and draft-edit/reverification paths invalidate affected comparisons, including an edit to the History side. Exercise `npc_publish.py` with advisory-only and blocking outcomes.
5. **Acceptance.** Run the [validation guide](quickstart.md), confirm the [interface contract](contracts/evidence-and-findings.md), then document the support field, legacy behavior and GM correction workflow in the existing summary-native CLI guide.

The [research decisions](research.md) describe existing mechanisms and alternatives. The [data model](data-model.md) specifies identity, scope and lifecycle.
