# Feature Specification: Hillsfar Ch. 62 Prep Replay

**Feature Branch**: `brainstorm/gm-prep-persistence`

**Created**: 2026-11-28

**Status**: Draft

**Input**: [#678, Inventory and replay Hillsfar Ch. 62 as a persistence acceptance fixture](https://github.com/kostadis/CampaignGenerator/issues/678), part of [#677](https://github.com/kostadis/CampaignGenerator/issues/677).

## User Scenarios & Testing

### User Story 1 - Replay the GM's recorded decisions (Priority: P1)

A reviewer resets a disposable copy of the relevant Ch. 62 state and follows the recorded ADVANCE answers and heist-window ruling. They can inspect the starting conditions, evidence, and expected results without reconstructing the entire campaign.

**Why this priority**: Later persistence work needs an agreed example of what must survive replay.

**Independent Test**: Reset the fixture twice and replay the same ordered decisions from each copy. Compare the outcome, provenance, and decisions with the expected results.

**Acceptance Scenarios**:

1. **Given** the Day 9 ADVANCE state, **When** the GM's recorded answer to Mother's horizon question is replayed, **Then** one answer records heavy losses for Hillsfar and Lords' Alliance troops if the party does not return, the question is answered for that prep date, and the move remains pending. The reviewed result contains no firing.
2. **Given** the pre-ruling heist window with the retreat as its closing condition, **When** the recorded heist-window decision is replayed, **Then** the window closes on entry to the Undying Temple and the reviewer can identify every in-scope affected structured view and passage, with its source and expected disposition.
3. **Given** an affected passage with established approved wording, **When** the heist-window ruling is replayed, **Then** the original wording is preserved exactly and the passage is flagged for a separately approved revision. Where historical prose approval is unverified, use a clearly labeled synthetic approved passage to test exact preservation.

### User Story 2 - Compare the bookkeeping (Priority: P2)

A maintainer records what the existing skills require and can compare a later persistence replay under the same starting state and GM decisions.

**Why this priority**: The project needs evidence about model effort and resulting artifacts to judge the proposed change.

**Independent Test**: Using the fixture, fill the comparison record for the existing workflow and verify that it can accept a second run under identical conditions.

**Acceptance Scenarios**:

1. **Given** the same selected cases, **When** a maintainer records a run, **Then** the report counts GM questions, model-issued file reads, model-issued file edits and tool calls, and lists differences from the expected outputs. It records tokens and elapsed time when observable, with measurement boundaries.
2. **Given** only the historical pilot and a current baseline, **When** measurements are summarized, **Then** the report distinguishes historical counts, measured replay counts, and missing observations. Once the new path exists, its report uses the same counting rules and identifies any difference in starting conditions.

### User Story 3 - Check cases outside the historical pilot (Priority: P3)

A reviewer can test travel beyond Day 9, commitment, and offscreen firing without treating the invented examples as Hillsfar history.

**Why this priority**: The original pilot did not exercise these states, and treating commitment or a date change as automatic evidence of a firing would give misleading results.

**Independent Test**: Run each labeled synthetic case from its own reset state and compare it with its explicit verdict and expected transition.

**Acceptance Scenarios**:

1. **Given** a synthetic travel advance, **When** the GM confirms the date and the later-day trigger becomes due, **Then** the reviewer sees the new due status and the move remains unfired.
2. **Given** a synthetic committed move, **When** its commitment is recorded, **Then** the commitment and firing remain distinct. In the separate offscreen firing case, the firing is recorded only after the applicable explicit GM authorization or reviewed outcome is supplied, with its source recorded.

### Edge Cases

- The dated answer to a pending horizon question counts as answered for that prep. An undated, earlier, missing or unresolved verdict cannot substitute for tonight's answer.
- Missing or conflicting provenance is identified for review. Post-ruling artifacts can establish the result, but reconstructed pre-ruling details are labeled and require confirmation where they affect the replay.
- Historical pilot omissions and synthetic additions remain visible in the expected results.
- A partial run can be discarded and reset without affecting any source campaign file or the next replay.

## Requirements

### Functional Requirements

- **FR-001** The fixture MUST include only the state needed for the selected Ch. 62 cases, a reproducible initial state, recorded GM verdicts in replay order, and expected results with revision-pinned source references.
- **FR-002** Each input and expected claim MUST distinguish reviewed summary evidence, GM intent or procedure, approved prose, and synthetic material. Any uncertain source, attribution, order or approval MUST be surfaced for GM confirmation before use as an authoritative expectation.
- **FR-003** The reset and replay procedure MUST keep source files intact and reproduce the same expected outcomes on repeated runs.
- **FR-004** The ADVANCE case MUST pin the post-pilot correction that recognizes tonight's explicit ruling on a pending horizon move. It MUST verify the answer status, date, contingency text, and firing status independently.
- **FR-005** The heist case MUST trace the old and new closing conditions, list the affected structured views and passages with citations, and show the expected disposition of each. The exact approved text MUST survive a changed ruling until an explicit replacement is approved.
- **FR-006** The feature MUST provide the existing workflow baseline and a common comparison procedure for the later persistence path. Use the same scenario boundary and count units for both runs. Record observed questions, model file reads and edits, tool calls, and output differences. Record tokens and elapsed time where observable and identify missing measures explicitly.
- **FR-007** The feature MUST include separate, labeled synthetic cases for travel past Day 9, a committed move, and offscreen firing, each with its own initial state and expected outcome.
- **FR-008** Replay MUST consume only the explicit rulings and approved inputs selected for each case. It MUST require no model to infer verdicts, classify uncertain historical evidence, or generate the expected results.
- **FR-009** Baseline preparation MUST use Hillsfar and mytools as read-only sources. Any separately authorized edits to those repositories require a sparse Hillsfar worktree and a full mytools clone.

### Key Entities

- **Replay case** — Selected starting state, ordered inputs, reset instructions, and expected observations.
- **Source reference** — Revision and location for a historical assertion, its evidence type and its approval status.
- **GM verdict** — Exact decision, date, subject and consequences. Its approval and the move's firing status are separate observations.
- **Expected view or passage** — A structured use or prose dependency, its baseline content, and the expected result after the decision.
- **Comparison record** — Counts, measurement boundaries, observed outputs and unavailable observations for a workflow run.

## Success Criteria

### Measurable Outcomes

- **SC-001** Two independent resets reproduce the same initial state and expected observations for both historical decisions, with zero changes to source campaign files.
- **SC-002** From the Mother's case alone, a reviewer can verify exactly one recorded answer for the prep date, a pending move and zero recorded firings.
- **SC-003** Every in-scope use of the heist-window ruling has a source and expected disposition. Exact comparison detects any change to approved wording before a replacement verdict.
- **SC-004** One baseline report accounts for all five comparison categories from FR-006. Each optional token or time metric has a value or an explicit unavailable status. The same record is usable for the later path.
- **SC-005** All three synthetic cases have a documented starting point, expected transition and provenance distinct from the historical replay.

## Assumptions

- The historical pilot, dated prep and the later move-check correction are the starting evidence. Exact earlier text or approval state is used only where supported. The reviewer confirms any consequential reconstruction before it becomes an acceptance expectation. [Pilot report](https://github.com/kostadis/campaigns/blob/3d52b32ee628e56633338d73ad891a06fe835a1e/Hillsfar/notes/session_prep/20261127_moves_pilot_report.md) · [Dated prep](https://github.com/kostadis/campaigns/blob/3d52b32ee628e56633338d73ad891a06fe835a1e/Hillsfar/notes/session_prep/20261127_chapter_62.md) · [Move check correction](https://github.com/kostadis/campaigns/commit/f124d072a)
- The fixture and baseline can be completed before the new persistence path exists. The paired run depends on that path becoming available through follow-up issues [#679](https://github.com/kostadis/CampaignGenerator/issues/679) through [#682](https://github.com/kostadis/CampaignGenerator/issues/682).
- Scope ends at the acceptance fixture, replay procedure and baseline. Storage design, campaign migration, production rendering and skill cutover belong to the follow-up work.
