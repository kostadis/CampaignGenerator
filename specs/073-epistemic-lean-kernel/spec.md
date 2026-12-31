# Feature Specification: Epistemic Continuity Ledger Foundation & Tamper-Evident Verification

**Feature Branch**: `073-epistemic-lean-kernel`

**Created**: 2026-12-26

**Status**: Draft

**Input**: User description: "Sub-issue #825 (parent #824): closed-schema epistemic continuity ledger initialization, deterministic chapter event approval, and tamper-evident consistency verification (`init`, `approve`, `check`) for tracking who knows what, who was lied to, and faction knowledge across campaign chapters."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Initialize Closed Epistemic Ledger From Campaign Canon (Priority: P1)

As a Game Master (GM) running a multi-faction intrigue campaign, I want to initialize an advisory epistemic ledger from my campaign's existing canonical entity registry and a small curated list of plot secrets so that every tracked character, faction, and secret belongs to a fixed, closed vocabulary before any chapter events are recorded.

**Why this priority**: Without a closed, authoritative vocabulary and verified baseline rules, downstream chapter records could introduce ad-hoc names or softened status labels that silently defeat continuity checking.

**Independent Test**: Can be fully tested on a campaign directory containing an entity registry and a curated secrets file by running ledger initialization and confirming that the closed vocabulary, baseline rules, and tamper-evident lock record are created and pass baseline verification with zero chapters approved.

**Acceptance Scenarios**:

1. **Given** a campaign directory with a valid entity registry and a curated secrets definition file, **When** the GM initializes the epistemic ledger, **Then** the system generates the closed character, faction, and secret vocabulary, verifies the baseline rule invariants, and records cryptographic integrity locks for the base ledger files.
2. **Given** a campaign directory without a secrets definition file, **When** the GM initializes the epistemic ledger, **Then** the system scaffolds an empty, documented secrets definition file and verifies a clean baseline ledger without modifying any promotion, review, or grounding files.
3. **Given** a secrets definition file referencing an initial knower that does not exist in the campaign entity registry, **When** the GM initializes or refreshes the epistemic ledger, **Then** the system refuses with a clear diagnostic naming the unknown character rather than inventing a new character entry.

---

### User Story 2 - Validate and Approve Chapter Epistemic Events Into Locked History (Priority: P2)

As a GM reviewing a chapter's epistemic events (`discovered`, `revealed`, `deceived`, `speakWithDead`, `died`), I want to validate candidate events against all locked prior chapters and explicitly approve the chapter so that valid knowledge transitions become immutable canon while impossible transitions are rejected with exact scene diagnostics.

**Why this priority**: Chapter-by-chapter approval with strict rule checking and immutability is the core human checkpoint that prevents both silent continuity errors and retroactive rewriting of earlier chapters.

**Independent Test**: Can be fully tested by placing a structured chapter event file into an initialized ledger, running chapter approval, verifying that valid events lock cleanly, and confirming that invalid events (such as a character revealing a secret they never learned or speaking normally while dead) are rejected without updating the lock record.

**Acceptance Scenarios**:

1. **Given** an initialized ledger and a candidate chapter event record whose events obey all epistemic and mortality rules, **When** the GM approves that chapter, **Then** the system verifies all prior locks, validates the chapter events, and adds the approved chapter's cryptographic digest to the lock record.
2. **Given** a candidate chapter event record containing multiple rule violations (e.g., an unlearned secret revelation and speaking with a living character as if dead), **When** the GM runs validation or approval for that chapter, **Then** the system refuses approval and reports every violation in that chapter with its scene citation rather than stopping at only the first error.
3. **Given** a candidate chapter event record referencing an unrecognized character, secret, or event type outside the closed vocabulary, **When** the GM attempts to approve that chapter, **Then** the system rejects the record before verification and lists every out-of-vocabulary reference.

---

### User Story 3 - Audit Full Campaign Epistemic Integrity and Detect Tampering (Priority: P3)

As a GM returning to a campaign across sessions, I want to run a single integrity and continuity check over the entire epistemic ledger—and safely re-sync the vocabulary when I intentionally add a new secret—so that accidental edits to locked history or rule files are caught immediately.

