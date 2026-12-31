# CampaignGenerator Documentation

Pick a doc by audience or task. The repo root has only the project README, the Claude rules (`CLAUDE.md`), and the backlog (`TODO.md`); everything else lives here.

## Core — start here

- [**Cross-system wiki**](system/index.md) — the *whole* toolchain map: how CampaignGenerator, MemPalace, turbovecdb, mytools rpg-lib, and the campaign/5etools data layer fit together. **Read this when the overall shape (not just CG) is what you've lost.**
- [System architecture](core/architecture.md) — layered system map of CampaignGenerator *internally*, both pipeline data flows, recurring concepts, and a "common task → start here" navigation table. **Read this first for CG itself.**
- [Configuration](core/configuration.md) — `config.yaml`, `platform.yaml`, `.campaigngenerator.local.yaml` and the per-service documents: who owns what, how the server resolves paths, how the CLI auto-detects.
- [Installable package](cli/installable_package.md) — non-editable wheel, shipped prompts, CLI-only installed mode, and checkout web UI.
- [External wiring migration](config/wiring-migration.md) — deliberate one-shot move from a source checkout to the mneme-rendered user config target.

## CLI tools and workflows

- [CLI tool reference](cli/cli_tools.md) — per-script flags and a typical new-campaign workflow.
- [Session-prep workflow](cli/session_prep_workflow.md) — end-to-end pre-session pipeline.
- [Session-doc pipeline](cli/session_doc_pipeline.md) — the 4-stage post-session pipeline (`enhance_summary` → `scene_extract` → `session_doc` → `assemble`) plus the 5-pass internals and design rationale.
- [Quote verification how-to](cli/quote_verification_howto.md) — operator's manual for `sd_verify_quotes` / `sd_agent`: checking that a generated summary or scene extraction actually quotes the tape. **Deterministic, free, calls no model, needs no DGX**, and fixes nothing by itself. Read this for what the three verdicts mean, why `near` is not "safe", and why the `.vtt` you pick moves the finding count 26%.
- [Genre rulebook how-to](cli/genre_rulebook_howto.md) — operator's manual for the per-campaign genre/register rulebook. It is **one file**, `voice/_genre.md`, addressed by `paths.genre_file` (#276 fix 2) — there is no YAML copy and no fallback, so a wrong path means Pass 5 renders with no register rules at all. Read this to migrate a campaign, to decode a migration refusal, or when a render suddenly reads generic. Includes the method for proving a rulebook rule actually arrives — test a rule the model would **not** have followed by accident.
- [Players how-to](cli/player_identity_howto.md) — **Start here for who is at your table.** `config/players.yaml` is the one place a player's identity is authored; the roster block, the transcript speaker labels and the `Player:` line in a sheet are all rendered from it. Read this to set a campaign up, when a player's Zoom name changes, when somebody leaves, when a character is renamed, or to decode any refusal. Also explains why a voice or example file that nothing declares now reaches **nobody** rather than everybody — before the change that fall-through was sending 51,073 characters of toee's house style to every narrator.
- [Transcript corrections how-to](cli/transcript_corrections_howto.md) — operator's manual for `sd_corrections`. The `.cleaned.vtt` is now **generated** from the raw tape plus a cue-indexed record (#250 R4); the raw file is never written. Read this before hand-editing a transcript — importing ch46 found **74 substitutions nobody had recorded**, including a surname no player spoke.
- [Post-session umbrella](cli/post_session.md) — short "which entry point matches how I want to work" page.
- [gm-assist anchor](cli/gmassist_anchor.md) — why the gm-assist document is the authoritative event skeleton.
- [Grounding documents](cli/grounding_docs.md) — when and how to refresh `campaign_state`, `world_state`, `planning`, `party`.
- [Ensemble workflow](cli/ensemble_workflow.md) — end-to-end: chapters → `ensemble_batch` → `facts_to_state` → synthesis (API + subscription paths); Phandalin worked example. **Start here for grounding-doc refreshes.**
- [Ensemble extraction](cli/ensemble_extraction.md) — single-file and multi-file `ensemble` deep dive; `--plan` YAML format, key flags, output layout.
- [planning workflow](cli/planning_pipeline.md) — the two-phase build-dossiers → synthesize design.
- [State Projection how-to](cli/state_projection_howto.md) — operator's manual for `event_spine` / `thread_registry` / `grounding_sections` and the State Projection UI page: what to run in what order, what every skip message means. **Read this if the projections page looks empty or errors.** Also covers the **Threads** page (`/grounding/threads`) — thread harvest, ratification and registry maintenance (#337).
- [Summary-native how-to](cli/summary_native_howto.md) — **Start here for summary-native grounding docs.** The fourth rendering path: `summary_native validate | build | extract | synth | annotate | audit | compare` builds `world_state` / `campaign_state` / `party` / `planning` drafts straight from your reviewed structured summaries. `world_state` and `campaign_state` are a four-step chunked build (extract, synth, annotate, audit) whose every note and line carries a checkable citation; generation does not edit summaries or write a live doc; reviewed source corrections use the authority workflow below. Read this for the summary format, every `validate` finding, fixing possible duplicates in the summaries (and `canon.yaml` rulings), the chunked build and its promotion, and every refusal and exit code.
- [Summary-native authority workflow](cli/summary_native_authority.md) — reviewed GM source corrections, classified planning notes, audience grants, conflict history, withdrawal, and recovery.
- [Summary-native review operations](cli/summary_native_review.md) — campaign-local review queues, private capability links, migration, exact reruns, identity proposals, sign-off, publication, and recovery.
- [Grounding bundle migration](cli/grounding_bundle_migration.md) — explicit preview/apply/verify migration from loose grounding files to one managed generation, including interruption recovery and editing limits.
- [Grounding bundle promotion](cli/grounding_bundle_promotion.md) — four-document v2 sign-off, dry-run preview, digest-bound publication, receipts, and recovery.
- [NPC dossiers how-to](cli/npc_dossiers_howto.md) — **Start here for NPC dossiers built from your summaries.** `summary_native npc-link | npc-draft | npc-verify | npc-compose | npc-publish`: every scene and moment that names an NPC is attached with no model, one model step drafts the prose (chunked, local Spark by default; Claude by flag), and a deterministic verifier checks every quote, citation and manual edit before you publish. Read this for the authored file (manual edits, Secrets), ruling on generic name forms, reading the link report / verify report / drops, the Spark-vs-Claude A/B, and every refusal and exit code.
- [Incremental updates how-to](cli/delta_howto.md) — **Start here to update NPC dossiers and the grounding documents from one newly reviewed session.** `summary_native delta plan | sources | census | npc draft | verify | publish | grounding propose | check | preview | apply | run resume | receipt`: you name the sources, a model only drafts, every approval is yours, and publication is preview-bound. Covers changed, passing-mention and new NPCs, baseline adoption, review handoff, recovery, worktree transfer, and every refusal and exit code.
- [Source-custody rebase how-to](cli/source_custody_rebase_howto.md) — **Start here when `claims select` fails with `CLAIMS_SOURCE_STALE` after a reviewed summary was corrected.** `summary_native delta rebase inspect | prepare | show | repair | propose | decide` then the existing grounding gates, then `delta rebind` of the pending plan: old-byte providers, holds, why hash-only adoption of a semantic change is refused, every refusal code, the `/grounding/rebase` page, and a ToEE ch43 example.
- [Epistemic continuity ledger how-to](cli/summary_native_epistemic.md) — **Start here for verified "Who Knows What?" & faction-asymmetry continuity tracking.** `summary_native epistemic init | extract | approve | check | query`: closed-vocabulary plot secrets (`secrets.yaml`), single-chapter extraction (`--backend dgx` on Spark or cloud/CLI backends + `--dump-only`), Lean-4-verified mortality/knowledge/deception rules (`Metatheory.lean`), SHA-256 tamper-evident locks, and deterministic session-prep queries (`--secret`, `--actor`, `--faction`, `--matrix`, `--allow-unapproved`).
- [NPC dossier layout migration](cli/npc_dossiers_migration.md) — one-shot, two-step (`--propose` then `--apply`) move of loose `docs/npcs/*` into `distilled/` and `authored/`, with the GM classifying every file the tool cannot prove is distilled. Readers refuse with this command until it is run.
- [Provenance search how-to](cli/provenance_howto.md) — task-oriented walkthrough: find a fact and know whether to trust it, scope to canon, ask what was true at chapter N, resolve a name, compare two campaigns. **Start here.**
- [Library search how-to](cli/library_search_howto.md) — **Start here for searching your converted DMsGuild books.** `library build | refresh | search | status | verify-citation`: whole-section passages with full text, the `library:` + `env:` keys in `hypostasis.yaml`, every exit code and refusal, refreshing after you fix a book's JSON, and the agent workflow (search, read, verify every quote, cite `title (book id) — section`). No UI; hypostasis decides when to build. Dirty converted JSON is expected and is fixed in the JSON.
- [Provenance-aware search](cli/provenance_search.md) — the reference behind it: the two hand-authored files (`provenance.yaml`, per-campaign `corrections.yaml`), trust tiers, the corrections matching rule, all ten `check` findings. **Read this before hand-editing either file.**
- [Kanka publishing & NPC portraits how-to](cli/kanka_publishing_howto.md) — **Start here to publish finished campaigns to a unified hosted Kanka world.** Covers the three-repo split (`CampaignGenerator/kanka` code, `campaigns` world config/portraits/prompts/calendars, `campaigns-public` public text), `sync-to-kanka.py`, `sync-calendar-to-kanka.py`, `npc_wave_helper.py` (`inspect` / `upload` / `compact`), Free-tier 150 MB storage compaction, and troubleshooting.

