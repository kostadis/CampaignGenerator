# Implementation Plan: Hillsfar Ch. 62 Prep Replay

**Branch** `brainstorm/gm-prep-persistence`
**Date** 2026-11-28
**Spec** [Hillsfar Ch. 62 Prep Replay](spec.md)

## Summary

Build a small, resettable acceptance fixture in CampaignGenerator from the Ch. 62 ADVANCE and heist-window decisions. Capture an observed baseline for the current skill workflow and make the same observation record usable by the later persistence path. Keep the historical evidence, explicit GM decisions, approved prose, and synthetic cases identifiable throughout.

## Technical Context

| Item | Plan |
| --- | --- |
| Language | CampaignGenerator's Python 3.10+ baseline |
| Dependencies | Existing pytest and standard library, with the pinned campaigns checkout used during source collection |
| Storage | Versioned fixture manifest, provenance, exact text samples, and baseline report on disk. Temporary copies for replay |
| Validation | Focused pytest suite for fixture integrity and replay expectations, plus a documented baseline run through the existing skill workflow |
| Scope | Two historical decisions and three synthetic cases |
| Performance | Record observed counts and available timing/token data. Keep reset and verification local and independent of model services |
| Repository boundaries | All edits in CampaignGenerator. Read Hillsfar and mytools as sources. Separately authorized edits require a sparse Hillsfar worktree or a full mytools clone, respectively |

## Constitution Check

| Principle | Before research and after design |
| --- | --- |
| I. Disk is Truth, the Model is a Draft | Versioned source excerpts and approved expectations on disk. Any baseline observations distinguish evidence from reconstruction. |
| II. The Human Checkpoint is Non-Negotiable | Preserve the recorded GM choices. Ask the GM to confirm consequential gaps in evidence before using them as expectations. No new model call decides scope, order, attribution, or verdicts. |
| III. Retrieval and Render are Separated | Source collection ends before replay. Replay checks supplied decisions and expectations against observed results. |
| IV. Verbatim is Sacred | Store exact approved passages separately from surrounding rendered structure and compare their bytes. Label synthetic prose and cite its fixture approval. |
| V. One Seam per Boundary | One fixture contract for recorded decisions and observations across both workflows. |
| VI. CLI is the Engine, UI is a Face | Existing test runner exercises internal fixture checks. |
| VII. Extract Once, Synthesize Deliberately | Collect the minimal cited inputs once and reuse them for each replay. |
| VIII. State is Discoverable | The manifest and comparison records show which cases, approvals, and measurements exist. |
| IX. The UI Mechanizes; Claude Converses | The GM's recorded decisions and any new review outcomes live on disk. |
| X. Selection is Explicit; There is No Silent “All” | Enumerate the selected cases and source revisions before replay. |
| XI. Parity is Bidirectional; Every CLI Capability Has a Face | This slice adds a test fixture and report, with no new product command, flag, or UI capability. |
| XII. One Spelling per Option | Use existing pytest invocation and product terminology. |
| XIII. Breaking State Changes Migrate Out of Band | Reset fresh fixture copies. Production layout and campaign state stay outside the write scope. |

## Project Structure

```text
specs/045-hillsfar-prep-replay/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
└── contracts/
    └── replay-observations.md

tests/
├── fixtures/hillsfar_prep_replay/
└── test_hillsfar_prep_replay.py
```

The fixture lives with CampaignGenerator's existing test fixtures. Use a small pytest helper only where needed to validate and compare observations. Keep the baseline report next to the fixture so a later run can reuse its source pins and measurement rules.

## Delivery sequence

1. Pin source revisions and inventory the two historical decisions, preconditions, observed representations, and gaps. Resolve consequential gaps with the GM or label a replacement synthetic case.
2. Capture the portable, minimal fixture and expected observations. Write exact-text samples independently of surrounding view fixtures.
3. Run the current workflow at the selected boundaries on a disposable copy with the recorded answers. Save observed outputs and counts. Show any discrepancy against expectations, including manual corrections, without folding them silently into the run.
4. Validate repeated reset, the distinction between answer and firing, heist scope and text preservation, and each synthetic case. Verify campaign sources are unchanged.
5. Preserve the case and observation contract for the persistence path in #679–#682. Record that path's measurement status as pending until it can run the same cases.

## Complexity Tracking

No constitution exceptions requested.
