# CLI coverage audit

[Survey #769](https://github.com/kostadis/CampaignGenerator/issues/769) · revision `8f8b364` · [Offline inventory](capability-inventory.json)

**Scope.** The survey covers 38 names and 81 runnable operations. The 683 findings include invocation, individual inputs and two cases for one option. Seven findings have direct evidence, 82 fall under recorded decisions and 594 await evidence or a decision. Pending counts include every choice under a missing action. They do **not** count proposed controls or proven defects.

## Three quick lookups

| GM task | Finding | Next step |
| --- | --- | --- |
| Check a roster | `players check:@run` · pending. Setup → Players edits the roster. Its check route has no demonstrated button. | [#769](https://github.com/kostadis/CampaignGenerator/issues/769) |
| Merge saved extractions | `ensemble_merge:@run` · deprecated. The CLI can reuse a manifest. The batch screen skips completed work or runs extraction first. | [#809 retirement review](https://github.com/kostadis/CampaignGenerator/issues/809) |
| Push to Kanka | `kanka_push:@run` · GM exemption. The specialized publishing integration stays CLI-only. | [Plan 070](../../specs/070-cli-ui-parity/plan.md#constitution-check) |

## Current UI gaps and open investigations

Use the issue groups to investigate a workflow once. Check the lifecycle before designing any new control. Only **Summary Native** and **Grounding Native** are current for summary and grounding work.

| Follow-up | Pending choices | Scope |
| --- | ---: | --- |
| [#769](https://github.com/kostadis/CampaignGenerator/issues/769) | 5 | Players check and omitted wiring destination |
| [#804](https://github.com/kostadis/CampaignGenerator/issues/804) | 95 | Entity registry, spelling and sheet metadata. Candidate triage can use Summary Native evidence. See [source selector](../../entity_registry/registry.py) and `registry triage-candidates:--source`. |
| [#805](https://github.com/kostadis/CampaignGenerator/issues/805) | 68 | Session production and review. Check standalone uses of sd_agent and summary_pronouns before adding controls. Preserve editorial judgments. |
| [#806](https://github.com/kostadis/CampaignGenerator/issues/806) | 8 | Workspace creation |
| [#807](https://github.com/kostadis/CampaignGenerator/issues/807) | 204 | NPC agent operations and character arc search |
| [#808](https://github.com/kostadis/CampaignGenerator/issues/808) | 87 | Source discovery, proposals, conversion and ingestion |
| [#605](https://github.com/kostadis/CampaignGenerator/issues/605) | 25 | Review whether to retain provenance before investing in controls |
| [#809](https://github.com/kostadis/CampaignGenerator/issues/809) | 93 | Legacy retirement and standalone splitting review |
| [#434](https://github.com/kostadis/CampaignGenerator/issues/434) | 8 | Verify residual Event Spine needs outside the legacy pipeline |
| [#768](https://github.com/kostadis/CampaignGenerator/issues/768) | 1 | Deprecated synthesise_facts --aliases input, replaced by --registry |

## Lifecycle decisions

The [GM ruling](../../specs/071-cli-capability-inventory/spec.md#gm-workflow-ruling) supersedes earlier descriptions of parallel rendering paths. The pinned source predates this decision record. Review links to spec 071 in this checkout. No commands were removed. No parent mapping met the full independent-invocation standard.

| Survey name | Evidence for the verdict |
| --- | --- |
| ensemble | [Extract](../../frontend/src/views/ensemble/EnsembleExtract.vue) submits selected chapters to [ensemble_batch](../../pipelines/ensemble/ensemble_batch.py). Per-chapter directories and aggregate output differ from a single user-selected workdir. |
| ensemble_extract | [The driver](../../pipelines/ensemble/ensemble.py) continues to merge. Standalone extraction stops with per-pass files and a manifest. |
| ensemble_merge | [Pipeline fixtures](../../tests/test_ensemble_pipeline.py) exercise a saved manifest and subject merge. Batch skips an existing merged.json and otherwise runs the driver. No independent re-merge demonstrated. |
| extract_facts | [The extractor](../../pipelines/ensemble/ensemble_extract.py) schedules lens passes. Choosing a batch does not expose one arbitrary input, prompt and facts output. |
| synthesise_facts | [The router](../../server/routers/ensemble.py) calls synthesise_polish. A deterministic profile from an independently selected merged file remains unverified. |
| split_chapters | [Renumbering](../../pipelines/ensemble/renumber_chapters.py) splits a rewritten bible. Independent splitting, output choice, dry run and validation controls remain unverified. Review standalone use. |
| event_spine | [Recent Events](../../server/routers/projections.py) invokes [a wrapper](../../pipelines/grounding/build_recent_events.py) that updates the store and renders output. Store and window choices do not provide update-only or read-only render. Review both uses. |

The first five paths and summary_map are deprecated for this purpose. The batch reads approved maps but does not establish a proposal control. Review retention of calibration and bible normalization separately from their exemptions. A deprecated path can retain readable historical inputs. A shared helper needs evidence of a current use. Preserve unresolved uses as review items.

## Approved CLI scope

[Plan 070](../../specs/070-cli-ui-parity/plan.md#constitution-check) covers configure_mcp, configure_openclaw_mcp, apply_ingest_manifest, normalize_bible_headings, calibrate_embed, kanka_push and kanka_sync. [Plan 044](../../specs/044-library-passage-search/plan.md#constitution-check) covers the [five library operations](../../specs/044-library-passage-search/contracts/cli.md). Each decision lists exact choice IDs. No exemption extends to neighboring ingestion tools.

## Reading a record

Look up a historical name in `entries`, then follow its canonical token prefix to `operations`. A space separates command tokens. Each choice ID appends a colon and the canonical flag, positional name or @run. A suffix after # distinguishes disjoint cases. Alternate spellings share a choice. Count each collection separately, never once per alias or workflow use. A lifecycle describes whether a task is still wanted. A finding describes what a user can do today.

## Reconciliation

The 38 names break down into 37 exact matches and one rename. Search for `migrate_wiring` or `migrate wiring`. Both identify the wiring operation of `migrate`. The four sibling migrations are outside the detailed review. Of 81 registrations, 43 other registrations have identification only. The hub lists 80 children because it omits itself. Discovery does not demonstrate invocation.

From the repository root, list the 43 other registrations offline with Python 3.

```sh
python3 -c 'import json; print(*(r["name"] for r in json.load(open("docs/cli/capability-inventory.json"))["registrations"] if r["scope"]=="outside"))'
```

## Reproduce the two pilot findings

Use disposable inputs and an intercepted browser request. **Never point Move wiring at an actual checkout for this audit.** A successful migration deletes the source file.

1. Open Setup → Players. Look for a coherence check, distinct from editing or saving the roster. Compare the available controls with `players check --campaign-dir /fixture/campaign --style-dir /fixture/a --style-dir /fixture/b --vtt /fixture/sample.vtt`. Check the route's finder arguments in `server/routers/players_routes.py`.
2. Follow the app shell mocks in `frontend/e2e/ui-audit-workflows.spec.ts`. Intercept POST /api/config/wiring/migrate before submitting Settings → Move wiring. Fill /old/checkout and /new/wiring.yaml. Leave replace unchecked and return exit 1 with “Already exists”. Check replace and return exit 0 with “Moved external wiring”. Compare both payloads and the status text with the observation and `tests/test_wiring_migration_route.py`. Clear the destination and check whether submission proceeds.

### Recorded pilot observations

| Lookup | Reproduction on the pinned revision | Evidence |
| --- | --- | --- |
| `players check` | Mocked Chromium with an empty roster showed Reload, Add player and Save players.yaml. The page mentions the command. The route uses only the active campaign. Neither repeated style directories nor a transcript reach the finder here. | [Players editor](../../frontend/src/components/shared/PlayersEditor.vue), [route](../../server/routers/players_routes.py), [#769](https://github.com/kostadis/CampaignGenerator/issues/769) |
| `migrate wiring` | Both overwrite values arrived with the selected source and destination. The two mocked outcomes appeared in the status area. Clearing the destination triggered required-field validation and sent no request. The CLI accepts omission. | `move-wiring`, [Settings](../../frontend/src/views/Settings.vue), [forwarding test](../../tests/test_wiring_migration_route.py), [#769](https://github.com/kostadis/CampaignGenerator/issues/769) |
| `sd_corrections apply` | Session Doc Editor → Transcript Sense Check → Regenerate Cleaned VTT accepts a session and record override. Dry Run submits record, not apply. Import and check are separate gaps. | `regenerate`, [component](../../frontend/src/components/scene-editor/TranscriptSenseCheck.vue), [route test](../../tests/test_editor_sense_check_routes.py), [#805](https://github.com/kostadis/CampaignGenerator/issues/805) |

### Acceptance record

| Check | Revision | Reviewer and date | Result |
| --- | --- | --- | --- |
| Independent Players and wiring reproduction | 8f8b364 | Pending | Pending both observations |
| GM lookup, two minutes each | 8f8b364 | Pending | Roster, saved merge and Kanka push unmeasured |