## MCP servers

- [MCP servers](mcp/mcp_servers.md) — the five servers a campaign can wire into its `.mcp.json` (`campaign`, `5etools`, `registry`, `kanka`, `provenance`): what each is for, what gates it, how to wire one in. `provenance` is the only unpinned one.

## Web UI

- [Web UI overview](web/web_ui.md) — pages, stores, dev workflow.
- [UI configuration & persistence](web/web_ui_config_persistence.md) — `ui_config.yaml` model and the in-progress unification.
- [Session Doc Editor walkthrough](web/session_doc_editor.md) — button-by-button operator flow for the post-session pipeline in the browser.

## RLM (retrieval) pipeline

- [RLM architecture](rlm/rlm_architecture.md) — three-pile model, MCP surface, retrieval contract.
- [RLM pipeline](rlm/rlm_pipeline.md) — how retrieval feeds approved proposals into the render pipelines.
- [Retrieval architecture](rlm/retrieval_architecture.md) — palace internals, hierarchical descent, dirty-flag index lifecycle.
- [Dossier aliases](rlm/dossier_aliases.md) — dossier merge rules and cross-pipeline alias propagation.
- [refs.yaml reference](rlm/refs_yaml_reference.md) — full field reference for refs.yaml and refs.local.yaml (5etools MCP scope).

