# Research

## Authority and storage

**Decision** Use immutable YAML record generations, separate Markdown for exact prose, and one small authority manifest. Bind each generation to its record, prose and source digests. Treat the active manifest as the sole publication point.

**Rationale** Per-record files support readable review and version history, and separate binary reads and writes preserve prose bytes. A complete generation can be backed up with its provenance and restored independently of derived data. A same-filesystem manifest replacement lets a reader see either complete generation. Sync the staged files and directories before publication, then sync the manifest directory. Revalidate and publish under one campaign-scoped writer lock. Readers pin the selected generation and its verification manifest for the whole operation.

| Approach | Replay and history | Backup and recovery |
| --- | --- | --- |
| Immutable versioned YAML files and Markdown blobs | Replay from one declared generation. Review individual changes and verify exact prose by digest. | Back up generation, manifest and referenced evidence together. Restore the previous selector and retain the candidate. |
| Mutable files with in-place edits | Readable diffs, but replay needs additional history for each contributing file. | A crash can expose a mixed set. A recovery journal adds another ordering contract. |
| One authoritative serialized snapshot file | One atomic output and straightforward restore. Embedding exact prose needs care. Diffs and merges span the full snapshot. | Easy whole-file backup, with coarse-grained review and recovery. |
| Transactional database | Transactions and query indexes can help derived retrieval. A database as sole authority would require changing the constitution. | Backup and replay depend on the database format if it owns truth. An optional derived index is recoverable from the declared disk generation. |

**Capacity assumption** Ch. 62 is small enough to write complete generations during rehearsal. Measure storage and timing during the fixture work before changing granularity.

## Identity and source custody

**Decision** Preserve explicit authored IDs where unique and keep an accepted mapping for legacy inputs that need durable identity. Derive preview keys from the frozen selection and observed content only for repeatable review.

**Rationale** A locator or hash can prove which input was examined. Neither can establish whether a renamed or moved observation is the same story record. Preserve competing inputs and require an explicit GM decision for uncertain matches.

**Alternatives considered** Matching by title or similarity could silently reinterpret scope or attribution. Auto-merging identical text could collapse independent approvals. An approved mapping survives display edits and records the evidence behind the identity.

## Comparison to #659 and the replay

**Decision** Keep #659's read-only inventory and diagnostics compatible with legacy sources. Reuse its provenance contract, and bind any future derived index to the selected authority generation and digest. Implement a small disposable rebuild that reads only the canonical candidate. Independently import the before and accepted Ch. 62 snapshots and compare their views to #678's expected observations.

**Rationale** This keeps the existing read-only foundation contract intact. The rebuild must prove that the records carry enough information without reading expected edit recipes or a previously generated view. Preparation of fixture inputs may use the pinned archival changes. The engine receives the legacy observations and approved dependencies, and the tests compare outputs separately.

**Alternatives considered** Making a second graph write path would introduce a competing authority. Passing expected replacements as commands, as the #678 fixture did to rehearse the old process, would avoid the question that #679 needs to answer.

## Cutover and recovery

**Decision** Exercise activation and rollback only on disposable data. Publish complete candidate records first, then switch the selector using the expected active revision. If staging fails, the previous generation remains active. If publication has completed, verify the new generation and its referenced files. A corrupt manifest fails closed and points to explicit recovery.

**Rationale** This proves the behavior of readers that use the selector. Legacy skill writers and readers do not consult it. Production cutover must quiesce those writers and coordinate the consumer switch in #682. A rollback keeps the superseded generation and approved changes available for an explicit recovery decision.

**Alternatives considered** Automatically falling back to legacy sources can conceal corruption and introduce split authority. Deleting a candidate on rollback would lose later approvals. Keep manual recovery and its verification visible.
