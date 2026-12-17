# Feature Specification: Transcript sense check

**Feature Branch** `codex/481-transcript-sense-check`

**Created** December 16, 2026

**Status** Draft

**Input** [CampaignGenerator #481](https://github.com/kostadis/CampaignGenerator/issues/481)

## User Scenarios & Testing

### User Story 1 - Find plausible transcription errors before enhancement (Priority: P1)

After the spell pass, the GM checks a selected session transcript for phrases that are spelled correctly but likely misheard in context. The GM receives a short queue with the original cue, nearby context, and a plausible reading or a reason to listen again. A cue can surface even when no recap quotes it.

**Why this priority** A plausible-looking garble can survive spelling and quote verification and reach every later document derived from the transcript.

**Independent Test** Run the pass on the Out of the Abyss April 13 session recording, now filed as Chapter 52. Use the cue text with the original mishearings and supply no recap or previously approved replacements for the target cues.

**Acceptance Scenarios**

1. **Given** the three original mishearings in the reference transcript, **when** the GM runs the pass, **then** cues 880, 892, and 946 appear for review, with `feat`, `Dex`, and `damage hack` offered as plausible readings.
2. **Given** legitimate uses of the flagged words, D&D jargon, and ordinary table disfluency in a control fixture, **when** the pass runs, **then** those passages do not become correction proposals.
3. **Given** a known opening boundary, **when** the pass runs, **then** it reports that boundary and starts there while preserving the original cue numbers.

### User Story 2 - Approve individual cue corrections (Priority: P2)

The GM listens to a flagged cue, then approves the suggested wording, enters a different correction, keeps the source wording, or leaves the cue unresolved. The existing correction workflow records approved wording at that cue and regenerates the corrected transcript.

**Why this priority** A likely mishearing is useful evidence for review. The GM decides the wording before it becomes a source for downstream work.

**Independent Test** Review three findings. Approve one, edit and approve another, and reject or defer the third. Regenerate the transcript from the resulting correction record.

**Acceptance Scenarios**

1. **Given** an unchanged cue and a GM approval, **when** the correction is recorded and applied, **then** regeneration changes that cue only and preserves its timestamp and speaker attribution.
2. **Given** a rejected or deferred finding, **when** decisions are recorded, **then** the review retains the disposition and the correction record contains no new approved wording for that cue.
3. **Given** that the reviewed cue text or source identity changed after discovery, **when** the GM attempts to apply a decision, **then** the pass reports the mismatch and preserves the current transcript and correction record.

### User Story 3 - See the limits of a review run (Priority: P3)

The GM can tell which cues were eligible, how many were considered, and whether incomplete analysis still needs review. The same information is available when the pass finds nothing.

**Why this priority** The GM needs to distinguish a completed scan with no findings from a scan that stopped before covering its declared input.

**Independent Test** Run the pass on a clear clip, a clip without a known play-start boundary, and a transcript with more candidates than the run can evaluate.

**Acceptance Scenarios**

1. **Given** no recorded play-start boundary, **when** the pass runs, **then** it reports that no boundary was supplied and checks from the first cue.
2. **Given** an exceeded candidate budget or a failed review step, **when** the pass reports its result, **then** it identifies the unevaluated scope and marks the report incomplete.
3. **Given** a completed scan with no findings, **when** the pass reports its result, **then** it includes the source identity, eligible cue range, and a zero-finding count.

### Edge Cases

- A valid in-world name or game term resembles an ordinary word. The finding depends on the cue's use of the phrase, including nearby context where needed.
- A probable correction spans multiple words or has no exact phonetic match with a rules term. The cue remains eligible for review.
- A short phrase is ambiguous without audio. A reviewer can defer it with the exact cue and timestamp intact.
- Two findings overlap within one cue, or a cue already has an approved correction. The reviewer sees one decision for the overlapping wording and must reconcile any conflict before applying it.
- The transcript is unreadable or cue identities are ambiguous. The run reports the input error and produces no approved correction.

## Requirements

### Functional Requirements

- **FR-001** The pass MUST accept an explicitly selected, cue-numbered session transcript after spelling review and before enhancement. It MUST run independently of recaps, enhanced summaries, and their quote selections.
- **FR-002** The pass MUST honor an existing declared play-start boundary or an explicitly supplied boundary. Without either, it MUST report that fact and use the first cue. The run MUST preserve original cue numbering and timing.
- **FR-003** The pass MUST narrow review to plausible mishearings using campaign and D&D vocabulary alongside the cue text. Plausible ordinary-word and multiword substitutions MUST remain eligible when the source wording and proposed wording lack an exact sound-key match.
- **FR-004** Any model-based sense review MUST be limited to the preselected candidates and the bounded context needed to assess them. An empty candidate set MUST complete without a model call. The judgment MUST distinguish likely mishearings from legitimate wording, disfluency, and interruptions.
- **FR-005** Each finding MUST carry the transcript identity, original cue number and timestamp, exact source excerpt, enough context to understand the concern, and a reason for flagging it. A suggested replacement MAY be omitted when wording needs audio confirmation. The GM MUST be able to locate the original audio if it is available.
- **FR-006** The review MUST allow a GM to accept a suggestion, enter and approve a different correction, keep the original, or defer the finding. Analysis output MUST stay provisional until the GM approves the exact change.
- **FR-007** Approved sense corrections MUST use the existing cue-scoped transcript correction record. The raw recording and raw transcript MUST remain intact. A correction MUST NOT create a global glossary replacement, change another occurrence, or change speaker attribution or cue timing.
- **FR-008** Before applying an approved decision, the correction workflow MUST check source and cue identity and the exact reviewed wording. A stale or conflicting decision MUST be reported without overwriting an existing accepted correction.
- **FR-009** The report MUST identify the selected source and effective boundary, count eligible cues, preselected candidates, and findings, and identify any unevaluated candidates or failed review work. Overlapping findings in a cue MUST be presented together for a single decision on the affected wording.

### Key Entities

- **Session transcript** — The explicitly selected cue-numbered source and its identity, with an optional declared play-start boundary.
- **Sense-check finding** — A reviewable cue excerpt with its position, supporting context, reason, optional proposed wording, and GM disposition.
- **Cue correction** — GM-approved exact before-and-after wording tied to one source cue through the existing transcript correction record.
- **Run report** — The selected source, scan scope, counts, and any gaps in candidate assessment.

## Success Criteria

### Measurable Outcomes

- **SC-001** The reference run finds all three original garbles with no recap or existing corrections for the target cues supplied as discovery inputs.

  | Cue | Transcript wording | Expected plausible reading |
  | --- | --- | --- |
  | 880 | associated feed | associated feat |
  | 892 | plus 2 to decks | plus 2 to Dex |
  | 946 | infinite diamond jack | infinite damage hack |

- **SC-002** The reference run preselects no more than 100 of the recording's 1,008 original cues for contextual assessment and presents no more than 40 cues to the GM. It reports any omitted candidate scope and meets SC-001 within those limits.
- **SC-003** A control fixture containing genuine uses of `feed`, `decks`, and `jack`, valid D&D jargon, and intelligible disfluency yields zero correction proposals for those passages.
- **SC-004** A review-and-regenerate fixture applies every approved replacement to its selected cue, applies zero rejected or deferred replacements, and preserves source transcript bytes, cue count, timestamps, and speaker attribution.
- **SC-005** Boundary, empty-result, and interrupted-run fixtures each report the effective scan scope and completion state. A stale-decision fixture makes zero changes.

## Assumptions

- The stage is scoped to ordinary-word or phrase mishearings in transcript cues. Bulk vocabulary changes, speaker attribution, and recap editing remain in their existing workflows.
- [#479](https://github.com/kostadis/CampaignGenerator/issues/479) tracks a durable play-start boundary in the correction record. This feature can use an already declared or explicitly supplied boundary while that issue is open.
- The regression recording is OotA April 13, referred to as Chapter 48 in its historical processing record and now filed under `2026-04-14-chapter_52-the-ember-grapple`. The reference input must preserve the target cue numbers and pre-repair wording.
- The 100-candidate and 40-review limits are draft acceptance targets for the reference recording, chosen to make the issue's review-size criterion measurable. They do not silently cap other recordings.
