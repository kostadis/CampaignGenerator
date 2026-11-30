# Feature Specification — Check claims against their cited evidence

**Branch** `053-check-claim-support` · **Created** 2026-11-30 · **Status** Draft

**Input** [Unsupported extracted notes, #641](https://github.com/kostadis/CampaignGenerator/issues/641) and [invented Manshoon simulacrum, #506](https://github.com/kostadis/CampaignGenerator/issues/506).

## User Scenarios & Testing

### User Story 1 — Keep unsupported notes out of campaign prep (P1)

A GM building Storm Giants grounding documents needs to know who actually cast a spell, made an offer or expressed a belief. One checked note calling the party allies of Everlund appeared about eight times in synthesis. The cited scene describes the party posing as diplomats. Checking support at extraction protects every document that would reuse that note.

**Independent test.** Extract the disputed statements and faithful paraphrases of the same passages. Inspect the checked notes, the drop report and a grounding draft generated from those notes.

1. Given scene 086.03, when one note calls the party allies of Everlund and another says they posed as Everlund diplomats, only the disguise claim is eligible for synthesis. The dropped claim and citation appear under `unsupported-claim` in `drops.md`.
2. Given a passage naming both Vardis and Unla Key, when a note attributes Unla Key’s forcecage to Vardis, drop it even if its supporting excerpt is verbatim. Keep the correctly attributed control. Apply the same distinction to Orsik’s belief about the Hand of Yartar in 034.05.
3. Given a true fact with the wrong scene attached, when the cited scene supplies no support, drop the note. A GM can correct its citation and rerun extraction. A later draft may use the corrected version once it passes.
4. Given a note that identifies the SEER as the source of a report about Hekaton, preserve that attribution. Drop a version that presents the report as a confirmed continuing commitment by Hekaton.

### User Story 2 — Keep the count consistent across an NPC’s history (P1)

A GM drafting Manshoon’s dossier should be able to follow one simulacrum from concealment to its later encounter. Counting each mention as a new individual changes what the GM may put into play.

**Independent test.** Draft from the reported Out of the Abyss evidence in 068.05, 069.05 and 070.02. Compare Identity and Last Observed State with History. Repeat with evidence that explicitly establishes a third individual.

1. Given a second simulacrum concealed in chapter 068 and subsequent encounters with that individual, the draft must preserve the supported count. Neither Identity nor Last Observed State may introduce a third.
2. Given two mentions whose relationship is unresolved, the dossier may describe the separate observations while leaving the total open. Given explicit evidence of a distinct third simulacrum, the dossier may report it and cite that evidence.

### User Story 3 — Review a suspicious dossier sentence (P2)

A GM reviewing an existing or edited draft needs to see why a sentence is questionable even when its citation opens successfully. The existing dossier verifier already distinguishes advisories from blocking problems.

**Independent test.** Restore the two erroneous “third simulacrum” sentences to an otherwise valid draft. Run dossier verification, inspect both findings, correct the sentences and verify again.

1. Each affected sentence is identifiable by section and location. The GM can compare the claimed ordinal with the cited evidence and the checked History bullet sharing its target.
2. A concrete disagreement with a checked bullet about the same subject and event can also be reported without a number, for example if the prose and bullet name different victims. A separate event in the same scene is insufficient grounds for a contradiction.
3. When those findings are the only problems, verification and publication retain their existing eligibility. If the draft also contains a blocking citation or quotation failure, that failure still determines eligibility. Correcting the unsupported assertions clears their advisories on reverification.

### Edge Cases

- A number elsewhere in the scene may count a different group. “Second” and “2nd” may describe the same supported ordinal. A chapter number in a citation supplies no evidence about the count.
- A short excerpt may use a pronoun or an established alias. Nearby text within the cited material can establish the referent. Co-occurrence of the names alone cannot establish who did what to whom.
- A compound note can contain a supported action and an invented motive. Keeping that note intact would admit the invented claim. Multiple cited passages can jointly support a note when every material assertion is accounted for.
- A staged disguise, a character’s belief, a reported offer and a witnessed event have different meanings even when they share the same nouns. A faithful paraphrase can use different words from the source.

## Requirements

### Functional Requirements

- **FR-001** Every newly checked grounding note must have short verbatim support from its cited, in-range material for each material assertion, including unquoted paraphrases. The GM must be able to trace that support to the specific target. Verbatim evidence retained for review is distinct from dialogue quoted in a draft.
- **FR-002** Check the actor or speaker, action, affected person or object, and relevant qualifications such as reporting, uncertainty, pretense and count. Drop the entire candidate note if the cited material cannot establish a material assertion. A correction may be checked as a new candidate.
- **FR-003** Record each such rejected note, its cited target(s) and a specific reason under `unsupported-claim` in the existing extraction drop report. Keep existing reasons for malformed citations and missing quotations distinguishable. Exclude the rejected note from checked inputs used by synthesis.
- **FR-004** Apply these criteria across extraction backends and only within the selected range and audience. Findings, excerpts and downstream drafts must respect the same evidence permissions as the run.
- **FR-005** Drafted NPC prose must distinguish later references to an individual from evidence of an additional individual. A specific count or ordinal must be supported for the entity being counted.
- **FR-006** Dossier verification must identify an unsupported numeric or ordinal claim in generated prose and a concrete disagreement with a checked History or other checked dossier bullet sharing the citation target. Show the disputed sentence, citation, reason and relevant comparison in the verification report.
- **FR-007** Dossier meaning findings are advisory. Keep the GM’s existing review, correction and publication authority, including authored corrections and existing blocking verification checks.
- **FR-008** The GM can rerun verification on an existing dossier draft. New extraction checks apply on extraction or re-extraction. Previously published work and existing checked notes retain their provenance and cannot acquire a new verification claim merely by being read.

### Key Entities

- **Grounding note** — A candidate factual statement, its citation targets, supporting excerpts and its extraction outcome.
- **Dossier assertion** — A locatable sentence about an NPC, with its cited evidence and any checked dossier bullet used for comparison.
- **Finding** — A discrepancy a GM can inspect, carrying the affected text, evidence location, reason and consequence at that stage.

## Success Criteria

### Measurable Outcomes

- **SC-001** Replay the seven named Storm Giants errors from #641: Everlund affiliation, forcecage caster, Hand of Yartar speaker, alliance offer, owner of guilt and rage, character raised in 029.08, and first mate’s weapon attributed to 084.02. All seven unsupported candidates appear in the drop report, zero enter checked notes, and all seven faithful corrected controls are retained. Include an additional true-fact/wrong-scene control and a compound-claim control.
- **SC-002** In a downstream replay where the rejected Everlund note was the only basis for the alliance claim, zero copies of that claim appear in the regenerated grounding draft.
- **SC-003** The Manshoon replay introduces zero unsupported third individuals. Verification locates both seeded “third” assertions, identifies the conflicting checked evidence, and clears both findings after correction. A supported third individual and an equivalent written ordinal pass the controls.
- **SC-004** In paired verification runs, advisory-only dossiers remain eligible for publication and dossiers with a seeded blocking failure remain ineligible. A restricted-audience replay exposes zero withheld source excerpts or findings based on withheld text.

## Assumptions

The reviewed chapter summaries, checked dossier history and applicable GM-authored evidence are available within the existing workflows. The two issues supply regression cases, not a promise of automatic adjudication of arbitrary prose. This feature specifies extraction, drafting and verification behavior. Editing a live OOTA campaign dossier or regenerating a campaign’s published documents is a separate operator action.
