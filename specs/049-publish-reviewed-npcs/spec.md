# Feature Specification: Publish reviewed NPC dossiers from another checkout

**Created** 2026-11-28 · **Status** Draft · **Source** [Issue #684](https://github.com/kostadis/CampaignGenerator/issues/684)

## User Scenarios & Testing

### User Story 1 — Publish Chapter 78 from the table machine (P1)

The GM has seven mechanically verified NPC drafts on WSL and the original machine is offline. The GM needs to finish native review and publish exactly the approved selection. This restores the blocked session workflow.

**Independent test.** Start two checkouts at the same published receipt. Take the original offline before any transfer. From WSL, verify the campaign and baseline against the designated branch, complete native sign-off, and publish. Inspect the remote for the seven exact dossiers and their ordinary receipt together. Repeat after establishing a transfer binding while the original is reachable.

### User Story 2 — Resume safely on the original machine (P1)

When the original machine returns, the GM needs to see what the other checkout published before advancing campaign history.

**Independent test.** Attempt publication from the original checkout using its old baseline. The GM sees the intervening receipt and the earlier publication remains intact. Repeat with two publishers starting simultaneously at the same branch head. Exactly one update can succeed against that head.

### User Story 3 — Recover a publication result (P2)

When a connection drops, the GM needs to distinguish an accepted publication from an attempt still awaiting confirmation.

**Independent test.** Drop the acknowledgment after the remote accepts a publication, then retry. The GM receives the original receipt even if a later commit has appeared. When the remote remains unavailable, the GM sees that publication is unconfirmed.

### Edge Cases

- A reachable original checkout missing its identity file and an inaccessible checkout produce distinguishable diagnostics.
- An unrelated branch edit requires revalidation. Sign-offs survive when their inputs still match.
- A changed draft, selection, source or baseline triggers the applicable review or stale-input checks. A different campaign identity blocks publication.
- A GM with read access only cannot obtain a successful publication result for a rejected update.

## Requirements

### Functional Requirements

- **FR-001** Every checkout MUST use the designated publication branch of the shared campaign Git remote as the publication authority, including a checkout at the original canonical path.
- **FR-002** Native review and sign-off MUST support both recovery scenarios in Story 1 after verifying campaign identity and prior receipt against that branch. The GM retains the decision about which drafts and exact wording to approve.
- **FR-003** Publication MUST preserve campaign identity, receipt lineage, explicit selection, exact-draft sign-offs and existing source and baseline validation. Mechanical verification and local draft approval alone cannot authorize publication.
- **FR-004** A successful publication MUST advance the branch from the exact head validated, with the selected dossiers and ordinary receipt in one commit. The GM receives confirmation only after remote acceptance is established.
- **FR-005** A competing branch update MUST trigger a fresh read and revalidation. Show the intervening receipt when another publication landed. Preserve valid sign-offs across unrelated edits.
- **FR-006** A retry after uncertain delivery MUST check remote history for the exact receipt and return it if present, without duplicating the publication.
- **FR-007** The existing CLI and web publication flows MUST enforce the same authority and report the same outcomes. Diagnostics MUST distinguish the original-checkout conditions described under Edge Cases.

### Key Entities

The **campaign identity** identifies the same campaign across checkouts. The **publication branch** carries its shared publication history. The **sign-off** records the GM's approval of an exact selected draft. The **publication receipt** identifies the accepted update in the campaign's existing lineage.

## Success Criteria

### Measurable Outcomes

- **SC-001** Both offline-original scenarios publish all seven selected Chapter 78 dossiers exactly as approved, with zero unselected dossier changes and one receipt per publication.
- **SC-002** Two attempts against the same starting revision produce at most one accepted update against that revision. A returning GM can identify the winning publication.
- **SC-003** Retrying an accepted update after a lost acknowledgment yields the same receipt and zero duplicate publications.
- **SC-004** Each stale-input case is detected before publication. An unrelated update requires zero repeated approvals for unchanged inputs.
- **SC-005** Neither a disconnected destination nor a rejected write is reported as confirmed.

## Assumptions

The campaign already has a shared Git remote, a designated publication branch and a prior NPC publication. The publishing GM has permission to update that branch. The scope is native NPC dossier publication and its review prerequisites. The mechanism for selecting the branch belongs in planning.
