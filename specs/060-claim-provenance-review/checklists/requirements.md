# Specification Quality Checklist: Provenance-only extraction gate and a reviewer for what notes mean

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-11
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- All three markers resolved by the GM on 2026-12-11 and recorded under `## Clarifications` in the spec: Q1 model reviewer with GM ruling on rejections (FR-010); Q2 status rows and closure tags fail closed without a verdict (FR-017, User Story 3); Q3 prose notes with no verdict stay usable by drafting (FR-016).
- Implementation detail: the spec names the web UI, the command line and a cache identity, as the repo's other specs do, because Principles VI, XI and XII make those user-facing obligations. The one code-level name, the support line's `assertion` field, is confined to Assumptions and deferred to planning.
- SC-001 and SC-002 are measured on a fixed corpus (cached Out of the Abyss ch002–080 output), so they are reproducible without a model.
- Revised 2026-12-11 after an independent plan review. Adopted: campaign-wide verdicts and rulings keyed by evidence identity (FR-013, FR-015, SC-009); status-bearing notes are held in place rather than excluded (FR-017, SC-008); view digest and staleness (FR-023, SC-010); adoption at first run (FR-024); evaluation eligibility (FR-025); refuse on unreadable state (FR-026); queue size measured (SC-011). The GM's post-review decisions (spike for rulings storage, disputed-only label review, reviewer's own config) are under Clarifications. All items still pass; the rulings vehicle is a plan-level choice pending the spike, not a spec gap.
