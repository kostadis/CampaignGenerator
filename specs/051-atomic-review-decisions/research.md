# Research decisions

## One journal per confirmation

**Decision.** Replan under the existing campaign authority lock and prepare all eligible changes together in one recoverable transaction. The current card apply loop delegates separate writes for groups of up to the configured cap. The existing partial-save test demonstrates the resulting committed prefix.

**Rationale.** A lock across that loop would serialize competing writers but still leave the first transaction committed if the process stopped before the second. One journal gives recovery the full set of intended changes. Existing recovery checks every target against its before/after digests and rolls forward. Unexpected bytes require operator attention.

**Alternative considered.** Undoing completed batches would require reversing visible history and accepted authority records. The existing journal already supports the required forward recovery.

## Preserve groups while preparing the entire write

**Decision.** Keep card ordering, per-group request IDs and the shape of existing receipts. Assemble unique event and receipt targets per group, aggregate authority changes and emit shared ledger, tip and audit targets once. The journal rejects duplicate target paths. Build lookup maps for active revisions, prior decision events and authority references from a single history read.

**Alternative considered.** One unbounded public decision request would change the existing batch contract. Independent delegated operations and their authorization checks can continue to use their current limits.

## Reconfirmation and recovery

**Decision.** Recompute the confirmation digest from the target identity (including review, packet and generation), the current decision plan and the reviewer. A preview issued before this binding was added requires a fresh confirmation. An unrelated edit that leaves the plan valid survives in the resulting ledger. A lost success response can safely lead to a changed-plan refusal on replay; a fresh preview shows identical decisions as no-ops. Requests already recorded by older partial saves remain history. Include the transaction ID in recovery guidance after preparation.

**Evidence.** The current decision store journals event files, a ledger replacement, an audit record, a tip and a request receipt. The shared review reader checks for pending authority work. The existing NPC sign-off check also reads draft dependencies; preserve its freshness checks as close to preparation as possible. The campaign lock serializes participating writers. Out-of-band filesystem edits still rely on custody and recovery conflict checks.