**Why this priority**: Long-running trials across dozens of sessions only remain trustworthy if any silent modification to past chapters or rules is surfaced deterministically.

**Independent Test**: Can be fully tested by approving two chapters, modifying a single byte in an approved chapter or rule file, running the ledger check, and confirming that the check fails naming the tampered file.

**Acceptance Scenarios**:

1. **Given** an epistemic ledger with one or more approved chapters, **When** the GM runs the ledger check and no locked files have changed, **Then** the system confirms all integrity locks match and the entire approved event history is consistent.
2. **Given** an epistemic ledger where an approved chapter record or frozen rule file was edited on disk after approval, **When** the GM runs the ledger check or attempts to approve a new chapter, **Then** the system fails immediately and identifies the tampered or missing locked file.
3. **Given** an epistemic ledger with approved chapters where the GM intentionally adds a new secret to the curated secrets file, **When** the GM explicitly re-initializes/syncs the closed vocabulary, **Then** the system updates the vocabulary lock while preserving and re-verifying all previously locked chapter histories.

---

### Edge Cases

- **Out-of-order or gap chapters**: Approving Chapter 19 after Chapter 17 when Chapter 18 had zero epistemic events (or is absent) MUST succeed in chronological chapter-number order, while attempting to insert an earlier chapter number before an already-locked later chapter MUST require explicit re-verification of all subsequent locked chapters (refusing if the inserted chapter invalidates a later locked chapter).
- **Secrets forbidding direct discovery**: When a secret is configured with direct discovery disabled (e.g., knowledge obtainable only from an interrogation or corpse), any `discovered` event for that secret MUST be rejected even if the actor is alive; only causal propagation (`revealed` or `speakWithDead` from an existing knower) or initial-knower configuration is permitted.
- **Deception vs. true knowledge**: Recording a `deceived` event (speaker gives listener a cover story about a secret) MUST record the false belief and its source without granting the listener true `knows` status, so the deceived listener still cannot `reveal` the true secret downstream.
- **Missing external verification toolchain**: If the required formal verification toolchain is not installed on the host, `init`, `approve`, and `check` MUST fail fast with a clear, actionable installation message rather than silently skipping verification.
- **Advisory isolation**: Running `init`, `approve`, or `check` (or deleting the epistemic ledger folder entirely) MUST NOT alter or block grounding promotion, review sign-offs, or delta runs.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST provide an advisory epistemic ledger workflow (`init`, `approve`, `check`) scoped entirely to a dedicated `docs/epistemic/` directory inside a campaign workspace, with zero coupling to or blocking of `promotion`, `review`, or `delta` pipelines.
- **FR-002**: System MUST build the closed `Actor` and `Faction` vocabularies deterministically from the campaign's `docs/entity_registry.yaml` (mapping each actor to their declared faction memberships, if any) and the closed `Secret` vocabulary from `docs/epistemic/secrets.yaml`, permitting zero open-string identifiers in state-transition rules.
- **FR-003**: System MUST validate `docs/epistemic/secrets.yaml` entries (`id`, `summary`, `initial_knowers`, `allow_direct_discovery`, optional `tags`), refusing unknown `initial_knowers` or duplicate secret IDs with explicit diagnostics.
- **FR-004**: System MUST enforce five pure-epistemic event types with scene citations—`discovered`, `revealed`, `deceived`, `speakWithDead`, and `died`—requiring no spatial location or travel events:
  - `died(actor)`: requires `actor` is currently alive; marks `actor` dead permanently.
  - `discovered(actor, secret)`: requires `actor` is alive and `secret` permits direct discovery; grants `knows(actor, secret)` with chapter/scene provenance.
  - `revealed(speaker, listener, secret)`: requires `speaker` is alive, `listener` is alive, and `knows(speaker, secret)` holds; grants `knows(listener, secret)` with chapter/scene/speaker provenance.
  - `deceived(speaker, listener, secret, claim)`: requires `speaker` is alive and `listener` is alive; records `deceived(listener, secret, speaker, claim)` without granting `knows(listener, secret)`.
  - `speakWithDead(caster, corpse, secret)`: requires `caster` is alive, `corpse` is dead, and `knows(corpse, secret)` holds; grants `knows(caster, secret)` with chapter/scene/corpse provenance.