## For players

- [Voice guide](player/voice_guide.md) — how to write a per-character voice file the narrator will use.

## Specs

- [File formats](specs/formats.md) — input/output shapes for the major tools.
- [Incremental grounding and NPC updates](../specs/039-incremental-campaign-updates/spec.md) — draft specification of the remaining baseline, selected-source, sparse-evidence, review and native-publication gaps, grounded in the Chapter 75 workflow.

## Design notes

- [Campaign story state design](design/CampaignStoryState_design.md) and [Spec Kit input](design/CampaignStoryState_specify_input.md) — package-owned arc, clock, and calendar bookkeeping, with a rebuildable Relate index; scopes the first feature to imports, diagnostics, prep queries, and shared calendar calculations.

- [**The extraction contract, as built**](design/ExtractionContract_implementation.md) — **start here for #250.** What shipped (R1–R6), the two axes and why they are not one, the end-to-end workflow, every measurement the build moved, and what it deliberately does not do.
- [Extraction contract for `scene_extractions_*`](design/ExtractionContract_proposal.md) — **ratified and implemented (#250)**: what happens when a scene extraction's two sections carry the same span in conflicting copies. R1 refuse-and-flag (but two verbatim copies are never a conflict), R2 a transcription garble is a ground-truth defect fixed per-cue in the `.cleaned.vtt`, R3 refuse-and-flag on editorial brackets inside a verbatim span — with the measured interruption cost of each, and why the model is not the flagger. Plus R4 (corrections become cue-indexed data; `.cleaned.vtt` becomes generated), R5 (`smoothed/` stops claiming verbatim, so the contract binds `new/`) and R6 — each with the options that lost. **This is the *why*; the build record is the doc above it.**
- [Quote verification handoff](design/QuoteVerification_handoff.md) — **pick-up note**: what 007 shipped, the three findings that outlived it (DeepSeek was not the problem; D1's 64% was measuring a bug; the failure mode is stitching), which corpora are worth re-extracting, and how to start the follow-up feature.
- [Source tree restructure](design/SourceTreeRestructure.md) — splits the 62 flat root scripts into subsystem packages under `pipelines/`, `entity_registry/`, and `session_doc/`, grouped by pipeline; migration complete.
- [RLM paper comparison](design/rlm_paper_comparison.md) — how this system relates to (and diverges from) the published RLM paper.
- [Chapter-extract consolidation (killed)](design/ChapterExtractConsolidation_killed.md) — why consolidating the three extract passes into one per-chapter extract regressed all three grounding docs, and the depth-vs-breadth lesson.
- [Ensemble grounding investigation](design/EnsembleGroundingInvestigation.md) — the "stamped ch62, contains ch61" hunt: four defects sharing one pattern (the pipeline computes a signal, serialises it, then ignores it), what shipped (#194/#197/#200), what is still open (#199/#201/#202), and the measurements + dead-end hypotheses worth not re-deriving.
- [**The genre rulebook as a file, as built**](design/GenreRulebook_implementation.md) — **start here for #276.** Why the rulebook lived in three places, why fix 1 (gate the delimited block on size, not newlines) shipped alone ahead of the ruling, and what fix 2 replaced it with. Holds the decision table with the options that lost, and the build's two transferable findings: a diff must be shaped like the data (word runs, not lines, when one copy is flattened), and **a rule that agrees with the model's default proves nothing about whether the rulebook is being read** — which is why one campaign's silent failure stayed invisible for ten sessions while two others looked fine.
- [**Narration — what to do next, in order**](design/NarrationNextSteps_handoff.md) — **start here to pick narration work back up.** The ordered plan across all three repos, the one decision that blocks the biggest win (where the genre rulebook lives: #276 fix 2 vs #220), the two tracks that outrank it on importance without blocking it, and a re-verify block because the plan has a shelf life.
- [#245 follow-ups — execution handoff](design/Issue245Followups_handoff.md) — the six work orders that came out of the Fable-vs-Opus narration benchmark, with a 2026-08-11 status table (five landed) and the standing constraints that bind them. **Start here for what the narration pipeline's current shape was built from**; the surviving item is the capstone re-render, never run.
- [**Player identity — where it lives today**](design/PlayerIdentity.md) — **start here before adding a `players.yaml`.** There is no player model: fourteen stores record some projection of the same person, joined by five keys. Everything that fails loudly is a *path* or an exact-match refusal; everything that fails silently is a *name approximately matched* — including the first-name prefix rule behind voice and example routing, which is a similarity-based identity assertion this codebase forbids everywhere else. Holds the 2026-08-15 measurement: out-of-the-abyss is silently broken by the `Gyrgum` rename (no voice spec and no style examples reach that narrator), the obvious one-line repair converts the drop into a bleed that reaches all four, and `party.yaml`'s `player:` has exactly one production reader.
- [**Narration gap marking and the block editor**](design/NarrationGapEditor_proposal.md) — **start here for the narration split.** Narration asks one call to reshape the players' dialogue *and* author the scene, and when the contract forbids showing the GM the model resolves the conflict by silently handing the GM's narration to a player character — an attribution error invisible in the finished prose. Proposes marking those passages as gaps for the GM to write and a block editor where **every** block is editable, the model's prose as much as the gaps. Holds the six-draft evidence that the reassignment is prompt-caused not model-caused, the four-scene/four-narrator confirmation, the run where letting the model resolve its own gaps reproduced the original failure on the one passage they had protected, and two corpus problems found on the way: speaker labels are not uniform across sessions, and apostrophe convention differs per renderer.
- [Voice-critic alignment](design/VoiceCriticAlignment_proposal.md) — the narration rules live in **five** copies and nothing keeps them in agreement; the checker carries a hand-copied fork of the rulebook. Measures what the narrator receives vs what `/voice-critic` reads, why the critic finds no voice spec at all on the fable-era campaign (pre-#247 lookup), the doc-level budgets a per-scene critique structurally cannot evaluate, and the flattened-`narrate.genre` bug found on the way (#276, kostadis/mytools#125).

## Archive

Shipped plans, deprecated docs, and one-time audits — kept for rationale, not currency. See [`archive/`](archive/).

## Prospective narration-wiki workflow

The post-session Narration Wiki is available from `/workflow/wiki` and the
[`narration_wiki` CLI](cli/narration-wiki.md). It collects one selected
session, persists a deterministic baseline, requires independent GM rulings at
Gate 1 and Gate 2, and keeps campaign guidance isolated. Portable craft
knowledge is read from a compatible companion deployment that declares
contract version 1, `campaign-resolved` guidance, and both maintainer and
proposer roles; CampaignGenerator never writes that deployment.

The reusable color/resize/scrollbar requirement belongs in the project
constitution, but that governance change is deliberately deferred to GitHub
issue #360 and is not part of this feature.
