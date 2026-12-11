# Architecture

System map for CampaignGenerator. Read this first when starting feature work; drill into the per-area docs in [Detailed docs](#detailed-docs) when you need depth.

## What this system is

A D&D session-prep + post-session toolkit. It assembles markdown grounding docs and Zoom transcripts, calls the Claude API to generate prep beats, scene extractions, and narrative documents, and exposes the whole thing through a Vue/FastAPI web UI on top of a CLI library. Markdown files on disk are the source of truth; Claude is a renderer between human checkpoints.

Hard rules — see [Critical rules](../../CLAUDE.md#critical-rules-apply-to-every-task):
 - All Claude API calls go through [`campaignlib.py`](../../campaignlib.py). Direct `import anthropic` is used internally by `campaignlib.py` to create the client.
- Render pipelines never consume raw retrieval output. They read a human-approved `docs/dossier_proposal.md`. Enforced by [`tests/test_retrieve_render_isolation.py`](../../tests/test_retrieve_render_isolation.py).
- LLM extracts → human reviews → LLM renders. Scope/ordering/attribution decisions need a human checkpoint.

## High-level diagram

```mermaid
flowchart TB
    subgraph User["User entry points"]
        CLI["CLI scripts (prep, sd_consistency, sd_plan, sd_narrate, polish, …)"]
        Web["Web UI (Vue 3, experimental routes: /api/experimental, /api/setup)"]
    end

    subgraph Server["FastAPI server (server/)"]
        Main["main.py — mounts /api/* + Vue dist"]
        Routers["routers/* — one per domain (including /api/experimental, /api/setup, /api/editor)"]
    SubRun["subprocess_runner.py — SSE stream of CLI output"]
    Cfg["PlatformConfigService — config.yaml, platform.yaml,<br/>.campaigngenerator.local.yaml + per-service config services"]
    end

    subgraph Core["Core library"]
        Lib["campaignlib.py — API surface (Claude calls, chunking, batch, logging)"]
    end

    subgraph Pipelines["CLI pipelines (each is extract → human review → synthesize/render)"]
        Prep["Session prep: prep / planning / party / scene_extract"]
        Post["Post-session: enhance_summary / scene_extract / session_doc / polish"]
        Ground["Grounding: distill / campaign_state / make_tracking / arc_triggers"]
        RLM["RLM: rpg_retriever / fivetools_* / dossier_proposer / mempalace_client"]
    end

    subgraph Disk["Campaign workspace (on disk)"]
        Docs["docs/ — campaign_state.md, world_state.md, planning.md, party.md, npcs/*.md"]
        Sess["summaries/{session}/ — vtt, gm-assist, extractions, scene_extractions"]
        Cfgs["config.yaml + ui_config.yaml"]
    end

    subgraph External["External services"]
        Claude["Anthropic API (Claude)"]
        MCP["MCP server (mcp_server) → MemPalace + 5etools"]
    end

    Web --> Main
    Main --> Routers
    Routers --> SubRun
    SubRun --> CLI
    Routers --> Cfg
    Cfg --> Cfgs
    CLI --> Lib
    Lib --> Claude
    CLI --> Pipelines
    Pipelines --> Disk
    Pipelines --> Lib
    RLM --> MCP
    MCP --> Disk
```

## Pipeline data flows

Two pipelines, one CLI/UI surface. Every arrow that crosses a HUMAN REVIEW box is a gating checkpoint — that's where the LLM has done a rendering pass and a human imposes structure before the next call (see the global "LLMs render, humans decide" rule in `~/.claude/CLAUDE.md`).

### Post-session pipeline
```
flowchart LR
    VTT[("Zoom .vtt<br/>transcript")]
    GM[("gm-assist.md<br/>(human recap)")]
    
    ES["Stage 1<br/><b>enhance_summary</b><br/>(supports --batch, --collect)"]
    SS[("session-summary.md<br/>◄ HUMAN REVIEW")]
    
    SE["Stage 2<br/><b>scene_extract</b><br/>(per-scene · cached VTT · --batch, --collect)"]
    SX[("scene_extractions/NN_*.md<br/>◄ HUMAN REVIEW")]
    
    SD["Stage 3<br/><b>sd_consistency / sd_plan / sd_narrate</b><br/>(3 LLM passes via session_doc/ helpers)"]
    NARR[("narration/session_doc_scene_NN_*.md<br/>◄ HUMAN REVIEW")]
    
    AS["Stage 4<br/><b>assemble</b>"]
    DOC[("session_doc.md")]
    POL[("polish (optional experimental refinement)")]

    VTT --> ES
    GM  --> ES
    ES  --> SS
    VTT --> SE
    SS  --> SE
    SE  --> SX
    SX  --> SD
    SD  --> NARR
    NARR --> AS
    AS  --> DOC
    DOC --> POL
    SX  -.-> QLED
    VTT -.-> QLED
```

Side-pipelines that build the grounding docs the above and `prep` consume (run periodically, not per-session):

```mermaid
flowchart LR
    SUMS[("summaries/*.md<br/>(rolling session log)")]
    PDFS[("D&D Beyond PDFs")]
    MOD[("adventure module .md")]

    DS["dnd_sheet"] --> CHARS[("characters/*.md")]
    MT["make_tracking"] --> TRK[("tracking.txt")]
    TRK --> CS["campaign_state"]
    SUMS --> CS --> CSDOC[("docs/campaign_state.md")]
    SUMS --> DI["distill"] --> WS[("docs/world_state.md")]
    CHARS --> PT["party"] --> PD[("docs/party.md")]
    SUMS --> PT
    SUMS --> PLAN["planning<br/>(--build-dossiers,<br/>then synthesize)"] --> PLDOC[("docs/planning.md")]
    PLAN --> DOSS[("docs/npcs/distilled/*.md<br/>distilled dossiers")]

    DOSS -. alias normalization .-> CS
    DOSS -. alias normalization .-> DI
    DOSS -. alias normalization .-> PT
    DOSS -. alias normalization .-> SE2["scene_extract /<br/>sd_narrate"]
```

### RLM retrieval pipeline

Three-state retrieval feeds a human-approved proposal file; render pipelines refuse to run without it.

```mermaid
flowchart LR
    Q[("Query<br/>(beat / NPC / faction)")]

    subgraph Sources["Three piles"]
        DRW[("MemPalace drawers<br/>(already ingested)")]
        FT[("5etools-kostadis<br/>canonical JSON on disk")]
        RPGLIB[("rpglib PDFs<br/>(not yet converted)")]
    end

    RR["rpg_retriever<br/>(retrieve)"]
    DRW --> RR
    FTC["fivetools_catalog<br/>(name index, mtime-cached)"] --> RR
    FT --> FTC
    RPGLIB --> RR

    Q --> RR

    HITS[("Tiered hits:<br/>drawer · statblock ·<br/>candidate (cheap/expensive)")]
    RR --> HITS

    DP["dossier_proposer"]
    HITS --> DP
    PROP[("docs/dossier_proposal.md<br/>◄ HUMAN APPROVES (header line)")]
    DP --> PROP

    SUGG["suggest_conversion<br/>(builds convert+ingest hint)"]
    HITS --> SUGG

    subgraph Ingest["Ingest path (explicit, never auto)"]
        CB["convert_book<br/>(pdf-translators wrapper)"]
        FI["fivetools_ingest<br/>(JSON → MemPalace drawers)"]
        FR["fivetools_render.py<br/>fivetools_copy.py<br/>(_copy resolve · entity → prose)"]
    end
    RPGLIB --> CB --> FI
    FT --> FI
    FI --> FR
    FR --> DRW

    LOAD["proposal_loader.py<br/>require_approved_proposal()"]
    PROP --> LOAD

    subgraph Render["Render pipelines (gated)"]
        PR["prep"]
        SDP["sd_narrate"]
        PLN["planning"]
    end
    LOAD --> PR
    LOAD --> SDP
    LOAD --> PLN

    MCP["mcp_server<br/>(rpg_search · propose_dossier · suggest_conversion)"]
    MCP -.-> RR
    MCP -.-> DP
    MCP -.-> SUGG
```

Detail: [`docs/cli/session_doc_pipeline.md`](../cli/session_doc_pipeline.md), [`docs/cli/session_prep_workflow.md`](../cli/session_prep_workflow.md), [`docs/rlm/rlm_pipeline.md`](../rlm/rlm_pipeline.md), [`docs/rlm/rlm_architecture.md`](../rlm/rlm_architecture.md), [`docs/rlm/retrieval_architecture.md`](../rlm/retrieval_architecture.md), [`docs/rlm/dossier_aliases.md`](../rlm/dossier_aliases.md).

## Layer 1 — Core library

[`campaignlib.py`](../../campaignlib.py) is the only module that talks to the Anthropic SDK. Every script imports from it. Group of responsibilities:

| Concern | Key functions |
|---|---|
| Config loading | `find_default_config`, `load_config`, `load_file`, `load_file_optional`, `assemble_docs` |
| Claude calls | `make_client`, `call_api`, `call_api_with_tools`, `stream_api` (auto-retries on rate limit/overload/timeout) |
| Batch API | `build_batch_request`, `submit_batch`, `poll_batch`, `collect_batch`, `write_batch_sidecar`, `read_batch_sidecar` |
| Pipeline helpers | `prepare_chunks`, `run_extract_pipeline`, `run_synthesize_pipeline`, `run_scene_extraction`, `plan_scene_extraction` |
| Dossier/alias | `parse_dossier`, `build_alias_normalizer`, `load_alias_map`, `format_npc_roster`, `extract_player_character_map` |
| VTT | `normalize_vtt_speakers`, `normalize_base64_images`, `parse_gmassist_scenes` |
| I/O | `save_log`, `copy_to_clipboard`, `utc_now_iso` |

`stream_api` and `call_api` already retry transient errors — do not wrap them in another retry loop.

## Layer 2 — Web server (FastAPI)

Entry point: [`startup`](../../startup) builds the frontend then runs `python -m server.main`.

[`server/main.py`](../../server/main.py) mounts nine routers under `/api/*` plus the Vue SPA at `/` (catch-all serves `index.html`):

| Router | Prefix | File |
|---|---|---|
| Config | `/api/config` | [`server/routers/config_routes.py`](../../server/routers/config_routes.py) |
| Grounding docs | `/api/grounding` | [`server/routers/grounding.py`](../../server/routers/grounding.py) |
| Session prep | `/api/prep` | [`server/routers/prep.py`](../../server/routers/prep.py) |
| Setup | `/api/setup` | [`server/routers/setup.py`](../../server/routers/setup.py) |
| Scene editor | `/api/editor` | [`server/routers/scene_editor.py`](../../server/routers/scene_editor.py) |
| Connection graph | `/api/connections` | [`server/routers/connections.py`](../../server/routers/connections.py) |
| State projection | `/api/projections` | [`server/routers/projections.py`](../../server/routers/projections.py) |

> This table and the "nine routers" count above are known to have drifted further than the one row
> `006-state-projection-service` added — `ensemble`, `planning_routes` and `party_routes` are also
> mounted in [`server/main.py`](../../server/main.py) and are not listed. That drift predates this
> feature and is tracked separately as [issue #215](https://github.com/kostadis/CampaignGenerator/issues/215),
> not fixed here.

Long-running endpoints spawn the underlying CLI script via [`server/subprocess_runner.py`](../../server/subprocess_runner.py) and stream stdout as Server-Sent Events. Each run is also persisted as a markdown log in `<cwd>/logs/`.

[`server/platform_config_service.py:PlatformConfigService`](../../server/platform_config_service.py) owns the **platform** tier: `config.yaml` (tracked, human-only, never machine-written), `platform.yaml` (`runtime.default_model` + `session_dir`) and `.campaigngenerator.local.yaml` (gitignored). It is constructed at boot in [`server/main.py`](../../server/main.py) and stashed on `app.state.platform`; routers reach it through the request, and `resolve_default_model` resolves every `/run/*` model field through it. Path resolution and atomic-rename writes live in the service; routers never touch YAML files.

Each **service** owns its own strict document beside it — `session_doc.yaml`, `ensemble.yaml`, `grounding.yaml`, `party.yaml`, `planning.yaml` — with its own service class and typed route. There is no shared UI-state document and no generic section route: both were retired once the last six `ui.<section>` blobs turned out to be empty and unwritten. Full design: [`docs/core/configuration.md`](configuration.md); the series history is in [`docs/config/`](../config/README.md).

## Layer 3 — Frontend (Vue 3 + Pinia)

Entry: [`frontend/src/router.ts`](../../frontend/src/router.ts). The top-level views (`PrepTools.vue`, `GroundingDocs.vue`, etc.) are 77-byte `<router-view />` shells; the real screens are nested children:

- `/workflow/{config,vtt,extract,editor}` — post-session flow (see [`views/session/`](../../frontend/src/views/session/))
- `/grounding/{campaign-state,distill,party,planning}` — grounding-doc generators (see [`views/grounding/`](../../frontend/src/views/grounding/))
- `/prep/{session-prep,npc-table,query,connections}` — pre-session tools (see [`views/prep/`](../../frontend/src/views/prep/))
- `/setup/{dnd-sheet,make-tracking}` — workspace setup
- `/experimental/{enhance-recap,narrative}` — opt-in experiments
- `/settings` — campaign/session selection, model picker

Stores: [`stores/config.ts`](../../frontend/src/stores/config.ts) (ui_config + models + API key status), [`stores/process.ts`](../../frontend/src/stores/process.ts) (per-process `{output, status, returnCode}`).

API client + SSE: [`api/client.ts`](../../frontend/src/api/client.ts), [`api/sse.ts`](../../frontend/src/api/sse.ts).

Deeper UI docs: [`docs/web/web_ui.md`](../web/web_ui.md), [`docs/web/web_ui_config_persistence.md`](../web/web_ui_config_persistence.md).

## Layer 4 — CLI pipelines

Each pipeline follows the **extract → human review → synthesize/render** pattern. Per-script flags live in [`docs/cli/cli_tools.md`](../cli/cli_tools.md).

### Session prep (pre-session)

| Script | Role |
|---|---|
| [`prep.py`](../../pipelines/session_prep/prep.py) | Single mode (one call), pipeline mode (Lore Oracle → Encounter Architect → Voice Keeper), session mode (outline → per-beat encounters) |
| [`planning.py`](../../pipelines/grounding/planning.py) | Two-pass: extract NPC/faction state from summaries, synthesize into `planning.md`. `--build-dossiers` writes per-NPC files for human review before `--synthesize` |
| [`party.py`](../../pipelines/grounding/party.py) | Two-pass: arc-score candidate events from summaries + character sheets → `party.md` |
| [`dossier_proposer.py`](../../pipelines/rlm/dossier_proposer.py) | Proposes NPC dossiers from narrative text; writes `docs/dossier_proposal.md` (the human checkpoint between retrieval and render) |
| [`scene_extract.py`](../../session_doc/scene_extract.py) | Stage-2 scene-anchored extraction (per-scene verbatim moments). Supports Batch API |

End-to-end walkthrough: [`docs/cli/session_prep_workflow.md`](../cli/session_prep_workflow.md).

### Post-session (session → narrative document)

| Script | Role |
|---|---|
| [`enhance_summary.py`](../../session_doc/enhance_summary.py) | Stage 1: Zoom WebVTT + gm-assist → structured `session-summary.md` (cached system prefix) |
| [`scene_extract.py`](../../session_doc/scene_extract.py) | Stage 2: per-scene verbatim moments |
| [`sd_consistency.py`](../../session_doc/sd_consistency.py) / [`sd_plan.py`](../../session_doc/sd_plan.py) / [`sd_narrate.py`](../../session_doc/sd_narrate.py) | Three single-LLM-call tools (Pass 1 / Pass 3 / Pass 5) split from the old `session_doc.py`. Shared helpers live under [`session_doc/`](../../session_doc/). Read [`docs/cli/session_doc_pipeline.md`](../cli/session_doc_pipeline.md). |
| [`polish.py`](../../pipelines/ensemble/polish.py) | Agentic loop with tools (read/edit/insert/finish) — experimental |

### Grounding docs (long-lived state)

| Script | Output | Reads |
|---|---|---|
| [`distill.py`](../../pipelines/grounding/distill.py) | `docs/world_state.md` (lore, NPC/faction states) | summaries.md |
| [`campaign_state.py`](../../pipelines/grounding/campaign_state.py) | `docs/campaign_state.md` (what's done, active threads) | summaries.md |
| [`make_tracking.py`](../../pipelines/grounding/make_tracking.py) | per-character/faction arc tracking files | adventure module |
| [`arc_triggers.py`](../../pipelines/grounding/arc_triggers.py) | candidate trigger events from chronicle | mempalace |
| [`summary_native`](../../pipelines/summary_native/cli.py) | the fourth rendering path: drafts of all four grounding docs under `docs/summary_native/ch<since>-<until>/` (never the live files), every one from the chunked build below, under `state/` | reviewed structured summaries, parsed with no model. See [`docs/cli/summary_native_howto.md`](../cli/summary_native_howto.md) |

### Chunked state documents (summary-native, specs 033 and 034)

All four documents (`world_state`, `campaign_state`, `party`, `planning`) are built by one chunked path (spec 034 retired the one-shot party and planning builds, `--parts` and the upstream-draft flags). The steps are, each with its own subcommand. Code
decides scope, order and attribution (chunking, routing, timeline order, Key NPCs selection, audit
candidates); a model only reads one chunk at a time, writes prose, or judges one item, and code
checks every model output before anything downstream reads it.

| Step | Model? | What it does | Writes (under `<range>/state/`) |
|---|---|---|---|
| `extract` | yes (map) | per-chunk notes from whole chapters, then a code check (citations resolve in-chunk, quotations verbatim); multi-endpoint queue with a preflight | `notes/` (`manifest.json`, `chunkNN.*.{user,out}.md`, `*.checked.json`, `drops.md`), `runs/` |
| `synth <doc>` | yes (prose, one call per section; party also one per character) | code builds the timeline, completed list, NPC status table, `reference/` files, Audit section and reading contract; Key NPCs (world_state) and NPC Dossiers (planning) come from published dossiers (missing one refuses; `--fallback-npc-lines` per run); then `annotate` runs | `drafts/`, `runs/` |
| `annotate` | no | detectors append `⚠ later:` / `ℹ since:` / `⚠ unverified:` under a line; a line's text never changes | `drafts/annotations.md` (and the draft's annotations) |
| `audit` | yes (judge, one item per call) | tracking items: code picks candidate chapters, model judges, code accepts SUPPORTED only for a resolving citation and a verbatim span | `audit/` (`items.json`, `audit.json`, `audit.md`), `runs/` |

```text
docs/summary_native/ch<since>-<until>/
  manifest.json, chronology.md, dossiers/ …   ← 031 corpus (read-only to these steps)
  state/
    notes/  audit/  runs/<stamp>/
    drafts/  world_state.draft.md  campaign_state.draft.md  canon_events_timeline.md
             reference/{factions,npcs,locations,items,threads,threats}.md
             annotations.md  npc_status_report.md  key_npcs_report.md  budget_report.json
```

`party` and `planning` add three code decisions to the same shape:

- **Party attribution and level.** `extract` makes every `## Party` bullet name its subject; code attributes
  each note to a player character, `Party`, a companion or nobody (exact name or alias through the registry and
  `players.yaml`), and builds each character's `Level:` line solely from the character sheet (never
  falling back to summary `[LEVEL]` rows). Companions have no section but are seen by the overview and dynamics.
- **Thread identity comes from the registry.** `thread_attach` attaches a thread note to a ratified thread of
  `docs/thread_registry.yaml` by exact title or alias, and decides open or dormant; Active Plots is built from
  that, with the dormant notes in a code-built block of their own and the unratified notes in `reference/threads_unratified.md` (Active Plots carries only their count and a pointer). The extractor's own thread
  names are not identity (554 names, 550 seen once, on Out of the Abyss). `thread-propose` (a model step; its
  output is checked by `thread_check`) groups the unattached notes into proposals, and only a GM ratification
  (`thread_registry ratify --key`) writes the registry.
- **Arc-score candidates** are checked by `arc_check`: a cited, verbatim-trigger event, never a value.

Beyond 033's layout, `state/` gains `threads/` (`attach.json`, `propose.NN.{user,out}.md`, `propose_report.md`)
and, in `drafts/`, `party.draft.md`, `planning.draft.md`, `reference/party.md`, `party_report.md`,
`planning_npcs_report.md`, `threads_report.md`, `arc_report.md` and `budget_report.{party,planning}.json`.
`party_notes`, `thread_attach`, `thread_check` and `arc_check` are AST-guarded no-LLM like the modules below;
`thread_propose` and `synth` are the model steps.

Nothing outside `state/` is written (`tests/test_state_docs_no_live_writes.py`). Promotion is manual:
the drafts, the timeline and `reference/` are copied into the live `docs/`. The documents are an
index for session prep and the summaries stay the authority (`CLAUDE.md`, "Grounding docs are an
index"). `notes`, `state_sections`, `key_npcs`, `annotate` and `audit_select` are AST-guarded no-LLM
(`tests/test_summary_native_no_llm.py`). Operator guide:
[`docs/cli/summary_native_howto.md`](../cli/summary_native_howto.md), Step 5b.

### NPC dossiers (summary-native, spec 032)

Per-NPC dossiers built from the same reviewed summaries as the table above. Five `summary_native`
subcommands; exactly one calls a model.

| Subcommand | Model? | Output (under `docs/npcs/summary_native/ch<since>-<until>/`) | Reads |
|---|---|---|---|
| `npc-link` | no | `evidence/<stem>.md`, `link_manifest.json`, `link_report.{md,json}` | the 031 corpus, the entity registry, `players.yaml`, `canon.yaml link_rulings`, a packaged word list |
| `npc-draft` | **yes** | `draft/<stem>.md`, `draft/<stem>.verify.md`, `gm/<stem>.md`, `runs/<stamp>/` | evidence + the numbered `manual` list of the authored file (never `secrets`) |
| `npc-verify` | no | `draft/<stem>.verify.md` | a draft + its evidence |
| `npc-compose` | no | `gm/<stem>.md` (draft + Secrets) | a draft + `docs/npcs/authored/<slug>.authored.yaml` |
| `npc-publish` | no | `docs/npcs/<slug>.md`, `docs/npcs/summary_native/publish_log.json` | a GM dossier (or a hand-built dossier in `authored/`) |

```
 summaries ──build──▶ corpus ──npc-link──▶ evidence/<stem>.md      (code: every scene + moment naming the NPC)
                                              │
                                              ▼
                       npc-draft:  chunk(code) → map call → map check(code) → stitch(code) → reduce call → assemble(code)
                                              │  (one-shot mode: a single call)         │
                                              ▼                                          ▼
                                       draft/<stem>.md ──npc-verify──▶ draft/<stem>.verify.md   (exit 5 on any failure)
                                              │
                          authored/<slug>.authored.yaml  (manual → prompt;  secrets → compose only)
                                              ▼
                                   npc-compose ──▶ gm/<stem>.md ──npc-publish (explicit, GM-gated)──▶ docs/npcs/<slug>.md
```

- **Linking is a scope decision, so it is code.** Name forms are exact strings (headings, registry
  `name`/`aliases`); an ambiguous form (it names two `(type, canonical)`) or a generic one (a single word
  in the word list) is withheld and reported, never guessed. Only registry NPCs with `type: npc` and
  `scope: persistent` that are not in `players.yaml` `plays` are *global*, and only global NPCs are drafted.
- **Drafting is the only prose step.** Chunked mode (the default; whole chapters, 60000 characters) puts a
  code check between every model call and the next, so no model output feeds another unchecked. Defaults:
  `dgx` / `qwen3.8-flash-next` (local Spark); Claude by flag. The dgx endpoint resolves `--endpoint` >
  `DGX_ENDPOINT` > wiring `dgx_endpoint`.
- **Verification is mechanical trust.** Citations point at this NPC's own evidence, quotes are verbatim,
  History bullets are cited, every manual edit is cited at least once ("used", not "meaning survived").
- **Config:** `<config>/npc_dossiers.yaml` (strict; `npc_root`, selection thresholds, `draft.*`), served by
  `server/npc_dossiers_config.py`. The server and the CLI read it through the same loader.
- Drift-prevention guards: `tests/test_summary_native_no_llm.py` (every `npc_*` module but `npc_draft`
  is no-LLM), `tests/test_no_writes_to_authored.py`, `tests/test_no_loose_dossier_reads.py`.

Operator's manual: [`docs/cli/npc_dossiers_howto.md`](../cli/npc_dossiers_howto.md); layout migration:
[`docs/cli/npc_dossiers_migration.md`](../cli/npc_dossiers_migration.md).

### RLM / retrieval

| Script | Role |
|---|---|
| [`rpg_retriever.py`](../../pipelines/rlm/rpg_retriever.py) | Three-pile orchestrator (mempalace → 5etools → rpg-library) |
| [`fivetools_catalog.py`](../../pipelines/rlm/fivetools_catalog.py) | Mtime-cached name index over canonical 5etools data |
| [`fivetools_ingest.py`](../../pipelines/content_ingest/fivetools_ingest.py) | 5etools JSON → MemPalace drawer prose |
| [`mempalace_client.py`](../../pipelines/rlm/mempalace_client.py) | HTTP client for MemPalace search |
| [`dossier_proposer.py`](../../pipelines/rlm/dossier_proposer.py) | Retrieval → `docs/dossier_proposal.md` (human checkpoint) |
| [`proposal_loader.py`](../../pipelines/rlm/proposal_loader.py) | Render pipelines load approved proposals from here |
| [`mcp_server.py`](../../pipelines/rlm/mcp_server.py) | MCPServer stdio server: read campaign docs, write to `notes/` only, semantic search via mempalace |

Deep dives: [`docs/rlm/rlm_pipeline.md`](../rlm/rlm_pipeline.md), [`docs/rlm/rlm_architecture.md`](../rlm/rlm_architecture.md).

### Workspace setup

| Script | Role |
|---|---|
| [`new_workspace.py`](../../pipelines/workspace/new_workspace.py) | Skeleton: `config.yaml`, `docs/`, `voice/`, `examples/`, `summaries/` |
| [`dnd_sheet.py`](../../pipelines/content_ingest/dnd_sheet.py) | D&D Beyond PDF → markdown (vision API) |
| [`transform.py`](../../pipelines/session_prep/transform.py) | NotebookLLM dossier → prep beat format |
| [`scabard_sync.py`](../../scabard_sdk/scabard_sync.py) | Sync workspace ↔ Scabard |

## Data flow — on-disk state

The campaign workspace is the database. All long-lived state is markdown.

> This tree predates the config-isolation series (`docs/config/`) and is known to have drifted well
> beyond `config.yaml`/`ui_config.yaml` — `platform.yaml`, `.campaigngenerator.local.yaml`,
> `session_doc.yaml`, `ensemble.yaml`, `grounding.yaml`, `party.yaml` and `planning.yaml` all exist
> per-campaign and are not shown below. `docs/config/schema.md` is the current, accurate map of
> `config/`; that reconciliation is [issue #215](https://github.com/kostadis/CampaignGenerator/issues/215),
> not this one. The two lines this feature adds — `config/projections.yaml` and `docs/projections/`
> — are shown for completeness.

```
<campaign>/
  config.yaml                 # Tool config (paths, prompts, models)
  ui_config.yaml              # Web UI state (campaign_dir, session_dir, model selections)
  config/
    projections.yaml          # State Projection service config — docs/config/projection-isolation.md
                               #   (see docs/config/schema.md for the rest of config/ — #215)
  docs/
    campaign_state.md         ← campaign_state        → prep, session_doc, mcp
    world_state.md            ← distill               → prep, party, planning, session_doc, mcp
    planning.md               ← planning              → prep, scene_editor, mcp
    party.md                  ← party                 → prep, session_doc, mcp
    mechanics.md              ← (manual)              → optional grounding
    dossier_proposal.md       ← dossier_proposer      → render pipelines (human-approved)
    npcs/                     # published dossiers + three subdirectories (spec 032)
      <slug>.md               ← summary_native npc-publish (the only writer)  → gm-assistant skills
      authored/               ← the GM only: <slug>.authored.yaml (manual, secrets) + hand-built dossiers
      distilled/              ← planning --build-dossiers (the retired distilled pipeline; moved here by migration)
      summary_native/         ← npc-link / npc-draft / npc-verify / npc-compose; ch<since>-<until>/ + publish_log.json
    projections/              ← grounding_sections (state-projection service) → GM diff+promote
  voice/                      # Per-character narrator personality notes
  examples/                   # Handcrafted style examples for sd_narrate
  notes/                      # MCP server's only writable directory
  summaries.md                # Concatenated session summaries (input to distill, campaign_state)
  summaries/{session}/
    session.vtt               # Zoom transcript
    gm-assist.md              # GM recap (scene structure for enhance_summary + scene_extract)
    session-summary.md        ← enhance_summary        → scene_extract, sd_plan, sd_narrate
    scene_extractions/        ← scene_extract          → sd_plan, sd_narrate
```

Typical session lifecycle:
1. `enhance_summary` → `session-summary.md` from the VTT + gm-assist (supports `--batch`, `--collect`)
2. `scene_extract` → `scene_extractions/` (supports `--batch`, `--collect`)
3. `sd_consistency` (if --context) + `sd_plan` + `sd_narrate` → narration files (optional refinement via `polish`)
4. Append summary to `summaries.md`
5. `distill`, `campaign_state`, `planning`, `party` update grounding docs
6. Next session: `prep` reads all four grounding docs (including any polish feedback)

## MCP integration

[`mcp_server.py`](../../pipelines/rlm/mcp_server.py) is a MCPServer stdio server registered per campaign via `.mcp.json` ([template](../../.mcp.json.template)). Reads `CAMPAIGN_DIR` from env. Tools:

- Read-only document access: `read_document`, `search_document`, `list_sessions`, `list_files`, `list_notes`
- Write (into `<campaign_dir>/notes/` only): `write_note`, `append_note`
- Search / retrieval: `quick_search`, `grounded_search`, `query_lore` (mempalace index over session summaries), `rpg_search` (RLM tiered retrieval), `arc_triggers` (arc-score trigger candidates from the chronicle wing)
- Generation: `session_prep` (beat → encounter doc), `generate_npc_table`
- RLM proposal / conversion: `propose_dossier`, `suggest_conversion`
- Semantic search passes through to `mempalace.searcher.search_memories()` if MemPalace is installed

## Tests

Run: `python -m pytest tests/`. Notable structural tests:

- [`tests/test_retrieve_render_isolation.py`](../../tests/test_retrieve_render_isolation.py) — fails the build if any function body mixes a retrieval call (`retrieve`, `search_hierarchical`, `rpg_search`) with a render call (`stream_api`, `call_api`). Don't bypass — fix the structure.
- [`tests/test_require_proposal_cli.py`](../../tests/test_require_proposal_cli.py) — render pipelines must require an approved proposal file.
- [`tests/test_campaignlib_pipeline.py`](../../tests/test_campaignlib_pipeline.py) — extract/synthesize pipeline end-to-end.

Per-script tests live alongside (`test_prep.py`, `test_sd_split.py` / `test_session_doc_prompts.py` covered by `test_polish.py` etc., `test_scene_extract.py`, `test_planning.py`, `test_party.py`, `test_distill.py`, `test_campaign_state.py`, `test_dossier_proposer.py`, `test_rpg_retriever.py`, `test_fivetools_*`, `test_connections.py`, `test_editor_pipeline.py`, `test_batch_api.py`).

## Recurring concepts (read once, recognize forever)

- **Two-pass extract → synthesize.** Nearly every grounding-doc generator (`distill`, `campaign_state`, `party`, `planning`) chunks the input, asks the LLM to extract per chunk, then synthesizes one document from the pile of extractions. Re-runs reuse cached extractions on disk. Implementation: `run_extract_pipeline` + `run_synthesize_pipeline` in [`campaignlib.py`](../../campaignlib.py).

- **Scene-anchored extraction.** Stage 2 caches the full VTT in the system prompt and asks for one scene's quotes per call. Live (`run_scene_extraction`) and batch (`scene_extract.py:_submit_pending`) paths share the cache breakpoint so the prompt cache stays warm.

- **Alias normalization.** A single source of truth — frontmatter in `docs/npcs/distilled/*.md` (or the entity registry, when present) — feeds an `{canonical: [aliases]}` map into every extractor that crosses pipelines. Variants get rewritten *before the LLM sees them*; a "Known NPCs" roster is appended to the system prompt. Empty map = identity / no-op.

- **Batch mode (`--batch`).** `enhance_summary` and `scene_extract` submit via Anthropic Message Batches API for 50% off, prompt caching honoured. Three sub-modes: block-and-poll (default), `--submit-only` (sidecar, exit), `--collect` (read sidecar, retrieve). Sidecars live next to the output: `<output>.batch.json` or `<output-dir>/.batch.json`.

- **Three-state RLM retrieval.** Every hit is a *drawer* (already ingested), a *statblock* (already ingested), or a *candidate* — and candidates are tagged `cost="cheap"` (5etools JSON on disk, ready for `fivetools_ingest`) or `cost="expensive"` (rpglib PDF needing `convert_book` first). The retriever never fetches; it suggests.

- **Proposal-gate.** Render pipelines (`prep`, `sd_plan`, `planning`) refuse to use retrieval results unless a human has flipped the status line in `docs/dossier_proposal.md` to "approved". Enforced in [`proposal_loader.py`](../../pipelines/rlm/proposal_loader.py); the rule is documented in [`docs/rlm/rlm_pipeline.md`](../rlm/rlm_pipeline.md).

- **CLI ↔ UI symmetry.** The FastAPI server never reimplements logic — it shells out to CLI scripts. Fixing a bug in a script fixes it in the UI; exposing a CLI flag means adding it to the corresponding `_build_*_cmd()` in the router.

- **MCP boundary.** Anything that touches MemPalace goes through [`mempalace_client.py`](../../pipelines/rlm/mempalace_client.py). Anything that exposes CampaignGenerator capability *outward* to other Claude sessions goes through [`mcp_server.py`](../../pipelines/rlm/mcp_server.py). One file, one direction each.

## Common task → start here

A fast-orientation table for "I need to change X, where does it live?"

| If you want to… | Open this first |
|---|---|
| Add a new CLI tool | [`campaignlib.py`](../../campaignlib.py) intro + a small existing script like [`npc_table.py`](../../pipelines/grounding/npc_table.py) |
| Change Stage 1/2 prompts | `ENHANCE_SYSTEM_PREFIX` in [`enhance_summary.py`](../../session_doc/enhance_summary.py); `SCENE_EXTRACT_SYSTEM_PREFIX` in [`scene_extract.py`](../../session_doc/scene_extract.py) |
| Add `--batch` to another script | Copy the pattern from [`enhance_summary.py`](../../session_doc/enhance_summary.py) (`_submit`, `_collect_and_write`, sidecar). Helpers already exist in [`campaignlib.py`](../../campaignlib.py). |
| Touch retry / cache wiring | [`campaignlib.py`](../../campaignlib.py) `# ── API ──` and `# ── Batch API ──` sections (`_is_retryable`, `stream_api`, `build_batch_request`) |
| Add a new Web UI page | A small existing view like [`frontend/src/views/setup/MakeTracking.vue`](../../frontend/src/views/setup/MakeTracking.vue) and its router [`server/routers/setup.py`](../../server/routers/setup.py) |
| Stream a long-running script to the UI | [`server/subprocess_runner.py`](../../server/subprocess_runner.py) + a `StreamingResponse` endpoint in [`server/routers/scene_editor.py`](../../server/routers/scene_editor.py) |
| Persist a new UI setting | [`frontend/src/stores/config.ts`](../../frontend/src/stores/config.ts); use a `sd_*` / `prep_*` / etc. prefix listed in CLAUDE.md |
| Change scene-extraction file format | `format_scene_output` in [`campaignlib.py`](../../campaignlib.py) (live + batch share it) and [`session_doc/io.py:load_scene_extractions`](../../session_doc/io.py) |
| Resolve NPC name variants | [`campaignlib.py`](../../campaignlib.py) NPC alias section + [`docs/rlm/dossier_aliases.md`](../rlm/dossier_aliases.md) |
| Understand the narration | [`sd_narrate.py`](../../session_doc/sd_narrate.py) docstring + [`session_doc/narrate.py`](../../session_doc/narrate.py) (build_narrate_system / build_narrate_prompt) |
| Add an MCP tool | [`mcp_server.py`](../../pipelines/rlm/mcp_server.py); for MemPalace I/O use [`mempalace_client.py`](../../pipelines/rlm/mempalace_client.py) only |
| Change retrieval ranking / tiering | [`rpg_retriever.py`](../../pipelines/rlm/rpg_retriever.py) (`retrieve`); name-index changes in [`fivetools_catalog.py`](../../pipelines/rlm/fivetools_catalog.py) |
| Touch the proposal-gate | [`proposal_loader.py`](../../pipelines/rlm/proposal_loader.py) — `require_approved_proposal` is the choke point |
| Render a 5etools entity to prose | [`fivetools_render.py`](../../pipelines/content_ingest/fivetools_render.py) (`render_<type>` family); resolve `_copy` first via [`fivetools_copy.py`](../../pipelines/content_ingest/fivetools_copy.py) |
| Convert a new RPG PDF | [`convert_book.py`](../../pipelines/content_ingest/convert_book.py) (wraps pdf-translators); then [`fivetools_ingest.py`](../../pipelines/content_ingest/fivetools_ingest.py) — keep the steps explicit |
| Build grounding docs straight from reviewed session summaries (incl. the chunked `extract` → `synth` → `annotate` → `audit` build) | [`docs/cli/summary_native_howto.md`](../cli/summary_native_howto.md); code in [`pipelines/summary_native/`](../../pipelines/summary_native/cli.py) |
| Build, verify and publish NPC dossiers from reviewed summaries | [`docs/cli/npc_dossiers_howto.md`](../cli/npc_dossiers_howto.md); code in [`pipelines/summary_native/`](../../pipelines/summary_native/cli.py) (`npc_link`, `npc_draft`, `npc_verify`, `npc_compose`, `npc_publish`) |

## Detailed docs

When you need depth on one area, read the matching file:

| Need | File |
|---|---|
| Per-script CLI flags + new-campaign workflow | [`docs/cli/cli_tools.md`](../cli/cli_tools.md) |
| Post-session narration pipeline (sd_consistency / sd_plan / sd_narrate) | [`docs/cli/session_doc_pipeline.md`](../cli/session_doc_pipeline.md) |
| End-to-end session prep | [`docs/cli/session_prep_workflow.md`](../cli/session_prep_workflow.md) |
| Web UI screens, ui_config.yaml | [`docs/web/web_ui.md`](../web/web_ui.md), [`docs/web/web_ui_config_persistence.md`](../web/web_ui_config_persistence.md) |
| NPC dossiers from summaries (link → draft → verify → compose → publish) | [`docs/cli/npc_dossiers_howto.md`](../cli/npc_dossiers_howto.md), [`docs/cli/npc_dossiers_migration.md`](../cli/npc_dossiers_migration.md) |
| Dossier merge + cross-pipeline aliases | [`docs/rlm/dossier_aliases.md`](../rlm/dossier_aliases.md) |
| RLM retrieval/render separation, MCP | [`docs/rlm/rlm_pipeline.md`](../rlm/rlm_pipeline.md), [`docs/rlm/rlm_architecture.md`](../rlm/rlm_architecture.md) |
| Retrieval architecture | [`docs/rlm/retrieval_architecture.md`](../rlm/retrieval_architecture.md) |
| Per-tool input/output formats | [`docs/specs/formats.md`](../specs/formats.md) |
| Configuration storage / load / save across CLI + UI + server | [`docs/core/configuration.md`](configuration.md) |
