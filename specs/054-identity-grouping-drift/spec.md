# Feature Specification: Keep transcription garbles out of identity drift

**Feature Branch** `054-identity-grouping-drift`

**Created** 2026-12-04

**Status** Draft

**Input** [CampaignGenerator issue #216](https://github.com/kostadis/CampaignGenerator/issues/216)

## User Scenarios & Testing

### User Story 1 — Check identity without promoting spelling mistakes (P1)

A GM runs the registry check after a VTT spell pass. The registry knows Klarg and Iarno “Glasstaff” Albrek, while the transcription glossary corrects “Clarg” and “Glastaff.” The GM needs the identity report to surface genuine disagreements without sending them to add transcription mistakes as aliases.

**Independent test.** Run the check on a campaign fixture with a registry, a glossary-derived alias map, and an independent reviewed identity grouping that disagrees with the registry.

1. **Given** only a glossary-derived grouping of “Klarg” and “Clarg,” **when** the GM checks the registry, **then** the check reports zero identity grouping findings and zero missing-identity entries attributable to that grouping.
2. **Given** an independent reviewed identity source groups “Captain Mira” with “Mira Vale” while the registry treats them as separate people, **when** the GM checks the registry, **then** the report identifies the names, the source, and the conflicting registry resolution.
3. **Given** a reviewed decision keeps two names distinct while the registry resolves them to one person, **when** the GM checks the registry, **then** the report preserves the rejected-merge finding.

### User Story 2 — Understand which alias file is being used (P2)

A maintainer checks a campaign with an older alias map and refreshes the registry’s generated identity projection. They need the report to distinguish independent identity evidence, generated identity output, and transcription repair.

**Independent test.** Run the check and refresh the identity projection against fixtures representing both alias-file roles.

1. **Given** a registry-generated identity projection, **when** the GM runs the check, **then** its presence, absence, or stale contents cannot produce an independent grouping finding or hide one from reviewed evidence.
2. **Given** an older map whose role cannot be established, **when** the GM runs the check, **then** it identifies the skipped source and explains the uncertainty. That source contributes zero identity findings.
3. **Given** separate identity and transcription artifacts, **when** the maintainer refreshes the identity projection, **then** the defined identity output is refreshed and the transcription data is byte-for-byte preserved.
4. **Given** an existing file at the output location is known to hold transcription repairs, **when** the maintainer refreshes the identity projection, **then** the operation identifies the conflict before overwriting that file.

### Edge Cases

- A legacy map contains both legitimate alternate names and garbles. Only groupings independently established as identity evidence can enter the identity report.
- Missing or unreadable inputs must be distinguishable from a source that was checked and agreed. A skipped source does not prevent review of available independent identity evidence.
- Existing registry aliases may warrant separate GM review. Running the check preserves their current meaning and leaves both authoritative sources unchanged.
- Campaigns without a transcription glossary can still run existing identity checks on their applicable sources.

## Requirements

### Functional Requirements

- **FR-001** The registry check MUST use independent identity evidence for grouping drift and the associated missing-identity accounting. It MUST exclude transcription-only evidence from those results and from any failure status driven by those results.
- **FR-002** The report MUST retain genuine conflicts from applicable reviewed identity decisions, dossier identity evidence, and other independently established identity sources. Each conflict MUST identify the source, names, and registry resolution.
- **FR-003** An alias map of uncertain provenance MUST contribute zero identity findings. The report MUST identify that it was skipped and give the reason. File name, shape, or location alone cannot establish that a map contains reviewed identity evidence.
- **FR-004** The registry’s generated identity projection MUST be distinguishable from transcription repair data and independent identity evidence. Refreshing that projection MUST preserve transcription repair data and surface a known role conflict at the output location before writing.
- **FR-005** Registry checking MUST remain read-only and MUST preserve the registry, the glossary, and existing GM identity rulings. A known garble MUST never be recommended for promotion on the basis of transcription evidence.
- **FR-006** Downstream consistency checks MUST continue to recognize legitimate registry aliases as valid alternate names. Running the registry check MUST leave their treatment of an unregistered transcription garble unchanged.

### Key Entities

- **Registry identity** — a person, place, or other entity with a canonical name, legitimate alternate names, and any GM distinctness rulings.
- **Transcription correction** — a recorded wrong-to-right form used to repair a transcript.
- **Independent identity evidence** — a source with an established identity role that can reveal a disagreement with the registry.
- **Identity projection** — a generated view of the registry used by downstream consumers.

## Success Criteria

### Measurable Outcomes

- **SC-001** In a fixture replaying the #216 examples, transcription-only variants contribute zero grouping findings, zero missing-identity entries, and zero suggested identity changes. The registry and glossary remain byte-for-byte identical after checking.
- **SC-002** In a mixed fixture with one reviewed split-identity disagreement and one violation of a rejected merge, both findings remain visible with their evidence sources. Adding or removing an unrelated garble map changes neither finding.
- **SC-003** In two projection scenarios, refreshing a valid identity output changes zero transcription bytes, and a known transcription file at the identity output location survives the refused refresh unchanged.
- **SC-004** In a downstream fixture, an established alias remains accepted and an unregistered garble is still eligible to be flagged after the registry check.

## Assumptions

The GM’s ruling in #216 governs scope. Transcription corrections stay in the VTT glossary, and ambiguous maps require independent evidence before their groups can drive an identity decision. This feature changes the check and clarifies the boundary around projection output. Auditing or migrating previously approved registry entries and changing transcript replacement behavior are separate work. Existing independently reviewed identity sources keep their current applicability.
