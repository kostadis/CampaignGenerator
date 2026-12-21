# Inventory exchange contract v1

Consumers are the GM, maintainers and future #810 checks. Read `docs/cli/capability-inventory.json` as UTF-8 JSON. Paths refer to the repository at the snapshot revision. No network, environment secrets or live runtime are required.

## Record layout

The root contains integer `version` (1), `revision` (full Git commit), `survey` (issue URL) and the following arrays. IDs are unique nonempty strings within a collection. References use exact IDs. Reject duplicate keys, duplicate IDs, unresolved internal links and unknown versions.

| Collection | Required fields and meaning |
| --- | --- |
| registrations | `name`, `target`, `role` (workflow, hub, service, launcher or utility), `scope` (survey, partial or outside). Use partial for migrate. |
| entries | `name` (historical), `registration`, `prefix` (canonical token array including registration), `source` (mapping evidence). For missing successors use null registration and prefix plus a pending or retired finding. |
| operations | `id`, `entry` (historical name), `path` (tokens starting at prefix), `definition` (source path and symbol), `lifecycle`. Identify each standalone action, even if also performed by a parent. |
| choices | `id`, `operation`, `kind` (invoke, positional, option), `name`, `aliases` (array), `required`, `repeatable` (booleans), `domain`, `default`, `case`, `ui_constraint`, `finding`. Use explicit descriptive strings for computed defaults and unconstrained domains, null for absent defaults or constraints. Case is “all” or one disjoint subset. |
| observations | `id`, `screen`, `control`, `prerequisites`, `input`, `execution`, `result`, `references` (nonempty list of reproducible test or source locations). Include selected values and visible outcome. |
| decisions | `id`, `human`, `date` (YYYY-MM-DD), `reason`, `source`, `choices` (explicit choice IDs). Preserve plan 044 separately from the seven plan 070 decisions. |

Lifecycle records carry `state` (current, review, deprecated or retired), `source`, `successor` (name or null), and `remaining_use`. A choice may override its operation's lifecycle. Review and deprecated records include `issue` and the decision sought, such as when to remove a deprecated path. For summary and grounding operations add a nonempty `uses` array to lifecycle. Each use records `workflow`, `state`, `source`, `successor` and `remaining_use`. Apply the [GM ruling](../spec.md#gm-workflow-ruling) to classify non-native flows as deprecated. Preserve a current shared operation if a native workflow uses it. Count the choice once even with multiple uses. Legacy-only gaps go to retirement review, never to new UI recommendations. A generic legacy label outside this ruling alone means review. Confirm retirement with removal or refusal evidence. Keep reasons specific to the affected operation or option.

## Findings

Exactly one tagged object per choice. All issues are positive CampaignGenerator issue numbers. References use project-relative paths with a locator or a stable source URL.

| status | Additional required fields |
| --- | --- |
| direct | `observation` ID covering this choice |
| parent | `observation`, `parent` (canonical workflow path), `comparison` with input, standalone execution, side effects and result evidence |
| exempt | `decision` ID whose scope explicitly includes the choice |
| retired | `source` and `reason` proving removal or refusal |
| pending | `issue` and `reason` naming the missing control, evidence or decision |

A parent may lie outside the survey. Resolve its registration and document the real workflow in the observation. Trace any further delegation to a reachable control and reject cycles. A forced default or a selectable alternative lacking proof is pending. An unresolved candidate for retirement stays visible even if some controls already work.

Example of a pending choice's finding, illustrative until reviewed:

```json
{"status":"pending","issue":769,"reason":"The Players check route does not receive repeated style directories. Verify whether another reachable control supplies them."}
```

Group by operation path, finding status and issue independently. Group pending lifecycle decisions separately from confirmed UI work. Count each choice ID once per breakdown, regardless of reused observations or aliases. Sort by canonical path and choice name for review.
