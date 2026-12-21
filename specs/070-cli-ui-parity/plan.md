# Principle XI audit and UI parity plan

[CampaignGenerator #769](https://github.com/kostadis/CampaignGenerator/issues/769) · Part of [#765](https://github.com/kostadis/CampaignGenerator/issues/765)

The survey identified 38 names by looking for subprocess calls in routers. Use those names as an audit baseline. For each capability, follow the path from a visible control through the route or shared service to the engine and back to a visible result. Check subcommands and user-selectable flags separately. A hardcoded choice or an unreachable route is a gap.

## Constitution Check

On 2026-12-21, Kostadis (GM) explicitly approved keeping the following seven commands CLI-only under Principle XI in the discussion of #769. These decisions apply to the listed operations. New capabilities require their own parity review.

| Command | Reason for GM exemption |
| --- | --- |
| `configure_mcp` | Configures the operator's agent installation. |
| `configure_openclaw_mcp` | Configures an external OpenClaw installation. |
| `apply_ingest_manifest` | Rebuilds the derived store from an existing ingest manifest. |
| `normalize_bible_headings` | Performs occasional source document maintenance. |
| `calibrate_embed` | Tunes embedding thresholds for engineering evaluation. |
| `kanka_push` | Publishes to a specialized external integration outside routine GM workflows. |
| `kanka_sync` | Imports from that integration outside routine GM workflows. |

Revisit both Kanka decisions if Kanka becomes routine. The existing [library passage search ruling](../044-library-passage-search/plan.md#constitution-check) remains separate. It does not exempt other retrieval or ingestion commands.

Principles VI and IX still apply. Reuse the engine, expose inputs, execution and results, and leave editorial judgment with the GM. Follow [#561](https://github.com/kostadis/CampaignGenerator/issues/561) when organizing advanced options.

## Audit baseline

Two existing screens and one previous exemption account for three names.

- `players` — verify roster operations and checks in Setup → Players against the shared service and CLI.
- `migrate_wiring` — track the current `migrate wiring` command under Settings, including source, target and force. See [spec 030](../030-installable-package/plan.md).
- `library` — apply the recorded scope of spec 044.

Seven proposed parent mappings need verification. Running a larger job can conceal a missing standalone operation, such as re-merging saved extractions without paying for extraction again.

| Commands | What to check |
| --- | --- |
| `ensemble`, `ensemble_extract`, `ensemble_merge`, `extract_facts` | Full run, individual stages, saved inputs and run options in Ensemble |
| `synthesise_facts` | Generation of profiles from saved merged facts |
| `split_chapters` | Standalone chapter splitting and output choices |
| `event_spine` | Compare recent-events coverage with [#434](https://github.com/kostadis/CampaignGenerator/issues/434) before claiming parity |

## Delivery sequence

The six GM workflows below cover the remaining 21 names. Verify gaps before designing controls.

1. **Inventory** — use Spec Kit to define a machine-readable record of entry points, subcommands, options, UI evidence, parent mappings, decisions and open work. Reconcile the original list with current registrations.
2. **P1 · Entities and canon** — `registry`, `spell_canon`, `sheet_frontmatter`. Inspect aliases and preview spelling or metadata changes before applying them.
3. **P1 · Session editor** — `sd_agent`, `sd_compose`, `sd_corrections`, `sd_review`, `summary_pronouns`, `voice_lint`. Reuse Regenerate for corrections apply. Check import and check separately. Coordinate with [#369](https://github.com/kostadis/CampaignGenerator/issues/369).
4. **P1 · Campaign setup** — `new_workspace`. Let the GM select inputs, create the workspace and inspect the result.
5. **P2 · Campaign intelligence** — `provenance`, `arc_triggers`, `npc_agent`. Resolve [#605](https://github.com/kostadis/CampaignGenerator/issues/605) before investing in provenance UI. Audit NPC operations individually.
6. **P2 · Source discovery and ingestion** — `rpg_retriever`, `dossier_proposer`, `query_rpg_lib`, `suggest_conversion`, `fivetools_catalog`, `fivetools_ingest`, `convert_book`. Keep discovery, proposal review, conversion and ingestion independently invocable.
7. **P2 · Grounding and ensemble** — `summary_map` and confirmed gaps from the seven parent mappings. Reuse existing issues for overlapping work.
8. **CI enforcement** — detect unclassified commands and options, missing decisions and broken parent references. Test representative non-default inputs through the UI and the engine. Keep pending work visible until verified or explicitly exempted.

Use Spec Kit for the workflow designs and enforcement. Close the audit when each baseline name has evidence, a scoped GM ruling or linked follow-up work. Track implementation separately from classification.
