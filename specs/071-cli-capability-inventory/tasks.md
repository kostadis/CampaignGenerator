# Tasks: CLI capability inventory and UI coverage

[Spec](spec.md) · [Plan](plan.md) · [Research](research.md) · [Data model](data-model.md) · [Contract](contracts/inventory.md) · [Quickstart](quickstart.md)

## Format and path conventions

Paths start at the repository root. Each numbered item has one owner. [P] identifies independent work within a named pair below. Use the plan's offline contract checks and the spec's acceptance scenarios. No production changes, live writes, new exemptions, workflow removal or ongoing drift enforcement (#810).

## Phase 1: Setup

- [X] T001 Confirm the audit revision 8f8b3643c20a23c5826f8d581ba9238143bb8916 and Python 3.11+ test environment using specs/071-cli-capability-inventory/quickstart.md. Compare the 38 original #769 names with specs/070-cli-ui-parity/plan.md before using that list.
- [X] T002 [P] Create docs/cli/capability-inventory.md with the review revision, survey URL, explicit detailed scope and separate headings for current UI gaps and lifecycle decisions.
- [X] T003 [P] Create docs/cli/capability-inventory.json with version 1, full revision, survey URL and the six collections from specs/071-cli-capability-inventory/contracts/inventory.md.

## Phase 2: Foundational prerequisites

- [X] T004 Implement the offline reader and minimal valid fixture in tests/test_cli_capability_inventory.py. Reject duplicate JSON keys, unsupported versions, malformed revisions, missing collections and duplicate identifiers. Keep fixtures independent of installed commands.
- [X] T005 Define canonical path, invocation, option and case ID conventions in docs/cli/capability-inventory.md. Explain independent counts for registrations, survey names, actions and choices, and the difference between lifecycle and parity (FR-003, FR-009, FR-010).

Checkpoint — confirm the draft structure against the GM ruling in spec.md. Preserve human control over exemptions and retirement.

## Phase 3: User Story 1 — Reconcile the survey (P1, MVP)

**Goal** — Find each historical name and identify registrations beyond the survey.

**Independent test** — Run quickstart §1–2. Confirm 38 survey entries, 81 registrations, 43 outside and one wiring operation accessible by either spelling. No sibling migration inherits coverage.

- [X] T006 [P] [US1] Add the independent #769 name set and reconciliation cases in tests/test_cli_capability_inventory.py. Cover duplicate aliases, incorrect sibling scope and absent successors requiring retirement evidence or a pending investigation (FR-001, SC-001).
- [X] T007 [P] [US1] Populate docs/cli/capability-inventory.json from the pinned pyproject.toml registrations. Record names, exact targets, roles and scopes. Distinguish cg, four services, the 5etools launcher and configuration tools using pipelines/cli.py (FR-001).
- [X] T008 [US1] Map the 37 direct names and migrate_wiring to migrate wiring in docs/cli/capability-inventory.json with source references to server/migrate_cli.py. Mark migrate partial and leave four siblings outside (FR-001, SC-001).
- [X] T009 [US1] Document both wiring lookups, 80 hub children versus 81 registrations, and a reproducible outside-survey listing in docs/cli/capability-inventory.md. Verify totals against the pinned revision and label this increment reconciliation only (FR-009, SC-001).

## Phase 4: User Story 2 — Verify GM invocation (P1)

**Goal** — Distinguish a real selectable operation from a mention, fixed default or inaccessible route.

**Independent test** — A second reviewer follows the Players and wiring observations with synthetic inputs. They can reproduce each verified result and identify missing choices without consulting the author.

- [X] T010 [US2] Triage all 38 mapped scopes in docs/cli/capability-inventory.json before enumerating options. Identify runnable operations from their definitions and record lifecycle, evidence, successors, remaining uses and linked decisions. For summary and grounding only Summary Native and Grounding Native are current. Separate shared uses from legacy-only paths. Route deprecated gaps to retirement review without dropping them from the audit (FR-010, SC-006, SC-007).
- [X] T011 [P] [US2] Add choice and observation validation to tests/test_cli_capability_inventory.py. Reject dangling references, overlapping cases, duplicate aliases within an operation, absent invocation choices, missing non-default proof and unsupported direct verdicts. Include a forced flag and an unsubmitted form (FR-002, FR-003, FR-004).
- [X] T012 [P] [US2] Prepare the safe reproduction instructions in docs/cli/capability-inventory.md using frontend/e2e/ui-audit-workflows.spec.ts and tests/test_wiring_migration_route.py. Specify synthetic values, interception before submission and visible success and error output (SC-002).
- [X] T013 [US2] Audit players check in docs/cli/capability-inventory.json. Trace PlayersEditor.vue through server/routers/players_routes.py to pipelines/workspace/players.py. Record invocation, campaign selection, repeated style directories and transcript separately. Link missing controls to #769 unless a closer issue exists (FR-004, FR-005).
- [X] T014 [US2] Audit migrate wiring in docs/cli/capability-inventory.json using frontend/src/views/Settings.vue and server/routers/config_routes.py. Exercise source, optional target and overwrite both ways with mocked responses. Capture forwarding and displayed results or record gaps. Never migrate real files (FR-004, FR-005).
- [X] T015 [US2] Expand the triaged operations into individual choices in docs/cli/capability-inventory.json from pinned definitions, including nested parsers and shared defaults. Record positional arguments, aliases, requiredness, repeatability, domains, disjoint alternatives, forced values and one invocation per runnable action. Preserve option-specific exceptions such as deprecated --aliases (#768). Verify every entry against its definition, including legacy choices, without proposing legacy-only controls (FR-002, FR-010).
- [X] T016 [US2] Complete direct observations in docs/cli/capability-inventory.json with screen, control, prerequisites, selected input, execution, result and reproducible references. Audit sd_corrections apply, import and check separately. Record exactly one finding per choice, leaving unproven choices pending with specific reasons and issues for review in US3 (FR-003, FR-004, FR-008).
- [X] T017 [US2] Prepare independent reproduction instructions in docs/cli/capability-inventory.md for both pilots, including synthetic inputs, expected findings, evidence IDs and a place for reviewer results. Confirm the cited evidence is available offline. Leave independent acceptance pending for T026 (SC-002).

## Phase 5: User Story 3 — Separate rulings from unfinished work (P2)

**Goal** — Distinguish indirect verification, scoped exemptions, confirmed retirement and linked work.

**Independent test** — Inspect a Kanka ruling, library search, adjacent ingestion, saved-input merge and a shared helper. Verify the decision source or outstanding issue for each. Confirm no legacy-only UI recommendation.

- [X] T018 [P] [US3] Add small valid and invalid examples in tests/test_cli_capability_inventory.py for unresolved or cyclic parents, missing comparisons, overbroad exemptions, unsupported retirement, pending items without issues and mixed workflow uses (FR-003, FR-006, FR-007, FR-008, FR-010).
- [X] T019 [P] [US3] Record seven individual decisions from specs/070-cli-ui-parity/plan.md and the separate specs/044-library-passage-search/plan.md ruling in docs/cli/capability-inventory.json. Cite human, date, reason, source and exact choice IDs. Verify adjacent ingestion receives no inherited exemption (FR-007, SC-004).
- [X] T020 [US3] Resolve ensemble, ensemble_extract, ensemble_merge and extract_facts mappings in docs/cli/capability-inventory.json. Compare inputs, standalone execution, side effects and output for each. Require captured evidence of saved-input merge without re-extraction. Keep deprecated gaps under retirement review (FR-006, SC-003).
- [X] T021 [US3] Resolve synthesise_facts, split_chapters and event_spine individually in docs/cli/capability-inventory.json. Check saved facts, independent splitting and recent-events limitations. Reconcile #434 and #809 and reject circular or unproven delegation (FR-006, SC-003).
- [X] T022 [US3] Review every pending, exempt and retired finding in docs/cli/capability-inventory.json. Match actionable gaps to #804–#809 or a closer issue including #605 and #768. Use #769 for unmatched investigations. Require removal or refusal evidence for retirement and a linked decision for each uncertain or deprecated use (FR-003, FR-008, FR-010, SC-004, SC-006).
- [X] T023 [US3] Publish grouped lookups by command, verdict and issue in docs/cli/capability-inventory.md. Reference snapshot IDs, show mixed results and separate retirement questions from active work. Require current-use proof for every shared UI recommendation and count each shared choice once (FR-009, SC-007).

## Phase 6: Polish and cross-cutting concerns

- [X] T024 [P] Link the guide and its audit scope from docs/cli/cli_tools.md. Verify relative links and discovery from the CLI reference (FR-009).
- [X] T025 [P] Run the offline snapshot and isolated evidence checks in specs/071-cli-capability-inventory/quickstart.md including tests/test_cli_capability_inventory.py. Check for private data, stale evidence, missing choices and mismatched totals. Resolve or link findings before sign-off (SC-001, SC-003, SC-004, SC-006, SC-007).
**Implementation checkpoint** — Report automated results and any unresolved audit findings after T024 and T025. Human acceptance remains a separate status. Never infer it from passing tests.

## Phase 7: Human acceptance

- [ ] T026 Have a second reviewer independently repeat the Players and wiring checks from specs/071-cli-capability-inventory/quickstart.md without author assistance. Record revision, reviewer, date and both outcomes in docs/cli/capability-inventory.md. Correct unsupported findings in docs/cli/capability-inventory.json, rerun T025 and repeat affected checks before acceptance (SC-002).
- [ ] T027 Time a GM lookup of roster check, saved-input merge and Kanka push from docs/cli/cli_tools.md. Record actual individual times and outcomes in docs/cli/capability-inventory.md. Improve navigation and repeat any lookup exceeding two minutes. Leave unmeasured results open (SC-005).

## Dependencies and execution order

T001 → (T002 ∥ T003) → T004 → T005 → US1 → US2 → US3 → (T024 ∥ T025) → implementation checkpoint. Human acceptance follows separately, T026 → T027. Leave each unperformed review open without blocking implementation checks. Each story builds on the previous snapshot and can be validated separately at its checkpoint. In US2 complete T010 before T011 and T012. Join each parallel pair before continuing in numerical order. Only one writer edits the JSON at a time.

## Parallel examples

- **US1** — T006 prepares reconciliation fixtures while T007 records registrations.
- **US2** — T011 checks evidence rules while T012 documents the safe walkthrough.
- **US3** — T018 exercises invalid decisions while T019 records scoped rulings.

## Implementation strategy

Deliver T001–T009 as the reconciliation MVP. Triage lifecycle first, then review the two pilot traces before scaling the audit. Verify indirect paths and decisions. Report offline results separately from reviewer and GM acceptance. Keep the snapshot revision explicit. Do not treat the MVP or a passing structural check as proof of UI parity.
