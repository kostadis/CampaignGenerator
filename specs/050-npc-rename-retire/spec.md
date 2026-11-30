# Feature Specification: Rename or Retire a Published NPC Dossier with Lineage

**Feature Branch**: `050-npc-rename-retire`

**Created**: 2026-11-30

**Status**: Draft

**Input**: User description: "cg#692 — npc-publish: rename or retire a published NPC dossier while keeping its lineage"

## Problem

A published NPC dossier is identified by a slug derived from its subject's name. When the GM rules that an already-published NPC's canonical spelling changes, publishing the corrected subject creates a dossier under a **new** slug, but nothing retires the **old** one: the old dossier file and its publication-log entry both remain. If the old file was live-patched earlier, its contents no longer match its logged digest, so baseline verification refuses the whole campaign and the remote-destination setup is blocked. The only escape today is to delete the file and edit the log by hand. That breaks the rule against hand-editing published replicas and loses the record of where the dossier came from.

Concrete case: Out of the Abyss (campaigns#846). The GM ruled (P-003, 2026-11-23) that **Khelessa Draga** is canonical, not "Khalessa". The dossier is published as `khalessa-draga` (range ch002-076). Its body was live-patched after publication, so body ≠ log digest.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Rename a published NPC to its ruled canonical spelling (Priority: P1)

The GM has ruled a new canonical spelling for an NPC whose dossier is already published. The GM builds a rename plan naming the old slug and the signed draft for the new subject, reviews it, signs off on the exact draft *and* the rename, and publishes. Afterwards the campaign holds exactly one dossier for that NPC, under the new slug, and its log entry names its predecessor.

**Why this priority**: This is the blocking case. Without it, campaigns#846 cannot designate a publication destination, and every future canonical-spelling ruling on a published NPC produces the same deadlock.

**Independent Test**: In a fixture campaign with a published `khalessa-draga`, run the rename to `khelessa-draga`. Verify one dossier file, one log entry with a predecessor record, a receipt recording the supersession, and that baseline verification passes.

**Acceptance Scenarios**:

1. **Given** a published dossier at the old slug whose bytes match the log, **When** the GM publishes a signed rename plan, **Then** the new dossier is written, the old dossier and its log entry are removed, and the new log entry records the predecessor's slug, published digest, run and range.
2. **Given** a published dossier at the old slug that was live-patched (bytes ≠ log digest) and the plan records those live-patched bytes, **When** the GM publishes, **Then** the rename succeeds and baseline verification passes afterwards.
3. **Given** a rename plan, **When** the old target's bytes no longer match what the plan was built against (neither the logged digest nor the recorded live-patched bytes), **Then** publication is refused and nothing on disk changes.
4. **Given** any step of the rename fails partway, **When** the operation stops, **Then** the operation ends either fully applied or untouched; recovery may complete a started operation (the existing journal recovery rolls forward and never rolls back).

---

### User Story 2 - Rename through the remote-destination publication path (Priority: P1)

The GM publishes from a sparse campaign checkout to a remote publication destination (the #684/#690 path). A rename must work there with the same guarantees.

**Why this priority**: campaigns#846 is published through this path; a local-only rename would not unblock it.

**Independent Test**: Run the rename from a sparse checkout against a destination; verify the destination ends with one dossier and one log entry, and that the destination's baseline check passes.

**Acceptance Scenarios**:

1. **Given** a sparse checkout publishing to a remote destination, **When** a signed rename plan is published, **Then** the destination receives the new dossier, the old dossier's removal and the log change as one all-or-nothing change.
2. **Given** the destination's old dossier differs from the plan's recorded bytes, **When** publishing, **Then** the publication is refused.

---

### User Story 3 - Retire a published dossier with no successor (Priority: P2)

The GM rules that a published dossier should not exist: it duplicates another NPC, or the subject is not an NPC. The GM plans and publishes a retirement. The dossier and its log entry are removed, and a retirement record keeps its lineage.

**Why this priority**: Same failure shape, less frequent, and not blocking a known campaign today.

**Independent Test**: Retire a published fixture dossier; verify the file and log entry are gone, a retirement record exists, and baseline verification passes.

**Acceptance Scenarios**:

1. **Given** a published dossier and a GM-signed retire plan, **When** published, **Then** the dossier and its log entry are removed and the receipt records what was retired (slug, digest, run, range, reason).
2. **Given** a retire plan with no GM signoff covering the retirement, **When** publishing, **Then** it is refused.

---

### Edge Cases

- The new slug is already occupied by a published dossier → refuse (the rename would clobber another NPC).
- The new slug or old slug is owned by an authored file under `docs/npcs/authored/` or by a hand-built dossier → refuse.
- The old slug is not in the publication log (the file was never published by the tool) → refuse; the tool retires only what it published.
- The old and new subjects map to the same slug (a change that does not alter the slug) → refuse as a rename; it is an ordinary republish.
- The GM's signoff covers the draft but not the rename → refuse.
- The old dossier was renamed earlier (it carries its own predecessor) → the new entry's lineage chains back. History is not flattened.
- Old file missing from disk but still present in the log → refuse with a message naming the inconsistency. Do not silently drop the entry.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a rename operation that publishes a signed draft under a new slug and retires a named old slug as a single all-or-nothing transaction.
- **FR-002**: The system MUST provide a retire operation that removes a published dossier and its log entry with no successor.
- **FR-003**: Both operations MUST be built as a reviewable plan first, then published only after the GM's explicit signoff. For a rename, the signoff covers both the exact draft and the rename (old slug → new slug).
- **FR-004**: The plan MUST record the bytes (digest) of the old target it was built against. At publish time the system MUST refuse if the old target's current bytes match neither that record nor the logged published digest.
- **FR-005**: A live-patched old target (bytes ≠ log digest) MUST be accepted only when the plan explicitly records those live-patched bytes.
- **FR-006**: The new log entry and the publish receipt MUST record lineage: the predecessor's slug, published digest, run identifier and chapter range. A retirement MUST record the same plus the GM's stated reason.
- **FR-007**: After a rename or retire, baseline verification MUST pass, and MUST understand the lineage records (it must not report a retired slug as missing).
- **FR-008**: The system MUST refuse if either slug is owned by an authored file or a hand-built dossier, if the new slug is already published, or if the old slug is absent from the publication log.
- **FR-009**: The system MUST never write to `docs/npcs/authored/`.
- **FR-010**: Both operations MUST work through the sparse-checkout / remote-destination publication path with the same refusals and atomicity.
- **FR-011**: Every refusal MUST name its cause and leave all files and logs unchanged.
- **FR-012**: No step of either operation may call a model. Rename and retire are publication bookkeeping.

### Key Entities

- **Rename/Retire Plan**: The GM-reviewable intent. It holds the old slug, the old target's expected bytes, the new slug and signed draft (for a rename), and the reason (for a retire).
- **Lineage Record (`supersedes`)**: Carried on the successor's log entry and on the receipt. It holds the predecessor slug, its published digest, run and range.
- **Retirement Record**: A receipt-level record of a dossier removed with no successor.
- **Publication Log Entry**: The existing per-slug record, extended with optional lineage.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Renaming a published NPC leaves exactly one dossier file and one log entry for that NPC, and the entry names its predecessor.
- **SC-002**: Baseline verification passes on the campaign immediately after a rename or retire, including the campaigns#846 case.
- **SC-003**: Every mismatched-bytes case in the test suite (stale, hand-modified, missing old target) is refused, with zero bytes changed on disk or at the destination.
- **SC-004**: The GM completes a rename without hand-editing any published file or log: zero manual edits required.
- **SC-005**: A fault injected at any step of the transaction ends either fully applied or untouched; recovery may complete a started operation. A fault before the journal is saved leaves the campaign byte-identical to its pre-operation state; a fault after it leaves a pending journal that every other publisher refuses until it is recovered to the committed outcome.

## Assumptions

- The existing exact-draft signoff and authority-apply journal mechanisms are reused and extended. No new approval channel is introduced.
- The GM's spelling ruling has already been recorded (registry/summaries) before the rename. This feature does not decide canonical spelling.
- Retired dossiers are not kept on disk as tombstone files. Lineage lives in log/receipt records only.
- Retiring the last remaining published NPC is refused (an empty publish log is not a baseline); the empty-log rule is unchanged.
- A UI surface is out of scope; CLI (and the existing publication service) only.
- Related: #587, #684, #690.
