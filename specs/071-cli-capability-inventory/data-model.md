# Phase 1 — Audit records

The snapshot covers one revision. See [the exchange contract](contracts/inventory.md) for the file layout.

| Entity | Identity and relationships | Validation |
| --- | --- | --- |
| Registration | Exact installed name and declared target | Unique name. Classify its role independently of audit scope. |
| Survey entry | Original #769 spelling → registration and operation prefix | Preserve all 38 names. A confirmed rename includes a source. Missing successors need retirement proof or a linked investigation. |
| Operation | Canonical command path including nested subcommands | Belongs to one surveyed scope. Record each runnable stage, including a runnable root. Shared prefixes alone confer no coverage. |
| Choice | Operation plus invocation, positional input or canonical option | Record accepted values, default or absence, requiredness, repetition, aliases and UI constraints. Every runnable operation has an invocation choice. |
| Finding | One verdict embedded in each choice | Validate according to its disposition. Split alternatives with different outcomes into disjoint cases. |
| Observation | Stable evidence identifier within the snapshot | Connect a specific control, selected value, execution and observed result. Reuse only for choices actually exercised. |
| Decision | Source and scope of a human ruling | Explicit list of choice identifiers, named human, date, reason and document. No inferred inheritance. |

## Relationships and change

Only registrations referenced by survey entries receive detailed review. A mapping to a subcommand covers its subtree alone. Account for an unmatched historical name on its survey record without inventing a current registration. Maintain separate totals for registered names, surveyed names, operations and findings. Count aliases once. A command with multiple verdicts shows the breakdown.

Start unproven choices as pending with a linked investigation. Accept direct or parent verification only after reproducing the evidence. A recorded human ruling can establish exemption. Retirement requires an authoritative removal record. When revisiting a revision, recheck affected evidence and revert unsupported claims to pending. Preserve the previous snapshot in Git. A completed issue alone never changes the verdict.

Validate uniqueness, reference resolution, absence of parent cycles, scope boundaries, complete case partitions and outcome-specific fields. Reject malformed records. A real-world missing parent or stale observation is represented by a valid pending finding describing the problem.

## Lifecycle review

Separate uses by workflow under the [GM ruling](spec.md#gm-workflow-ruling). A helper used by both legacy Ensemble and a native workflow has one capability identity with separate use records. Require evidence of current use to recommend a control. Record lifecycle on each operation and override it for individual choices where needed. Review uncertain flows with the GM before proposing UI investment. A successor may cover only some uses. Document the remainder and link unresolved decisions. A deprecated but runnable operation retains its own parity finding. Only confirmed retirement permits a retired verdict.
