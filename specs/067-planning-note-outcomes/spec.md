# Feature Specification: Planning Note Outcomes

**Feature Branch** `codex/516-planning-note-outcomes`

**Created** 2026-12-16

**Status** Draft

**Input** [CampaignGenerator #516](https://github.com/kostadis/CampaignGenerator/issues/516) and the follow-up review of the shipped [GM ruling and authority feature](../035-gm-ruling-authority/spec.md).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See the GM's Intended Plot Order (Priority: P1)

As a GM reviewing a regenerated planning draft, I want Active Plots to follow my approved order of operations for upcoming play so I can use the draft without rearranging it by hand.

**Why this priority** — The top of Active Plots is where the GM looks for what to handle first. The Phandalin chapters 2–57 run exposed the cost of reconciling that list with campaign notes.

**Independent Test** — Generate a plan with two open plots that conflict with recency order and a third plot with no ordering instruction. Inspect the order, its source, and a restricted-audience result.

**Acceptance Scenarios**

1. **Given** an in-scope, reviewed note directs the GM to handle the Neverwinter commission before another open plot that was played more recently, **when** the GM regenerates planning, **then** the commission appears first among those two plots and the draft identifies the decision as planning direction with a source reference.
2. **Given** a reviewed instruction orders only two of several eligible open plots, **when** the plan is regenerated, **then** the two appear in the approved relative order and all other ordering follows the existing newest-activity-first rule wherever the instruction permits.
3. **Given** approved ordering instructions contradict one another or an instruction refers to a plot that cannot be matched to an eligible active plot, **when** the GM runs planning, **then** the GM sees what requires review and the affected instructions have no effect on the order. The draft identifies any fallback order as the regular activity order.
4. **Given** a GM-only ordering instruction, **when** a player or character runs planning with otherwise sufficient reviewed inputs, **then** the instruction, its source, and its ordering effect are absent from their result and diagnostics. Played history is derived from the reviewed record of play.

---

### User Story 2 - See Open Questions and Future Prep in the Draft (Priority: P2)

As a GM, I want unresolved questions and planned scenes to stay visibly labeled in the draft so I can tell what still needs a decision and what I have only prepared.

**Why this priority** — A draft can look complete even when it has dropped an unresolved decision or presented a prepared scene as an event.

**Independent Test** — Select classified notes for an open question, a speculative lead, a future scene, and current planning direction. Generate a draft and compare each applicable item with the reviewed source.

**Acceptance Scenarios**

1. **Given** selected, applicable notes contain an `OPEN` question and a speculative possibility, **when** the GM generates planning, **then** both appear as unresolved material with source references, even if the generated prose omits them or the campaign has no open plot with recent activity.
2. **Given** selected, applicable `PREP` and `OVERLAY` notes, **when** planning is generated, **then** the draft identifies the included material as future prep or current planning direction, and the corresponding events remain absent from its account of played history.
3. **Given** an overlapping `OVERLAY` supersedes a conflicting `PREP` instruction under the existing authority rules, **when** the plan is generated, **then** the draft reflects the applicable direction and the run record retains the provenance of both selected inputs.
4. **Given** the GM reviews a selection containing an explicit file and a scoped glob, **when** planning succeeds, **then** the run records each selected file and its classifications and digest, and excludes files beyond the reviewed selection. Editing a selected file makes the draft stale.

---

### User Story 3 - Notice Prep That May Already Have Played (Priority: P3)

As a GM, I want an early warning when a selected prep note predates the latest included session so I can check whether its proposed scene is still relevant.

**Why this priority** — A warning in run history alone requires the GM to know what to look for after the draft has already been produced.

**Independent Test** — Generate a plan with older, same-session, and future prep, using both chapter and calendar references. Check the warning shown during generation and the saved run record.

**Acceptance Scenarios**

1. **Given** applicable future prep was prepared before or at the latest included chapter, or its declared calendar date is on or before the trusted date of the latest included session, **when** planning starts, **then** the GM sees a warning before synthesis identifying the note, the comparison, and that its events may already have played. The run record retains the warning.
2. **Given** a note is dated after the latest included session, **when** planning starts, **then** that date produces no stale-prep warning.
3. **Given** a calendar-dated note and a latest included session with no trustworthy comparable date, **when** planning starts, **then** the GM sees that the date could not be checked. The note retains its planning classification and the run does not infer that any event occurred.

---

### Edge Cases

- A planning run without a reviewed ordering instruction has the existing activity-based order. Writing a plot name first in ordinary note prose or naming it in a speculative note does not authorize an ordering change.
- Repeated compatible ordering instructions produce one consistent result. Cycles, contradictory directions, and ambiguous plot names require review. Only affected instructions are set aside.
- A retired, withdrawn, out-of-scope, inaccessible, or superseded instruction cannot drive ordering or add visible planning content for that audience.
- If a note has both a chapter reference and a calendar date that give conflicting comparisons, the draft workflow reports that the date needs review and does not silently choose one. A missing or unparseable note date yields an explicit unable-to-check status for affected future material.
- A single stale note can describe several scenes at different stages. The warning applies to the note and the GM decides what has actually played.
- An edit to a selected note or change to reviewed selection membership still makes the previous draft stale before it can be reused as current.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** — Planning MUST apply explicit, applicable, audience-authorized, GM-reviewed ordering instructions to the displayed Active Plots list. Only instructions that identify eligible active plots unambiguously may affect their order. The system MUST preserve the previous recency preference wherever it is compatible with all valid reviewed instructions and provide a source reference for the approved ordering.
- **FR-002** — Planning MUST surface conflicting or unresolvable ordering instructions to the authorized reviewer with enough detail to find and resolve them. It MUST use the regular activity order for affected plots wherever compatible with the remaining valid instructions and identify the fallback when it is used. The synthesis model MUST have no authority to choose between conflicting instructions or create an ordering decision.
- **FR-003** — The planning draft MUST visibly carry each selected and applicable unresolved item as `OPEN`, and visibly distinguish included future `PREP` and current `OVERLAY` directions from played history. These labels and source references MUST survive absent or incomplete generated prose. The existing reviewed authority and supersession rules govern which directions apply. An explicit human decision is required to resolve an open item or turn a planned event into an assertion of played history.
- **FR-004** — Planning MUST warn when a selected, applicable future-planning note is dated on or before the latest included session, using a comparable chapter reference or a trusted calendar date. It MUST distinguish a possible already-played note from one whose date cannot be checked, state the basis for the warning, and retain the warning in the run record. The CLI and graphical generation workflows MUST surface the warning to the authorized GM before synthesis begins.
- **FR-005** — The configured file and scoped-group selection, human review of the resolved selection, six existing authority classifications, and separate player, character, and GM audiences MUST apply throughout generation. Restricted planning results MUST exclude content, ordering effects, source references, and diagnostics derived from inputs outside the target audience.
- **FR-006** — The planning run record MUST continue to list every selected input visible to its audience with its source, applicable authority classification and digest, including inputs displaced by precedence. A selected note edit or change in reviewed selection membership or applicable authority MUST invalidate reuse of the prior draft as current.
- **FR-007** — The output MUST remain a reviewable planning draft. Regeneration MUST preserve authored summaries, notes, and decisions. Changes to established history follow the existing reviewed source-correction workflow. The feature MUST be usable within the existing command-line and graphical planning workflows.

### Key Entities

- **Reviewed plotting instruction** — A GM-authorized direction that identifies the relative order of eligible active plots, the applicable scope and audience, and the source of the decision.
- **Classified planning item** — A selected note or ruling with a source, authority, scope, audience, and digest, including unresolved questions and prospective scenes.
- **Latest included session** — The final session in the requested range, identified by chapter and by a trusted session date when available.
- **Planning draft and run record** — The reviewable plan and its accompanying record of selected material, authority, decisions, and warnings.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — In every approved ordering case in the acceptance fixture, the displayed Active Plots match the GM's instructions across two regenerations. In cases without an applicable instruction, the plot order matches the existing activity order. Every conflict case identifies the affected decision without guessing an order on the GM's behalf.
- **SC-002** — All applicable open questions and speculative items in the fixture are visibly unresolved in the draft. All included prospective items are labeled with their planning status and source, with zero prospective claims presented as played history.
- **SC-003** — All older and same-session prep cases in the fixture show a warning before synthesis and retain it in the run record. Future-dated cases show zero stale-prep warnings, and uncheckable cases are visibly distinguished from comparable dates.
- **SC-004** — Every selected input visible to the fixture's run audience is accounted for with source, classification and digest. Every selected-note edit or selection-membership change in the fixture makes the previous draft stale. Restricted-audience cases show zero GM-only content, provenance, diagnostics or ordering effects.
- **SC-005** — In an end-to-end Phandalin-style review exercise, the GM can identify which plot to handle first, which question remains open, and which prep needs rechecking in under two minutes from the planning result and its displayed warnings, without reconciling the ordering against the source notes by hand.

## Assumptions

- The existing authority feature supplies reviewed selection, provenance, audience grants and source-correction review. These are the starting point for completing #516.
- “Plot order” means ordering eligible entries within Active Plots. Closing or promoting threads and creating an order from narrative inference are outside this feature.
- A reviewed `OVERLAY` can express the GM's order for upcoming play. A `RULED` record used by this workflow follows the existing source-correction requirements when it changes established history.
- Same-chapter and same-date preparation receives the cautious “may already have played” warning. Calendar comparison uses a trusted date for the latest included session. File modification times and inferred dates from prose are outside this policy.
- The acceptance exercise can use a representative Phandalin-style fixture. Editing the live Phandalin campaign, classifying its backlog of notes, and determining whether prepared scenes actually played are outside this feature.
