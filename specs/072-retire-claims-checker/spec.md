# Feature Specification: Retire Pairwise Claims Ontology Checker

**Feature Branch**: `[072-retire-claims-checker]`

**Created**: 2026-12-24

**Status**: Draft

**Input**: User description: "remove the checker per 813"

## Overview

Issue #813 established that the grounding-promotion workflow combined two distinct systems:

1. **The evidence-check notary** (verbatim excerpt review, exact-bytes document sign-off, atomic bundle promotion, and cryptographic review custody), which works and catches real continuity errors.
2. **The pairwise claims ontology checker** (extracting prose into 10-predicate `(subject, predicate, value, time)` tuples, requiring up-front GM mapping ratification, and running pairwise comparisons before promotion), which caught zero mechanical contradictions across 2,864 unique extracted claims and 1,868 approved mappings while generating 967 non-contradiction warnings and 25 of 30 silent `"passed"` reports.

This feature retires the pairwise claims ontology checker—removing its extraction, mapping-ratification, and pairwise-checking surfaces from the active workflow—while preserving the evidence-check notary, existing GM review history, and routine grounding-document promotion.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Promote Reviewed Grounding Bundles Without Claims Ontology Overhead (Priority: P1)

As a GM publishing updated grounding documents (`world_state`, `campaign_state`, `party`, `planning`) after a session, I want to review and sign off on the exact drafts and promote the bundle atomically without running claim-ontology extraction, ratifying claim mappings, or generating a pairwise claim check report.

**Why this priority**: Removing the broken ontology gate from the active promotion path is the core value of this feature—it immediately eliminates the up-front mapping ratification tax and unparseable-scope blocks while keeping routine campaign production available.

**Independent Test**: Can be fully tested by taking a reviewed grounding bundle with signed-off drafts and running dry-run preview and atomic promotion to completion with no claim selection, claim extraction, claim mapping approval, or claim check report present.

**Acceptance Scenarios**:

1. **Given** a campaign with reviewed grounding drafts that pass pointer checks, outline checks, and exact-bytes GM sign-off, **When** the GM previews or runs grounding promotion, **Then** promotion succeeds without requiring any claim selection, claim mapping confirmation, or pairwise claim report.
2. **Given** a campaign with an unsigned or modified grounding draft, **When** the GM attempts to promote the bundle, **Then** promotion is still blocked by the existing exact-bytes sign-off and custody safeguards.
3. **Given** a GM invoking promotion through either the command line or the web interface, **When** they inspect available options and status screens, **Then** no claim-report flags, claim-mapping controls, or pairwise-checker steps appear as required or broken actions.

---

### User Story 2 - Preserve Historical Review Evidence and Prior Sign-Offs Read-Only (Priority: P1)

As a GM with existing campaigns (`Hillsfar`, `ToEE`, `Out of the Abyss`, `Phandalin`, `Storm Giants`) that already contain historical review records, authority ledger entries, and previously promoted grounding bundles, I want upgrading to this version to preserve all prior GM decisions and receipts intact without forcing me to re-approve past chapters or breaking inspection of historical bundles.

**Why this priority**: Issue #813's primary invariant is that a software upgrade must never discard historical GM decisions or require repeating prior intellectual work solely because the representation changed.

**Independent Test**: Can be fully tested against a workspace containing pre-retirement promotion receipts, authority ledger records, historical review histories (including past claim-mapping and finding events), and legacy sign-off contexts—verifying that read-only inspection, history browsing, and subsequent new-chapter promotions succeed without mutating historical files.

**Acceptance Scenarios**:

1. **Given** a workspace containing historical promotion receipts and sign-off records created while the claims checker was active, **When** the GM inspects promotion history, review history, or authority records after the upgrade, **Then** all historical decisions, timestamps, rationales, and provenance digests remain readable and unmodified on disk.
2. **Given** a workspace that still has leftover claim-checker files on disk from prior runs, **When** the GM runs a new grounding update and promotion for the next chapter, **Then** the workflow does not fail on leftover historical files and does not silently rewrite or delete historical records in place.
3. **Given** an operator migrating an existing campaign workspace, **When** they consult the migration documentation, **Then** it clearly states what changed, which workspaces are affected, whether any one-shot cleanup command is required, and how to verify the workspace after upgrading.

---

### User Story 3 - Clean Removal of Retired Claims Checker Surfaces and Documentation (Priority: P2)

As a GM or operator navigating the command hub, web interface, and system documentation, I want all retired claim-ontology commands, web controls, and architecture references removed (or clearly refused with guidance where a retired artifact is invoked) so that no dead commands, orphaned flags, or stale documentation remain.

**Why this priority**: Leaving half-retired commands, UI panels, or architecture references creates operator confusion and violates the project's discoverability, CLI/UI parity, and living-architecture-map standards.

**Independent Test**: Can be fully tested by checking the command discovery listing, web interface navigation/review views, and architecture documentation to confirm no active references to the retired claims checker remain, while all non-claim review workflows (evidence checks, NPC dossier sign-offs, document sign-offs, duplicate-identity reviews) continue to operate identically.

**Acceptance Scenarios**:

1. **Given** an operator running the top-level command discovery help, **When** they inspect available commands, **Then** no retired claim-ontology extraction, import, check, or report commands are advertised.
2. **Given** a GM reviewing grounding drafts or NPC dossiers in the web interface or card review pages, **When** they open active review items, **Then** evidence-check reviews and exact-document sign-offs work cleanly with no dead claim-mapping or claim-finding panels.
3. **Given** an operator reading the system architecture map and grounding-promotion operator docs, **When** they follow the documented workflow, **Then** the docs accurately reflect the post-retirement promotion workflow with no broken links or references to removed subsystems.

