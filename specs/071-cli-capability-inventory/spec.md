# Feature Specification: CLI capability inventory and UI coverage

**Feature Branch**: `codex/803-cli-capability-inventory`
**Created**: 2026-12-21
**Status**: Draft
**Input**: [#803](https://github.com/kostadis/CampaignGenerator/issues/803) under [#769](https://github.com/kostadis/CampaignGenerator/issues/769), following the [approved parity plan](../070-cli-ui-parity/plan.md).

## GM workflow ruling

On 2026-12-21 the GM confirmed that **Summary Native and Grounding Native are the only current summary and grounding workflows**. Treat other end-to-end paths for those tasks, including legacy Ensemble, as deprecated. Direct new UI work to the native workflows. Keep shared tools in scope where they support an active use. Audit installed legacy choices for transparency, with any unresolved gaps routed to retirement or replacement review. This ruling authorizes neither deletion nor a new parity exemption.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reconcile the survey with today's commands (Priority: P1)

As a maintainer, I want to find any surveyed command by its old or current name and see which installed commands the survey missed. This lets me distinguish a rename from a missing feature.

**Why this priority**: A misleading count sends the GM to review the wrong work.

**Independent Test**: Compare the inventory with the original survey and the installed command list at the recorded revision. Look up the wiring migration under both names.

**Acceptance Scenarios**:

1. **Given** the 38 survey names, **when** a reviewer searches for `migrate_wiring` or `migrate wiring`, **then** both lead to one operation under `migrate`, without claiming coverage of any sibling operation.
2. **Given** a registered command outside the survey, **when** the reviewer reconciles the two lists, **then** it appears separately with its role and review scope, without a presumed exemption or coverage claim.
3. **Given** a survey name with no confirmed successor, **when** registrations are compared, **then** its history remains visible with retirement evidence or a linked investigation.

### User Story 2 - Verify what a GM can actually run (Priority: P1)

As a GM, I want to know which choices I can make from the web application, how to reach them and where to see the outcome.

**Why this priority**: A visible action may silently force an expensive rerun or omit choices that matter to the GM.

**Independent Test**: Follow the recorded instructions for Players and Settings → Migrate Wiring using disposable examples. Compare a non-default input and its result with the command-line behavior.

**Acceptance Scenarios**:

1. **Given** Players can check a roster, **when** the reviewer inspects campaign selection, repeatable style directories and transcript selection, **then** each choice has its own evidence or gap, even when both interfaces share the same check.
2. **Given** the migration form, **when** the reviewer checks source, target and force, **then** each supported choice can be followed through execution to the visible outcome. A fixed value leaves that choice pending.
3. **Given** Regenerate invokes `sd_corrections apply`, **when** the reviewer examines import and check, **then** neither inherits apply's evidence.
4. **Given** a command listed in the Command reference or an operation reachable only behind the scenes, **when** the GM cannot invoke it from an accessible control, **then** the inventory identifies the missing step and its follow-up.

### User Story 3 - Separate approved decisions from unfinished work (Priority: P2)

As a GM reviewing the backlog, I want to see why a choice is deliberately command-line only, available through another workflow or still awaiting work.

**Why this priority**: Reviewers need to preserve prior rulings and avoid redundant feature requests.

**Independent Test**: Review a Kanka exemption, a library operation, a source ingestion operation and a request to merge saved extractions.

**Acceptance Scenarios**:

1. **Given** a scoped ruling, **when** the reviewer inspects a covered operation, **then** the decision, GM, date, reason and source are visible. Adjacent operations outside its scope require separate evidence.
2. **Given** a workflow that always extracts before merging, **when** the GM asks to merge saved input alone, **then** that standalone operation remains a linked gap even if full generation works.
3. **Given** an open issue for Event Spine, **when** the reviewer checks recent events, **then** only demonstrated choices count as verified. The issue identifies remaining work.
4. **Given** a workflow described as legacy but still runnable, **when** a reviewer considers new controls, **then** the GM sees its possible replacement, any unique remaining use and the decision needed before investing in UI. A deprecated flag alone does not retire its command.
5. **Given** a legacy grounding flow and a helper also used by a native workflow, **when** the GM reviews priorities, **then** the old flow appears under deprecation, the shared use remains eligible for current UI work and the native successor is named without assuming feature equivalence.

### Edge Cases

- Two spellings for one choice share a record. Identical flag names on different operations retain independent evidence.
- A hidden, disabled or ignored control cannot prove reachability. Record any prerequisites that enable it.
- A missing or circular parent reference, stale proof or conflicting decision leaves the affected choice pending with a reason and follow-up.
- When an operation requires credentials, a live write or paid processing, use a safe demonstration or existing test evidence. Record an unresolved gap if neither is available.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** The inventory MUST be machine-readable and reviewable by a person. Identify the reviewed revision, original survey names, current registrations and their relationships. Account for discovery tools and service launchers separately from GM workflows.
- **FR-002** For every surveyed operation, the inventory MUST identify its subcommands, selectable inputs, positional arguments, flags, defaults and supported alternatives, including repeated values and standalone actions. Identify any forced or unavailable choices.
- **FR-003** Each audited choice MUST have one disposition at the reviewed revision. Allowed outcomes are verified directly, verified through a parent, explicitly exempt, retired with evidence or pending with a linked issue. Show mixed outcomes within a command. Keep registrations outside the survey separately identifiable.
- **FR-004** Every verified choice MUST cite reproducible evidence identifying the screen, control, prerequisites, selected input, how the underlying operation receives it and where the GM sees the result. Include a non-default demonstration where a choice exists. A shared operation qualifies under the same standard.
- **FR-005** The audit MUST cover Players checks and Settings → Migrate Wiring as described in Story 2. Record command discovery separately from invocation.
- **FR-006** Verify the seven proposed parent relationships in [plan 070](../070-cli-ui-parity/plan.md#audit-baseline) individually. For `ensemble`, `ensemble_extract`, `ensemble_merge`, `extract_facts`, `synthesise_facts`, `split_chapters` and `event_spine`, the reviewer MUST establish equivalent inputs, independent execution where offered, side effects and results, or identify the precise gap.
- **FR-007** Exemptions MUST cite the deciding human, date, rationale, affected operations and source. Preserve [plan 070](../070-cli-ui-parity/plan.md#constitution-check) for `configure_mcp`, `configure_openclaw_mcp`, `apply_ingest_manifest`, `normalize_bible_headings`, `calibrate_embed`, `kanka_push` and `kanka_sync`. Apply [plan 044](../044-library-passage-search/plan.md#constitution-check) separately to its library scope. Never extend a ruling by association.
- **FR-008** Each pending item MUST describe the missing choice or proof and link to the relevant work under #769 or another matching issue. Reuse existing issues where possible. A link alone cannot establish coverage.
- **FR-009** Reviewers MUST be able to group findings by command, disposition and follow-up, reconcile totals without double-counting aliases, and distinguish surveyed names from individual choices. Reading the inventory MUST require no live campaign actions or secrets.
- **FR-010** Reviewers MUST distinguish current, uncertain, deprecated and retired workflows independently of UI coverage. Record supporting evidence, any known successor, remaining uses and a linked decision for unresolved or deprecated cases before recommending new UI. Deprecation alone grants no exemption.

### Key Entities *(include if feature involves data)*

- **Survey entry** — historical name, current identity and evidence of any change.
- **Capability** — independently usable operation or choice, its parent command, accepted inputs and default behavior.
- **Finding** — disposition at a revision, supported by a reproducible observation, scoped ruling, retirement record or linked gap.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** All 38 original names are accounted for exactly once. Every current registration can be located in the reconciliation, including all entries outside the survey.
- **SC-002** A second reviewer can reproduce the recorded Players and wiring findings without consulting the author and can distinguish a fixed choice from a selectable one in both workflows.
- **SC-003** All seven parent claims have an individual verdict. Zero standalone actions receive credit solely because a larger workflow runs them.
- **SC-004** All seven approved exemptions and the separate library decision are traceable to their original scope. Every pending choice has a specific reason and linked owner issue.
- **SC-005** A GM can locate the evidence, decision or next issue for a roster check, a saved-input merge and a Kanka push within two minutes per lookup.
- **SC-006** Every flagged lifecycle question is traceable to evidence and a decision or follow-up. Zero runnable flows count as retired solely because they are labeled legacy.
- **SC-007** Zero legacy-only summary or grounding workflows are recommended for new UI. Every shared capability recommended for UI work has evidence of current use.

## Assumptions

- The original survey defines the detailed audit. At revision `8f8b364`, 37 names match directly and one maps to wiring migration. The other 43 of 81 registrations require identification only. Counts change with the reviewed revision.
- This feature delivers the inventory and audit findings. Changes to GM workflows belong to #804–#809. Automated enforcement belongs to #810. No new runtime command, dashboard or exemption is assumed.
- The audit uses the existing [constitution](../../.specify/memory/constitution.md), published GM decisions and available checks. Evidence must avoid private campaign content.
