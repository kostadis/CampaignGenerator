# Feature Specification: Publish Signed NPC Dossier Corrections

**Feature Branch** `codex/782-publish-dossier-corrections`

**Created** 2026-12-20

**Status** Draft

**Input** [CampaignGenerator #782](https://github.com/kostadis/CampaignGenerator/issues/782)

A GM can already verify and sign a corrected NPC dossier. In a campaign that publishes through chapter deltas, an NPC absent from the next chapter cannot be included. Replaying an older chapter risks appending the same events twice and replacing the signed draft. The GM needs to publish an approved correction directly to an existing dossier while keeping its history and publication record intact.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Publish the signed corrections (Priority: P1)

As GM, I want to select the exact drafts I already approved and publish them to their existing dossiers, including NPCs absent from the current chapter.

**Why this priority** — An approved ruling should reach the live dossiers as soon as the GM chooses to publish it.

**Independent Test** — Use a disposable fixture based on Phandalin's Harper Seat ruling. Start with the published dossiers for the Harper Seat, Adrian, and Cullen Sharpe. Provide the three individually verified and signed drafts from their respective prior review ranges. Publish the three together to the designated branch.

**Acceptance Scenarios**

1. **Given** the three dossiers are already published and each selected draft has applicable exact-draft approval, **when** the GM verifies, previews, and explicitly confirms the selection, **then** all three live dossiers use the approved wording, each at its existing location. The chapter coverage and event counts are unchanged, and the existing sign-offs are reused.
2. **Given** a correction can be published from the selected drafts and their retained verification and review records, **when** the GM publishes it, **then** zero chapter sources are reread, zero events are appended, and zero replacement drafts are generated.
3. **Given** the GM opens the campaign's dossier workflow in the interface or at the command line, **when** they select the same members and drafts, **then** each surface exposes the same verification results, destination, preview, confirmation, and final status. A preview prepared on either surface can be confirmed from the other.

---

### User Story 2 - Refuse a stale or incomplete correction (Priority: P1)

As GM, I want publication to stop if any selected correction lacks valid approval or the destination has changed, so that I can resolve the specific problem before confirming again.

**Why this priority** — A selected batch is one publication decision. Publishing only the eligible members can leave dossiers that describe the same ruling in disagreement.

**Independent Test** — Select two signed drafts, then independently test a missing sign-off, a draft edited after sign-off, and a changed destination baseline. In each case, check the affected member, refusal reason, and published state.

**Acceptance Scenarios**

1. **Given** one selected draft is missing, unverifiable, unsigned, changed since sign-off, or signed for a different campaign or dossier, **when** the GM runs the publication checks, **then** the workflow identifies the affected member and failed gate and holds the full selection.
2. **Given** the GM has a valid preview, **when** the selected members, selected drafts, cause, relevant verification or approval, designated branch, or published baseline no longer match it, **then** confirmation is refused before publication and the GM sees what must be reviewed or previewed again.
3. **Given** the GM has selected no members or supplies conflicting drafts for the same member, **when** they attempt to preview, **then** the workflow asks for an explicit, unambiguous selection and publishes nothing.

---

### User Story 3 - Follow the correction into later work (Priority: P2)

As GM, I want the corrected dossier to become the baseline for later work, with a durable record of which version it corrected and why.

**Why this priority** — Later publication work needs to carry the corrected text forward and distinguish the correction from a new chapter.

**Independent Test** — Publish one approved correction, inspect its lineage, rebind the campaign's publication baseline, and run a later chapter delta for the same NPC.

**Acceptance Scenarios**

1. **Given** a dossier correction was published, **when** the GM inspects its publication record, **then** it identifies the immediately prior publication and the cited corrected summary or GM ruling. The recorded chapter coverage is unchanged.
2. **Given** a correction is current, **when** the campaign rebinds its publication baseline or a later chapter delta includes that NPC, **then** it accepts the corrected dossier as the predecessor and carries forward the corrected history once.
3. **Given** a correction was accepted but the caller lost the acknowledgement, **when** the GM retries that confirmed correction, **then** the workflow reports or recovers the same publication with no second correction record or duplicate event history.

---

### Edge Cases

- An NPC can be absent from all current chapter selections. Eligibility comes from its existing publication and the explicitly selected signed draft.
- One batch can use drafts from different prior review ranges. Each draft retains its own review and verification context.
- A dossier that is unpublished, retired, manually authored, or inconsistent with the designated baseline is refused under the existing publication rules. A rename or retirement belongs to the separate dossier lineage workflow.
- A stale preview or interrupted publication must leave the designated branch with either the complete correction and its lineage or the previous publication. A retry reconciles the existing outcome before any new write.
- A second correction to the same dossier must cite the immediately preceding correction and leave the earlier publication history traceable.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** — The GM MUST select a non-empty list of existing published dossiers and one specific signed draft per dossier. The workflow MUST identify the designated campaign destination and record the corrected source summary or GM ruling that caused the correction.
- **FR-002** — The workflow MUST use the selected prepared drafts. The workflow MUST make zero chapter-source reads and MUST append zero events or generate replacement drafts. Verification uses the selected drafts and their retained evidence and review context. A correction MUST preserve the published dossier's identity, destination and chapter coverage while applying the approved content.
- **FR-003** — Before publication, the workflow MUST apply the existing dossier verification, designated-branch preflight, and exact-draft review gates. Existing approval MAY satisfy the review gate when it applies to the exact draft and its required verification, review and destination context. Missing or stale records MUST produce an actionable refusal.
- **FR-004** — The GM MUST be able to inspect a preview identifying the selected dossiers and drafts, reason, designated branch and prior publications, and explicitly confirm that exact preview. Confirmation MUST recheck the gates and refuse when that preview is stale.
- **FR-005** — A confirmed batch MUST publish as one complete change with its publication records. A refusal MUST leave every selected live dossier and publication record unchanged. Retrying an already accepted correction MUST recover or report its existing outcome without publishing it a second time.
- **FR-006** — Each successful correction MUST trace back to the prior publication and the cited cause. Rebind and later chapter deltas MUST accept the corrected publication as the current baseline and preserve its lineage.
- **FR-007** — The command line and existing campaign interface MUST expose the same selection, checks, preview, confirmation, and outcomes. The interface MUST use shared controls and styling. Acceptance MUST include visual review and browser checks at 1280×720 and 1024×600, with keyboard and pointer access to the selection, preview, errors, and confirmation through scrolling. Exercise both scroll axes together for wide previews.

### Key Entities

- **Correction selection** — The GM's explicit dossier-to-draft choices, the correction cause, and the designated publication branch.
- **Signed draft** — The exact reviewed dossier content and its applicable verification and approval records.
- **Correction preview** — The proposed changes and prior publication state to which the GM's explicit confirmation applies.
- **Correction record** — The durable link between the corrected publication, its immediate predecessor and its cause.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — In the Phandalin acceptance fixture, all three selected signed corrections publish together using their original approvals. There are zero chapter replays, zero redrafts, zero appended events and zero changes to unselected dossiers.
- **SC-002** — All refusal fixtures for empty or conflicting selection, missing or changed approval, failed verification, and changed destination or preview leave every selected live dossier and publication record unchanged. Each refusal names its failed gate and the affected member when known.
- **SC-003** — Every corrected dossier in the fixture has one correction record identifying its immediately prior publication and cause. A rebind accepts all three corrected dossiers. A later delta carries each affected history forward once, and a retry after a lost acknowledgement adds zero correction records.
- **SC-004** — The two interfaces produce the same preview, refusal, and publication outcomes for the same fixtures. At both declared window sizes, a tester can reach the preview, error details, and confirmation by keyboard and pointer with no clipped action.

## Assumptions

- This feature starts with a GM-selected set of existing dossiers and prepared, verified drafts. Automatic discovery from summary edits and drafting minimal repairs are outside this increment. Staleness reporting is tracked in [#628](https://github.com/kostadis/CampaignGenerator/issues/628).
- This workflow corrects a dossier in place on the designated publication branch. Canonical identity changes, retirement, and repair of a manually changed publication remain with their existing workflows. See [#692](https://github.com/kostadis/CampaignGenerator/issues/692).
- The existing draft approval represents the GM's decision about content. Explicit preview confirmation represents the decision to publish that content to the named destination.
- The correction flow uses the existing scrollable dossier interface and requires no new resizable panels.
- The audit cause can be a reference to a corrected summary or a recorded GM ruling. Including that reference does not make the summary a chapter input for this publication.
