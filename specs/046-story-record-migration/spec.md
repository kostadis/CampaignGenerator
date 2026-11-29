# Feature Specification: Story Records and Migration Preview

**Feature Branch** `spec/story-record-migration`

**Created** 2026-11-28

**Status** Draft

**Input** [#679, Define story records and preview migration from campaign documents](https://github.com/kostadis/CampaignGenerator/issues/679), part of [#677](https://github.com/kostadis/CampaignGenerator/issues/677).

## User Scenarios & Testing

### User Story 1 — Review what the import would carry forward (Priority P1)

The GM selects a campaign and a set of existing records. The maintainer previews their conversion into authoritative story records. The preview shows what maps cleanly, what needs a GM decision, and where the original evidence lives.

**Why this priority** — The GM needs to see whether conversion would preserve the decisions already made.

**Independent test** — Preview the same selected Ch. 62 fixture twice. Compare proposed identities, provenance, values, dependencies, and diagnostics, then verify the source bytes did not change.

1. **Given** the Ch. 62 starting fixture, **when** a maintainer previews the selected move and heist deadline, **then** the report identifies every selected input, its revision and location, and the proposed record or review question.
2. **Given** two conflicting deadlines, an ambiguous identity, or a prose passage whose approval is unknown, **when** preview runs, **then** the report preserves the competing evidence and marks the unresolved decision. The proposed authority contains no invented resolution.
3. **Given** a dated GM contingency and a pending move, **when** the case is imported, **then** the preview presents the ruling date, consequence, and move status separately. The contingency supplies no evidence of a firing.

### User Story 2 — Prove the selected records can rebuild the fixture (Priority P1)

The maintainer validates a candidate set of canonical records in a disposable campaign copy. They rebuild the selected read views after discarding rendered copies and any optional index.

**Why this priority** — The rebuild tests whether the migrated records contain the facts and approved wording the skill will need before any switch in authority.

**Independent test** — Materialize the accepted #678 cases as candidate records, remove their derived views, and generate comparable observations using the approved records and their explicit references.

1. **Given** the starting and accepted Ch. 62 snapshots, **when** each is rebuilt independently, **then** the reported deadline and its declared uses match that snapshot, the import preserves independent outcome and review states, and no legacy rendered view is needed.
2. **Given** the fixture's approved synthetic passage and its heist-window dependency, **when** derived views are rebuilt from the accepted snapshot, **then** the passage bytes are exact and the pending review is visible with its dependency and source. The report identifies the passage as synthetic fixture material.
3. **Given** an undated clock, a ledger claim with uncertain attribution, or an unresolved review item, **when** its record is read back, **then** uncertainty, audience and review status are retained independently.

### User Story 3 — Know how to activate and recover the new authority (Priority P2)

A campaign maintainer can read and rehearse the cutover and rollback contract before a production change. The GM reviews the selected source scope and any consequential ambiguity before activation.

**Why this priority** — The campaign must have a single current authority throughout the handoff, including recovery.

**Independent test** — Use a disposable copy with the cutover and rollback instructions. Exercise changed input, interrupted activation, and restoration, and verify which authority each subsequent reader would use.

1. **Given** a source changes or a review is still unresolved after preview, **when** a maintainer attempts activation under the contract, **then** affected work stays on the previous authority and the maintainer sees what must be re-previewed or decided.
2. **Given** a rehearsed switch is interrupted, **when** the maintainer follows recovery instructions, **then** one complete authority is readable and the verification procedure identifies the selected source revision and active records.
3. **Given** a rehearsed migration is active, **when** the maintainer rolls it back, **then** the previous authority is restored, all approved records remain recoverable, and the verification report identifies both the restored and retained revisions.

### Edge Cases

- A line number or display label changes while the same record keeps its identity. Ambiguous matches and explicit ID collisions appear in review.
- A source is outside the selected campaign or a dependency names a missing record. Preview reports the reference and withholds authority for the unresolved relationship.
- A targeted legacy row contains additional text the importer cannot interpret. The report preserves and accounts for the original content.
- Source bytes differ after approval, or a second attempt uses an older preview. The cutover contract requires a fresh preview and reports the stale input.
- An unapproved draft and an approved passage use the same wording. The approval state travels with the exact identified passage and its revision.

## Requirements

### Functional Requirements

- **FR-001** Preview MUST accept an explicit selection in one campaign. It MUST identify the input scope, report each selected item as mapped, unresolved or unsupported, and preserve the source documents and active authority.
- **FR-002** Candidate records MUST have stable campaign-scoped identities, revision information, and source revision and location. Re-preview of unchanged inputs MUST preserve mappings and expose identity conflicts for GM review.
- **FR-003** The record contract MUST preserve evidence, played outcomes, GM rulings and intent, clocks, calendar spans, moves, character knowledge and review verdicts as distinguishable concepts. It MUST retain uncertainty, pending states, source attribution and disclosure restrictions. A dated answer MUST remain distinct from a move commitment or firing.
- **FR-004** Candidate records MUST preserve declared dependencies and expose missing, ambiguous or incompatible references for review. The GM MUST settle consequential scope, order and attribution decisions before the affected records can become authoritative.
- **FR-005** Approved prose MUST retain exact bytes and its approval reference. A changed dependency MUST produce a visible review requirement for the affected passage. A replacement requires separate approval. Unknown historical approval MUST remain unknown.
- **FR-006** The import MUST preserve both source evidence and accepted decisions on disk. The feature MUST compare candidate storage approaches against replay, backup, version history, and recovery requirements under the project's disk authority rule. The selected authority MUST survive loss of derived views and indexes.
- **FR-007** The feature MUST show how #659's read-only source inventory, citations and diagnostics can coexist with migration preview. Any optional index MUST be rebuildable and MUST derive from the declared authority.
- **FR-008** A disposable Ch. 62 candidate MUST rebuild the selected observations from canonical records with the derived views removed. The verification MUST compare against the independent #678 expected observations, preserve exact approved bytes, and keep an open prose review distinct from an approved change.
- **FR-009** The feature MUST document an explicit one-shot cutover and rollback contract, covering version checks, backup, interrupted execution, verification, and handling of an unmigrated workspace. The contract MUST specify a single active authority and how to restore the previous one without losing approved records.
- **FR-010** Candidate records and diagnostics MUST be inspectable without a model call. When a legacy input requires interpretation, the preview MUST preserve the evidence and make that decision available for human review.
- **FR-011** Hillsfar and mytools MUST be treated as read-only sources for preview and fixture work. Any separately authorized edits require a sparse Hillsfar worktree or a full mytools clone, respectively.

### Key Entities

- **Story record** — Identified campaign state with a kind, revision, source references, evidence or intent, and applicable status and disclosure fields.
- **Dependency** — Explicit relationship between records, or between a ruling and an approved passage, with resolution status.
- **Approved passage** — Exact text, stable identity, revision, approval reference, dependency and review status.
- **Migration preview** — Selected source revisions, proposed mappings, provenance, diagnostics and unresolved review items.
- **Authority snapshot** — Identified set of active records and retained recovery information used to verify cutover or rollback.

## Success Criteria

### Measurable Outcomes

- **SC-001** Two previews of the same Ch. 62 inputs produce the same proposed identities, values, dependencies and review items. The selected source files remain byte-identical.
- **SC-002** Every selected input is accounted for. Each supported candidate has a source locator. Each ambiguous, unresolved or unsupported input has a review item or diagnostic.
- **SC-003** With all selected derived views removed, the rebuild matches the independent #678 observations for the applicable snapshot, including Mother pending, the declared heist-window uses, the approved passage's exact bytes, and one review item for the affected passage.
- **SC-004** The disposable cutover rehearsal confirms source drift requires a fresh preview, interrupted activation leaves one complete readable authority, and rollback restores the previous active revision while preserving approved records.
- **SC-005** The storage evaluation compares replay, backup, version history and crash recovery for each considered approach, and explains how the selected authority survives a clean rebuild of derived data.

## Assumptions

- #678 supplies the first scoped acceptance fixture. The historical and synthetic examples remain explicitly distinguishable. [Replay evidence](../../tests/fixtures/hillsfar_prep_replay/sources.md)
- #679 covers the record contract, import preview and validation on a disposable fixture. Production activation needs separate authorization. The supported ruling operation and same-state retry experiment are addressed by #680, production rendering by #681, and integration and rollout by #682.
- The initial evidence comes from the selected Ch. 62 fixture. Other legacy inputs may surface as unsupported or unresolved until their formats and scope are reviewed. This spec makes no claim of coverage for every historical campaign layout.
- The project's constitution keeps authoritative records on disk. Storage mechanics and the optional index choice are planning decisions. [CampaignGenerator constitution](../../.specify/memory/constitution.md) · [#659](https://github.com/kostadis/CampaignGenerator/issues/659)
