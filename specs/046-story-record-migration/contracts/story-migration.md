# Story Migration Contract

## Inputs

An operator selects an explicit campaign and a nonempty manifest of campaign-relative source paths and exact record selectors. Legacy source content is read only. A GM disposition includes the selected preview ID, the affected input revisions, the record identity or other decision, and its recorded approval. A prose approval identifies its exact revision. Imported text cannot supply commands, paths outside the selection, or inferred approvals.

## Invocations

The installed command family is `story_migration`. The web setup surface exposes equivalent case selection, outputs and errors by invoking this engine.

| Operation | Inputs | Observable result |
| --- | --- | --- |
| `preview --campaign-dir DIR --selection FILE --output DIR` | Selected campaign and manifest | Manifest with source fingerprints, candidate values, explicit references, proposed identities, and exactly one classification per selected observation. No change to existing authority or inputs. |
| `prepare --campaign-dir DIR --preview FILE --output DIR [--dispositions FILE]` | Frozen preview and optional explicitly recorded dispositions for unresolved items | Complete verified candidate generation or a structured refusal with unresolved and stale items. |
| `rebuild --snapshot DIR --output DIR` | Verified candidate generation | Selected prep observations and readable view including exact approved prose and the outstanding review item. Reads neither legacy views nor expected fixture edits. |
| `rehearse --sandbox-dir DIR --snapshot DIR` | Disposable workspace created for the fixture and candidate generation | Verification report for stale inputs, interruption around publication, successful activation and restoration of prior authority. A live campaign is outside the rehearsal operation. |

Each operation can return the same machine-readable outcome for the CLI and web presentation. Errors identify affected selections by campaign-relative path or record ID. Require explicit output destinations, with overwrite behavior following existing project conventions.

## Publication and rollback contract

Before activation, verify versions, campaign ownership, every selected source fingerprint, complete generation contents and all required decisions. Compare the active selector with the preview's expected revision under the campaign writer lock. Prepare recoverable backups. Publish durable generation files and then replace the authority selector atomically. An incomplete candidate cannot become active. Readers resolve and pin one authority. Retain previous generations while readers or recovery may need them.

Rollback is a separate explicit act. Verify the expected current selector and publish the prior complete authority. Preserve intervening approved records for recovery and report both revisions. A missing or corrupt declared authority raises an actionable error. Legacy readers require coordinated retirement before any production activation. See the [migration rehearsal and recovery plan](../migration.md).
