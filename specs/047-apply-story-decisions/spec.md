# Feature Specification: Apply Approved Story Decisions

**Feature Branch** `spec/story-decision-apply`

**Created** 2026-11-28

**Status** Draft

**Input** [#680, Apply approved arc and ADVANCE decisions transactionally](https://github.com/kostadis/CampaignGenerator/issues/680), part of [#677](https://github.com/kostadis/CampaignGenerator/issues/677).

## User Scenarios & Testing

### User Story 1 — Change one ruling and rebuild its declared views (Priority P1)

The GM reviews one heist-window question and explicitly chooses a new deadline. CampaignGenerator records the decision, rebuilds its declared uses, and identifies any approved text that needs a separate wording decision. The skill presents the review and invokes the operation without editing campaign files.

**Why this priority** — The heist ruling tests whether one decision can update every approved dependency consistently and preserve exact wording. Mechanical reads, writes, verification and repair should be handled by CampaignGenerator so the model spends its context on the GM decision.

**Independent test** — Start from the before fixture, submit the recorded A7 ruling through a skill-facing invocation, and inspect the resulting state and rebuilt Ch. 62 views. Restart the invoking process and submit the identical approved decision again.

1. **Given** the confirmed A7 dependency list and an explicitly approved fixture passage, **when** the GM approves changing the closing condition to entry into the Undying Temple, **then** the ruling and six declared structured uses reflect the change. The prep embeds the approved passage byte-for-byte and shows one open review item.
2. **Given** the same question, **when** the GM leaves it unanswered, selects Discuss or declines it, **then** the ruling is untouched. An unanswered or Discuss item remains open. A decline is recorded as an explicit decision and applies no story change.
3. **Given** the applied decision, **when** it is submitted again after restart, **then** the result identifies the original application. The authoritative record revision, decision count and open review count remain unchanged.

### User Story 2 — Keep prep answers and played outcomes distinct (Priority P1)

At ADVANCE, the GM answers what Mother will do if the party stays away. After play, the GM can separately record an outcome from a reviewed summary. The two operations show different evidence and effects.

**Independent test** — Replay the dated A4 answer, query the current and later prep dates, then test one separate cited played outcome and a rejected attempt to use prep intent as evidence.

1. **Given** Mother’s pending move, **when** the GM approves the dated A4 contingency, **then** the prep for that date shows it as answered, the consequence and date are recorded, and the move stays pending. Querying a later date does not count the old answer as that date’s decision.
2. **Given** an explicitly approved played-outcome proposal with a matching reviewed summary revision and scene citation, **when** it is applied, **then** the record carries the actual outcome and evidence independently of any prep contingency.
3. **Given** an ADVANCE ruling, an unreviewed summary, or a changed cited source, **when** it is offered as played-outcome evidence, **then** CampaignGenerator refuses the unsupported apply and identifies the evidence gap. The GM confirms what occurred and who did it.

### User Story 3 — Recover and resume safely (Priority P1)

The maintainer can resume after interrupted publication or rendering without re-entering the GM verdict. A competing change requires a fresh preview if it affects the approved scope or result.

**Independent test** — Compete two previews for the same dependency revision and inject interruption before authority publication, after publication, and during rendering.

1. **Given** a dependency, evidence source or expected record revision changes after preview, **when** the original approval is submitted, **then** no part of that approval is applied and the maintainer sees the changed dependency and the need for a fresh preview.
2. **Given** two competing applications, **when** they reach the same authority, **then** neither can overwrite a newer revision with an old approval. A competing request that is the same previously applied decision returns the prior result.
3. **Given** an interruption before publication, **when** the workspace is reopened, **then** the story changes and apply receipt are both absent from active authority. Given an interruption after publication or during rendering, both are committed, partial views are identifiable as stale or unavailable, and rebuilding from authority does not require another GM verdict.

### Edge Cases

- The same operation identity arrives with a different verdict, evidence, or change. It is refused as a conflict and is never treated as a successful retry.
- Two passages have identical wording but distinct identities or approval revisions. Affected review items identify the declared dependency and exact approved passage revision.
- A later ruling references a dependency outside the approved campaign or affected set. Preview exposes the conflict and apply is refused until resolved.
- Rendering fails after one view is written. The system reports which revision the visible output represents and supports regeneration from the committed authority.
- An explicit dated contingency references a separate commitment. Answered status, commitment and firing evidence remain independently inspectable.

## Requirements

### Functional Requirements

- **FR-001** Each proposal MUST be bound to one campaign, an explicit set of affected records, expected revisions, source evidence and the requested operation. It MUST have a stable operation identity across retries.
- **FR-002** The preview MUST pair a plain-language question with the choices, exact before and after values, affected dependencies and source references. The evidence and expected effects MUST identify the revision the GM is reviewing.
- **FR-003** Apply MUST require an explicit approval bound to the same preview, choice, revisions and evidence. Unanswered and Discuss verdicts MUST remain open. Explicit declines MUST apply no story change.
- **FR-004** The implementation MUST support changing the heist-window ruling, a dated ADVANCE answer on a pending move, and recording an approved played outcome with a reviewed-summary revision and chapter or scene locator. Only the GM decides scope, order, what happened and who did it.
- **FR-005** An ADVANCE answer MUST retain its date, consequence and provenance independently from commitment and firing. An approved prep decision MUST be refused as evidence of a played outcome.
- **FR-006** Apply MUST validate current campaign authority, approved scope, relevant dependency revisions and evidence before publishing. Stale approval anywhere in the selected operation MUST prevent partial publication and require a fresh preview.
- **FR-007** The approved decision, effective record changes, and durable apply receipt MUST become visible together. Readers MUST see one complete authority even if publication is interrupted or writers compete.
- **FR-008** A retry MUST recognize an identical previously applied operation before requiring a new approval for its now-old preview. Reusing the same identity with different contents MUST be refused. A retry MUST add no record revision, decision or duplicate review item.
- **FR-009** Rebuilding the selected read views MUST use the committed authority revision and declared dependencies. Approved prose MUST remain byte-identical. A changed ruling that affects the approved passage MUST result in exactly one open review item for that passage and affected revision set. Replacement wording requires separate approval.
- **FR-010** A rendering interruption MUST leave the committed authority recoverable and allow rebuilding without repeating the decision. Consumers MUST be able to identify stale or incomplete output.
- **FR-011** The bounded replay MUST exercise the skill-facing entry point with no model-issued campaign file edits and use the #678 measurement categories. Measure the complete selected interaction from question preparation through delivery. Report historical, replayed and live observations separately and indicate unavailable metrics.
- **FR-012** Test inputs MUST use Hillsfar and mytools read-only. Any separately authorized edits require a sparse Hillsfar worktree or a full mytools clone, respectively.

### Key Entities

- **Proposal and preview** — Campaign, operation identity, question, choices, expected record revisions and evidence, dependency scope, and exact requested change.
- **GM verdict** — Explicit response linked to the preview and selected choice, with its source and approval status.
- **Apply receipt** — Durable record of the approved operation, input identity, committed revision and outcome, sufficient to identify an identical retry.
- **Review item** — An open requirement to review specific approved prose against its changed ruling dependency. It carries no replacement approval.
- **View status** — The authority revision represented by the available generated output and its rebuild status.

## Success Criteria

### Measurable Outcomes

- **SC-001** One explicit A7 verdict produces six updated declared uses, one open review item, and zero changed bytes in the embedded approved passage. The skill-facing replay performs zero model-issued file edits.
- **SC-002** After one restart and identical resubmission, there is exactly one applied A7 decision, the original receipt is returned, and there are zero additional authoritative revisions or prose review items.
- **SC-003** The A4 replay records one dated answer and zero firings, and the later-date query does not mark the move answered for that date. A reviewed played-outcome example succeeds, and every prep-only, unreviewed, or stale summary example is refused.
- **SC-004** The competing-writer and interruption tests each leave one readable authority. Recovery after recorded publication rebuilds the complete expected output with zero further GM approvals. Failure before publication exposes zero partial changes.
- **SC-005** The replay reports missed or unexpected output changes, altered approved bytes, duplicate decisions and unresolved stale output. It separately counts model reads needed for file bookkeeping, model-issued initial edits and corrective re-edits across the selected interaction. Record tokens attributable to those operations when observable and report the scope and limits of each comparison. Timing is secondary context.

## Assumptions

- #679 supplies the selected story-record and authority contract. Publication and recovery must preserve the CampaignGenerator constitution’s disk-authority rule. [Constitution](../../.specify/memory/constitution.md) · [#679](https://github.com/kostadis/CampaignGenerator/issues/679)
- Use the Ch. 62 replay and independent expected observations from #678. Its historical prep stopped before Pass 2 dialogue. The approved passage in the experiment is synthetic, and its approval is explicit fixture data. A recorded A7 decision drives the application, without passing expected file replacements into the operation. [Replay sources](../../tests/fixtures/hillsfar_prep_replay/sources.md)
- Use a bounded read-view rebuild to prove the transaction and exact-text behavior. Production rendering and full skill cutover are follow-up scopes in [#681](https://github.com/kostadis/CampaignGenerator/issues/681) and [#682](https://github.com/kostadis/CampaignGenerator/issues/682).
- Automated tests use recorded verdicts. New consequential scope, order or attribution decisions stay with the GM. No live campaign migration is needed for this experiment.