---

### Edge Cases

- **Historical sign-off contexts referencing retired claim digests:** How does read-only verification of an already-published historical bundle behave when its recorded sign-off context contains a legacy claim analysis or resolution digest? It MUST remain inspectable as valid historical provenance rather than being rejected as corrupt.
- **Leftover `state/promotion/claims/` or `state/promotion/checks/` directories in existing campaigns:** Existing campaign workspaces will still have these directories on disk; routine operations MUST ignore them safely (never silently deleting them) unless the operator runs an explicit archive/cleanup step.
- **Invoking a removed subcommand or flag:** If an operator or old script passes a retired claim-report flag or invokes a retired claims command, the system MUST fail clearly with a message stating that the pairwise claims checker was retired (per #813) rather than silently ignoring the argument.
- **Active non-claim review workflows:** Evidence checks (`review_claim_against_evidence`), NPC dossier reviews and sign-offs, document sign-offs, authority ledger rulings/notes, pointer checks, and outline checks MUST remain completely intact and unaffected.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST remove the pairwise claims ontology checker—including claim source selection, packet assembly, LLM claim-tuple extraction, claim-candidate import, pairwise claim comparison, and claim check report generation—from the active grounding-promotion workflow.
- **FR-002**: Grounding-bundle preview and atomic promotion MUST succeed using exact-bytes GM document sign-offs, pointer checks, outline checks, and source custody verification without requiring any claim check report or claim-mapping confirmation.
- **FR-003**: Grounding-bundle promotion MUST rely strictly on existing exact-bytes document sign-offs, pointer checks, outline checks, and source custody verification; this feature MUST NOT introduce a replacement automated contradiction checker.
- **FR-004**: System MUST preserve all existing evidence-check review capabilities, NPC dossier review and sign-off workflows, whole-document sign-off custody, and authority ledger ruling/note management without regression.
- **FR-005**: System MUST leave pre-existing historical claim artifacts (`state/promotion/claims/`, `state/promotion/checks/`) and historical claim-mapping/finding review records untouched on disk while keeping historical promotion receipts, sign-offs, and review histories read-only inspectable without running any destructive cleanup or mandatory migration command.
- **FR-006**: System MUST remove retired claims-checker commands, flags, web interface controls, and API endpoints together so CLI and web interface capabilities remain in parity with no orphaned controls or dead options.
- **FR-007**: System MUST refuse any retired claims-checker flag passed to promotion commands with a clear operator-facing error message rather than silently ignoring the flag.
- **FR-008**: System MUST NOT silently modify, upgrade, or delete historical campaign files on disk as a side effect of running routine commands.
- **FR-009**: Feature MUST ship an operator migration document (`migration.md`) describing what was retired, which existing workspaces are affected, what happens to leftover historical artifacts, and how to verify a workspace after upgrading.
- **FR-010**: System MUST update top-level command discovery listings, operator documentation, and the system architecture map in the same feature so no retired claims-checker references or broken links remain.

### Key Entities *(include if feature involves data)*

- **Grounding Bundle**: The four campaign grounding documents (`world_state`, `campaign_state`, `party`, `planning`), timeline, and references promoted atomically as one generation once reviewed and signed off.
- **Document Sign-Off**: The GM's exact-bytes approval of a reviewed grounding document, bound to source custody and required before promotion.
- **Historical Review Record & Promotion Receipt**: Immutable records of past GM rulings, reviews (including historical claim-mapping/finding events), and prior bundle promotions that must remain preserved and inspectable on disk.
- **Retired Claim Artifact**: Pre-existing claim selections, packets, annotations, and check reports stored in historical campaign workspaces from before the checker was retired.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A GM can preview and atomically promote a reviewed grounding bundle in **zero** claim-mapping review steps (down from 100+ claim-mapping confirmations per chapter update).
- **SC-002**: 100% of existing exact-bytes document sign-off, pointer-check, outline-check, and custody-tamper safeguards continue to block invalid or unsigned promotions.
- **SC-003**: 100% of historical promotion receipts and review histories in existing workspaces (`Hillsfar`, `ToEE`, `Out of the Abyss`, `Phandalin`, `Storm Giants`) remain intact on disk with zero silent file modifications after upgrading and running a routine promotion dry-run.
- **SC-004**: Zero retired claims-checker commands, flags, or UI controls remain reachable in the command hub, web interface, or system architecture documentation, and 100% of remaining CLI/UI/architecture guard tests pass.

## Assumptions

- **Single-user system:** Per project doctrine, retired live code paths are removed cleanly rather than maintained behind dual-mode compatibility shims; only immutable historical records on disk require read-only preservation/inspectability.
- **Separate scope for #812 / #814:** Fixing repeat GM questions across general review kinds (`review carry`, #812) and building a cross-campaign historical evidence inventory CLI (#814) are tracked separately unless explicitly pulled into this feature.
- **Authority ledger retained:** `authority.yaml` structured rulings and notes remain in place for GM-authored canon decisions; only the pairwise prose-to-ontology claims checker is retired.
- **UI styling & reachability:** Because this feature removes retired UI panels rather than introducing new UI layouts, remaining review and promotion screens retain their existing shared styling, resizing, and keyboard/pointer reachability.
