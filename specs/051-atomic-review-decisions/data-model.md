# Data model and transaction lifecycle

| Entity | Identity and constraints |
| --- | --- |
| Confirmed plan | The plan digest is SHA-256 of canonical `{campaignId, reviewId, packetId, generation, reviewer, cards}`. Rebuild against the stored packet under the write lock. Validate card echoes and bind verdicts, notes, member dispositions and supersessions to the displayed plan. |
| Eligible member | One distinct item with its current item revision, review digest, expected decision revision and action. Explicit refusals, unmarked cards and identical decisions contribute zero writes. |
| Request group | Existing card-aligned group bounded by the configured cap. Retain deterministic request identity, digest, event ordering and receipt shape. A single card may span groups. |
| Decision history and authority | Emit each event once, preserve prior event references, and derive accepted or superseded authority records from the validated decisions. Update the ledger, its tip and audit record together. |
| Authority journal | One unique target per affected path. Before/after digests and staged bytes describe the whole confirmation. Existing journal and review schema versions apply. |

Before preparation, a validation refusal or interruption creates zero authoritative decisions. After durable preparation, recovery owns the operation. Participating readers either see the previous complete state, wait for the writer, receive recovery guidance, or see the completed state. A conflicting target during recovery enters attention-required status; preserve the unexpected bytes and identify the affected transaction. Retrying recovery after completion leaves history unchanged. A validated plan with zero eligible members returns immediately without preparing a journal.
