# Implementation Plan: Apply Approved Story Decisions

**Branch** `spec/story-decision-apply`
**Date** 2026-11-28
**Spec** [Apply Approved Story Decisions](spec.md)

## Summary

Prove the smallest transaction that replaces model-directed file edits. Replay A7 from the Ch. 62 before snapshot through a skill-facing invocation, publish a single approved change, rebuild the declared views and embedded prose, and retry after restart. Add A4 and an independently cited played-outcome case through the same transaction boundary. Keep legacy workflows outside this experiment.

## Technical Context

| Item | Plan |
| --- | --- |
| Runtime | CampaignGenerator Python 3.10+, existing YAML and subprocess stack, existing Vue setup surface |
| Base | #679's verified file generations, selector publication and bounded rebuild, plus the #678 replay expectations |
| Authority | Disk generations with an append-only set of applied decisions and receipts carried forward. One manifest publication per approved operation. |
| Review | Explicit plain-language choice, frozen preview digest and referenced GM verdict. Durable unresolved review state and inspectable declines. |
| Testing | Pytest fixtures and new-process replay, competing processes, publication failure injection, rebuild and CLI/web parity checks |
| Platform | Local POSIX filesystem for the supported lock, sync and atomic replacement semantics |
| Reliability and model bookkeeping | Check for stale or partial state, missed dependencies, duplicate decisions and changed prose. Count model path reads, first edits and corrective re-edits. Record attributable token usage where observable and keep elapsed time as context. |
| Constraints | No live cutover, model-issued campaign file edits, inferred verdicts or rewrites of approved text in the experiment. Hillsfar and mytools are read-only. |

## Constitution Check

| Principle | Before and after design |
| --- | --- |
| I. Disk is Truth, the Model is a Draft | The selected disk generation contains effective records and approved apply receipts. Captured outputs are rebuildable. |
| II. The Human Checkpoint is Non-Negotiable | The operation relies on an explicit GM verdict for scope, order, attribution and outcome. No new model call makes any of those decisions. |
| III. Retrieval and Render are Separated | Preview freezes the selected source observations. The renderer reads the committed generation and does not settle scope. |
| IV. Verbatim is Sacred | Embed original approved bytes. Create a linked review item for a changed dependency. |
| V. One Seam per Boundary | Use one publication path shared through the CLI. Keep one reviewed-summary custody check at the evidence boundary. |
| VI. CLI is the Engine, UI is a Face | Subprocess routes invoke the same CLI implemented for the skill-facing replay. |
| VII. Extract Once, Synthesize Deliberately | Preserve the reviewed evidence reference once. Rebuild from a known authoritative snapshot without reopening legacy rendered views. |
| VIII. State is Discoverable | Persist preview, verdict, receipt, selected revision, and rendered revision so recovery can be diagnosed from disk. |
| IX. The UI Mechanizes; Claude Converses | The operator can inspect the same review file and invoke the same operations from the terminal or web. |
| X. Selection is Explicit; There is No Silent “All” | Require a campaign and the exact set of affected records for one proposal. Newly discovered dependencies are shown for a fresh review. |
| XI. Parity is Bidirectional | Expose every new supported invocation and input through the existing setup UI or a sibling within that workspace. |
| XII. One Spelling per Option | Reuse `--campaign-dir` and machine-readable output conventions. Keep defaults and validation in the shared engine. |
| XIII. Breaking State Changes Migrate Out of Band | Verify how the receipt-bearing format interoperates with #679 before writing it. Any breaking manifest or state shape requires explicit version detection and a documented one-shot migration path, exercised only on disposable data. |

## Project Structure

```text
campaignlib/story/
    records.py
    snapshots.py
    decisions.py
pipelines/story/
    decision_cli.py
    decision_workflow.py
server/routers/
    story.py
frontend/src/views/setup/
    StoryMigration.vue
tests/
    test_story_decisions.py
    test_story_decision_routes.py
    fixtures/story_decisions/
specs/047-apply-story-decisions/
    plan.md
    research.md
    data-model.md
    contracts/story-decisions.md
    quickstart.md
```

Reuse #679's store and projection where they meet the new contract. Add one higher-level authority transaction over verified generations. Add focused operation and approval types. Keep the skill-facing adapter in CampaignGenerator for the fixture. Use the existing story route and setup navigation for parity.

## Delivery sequence

1. Commit or land #679 and bring its immutable commit into this branch before implementation. Confirm the generation format, custody expectations and source paths are the reviewed versions.
2. Define the immutable proposal, verdict and receipt contracts and write tests for scope, stale inputs, duplicate identities and read visibility. Add the shared authority transaction.
3. Replay A7 through the skill-facing command sequence. Submit the historical decision and independent approved dependency list. Render six declared uses, exact embedded text and one open review item from the committed revision. Repeat the same approved operation in a new process.
4. Add A4 dated answer and reviewed-summary `record` cases. Verify distinct fields and future-date behavior. Refuse historical-event claims backed only by prep intent, a source lacking review, or a stale revision.
5. Exercise competing writers, interruption across publication and rendering recovery. Expose equivalent CLI/web invocations. Measure the complete bounded A7 interaction and document remaining evidence limits before cutover.

## Complexity Tracking

No constitution exception is proposed.