- **FR-005**: System MUST bundle machine-checked rule-engine safety proofs verifying across all arbitrary event histories that death is irreversible, `revealed` cannot succeed without speaker knowledge, `speakWithDead` cannot succeed on a living actor or non-knower corpse, and secrets with `allow_direct_discovery: false` cannot be acquired via `discovered`.
- **FR-006**: System MUST accept chapter candidate events in a strict, schema-validated structured file (`docs/epistemic/chapters/chNNN.json`) and deterministically generate the formal chapter module without hand-authored or model-authored formal syntax.
- **FR-007**: System MUST provide non-short-circuiting chapter diagnostics so that validating or attempting to approve a chapter with multiple rule violations reports every violation and its scene citation in one run.
- **FR-008**: System MUST maintain a cryptographic lock file (`docs/epistemic/locks.json`) pinning SHA-256 digests of the generated vocabulary, rule definitions, safety proofs, and every GM-approved chapter module, refusing `check` or `approve` whenever any locked file is missing or modified.
- **FR-009**: System MUST allow intentional vocabulary growth (e.g., adding a new secret to `secrets.yaml` or syncing newly registered entities from `entity_registry.yaml`) via an explicit re-init/sync action that re-verifies all existing locked chapters before updating the vocabulary lock.
- **FR-010**: System MUST expose all `epistemic` commands through the top-level `cg` CLI discovery hub with consistent `--campaign-dir`, `--config`, and `--json` flags and update the architecture map (`docs/core/architecture.md`).
- **FR-011**: System MUST ship as a CLI-only workflow for the 1-week live trial per explicit GM ruling under Constitution Principle XI (no FastAPI routes or Vue UI components in `#824` / `#825`–`#827`), with the exemption recorded in `plan.md` and any CLI/UI parity or capability-inventory registries kept consistent.

### Key Entities

- **Tracked Actor**: A canonical character imported from the campaign's entity registry, carrying a life state (`alive` or `dead`) and zero or more faction memberships.
- **Faction**: A canonical group imported from the campaign's entity registry to roll up member knowledge and information asymmetries.
- **Plot Secret**: A GM-curated discrete fact (`id`, `summary`, `initial_knowers`, `allow_direct_discovery`, optional `tags`) whose propagation across actors is formally tracked.
- **Cited Epistemic Event**: An atomic, chapter- and scene-cited transition (`discovered`, `revealed`, `deceived`, `speakWithDead`, or `died`) stored in structured form per chapter.
- **Integrity Lock Record**: The persisted map of relative file paths to SHA-256 digests guarding the frozen rules, vocabulary, and approved chapter histories against silent modification.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Initializing and verifying an epistemic ledger on a campaign with up to 600 registered entities and 30 secrets completes in under 15 seconds on a single developer workstation.
- **SC-002**: Full continuity and tamper verification (`check`) across 20 approved chapters (up to 300 cumulative epistemic events) completes in under 5 seconds.
- **SC-003**: 100% of out-of-vocabulary references, tampered locked files, and rule violations (dead actors acting, unlearned secret revelations, unauthorized direct discoveries, invalid `speakWithDead` targets) are deterministically rejected with exact file or scene diagnostics and zero false positives on valid histories.
- **SC-004**: Deleting `docs/epistemic/` leaves 100% of existing campaign grounding, review, promotion, and delta workflows unaffected.

## Assumptions

- The host environment running `epistemic init`, `approve`, and `check` has the Lean 4 (`lean` / `lake`) toolchain installed on `PATH` or under `~/.elan/bin` (installed during research prototyping).
- `docs/entity_registry.yaml` is already present in target trial campaigns (such as *Phandalin*) and serves as the single authority for canonical entity IDs and faction memberships; entities without faction tags simply belong to no faction.
- LLM-assisted chapter extraction (`extract`, #826) and interactive prep queries (`query`, #827) are delivered in the subsequent sibling sub-issues on top of this verified kernel and lock foundation.
