# Feature Specification: Managed incremental grounding coverage

**Issues**: #714 and #720

## User stories

1. **P1 — Preflight a managed update.** Given a managed generation, explicit chapter sources and a target branch, a batch operator can see the current and requested coverage of all four documents, the timeline, the full reference tree and the retained run records before drafting. A report identifies absent numbered sources, existing summaries that lack a custody pin, and stale or missing target-branch blobs independently. It states what each model call would receive and which historical checked inputs are eligible for reuse.
2. **P1 — Advance the whole bundle.** Given compatible checked notes for the requested coverage, a batch operator can draft the prose delta, rebuild the timeline and all reference files deterministically, and publish the reviewed bundle in one managed generation. The previous generation remains available.

## Requirements

- Block proposal and review staging when the requested range has any source, branch, or checked-note gap, or unresolved live drift.
- Use the exact selected and inherited source byte identities. An existing numbered file alone grants no custody.
- Reuse historical checked notes locally and register all covered summaries and citation targets with the promoted bundle. Rebuild derived members with zero model calls.
- Extend coverage only on a reviewed managed publication. A prose-only delta that carried files forward must not increase the reported timeline/reference coverage.
- Leave editable-live corrections as their own explicit workflow.

## Success criteria

- A 72-to-79 request with local prose reaching 78 shows missing custody for present but unselected chapters and distinguishes absent numbered files and stale Git blobs.
- An incremental publication through the next chapter activates the new notes in both timeline and references, leaves historical generation bytes intact, and sends no historical summaries or checked notes to either delta model call.
