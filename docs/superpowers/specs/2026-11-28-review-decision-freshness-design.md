# Current review decisions across status, CLI and card export

[Issue #656](https://github.com/kostadis/CampaignGenerator/issues/656) · 2026-11-28

## Intent

When the GM approves a review item and someone restages it, every reader should require a decision on the new revision. The earlier event remains available as history. Today card export checks revision and digest, the CLI performs a similar check, and status can count the latest verdict even when it belongs to the previous revision.

## Approaches

The GM selected one shared rule for all three readers. Fixing status alone would address the reported miscount but leave the same decision encoded separately in the CLI. Sharing the rule also allows each reader to index events once per snapshot.

## Design

Extract the existing Spec 043 event index and current-decision predicate into a read-only module with no dependency on the store. This placement is a proposed implementation choice because delegated.py already imports the store. Have delegated helpers, card export, CLI show and store status use the same lookup. Preserve event order, decision revision tracking and the existing lock boundary.

Use the latest event for the item. A current verdict requires a decision revision, a matching item revision and review digest, a supported verdict, and an item outside the snapshot’s stale IDs. A withdrawal ends the preceding decision. Never search backward for an older approval. Keep the GM’s explicit carry-forward workflow as the way to record a new decision.

Apply that answer to each reader’s existing output. Status counts a superseded approval as pending and contributes zero to approved. A withdrawal retains its withdrawn and pending counts. Current reject and discuss verdicts keep their existing pending semantics. Preserve the separate live source-custody count, the refresh-time stale count, and the CLI’s historical event detail. Card export retains its existing eligibility filters. The change requires no ledger migration or model call.

## Acceptance

Exercise one eligible item through all three readers on the same snapshot at each step.

| Item history | Status | CLI show | Card export |
|---|---|---|---|
| Approve revision 1 | One approved | Current approval | Item omitted from undecided work |
| Restage as revision 2 | One pending, zero approved | Prior approval is stale | Item offered again |
| Approve revision 2 | One approved | Current approval on revision 2 | Item omitted again |

Cover digest mismatch independently of revision mismatch. Check withdrawal and refresh-marked stale items so an older approval cannot become current again. Use existing custody tests to guard the separate live-source count.
