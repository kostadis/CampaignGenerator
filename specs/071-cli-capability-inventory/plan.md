# Implementation Plan: CLI capability inventory and UI coverage

**Branch** `codex/803-cli-capability-inventory` | **Date** 2026-12-21 | **Spec** [#803](spec.md)

**Input** [Feature specification](spec.md) and [approved audit baseline](../070-cli-ui-parity/plan.md).

## Summary

Publish a revision-specific inventory and a short GM lookup guide. Reconcile registrations first. Identify legacy workflows and their remaining uses before recommending new controls. For each surveyed choice record what the GM can actually invoke, the evidence for that conclusion and the next decision or issue. Preserve approved exemptions at their exact scope.

## Technical Context

| Area | Decision |
| --- | --- |
| Language and dependencies | UTF-8 JSON and Markdown. Python 3.11+ for audit validation with standard library JSON and TOML readers and existing pytest. Product minimum Python 3.10 stays unchanged. |
| Storage and platform | Versioned repository files readable offline from a checkout. No campaign state or new installation. |
| Project type | Documentation and audit data with snapshot contract tests. |
| Testing | Positive and negative snapshot examples, isolated CLI and route tests, browser evidence and a second reviewer walkthrough. |
| Performance | GM can locate each of three representative findings within two minutes. |
| Constraints | No production writes, credentials, model calls, bulk command execution or inferred exemptions. No new CLI, UI, migration, CI policy or workflow removal. |
| Scale | At `8f8b364`, 38 detailed survey names, 81 registrations, 43 outside and four additional migration siblings outside the wiring review. |

## Constitution Check

[Constitution v2.3.0](../../.specify/memory/constitution.md). The two gates evaluate the specification and the resulting design respectively. Existing product gaps remain findings.

| Principle | Before research | After design and basis |
| --- | --- | --- |
| I. Disk is Truth, the Model is a Draft | Pass | Pass. Pin source evidence and review proposed findings. |
| II. The Human Checkpoint is Non-Negotiable | Pass | Pass. Apply the GM's native workflow ruling. Retirement and exemptions require separate decisions. Uncertain cases stay open. |
| III. Retrieval and Render are Separated | Pass | Pass. No retrieval or rendering pipeline changes. |
| IV. Verbatim is Sacred | Pass | Pass. Preserve actual names, link evidence and exclude campaign content. |
| V. One Seam per Boundary | Pass | Pass. Offline artifacts introduce no external service. |
| VI. CLI is the Engine, UI is a Face | Pass | Pass. Trace existing execution without duplicating it. |
| VII. Extract Once, Synthesize Deliberately | Pass | Pass. Verify saved-input paths with isolated evidence. |
| VIII. State is Discoverable | Pass | Pass. Link the guide from the CLI reference and show pending work. |
| IX. The UI Mechanizes, Claude Converses | Pass | Pass. Record mechanical reachability separately from judgment. |
| X. Selection is Explicit | Pass | Pass. Enumerate survey membership and choices explicitly. |
| XI. Parity is Bidirectional | Pass | Pass. No new capabilities. Cite plans 070 and 044. Deprecation cannot waive parity. |
| XII. One Spelling per Option | Pass | Pass. Preserve canonical spelling and actual aliases, introduce no options. |
| XIII. Breaking State Changes Migrate Out of Band | Pass | Pass. No existing state changes. |
| XIV. Every CLI Command Is Discoverable Through cg | Pass | Pass. Compare registrations with discovery, add no command. |
| XV. The Architecture Map Moves With the Code | Pass | Pass. No new subsystem, architecture boundary or runtime invariant. |
| XVI. Consistent UI and Reachable Controls | Pass | Pass. Require reachable controls as evidence. No UI redesign. |

## Project Structure

### Documentation (this feature)

[Research](research.md) records Phase 0. Phase 1 defines the [data model](data-model.md), [inventory contract](contracts/inventory.md) and [validation guide](quickstart.md). The [requirements checklist](checklists/requirements.md) accompanies the draft.

### Source Code (repository root)

| Planned file | Responsibility |
| --- | --- |
| `docs/cli/capability-inventory.json` | One authoritative snapshot with survey mappings, decisions, observations and per-choice findings |
| `docs/cli/capability-inventory.md` | GM lookup examples, lifecycle review list, mixed outcomes and linked next steps keyed to snapshot IDs |
| `docs/cli/cli_tools.md` | Link to the audit and describe the reviewed scope |
| `tests/test_cli_capability_inventory.py` | Offline snapshot integrity and negative examples, independent of changing registrations |

## Delivery and verification

1. **Reconcile** (FR-001, FR-009). Compare the independent #769 list with the pinned registrations. Document hub and launcher roles, aliases, wiring and the limited review of migrations. Check totals against the revision once during the audit.
2. **Triage lifecycle** (FR-010). Classify each surveyed operation before enumerating its choices. Refine individual option lifecycles during the detailed audit. Use the [GM ruling](spec.md#gm-workflow-ruling). Only Summary Native and Grounding Native are current for summaries and grounding. Split shared uses from deprecated paths. Route legacy-only gaps to retirement review under #809 or #769 and exclude them from new UI recommendations. Check deprecated registry inputs separately. Identify the GM task, successor and outstanding needs. List review decisions separately from recommended UI work. Preserve every surveyed entry.
3. **Audit choices** (FR-002–005). Enumerate actions and options from their definitions. Pilot Players and wiring before extending to all reviewed operations. Include negative controls for a fixed default and an unsubmitted form.
4. **Review exceptions and gaps** (FR-006–008). Test each parent claim, verify decision scope and route gaps to #804–#809 or an applicable existing issue. Use #769 for unmatched investigations. Reconcile #434, #605 and #768. Do not close, retire or grant exemptions by inference.
5. **Implementation checks** (SC-001, SC-003, SC-004, SC-006, SC-007). Run offline checks and report evidence gaps separately. #810 owns ongoing drift detection.
6. **Human acceptance** (SC-002, SC-005). Record independent reproduction and GM lookup times separately. Missing observations keep acceptance pending without blocking the automated checks. Human review of this draft still precedes implementation.

No constitutional exceptions are requested. No unresolved design dependencies remain.
