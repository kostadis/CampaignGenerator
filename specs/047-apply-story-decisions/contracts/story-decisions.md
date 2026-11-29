# Story Decision Contract

The skill-facing adapter, CLI and web use the same implementation for the Ch. 62 experiment. The commands operate on a disposable workspace initialized from a verified candidate.

| Invocation | Required inputs | Observable result |
| --- | --- | --- |
| `story_decision init --campaign-dir NEW_DIR --snapshot DIR [--reviewed-bundle FILE]` | Verified #679 candidate, optional separately reviewed evidence bundle | One fresh disposable authority. Existing workspace paths are refused. |
| `story_decision preview --campaign-dir DIR --proposal FILE --output FILE` | Explicit proposal and initialized authority | Frozen question, choices, revisions, evidence and affected records, with exact before and after values. |
| `story_decision verdict --campaign-dir DIR --preview FILE [--verdict FILE]` | Explicit response tied to the preview, if supplied | Records approval for apply, decline with no story change, or open review for unanswered and Discuss. |
| `story_decision apply --campaign-dir DIR --preview FILE --verdict FILE` | Frozen preview and corresponding recorded approval | Publishes one complete generation and receipt, returns the original receipt for an identical retry, or refuses a stale or conflicting approval. |
| `story_decision rebuild --campaign-dir DIR --output DIR` | Committed authority and output destination | Complete selected GM read views, or a refusal identifying the relevant revision and output status. |
| `story_decision status --campaign-dir DIR --output DIR` | Authority and nominated derived views | Committed revision, receipt count and current, stale or unavailable output status. |
| `story_decision answered --campaign-dir DIR --move-id ID --prep-date YYYY-MM-DD` | Move ID and prep date | Dated answer and independent move, commitment and firing status. |

Preview and verdict leave active story records intact. Explicit approvals bind the operation, choice, affected scope and evidence to the preview. Apply revalidates under the authority lock. A duplicate request is matched against committed receipt history, independent of any failed output generation.

## Supported changes

- Ruling change. Require a stable target and declared affected set. Compare the old and proposed closing conditions. Identify the approved passage and affected revision.
- Dated ADVANCE answer. Record date and consequence independently of pending status, commitment and firing evidence. Inspect answered status by prep date.
- Played outcome. Verify a reviewed summary reference, exact revision and scene or chapter locator independently of the proposal. Require a separate explicit GM verdict on the claim.

All invocations expose equivalent structured results through CLI and web. Distinguish open review, explicit decline, stale preview, operation conflict, invalid evidence, invalid authority, and stale rendering. State the affected IDs and revision when available.

## Generation compatibility

Decision workspaces use generation version 2 with a verified receipt inventory. Existing version 1 snapshots remain readable and can be used as inputs to explicit disposable initialization. Initialization creates a new directory and leaves the version 1 snapshot intact. Existing live campaigns continue through their legacy path. Recovering a missing or corrupt selector requires choosing a complete retained authority deliberately.

The reviewed evidence bundle supplied at initialization contains separately reviewed source items. Each item has an ID, campaign, session, kind, review reference and body. The outcome proposal refers to the matching source ID, exact body digest and unique heading. The bundle digest is retained with authority and checked at preview and apply.
