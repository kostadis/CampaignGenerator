# Feature Specification: Honor Unchanged Attestations for Key NPC Dossier Carryover

**Feature Branch**: `061-npc-attestation-carryover`

**Created**: 2026-12-14

**Status**: Draft

**Input**: User description: "Issue #754 — Break the Catch-22 between incremental NPC change classification and grounding-document dossier carryover when a previously published Key NPC is only mentioned incidentally in newly added chapters."

## Clarifications

### Session 2026-12-14

- Q: When a checked note in an added chapter mentions a previously published Key NPC only incidentally (for example, as a possessive reference inside another NPC's note) and the incremental census classified the NPC as absent, should carryover still require an explicit GM unchanged attestation, or carry over automatically? → A: Require a valid GM unchanged attestation whenever any checked note in an added chapter names the NPC (Option A). Keeping the conservative mention check preserves the human checkpoint against real state changes reported inside another NPC's note, while honoring valid attestations breaks the deadlock with clear refusal guidance.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Carry Over an Attested-Unchanged NPC Dossier During Grounding Builds (Priority: P1)

A Game Master (GM) runs a full-range grounding build for the campaign's world state or planning document after adding one or more new chapters. A selected Key NPC already has a verified published dossier through an earlier chapter, and the new chapter's checked notes mention that NPC incidentally (for example, as a possessive reference inside another NPC's description). The GM has already reviewed the NPC against the new chapter and recorded an unchanged attestation confirming that the published dossier remains accurate through the added chapter. When the GM builds the world state or planning document for the extended range, the build accepts and reuses the published dossier rather than refusing the run.

**Why this priority**: Today, campaigns that enforce the incremental remote-publication workflow hit a hard deadlock: the incremental workflow refuses to draft a new dossier update when the NPC has no direct change evidence, direct local re-publication is blocked by the publication policy, and the grounding build refuses to reuse the prior dossier despite an explicit GM unchanged attestation. Resolving this deadlock unblocks routine post-session grounding updates.

**Independent Test**: Run a world state build and a planning build for an extended chapter range where a selected Key NPC is published through an earlier chapter, mentioned in a checked note for the newly added chapter, and covered by a valid unchanged attestation for that added chapter; confirm both builds succeed using the published dossier without needing fallback lines.

**Acceptance Scenarios**:

1. **Given** a selected Key NPC with a verified published dossier covering chapters 2–79, a checked note in chapter 80 mentioning that NPC (or a registered alias), and a valid unchanged attestation bound to the current published dossier and chapter 80's current summary, **When** the GM builds the world state document for chapters 2–80, **Then** the build accepts the published dossier from chapters 2–79 and renders the NPC's entry from it without refusing.
2. **Given** the same published dossier, incidental chapter 80 mention, and valid unchanged attestation, **When** the GM builds the campaign planning document for chapters 2–80, **Then** the build accepts the published dossier and renders the NPC's planning block from it without refusing.
3. **Given** a selected Key NPC published through chapter 79, mentioned in chapter 80 with a valid unchanged attestation for chapter 80, and not mentioned at all in chapter 81, **When** the GM builds the world state document for chapters 2–81, **Then** the build accepts the published dossier from chapters 2–79 because chapter 80 is covered by a valid attestation and chapter 81 has no mentions.
4. **Given** a selected Key NPC published through chapter 79, mentioned in both chapter 80 and chapter 81, with one valid unchanged attestation covering chapter 80 and a second valid unchanged attestation covering chapter 81 (both bound to the same current published dossier), **When** the GM builds the world state document for chapters 2–81, **Then** the build accepts the published dossier because every mentioned added chapter is covered by a valid attestation.

---

### User Story 2 - Fail Closed on Missing, Incomplete, or Stale Attestations with Clear Guidance (Priority: P1)

When a selected Key NPC is mentioned in newly added chapters and does not have valid unchanged-attestation coverage for every such chapter, the grounding build continues to refuse by default so that real character changes are never silently skipped. The refusal message clearly distinguishes why the prior dossier could not be reused (for example, no covering attestation versus an attestation invalidated by a modified summary or modified dossier) and presents the GM with actionable next steps, including recording an unchanged attestation when no dossier update is warranted.

**Why this priority**: Preserving the human checkpoint is non-negotiable. Accepting an attestation whose underlying chapter summary or published dossier has changed since the GM reviewed it would silently carry forward outdated lore. Likewise, telling the GM only to run local full-range publication commands misleads operators whose campaign restricts local publication.

**Independent Test**: Run grounding builds against fixtures covering (a) no attestation, (b) an attestation covering only chapter 80 when chapter 81 also mentions the NPC, (c) an attestation whose chapter summary was edited afterward, (d) an attestation whose published dossier was modified afterward, and (e) a published dossier that failed verification; verify every case refuses with a specific diagnostic reason and actionable guidance.

**Acceptance Scenarios**:

1. **Given** a selected Key NPC published through chapter 79, mentioned in chapter 80, with no unchanged attestation covering chapter 80, **When** the GM builds the world state or planning document for chapters 2–80, **Then** the build refuses and explains that checked notes mention the NPC in the added chapter(s) with no covering unchanged attestation, presenting both the update/publish path and the unchanged-attestation path.
2. **Given** a selected Key NPC published through chapter 79, attested unchanged for chapter 80, whose chapter 80 summary file was subsequently edited, **When** the GM builds for chapters 2–80, **Then** the build refuses because the attestation no longer matches chapter 80's current summary.
3. **Given** a selected Key NPC published through chapter 79, attested unchanged for chapter 80, whose published dossier was subsequently edited or replaced without re-attesting, **When** the GM builds for chapters 2–80, **Then** the build refuses because the attestation no longer matches the current published dossier.
4. **Given** a selected Key NPC published through chapter 79 with a valid unchanged attestation for chapter 80, where chapter 81 also mentions the NPC without attestation, **When** the GM builds for chapters 2–81, **Then** the build refuses and identifies that the added chapter coverage is incomplete.
5. **Given** a selected Key NPC whose published dossier failed verification, even if an attestation exists on disk, **When** the GM builds for the extended range, **Then** the build refuses because an unchanged attestation never overrides failed dossier verification.

---

### User Story 3 - Make Attested Carryover Visible in Build Reports (Priority: P2)

Whenever a grounding build reuses an earlier published dossier because of an unchanged attestation, the build's NPC report explicitly records that the dossier was carried over from its prior range via unchanged attestation rather than leaving the carryover unexplained or indistinguishable from an untouched NPC.

**Why this priority**: Campaign state and build provenance must remain discoverable on disk so the GM can audit why a chapter 2–79 dossier was trusted for a chapter 2–80 build without digging through attestation directories manually.

**Independent Test**: Run a successful world state build and planning build with one untouched carried-over NPC and one attested carried-over NPC; inspect the resulting build reports and confirm each NPC's carryover basis is clearly distinguished.

**Acceptance Scenarios**:

1. **Given** a successful world state build for chapters 2–80 where NPC A was untouched in chapter 80 and NPC B was mentioned in chapter 80 and accepted via an unchanged attestation, **When** the GM inspects the Key NPCs build report, **Then** the report records NPC A as carried over from chapters 2–79 and records NPC B as carried over from chapters 2–79 with its covering unchanged attestation identifier(s).
2. **Given** a successful planning build under the same conditions, **When** the GM inspects the planning NPC report, **Then** the report records the same attested carryover provenance for NPC B.

---

### Edge Cases

- **Incidental mentions without attestation**: When a checked note in an added chapter mentions a previously published Key NPC only incidentally (for example, as a possessive reference inside another NPC's note) and no valid unchanged attestation covers that chapter, carryover is refused even if the incremental change census classified the NPC as absent. Once the GM records a valid unchanged attestation covering that chapter, carryover succeeds.
- **Different starting chapter**: A published dossier covering chapters 5–79 is NOT eligible for carryover into a chapters 2–80 build, even if an unchanged attestation covers chapter 80, because the dossier's starting coverage differs.
- **Future published horizon**: A published dossier covering chapters 2–85 is NOT eligible for carryover into a chapters 2–80 build, regardless of any attestations, because it already incorporates later events beyond the requested range.
- **Malformed or unreadable attestation records**: A corrupt or unreadable attestation record on disk is ignored (or treated as invalid) rather than crashing the build or granting carryover; if no other valid attestation covers the mentioned added chapter, the build fails closed.
- **Multiple attestations for the same dossier**: If multiple valid attestations exist for the same unchanged published dossier (for example, one recorded for chapter 80 and another for chapter 81), their covered added sources combine; stale attestations bound to older published versions are ignored.
- **Unrelated scope attestations**: Only attestations declaring an unchanged-through-added-sources scope qualify for carryover; attestations or approvals for other purposes do not satisfy dossier carryover.
- **Alias resolution**: An attestation recorded under the NPC's canonical name or identifier applies equally when the added chapter's checked note mentions the NPC via a registered alias.
- **Restricted-audience builds**: When a grounding build targets a non-GM audience, GM-only attestation reasons and internal notes must never leak into restricted-audience outputs or reports; if attestation records are not part of the audience's authorized inputs, the build fails closed rather than reading unauthorized GM files.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: When evaluating whether a Key NPC's earlier verified published dossier (same start chapter, earlier end chapter) can be reused for an extended grounding build (`world_state` or `planning`), the system MUST allow carryover when every added chapter in which checked notes mention the NPC (by canonical name or registered alias) is covered by one or more valid GM unchanged attestations.
- **FR-002**: An unchanged attestation MUST be considered valid for carryover only when all of the following hold:
  1. It belongs to the same NPC and declares an unchanged-through-added-sources scope.
  2. It is bound to the exact content fingerprint of the NPC's currently published dossier on disk.
  3. The published dossier itself passes all existing eligibility checks (verified status, matching start chapter, and earlier end chapter).
  4. For each added chapter it claims to cover, the attestation records the exact current content fingerprint of that chapter's summary source used by the build.
- **FR-003**: When checked notes mention an NPC across multiple added chapters, the system MUST allow cumulative coverage across multiple valid unchanged attestations bound to the same current published dossier, and MUST NOT require attestation for added chapters in which no checked note mentions the NPC.
- **FR-004**: The system MUST continue to reuse an earlier verified published dossier without requiring any attestation whenever no checked note in any added chapter mentions the NPC (preserving existing untouched carryover behavior).
- **FR-005**: The system MUST keep the conservative added-chapter mention check across all checked notes citing an added chapter (including mentions inside other NPCs' notes) and MUST require a valid GM unchanged attestation before carrying over a prior published dossier whenever any checked note in an added chapter names the NPC or a registered alias — even if the incremental change census classified the NPC as absent.
- **FR-006**: The system MUST fail closed (refuse carryover) when an unchanged attestation is missing for any mentioned added chapter, when an attestation is bound to a superseded or modified published dossier, when an attested added chapter's summary source has changed since attestation, or when the attestation record is malformed.
- **FR-007**: When a grounding build refuses because one or more selected Key NPCs lack a usable dossier for the requested range, the refusal diagnostic MUST distinguish between:
  - an NPC mentioned in added chapters with no covering unchanged attestation,
  - an NPC whose existing attestation is stale (dossier or added summary changed) or incomplete (some mentioned added chapters uncovered), and
  - other existing missing-dossier states (not drafted, unverified, failed verification, mismatched start or future end range).
- **FR-008**: When refusing due to added-chapter mentions without valid unchanged-attestation coverage, the refusal guidance MUST inform the GM of the unchanged-attestation workflow alongside the dossier update/publish workflow so operators in campaigns with local-publication restrictions have a clear, working path forward.
- **FR-009**: When a published dossier is carried over via unchanged attestation(s), the build's NPC report for both `world_state` and `planning` MUST explicitly record the carryover source range and the covering attestation identifier(s).
- **FR-010**: Carrying over a published dossier via unchanged attestation MUST NOT modify the published dossier's content, chapter range header, or publication history; the dossier remains authoritative at its original published horizon.
- **FR-011**: For non-GM (restricted-audience) grounding builds, the system MUST NOT read unauthorized GM-only files or expose GM attestation reasons in restricted-audience outputs or reports.
- **FR-012**: Because both the command-line workflow and any user-interface surface invoke the same grounding build engine, no new command-line option is introduced and existing UI-triggered grounding builds inherit the attestation-aware carryover and refusal diagnostics automatically.

### Key Entities

- **Published NPC Dossier**: The authoritative, verified profile document for a persistent campaign NPC, carrying its canonical name, covered chapter range, verification status, and content fingerprint.
- **Unchanged Attestation**: An explicit GM-authored record asserting that a specific published NPC dossier (identified by its exact content fingerprint) remains accurate after reviewing one or more specific added chapter summaries (each identified by its exact content fingerprint), along with the GM's stated reason and scope.
- **Checked Chapter Note**: A provenance-verified note extracted from a chapter summary, tied to one or more chapter citations and optional subject, used to detect whether an NPC appears in chapters added since a dossier's published horizon.
- **Carryover Determination**: The per-NPC eligibility result for a grounding build range, classifying an earlier published dossier as usable (untouched or attested-unchanged) or unusable (with a specific diagnostic reason).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a campaign enforcing the incremental remote-publication policy, 100% of Key NPCs who have a verified prior published dossier, an incidental mention in an added chapter, and a valid GM unchanged attestation covering that added chapter succeed in both `world_state` and `planning` builds without requiring fallback lines or disabling the publication latch.
- **SC-002**: 100% of invalid attestation scenarios (edited chapter summary, modified/republished dossier, uncovered second mentioned chapter, failed dossier verification, mismatched start chapter, or corrupt attestation record) are rejected before synthesis begins, with zero silent carryovers of stale dossiers.
- **SC-003**: Every refusal caused by missing, incomplete, or stale attestation coverage identifies the specific NPC, names the specific cause, and provides actionable next-step guidance usable under both local-publication and remote-publication-latch campaigns.
- **SC-004**: Every build report produced when one or more Key NPCs are carried over via unchanged attestation explicitly identifies both the prior published range and the covering attestation identifier(s) for 100% of attested carryovers.

## Assumptions

- Unchanged attestations continue to be authored by the GM through the existing incremental delta attestation workflow; this specification governs how grounding builds recognize, validate, and report those attestations during dossier carryover rather than changing how attestations are created.
- Existing untouched carryover behavior (reusing an earlier verified dossier with the same start chapter when no checked note in the added chapters mentions the NPC) remains intact and unchanged.
- Existing fallback-line behavior (rendering code-built summary lines from checked notes when a dossier is unavailable) remains intact for NPCs that still lack a usable dossier after attestation evaluation.
- No on-disk schema migration is required: existing unchanged-attestation files already record the published dossier fingerprint, added source paths and fingerprints, scope, and identifier.
- Both `world_state` and `planning` share the same published-dossier eligibility evaluation, so resolving the Catch-22 once applies consistently to both grounding documents and any UI surface invoking them.
