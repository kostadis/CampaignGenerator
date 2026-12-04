# NPC publication preflight

## User Story 1 — Inspect and sign the final NPC dossier

A GM can identify required source files missing or different on the designated
branch, and detect a stale composition, before approving an NPC dossier. After
repairing a draft, the GM receives a mechanically verified composition of that
draft. An unchanged member's decision can carry into the refreshed review.

## Requirements

- FR-001 Provide a read-only report of destination source and composition
  mismatches. Enforce the same eligibility checks when publishing.
- FR-002 Review handoff composes the final repaired draft, verifies its source
  support and binds the decision to the draft, composition, sources and target.
- FR-003 Quote assembly preserves a verbatim quote with a separate attribution
  line. Verification detects attribution lines without a quote.

## Success Criteria

- SC-001 A missing numbered source blocks preview before a confirmation digest
  is issued.
- SC-002 Fixing one verified final dossier keeps another dossier's unchanged
  approval eligible.
- SC-003 A quote with an external attribution passes through assembly,
  verification, composition and publication preview intact.
