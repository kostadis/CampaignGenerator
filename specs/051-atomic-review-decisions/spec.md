# Feature Specification: Apply a confirmed review plan atomically

**Feature branch** `051-atomic-review-decisions`

**Created** 2026-11-30

**Status** Draft

**Source** [Issue #657](https://github.com/kostadis/CampaignGenerator/issues/657) and [the review-card contract](../043-review-card-contract/spec.md).

## User Scenarios & Testing

### User Story 1 — Record exactly the plan I confirmed (P1)

A GM previews 120 decisions and confirms them once. Today the first 100 can be saved before a conflict stops the final 20. The GM needs that confirmation to have one outcome across cards, including when one card contains more than 100 members.

**Independent test.** Confirm a mixed plan and compare the resulting review history with the preview, item by item.

1. **Given** a current preview, **when** the GM confirms it, **then** every proposed new or superseding decision is recorded once with the previewed reviewer, verdict, note and prior decision reference where applicable.
2. **Given** a preview that also shows unmarked cards, already-identical decisions or explicit refusals, **when** the GM confirms, **then** these retain their displayed dispositions and contribute zero new decisions. A plan with no eligible writes succeeds with zero recorded.
3. **Given** a finding and a related sign-off in the same plan, **when** the GM confirms, **then** the sign-off and the findings named in its previewed note agree in the saved review.

### User Story 2 — Resolve a competing decision (P1)

A second GM session or the per-item review form records a decision while the first session is applying its plan.

**Independent test.** Make a competing edit to item 120 before confirmation and again during application. Inspect both writers’ results and the review history.

1. **Given** a competing edit that has already changed the preview, **when** the original confirmation arrives, **then** it adds zero decisions, preserves the competing edit and directs the GM to preview and confirm again.
2. **Given** two overlapping writes in progress, **when** both finish, **then** the result is consistent with one complete operation preceding the other. A competing writer can subsequently supersede a decision only under the ordinary review rules. A reader opening the review while the plan is being applied sees a complete review state or is told to wait for recovery.
3. **Given** an edit elsewhere that leaves the confirmed plan and its prerequisites valid, **when** the GM applies the plan, **then** both sets of decisions are preserved.

### User Story 3 — Determine what happened after an interruption (P2)

A write fails or the GM loses the response. On returning, the GM needs to know which decisions took effect before taking further action.

**Independent test.** Interrupt a multi-card application during saving and separately after saving but before delivery of its result. Reopen the review and repeat the normal preview and confirmation flow.

1. **Given** an interrupted application, **when** recovery completes, **then** the authoritative review contains either all eligible decisions from that confirmation or none. The GM can determine the outcome from the review history.
2. **Given** an already completed application whose response was lost, **when** the GM retries, **then** existing decisions and supersessions are not duplicated. If the original confirmation is stale, a fresh preview identifies identical decisions and shows any intervening changes.

### Edge Cases

Exercise 99, 100, 101 and 120 eligible decisions, a single card larger than 100, and the existing 802-item scale case. Include a change to a sign-off prerequisite and an application that fails before its first write. Existing reviews with a partial save from the previous workflow remain legitimate history; their next preview must account for those decisions.

## Requirements

### Functional Requirements

- **FR-001** A confirmation MUST cover precisely the eligible new and superseding decisions in one preview for one review, packet and reviewer, regardless of the number of cards or members.
- **FR-002** The system MUST validate the confirmation and the decision prerequisites against the authoritative review at application time. Any difference that changes what the GM approved MUST require a fresh preview and confirmation before recording changes.
- **FR-003** Applying the plan MUST make its decisions visible together across review entry points. A refused apply MUST leave zero new decisions from that attempt. Competing writes MUST preserve prior decisions and ordinary supersession rules.
- **FR-004** The result MUST distinguish completion, refusal requiring a new preview, and any interruption whose outcome still requires recovery. It MUST report success only once all eligible decisions are durable.
- **FR-005** Recovery and retries MUST preserve reviewer attribution, notes and history, including decisions already present before the attempt. Repeating a completed operation MUST add zero duplicate decisions.
- **FR-006** The preview MUST remain read-only. Existing card selection, refusal, sign-off and no-op rules MUST continue to determine which members are eligible.

### Key Entities

- **Confirmed plan** — the specific preview the GM authorized, including the reviewer, selected cards, member dispositions and relevant review state.
- **Decision history** — the authoritative record of each member’s verdict, note, reviewer and superseded decision, where applicable.

## Success Criteria

### Measurable Outcomes

- **SC-001** For every plan size in Edge Cases, successful execution records 100% of eligible changes and zero changes to ineligible members. A fresh preview of the same decisions proposes zero additional writes in the absence of intervening edits.
- **SC-002** In the 120-item conflict scenario, a competing change that invalidates the plan leaves zero of the original 120 newly recorded. If the plan wins the race, all 120 appear together before any subsequent authorized change.
- **SC-003** After each tested interruption and recovery, the count attributable to the confirmation is either zero or the full eligible count. The GM can determine which from a single reopened review without manually reconciling batches.

## Assumptions

The GM’s single confirmation is the unit of work. A card explicitly refused in the preview remains excluded, as in spec 043. This changes the partial-save behavior of confirmed card decisions only; other review commands participate as competing writers. Historical decisions retain their existing meaning. The reported 26 seconds for 802 items is a comparison point for planning; #657 sets no latency target.
