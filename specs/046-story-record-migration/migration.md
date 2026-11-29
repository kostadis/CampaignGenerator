# Migration Rehearsal and Recovery

#679 previews and prepares selected record forms from one campaign and rehearses authority changes on a fresh disposable workspace. Existing campaign workspaces continue through their current readers and writers. The affected input forms and record coverage are visible in the preview.

## Operator steps

Follow the [CLI example](../../docs/cli/story_migration.md) to produce a preview, verified candidate, and rebuilt views. Resolve required source or identity questions explicitly. Versioned YAML, source inventory, and exact approved Markdown bytes are part of the candidate. Retain the full generation, its verification manifest, relevant source revisions, and the prior authority for recovery.

Run `story_migration rehearse --snapshot DIR --sandbox-dir NEW_DIR` with a verified candidate. Supply a new disposable path. Inspect `rehearsal.yaml` for the active generation at each boundary. An existing workspace is refused.

## Authority and recovery boundaries

| Situation | Expected behavior |
| --- | --- |
| Selected source fingerprints or expected authority change | Refuse the switch before publication. Resolve the changed inputs and preview again. |
| Interruption before publication | Readers resolve the previous complete authority. Retain the staged candidate for verification. |
| Interruption after publication | Readers resolve the complete candidate. Verification checks its ID and contents. |
| Selector invalid or selected generation missing | Report an explicit recovery error. Verify retained generations and select a complete one deliberately. |
| Rollback | Verify the current selector and restore the prior one. Retain intervening approved changes in the candidate generation for explicit recovery. |

The rehearsal tests the selector contract with cooperating readers and writers. It simulates interruption immediately before and after replacement, rather than a power-loss test. The future one-shot production migrator must quiesce legacy writers, verify all source fingerprints and a complete backup, and coordinate consumer activation through #682. Workspaces never migrated keep their existing workflow. A future reader requiring canonical records must give an actionable migration message for an unmigrated workspace.
