# Implementation Plan: Story Records and Migration Preview

**Branch** `spec/story-record-migration`
**Date** 2026-11-28
**Spec** [Story Records and Migration Preview](spec.md)

## Summary

Import an explicitly selected slice of legacy campaign material into candidate story records, account for every selected input, and rebuild a small Ch. 62 read view from those records alone. Rehearse a single-authority cutover and rollback on disposable data. Use the replay from #678 as an independent acceptance reference and compare storage approaches in [research.md](research.md).

## Technical Context

| Item | Plan |
| --- | --- |
| Runtime | CampaignGenerator Python 3.10+, existing YAML support and standard library. Web parity uses the existing FastAPI subprocess and Vue surfaces. |
| Storage | Immutable, versioned YAML record generations and exact Markdown passage bytes. A small manifest selects a complete generation. |
| Read paths | Read-only preview from explicit legacy sources. Rebuild reads candidate records and their stored passages only. No optional index required. |
| Validation | Pytest fixture and integration tests, plus focused web invocation tests. Exercise recovery boundaries on local POSIX temporary directories. |
| Scale | One campaign and a selected set of records. Ch. 62 provides the first supported format slice. |
| Performance | Deterministic preview and rebuild with zero model calls. Record counts and diagnostics. Establish timing during implementation. |
| Constraints | Preserve provenance and exact bytes. Cutover steps are exercised on a disposable fixture. Operate on snapshots or explicit copies of campaign inputs. |

## Constitution Check

| Principle | Design check before and after research |
| --- | --- |
| I. Disk is Truth, the Model is a Draft | The YAML generation, exact prose files, and authority manifest are disk records. Every view or index can be discarded and rebuilt. |
| II. The Human Checkpoint is Non-Negotiable | Preview surfaces competing interpretations. Explicit GM rulings tied to a preview and evidence resolve consequential choices before activation. Zero precision decisions are delegated to a model. |
| III. Retrieval and Render are Separated | Preview captures and normalizes selected sources. Rebuild uses only accepted structured records and stored approved bytes. |
| IV. Verbatim is Sacred | Preserve exact passage bytes and recorded approval with a digest. Preserve uncertainty and source locators for imported evidence. |
| V. One Seam per Boundary | The preview, rebuild and rehearsal core share one store contract. CLI entry points call the same core. Web invokes those commands. |
| VI. CLI is the Engine, UI is a Face | Plan one CLI with thin router builders using the existing subprocess runner. |
| VII. Extract Once, Synthesize Deliberately | Persist candidate generations for inspection and rebuild. Read views do not reparse legacy sources. |
| VIII. State is Discoverable | Preview, unresolved items, approved input revisions, the active generation and retained rollback revisions are recorded on disk. |
| IX. The UI Mechanizes; Claude Converses | The UI presents selections, preview diagnostics, and rehearsal results. GM rulings are explicit records and remain available outside the browser. |
| X. Selection is Explicit; There is No Silent “All” | Require a named campaign and nonempty manifest of exact paths and selectors. |
| XI. Parity is Bidirectional; Every CLI Capability Has a Face | Preview, prepare, rebuild and disposable rehearsal are reachable from the setup UI with equivalent inputs and outputs. |
| XII. One Spelling per Option | Reuse `--campaign-dir` for the workspace and follow the existing output and JSON conventions. Share defaults and validation in the engine. |
| XIII. Breaking State Changes Migrate Out of Band | Publish a separate one-shot activation and recovery contract and operator guide. Exercise it only on disposable copies in #679. A normal reader chooses one declared authority and reports required migration rather than switching layout. |

## Project Structure

```text
campaignlib/story/
    records.py
    snapshots.py
pipelines/story/
    migration.py
    rehearsal.py
    cli.py
server/routers/
    story.py
frontend/src/views/setup/
    StoryMigration.vue
tests/
    test_story_migration.py
    test_story_migration_routes.py
    fixtures/hillsfar_prep_replay/
    fixtures/story_migration/
specs/046-story-record-migration/
    plan.md
    research.md
    data-model.md
    contracts/
        story-migration.md
    migration.md
    quickstart.md
docs/cli/
    story_migration.md
```

Use repository-standard command entry point and router registration. Verify existing helper fit during implementation. Keep selected legacy parsing and the rebuild projection narrow: Mother, the heist deadline and declared uses, plus representative uncertain clock, calendar, knowledge, and review records. Reuse #678 fixture data through test adapters. The engine must never consume its expected replacements as instructions.

## Delivery sequence

1. Define the record and selection contracts and tests for stable identity, uncertainty, revision and evidence custody.
2. Implement read-only selection and preview. Classify every selected input, retain original excerpts, bind any explicit decisions to the exact source revision, and reject stale dispositions.
3. Materialize the #678 before and accepted cases independently as candidate generations. Render the selected read views with approved bytes embedded. Compare with independent fixture observations and rebuild again after deleting views.
4. Implement disposable rehearsal of authority switching and recovery. Exercise source drift, interrupted staging and publication, rollback, and exactness of retained data. Document the activation contract and its future operator use.
5. Expose equivalent CLI and web invocations. Validate that either interface produces the same dispositions from identical inputs.

## Complexity Tracking

No constitution exception is proposed.
