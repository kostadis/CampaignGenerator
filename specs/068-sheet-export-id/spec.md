# Feature Specification: Attribute Sheets by Export ID

**Feature Branch** `codex/312-sheet-export-id`

**Created** 2026-12-17

**Status** Draft

**Input** [CampaignGenerator #312](https://github.com/kostadis/CampaignGenerator/issues/312) and the GM's ruling to use original D&D Beyond export filenames, with no fallback or migration for older renamed PDFs.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Import an Export into the Right Sheet (Priority: P1)

As a GM updating character sheets, I want the original export filename to identify the character before conversion so a spelling difference or character rename cannot redirect the update.

**Why this priority** — Attribution determines which sheet is replaced and archived. The GM owns that decision through the campaign roster.

**Independent Test** — Map two characters to different export IDs, then import the first character's original export using a test conversion that returns the second character's name. Verify the first character's destination was decided before conversion, only that character's sheet was replaced and archived, and the rendered name follows the existing roster-owned naming rules.

**Acceptance Scenarios**

1. **Given** the character roster maps ID `67390528` to one character, **when** the GM imports `kostadis1_67390528.pdf`, **then** the importer identifies the character and destination from that mapping before conversion starts.
2. **Given** the same character ID appears in an export under a different downloader prefix or the roster's character spelling has changed, **when** the GM imports the export, **then** it still updates the character bound to that ID and retains the existing sheet and archive behavior.
3. **Given** two characters share a player, **when** the GM imports either character's export, **then** the two destinations are distinguished by the separate IDs approved on the character records.

---

### User Story 2 - Reject Unidentified and Conflicting Exports Early (Priority: P2)

As a GM, I want the importer to identify any file whose destination cannot be determined before it spends a conversion call or changes my campaign files.

**Why this priority** — An early refusal protects the current sheet and archive and tells the GM how to resolve the attribution.

**Independent Test** — Submit a mixed import containing a mapped export, a renamed PDF, an original export with an unknown ID, and two exports targeting the same character. Verify the preflight results, which PDFs reach conversion, and which destinations actually change.

**Acceptance Scenarios**

1. **Given** the GM submits a hand-renamed file such as `orsic.pdf` or a filename with a malformed ID, **when** roster-backed import is requested, **then** the importer reports that it needs an original D&D Beyond export filename and leaves the sheet and archive untouched. It makes no conversion call for the file.
2. **Given** a well-formed ID appears in the filename but is absent from the campaign's character roster or is assigned to multiple characters in that roster, **when** import is requested, **then** the importer reports the missing or conflicting mapping before conversion and changes no destination for that input.
3. **Given** a selected batch has two inputs aiming at the same character or sheet path, **when** the importer checks the batch, **then** it reports the collision before starting conversion, refuses all competing inputs, and can process independent, valid inputs using existing per-file reporting.

---

### User Story 3 - Record and Use the Character Mapping (Priority: P3)

As a GM, I want to record a character's D&D Beyond ID once and use it through the existing CLI and web conversion workflows.

**Why this priority** — The approved mapping needs to be visible and reusable for future exports.

**Independent Test** — Add a mapping through the existing character roster editing workflow, then submit the same original-named PDF through each conversion surface in a disposable campaign. Verify both report the same character, destination, and refusal when the mapping is removed.

**Acceptance Scenarios**

1. **Given** a character entry with no export ID yet, **when** the GM saves the ID on that character and requests an import, **then** the mapping is persisted and used on subsequent imports.
2. **Given** a campaign whose roster contains both mapped and unmapped characters, **when** the GM imports one export of each, **then** both the CLI and web workflow show which file can be converted and why the other was refused. A player-level ID alone never supplies a character mapping.

---

### Edge Cases

- The filename must end in an underscore followed by a numeric character ID and the PDF extension. An account prefix may contain underscores, spelling differences, and digits. Only the final ID identifies the character.
- A numeric segment found elsewhere in the filename, or even inside the PDF, does not establish attribution. The original export basename is required.
- A character with a manually chosen sheet path keeps that destination. A later change to a character name does not change ownership of the ID.
- A conversion failure leaves the existing sheet and archive intact for that input. A resolved ID does not authorize replacing a different path.
- Campaigns can add IDs as needed. Unmapped entries remain valid roster entries and cannot receive roster-backed imports until the GM maps their IDs.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** — The campaign character roster MUST support an optional D&D Beyond character ID. The GM MUST be able to record or correct it via the existing roster workflow. The ID belongs to the character and MUST have at most one owner in the selected campaign roster.
- **FR-002** — Roster-backed conversion MUST derive the ID from the submitted original D&D Beyond export basename, in the form `<downloader_account>_<numeric_character_id>.pdf`. The downloader prefix MUST have no role in attribution.
- **FR-003** — The importer MUST resolve exactly one campaign character and their declared destination before starting a conversion call for that file. The model's output, player ID fields, and PDF contents MUST have no authority to choose or change the destination. A successful import MUST preserve existing roster-owned output naming and archive placement.
- **FR-004** — A missing or malformed filename ID, missing mapping, or ambiguous mapping MUST produce a per-file diagnostic and refuse conversion before changing sheet or archive files. The diagnostic MUST distinguish a filename problem from a roster mapping problem. The import MUST have no fallback to name matching.
- **FR-005** — For a batch, preflight MUST inspect the entire user-selected set before conversion starts and refuse each input that shares a destination with another input in the same batch. Other eligible inputs MUST remain eligible to proceed under the existing per-file outcome contract. Every selected file MUST have an outcome, and an empty selection MUST start no conversion.
- **FR-006** — The existing CLI and web roster-backed conversion workflows MUST use the same attribution rules and expose equivalent results. In the web workflow, the original filename, errors, and corrective guidance MUST stay reachable with pointer and keyboard at 1280×720 and 1024×600. Acceptance MUST include browser reachability checks and a visual review against shared UI styles under Principle XVI.

### Key Entities

- **Character roster entry** — A GM-authored campaign record that owns the optional D&D Beyond ID and declares the current sheet destination.
- **D&D Beyond export** — A user-selected PDF whose original basename carries the downloader prefix and numeric character ID.
- **Import preflight result** — The selected filename, resolved character and destination when known, or the refusal reason before conversion.
- **Sheet and archive** — The current sheet and its retained prior version, managed under the existing conversion workflow.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — Every valid mapped export in the acceptance fixture reaches its intended sheet when the downloader prefix, roster spelling, or rendered name differs. Zero files are attributed from a generated name.
- **SC-002** — Every renamed, malformed, unmapped, ambiguous, or competing export in the acceptance fixture is diagnosed before conversion, with zero changes to the affected destinations or archives.
- **SC-003** — In a mixed batch, every submitted file receives an outcome and all independent valid conversions preserve their roster destination and existing archive behavior.
- **SC-004** — The CLI and web fixture runs agree on the accepted destination and refusal reason for each tested export. The web tests verify that all tested filename errors and recovery guidance remain reachable at both declared viewport sizes.

## Assumptions

- The GM obtains IDs from original exports and explicitly records them per character. Automatic discovery, fallback and migration for hand-renamed PDFs are outside the feature.
- The feature covers roster-backed conversions that select and update a character sheet. Explicit-output conversion outside roster management is outside this scope and is never an automatic recovery path.
- The existing per-file batch contract is retained. Unrelated valid inputs can proceed after preflight flags unsuitable or conflicting inputs.
- The web acceptance sizes are 1280×720 for the standard desktop and 1024×600 for a reduced window. The existing roster and conversion panels retain their applicable overflow requirements.
