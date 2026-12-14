# Phase 0 Research: Campaign-Agnostic Who-Is-Who Identity Resolution

**Feature**: `062-who-is-who-cli`  
**Date**: 2026-12-14  
**Spec**: [spec.md](./spec.md)

## R1: Package Placement and CLI Registration

- **Decision**: Create package `pipelines/who_is_who/` exposing console script `who_is_who = "pipelines.who_is_who.cli:main"` in `pyproject.toml`, registered in `pipelines/cli.py` under `"Sources and entities"` (alongside `entity_registry` and `provenance`), with subcommands `prepare`, `run`, `evaluate`, `cards`, and `record` (plus `status` for machine-readable disk discovery shared by CLI and web UI).
- **Rationale**: Matches CampaignGenerator's package layout (`pipelines/summary_native/`, `pipelines/story/`, `pipelines/npc_agent/`) and satisfies `tests/test_layering.py` (engine packages never import `server/`) and `tests/test_cg_cli.py` (`cg who_is_who ...` auto-discovery without eager imports). Keeping `record` as an explicit subcommand separates card generation (`cards`, read-only on the campaign workspace) from writing `docs/identity/identity_rulings.yaml` (`record`, GM-decision application).
- **Alternatives considered**:
  - Placing code inside `entity_registry/`: rejected because who-is-who does not mutate `docs/entity_registry.yaml` and runs multi-arm LLM proposals + cross-chapter retrieval, which belongs in `pipelines/`.
  - Folding `record` into `cards` via a flag: rejected because emitting review cards and importing completed GM decisions are distinct lifecycle phases separated by a human checkpoint (Constitution Principle II).

## R2: Source-Layer Resolution (`summaries` Default vs. `--source chapters`)

- **Decision**: Support `--source {summaries,chapters}` with default `summaries`.
  - In `summaries` mode, resolve chapters from `<campaign-dir>/summaries/` (or explicit `--summaries-dir`) using the same flat `*.md` layout and chapter-prefix parser as `pipelines.summary_native.validate` / `parse.py` (`schema.PREFIX_RE`). Reject duplicate chapter numbers in the same summary directory.
  - In `chapters` mode (`--source chapters`), resolve chapters strictly from `<campaign-dir>/docs/chapters/chapter_<N>*.md`.
  - Enforce **single-source provenance per run** with **no silent fallback**: if a chapter requested by a question is missing from the selected source layer, `prepare` fails with an explicit refusal naming the missing chapter, the active `--source`, and the alternate `--source` option if files exist there.
- **Rationale**: Directly implements GM ruling Q1: B, honors the 2026-11-13 ruling that summaries are authoritative and `docs/chapters/` is non-canon review prose, and upholds Constitution Principle XIII (no silent dual-location fallback probes).
- **Alternatives considered**:
  - Auto-falling back from `summaries/` to `docs/chapters/` per chapter: rejected because stale chapter splits could silently shadow corrected summaries and complicate single-run provenance.

## R3: Dynamic Party Context and Canon Candidate Assembly

- **Decision**:
  - Load party characters via `campaignlib.party_config.load_party_config(<campaign-dir>/config/party.yaml)` and render the system prompt's party roster dynamically from each character's `name`, `race`/`class`/`role`/`note` (and aliases if declared). Never embed Curse of Strahd names or campaign assumptions.
  - Load entity canon via `campaignlib.registry.load_registry(<campaign-dir>/docs/entity_registry.yaml)`.
  - Optionally load `<campaign-dir>/notes/vtt_known_additions.md` (if present) using the existing `- **Name** — note` parser, tagging those candidates with `source: "known_addition"` while succeeding cleanly when the file is absent.
  - Match canon candidates against each question's `surface` + `question` (and optional human-only `reviewer_evidence`, which is used only for candidate matching and never forwarded to the model prompt) via word-boundary matching on canonical names and declared aliases (length > 2).
- **Rationale**: Reuses CampaignGenerator's canonical loaders (Constitution Principle V) and eliminates both Curse of the Hags hard-coding defects from issue #712.
- **Alternatives considered**:
  - Raw `yaml.safe_load` of `party.yaml` and `entity_registry.yaml`: rejected because `campaignlib.party_config` and `campaignlib.registry` already enforce schema validation and catch misplaced legacy fields cleanly.

## R4: Cross-Chapter Retrieval Frozen in `prepare` (Retrieval/Render Separation)

- **Decision**: Perform all cross-chapter evidence retrieval during `prepare` inside a dedicated retrieval module (`pipelines/who_is_who/retrieval.py`), writing top-K chapter-labelled excerpts into `payload.json` before any model call occurs. `run.py` never imports or invokes retrieval.
  - **Cue extraction**: Deterministically extract distinctive non-stopword tokens and noun phrases from each question's `surface` and `question` (plus matched canon candidate names).
  - **In `summaries` mode**: When a MemPalace palace is configured/reachable (via `pipelines.rlm.mempalace_client.MempalaceClient`, Constitution Principle V) and `--no-index` is not passed, query indexed summary hits scoped to the campaign and map each hit back to its authoritative summary file on disk (verifying the excerpt verbatim against disk per Principle I). Always augment/fall back cleanly to deterministic lexical cue scoring (BM25/TF-IDF-like token overlap + exact phrase bonus) over all other chapters in the selected summary directory so preparation works offline and when no index exists.
  - **In `chapters` mode**: Run deterministic lexical cue scoring over all other `docs/chapters/chapter_*.md` files (excluding the question's own chapter, which is already sent in full).
  - **Hit bounds**: Freeze up to `--max-cross-hits` (default `5`) chapter-labelled excerpts per question, each bounded to a clean paragraph/window around the match, carrying `{chapter, file, excerpt, retrieval_method, score}` plus the source file's SHA-256 in `input_hashes.json`.
- **Rationale**: Strictly satisfies Constitution Principle III and passes `tests/test_retrieve_render_isolation.py` by separating retrieval (`prepare.py` / `retrieval.py`) from model calls (`run.py`) across the frozen `payload.json` boundary on disk. Also guarantees Principle I (disk is truth: every frozen excerpt is sliced from and hashed against disk files, never trusting a vector DB snippet unchecked).
- **Alternatives considered**:
  - Letting the LLM call search tools during `run`: rejected because it violates Principle III (retrieval mixed with render), makes runs non-reproducible, and breaks exact-substring provenance auditing.
  - Requiring MemPalace / zvec-grep unconditionally: rejected because unrecorded campaigns (`--source chapters`) and fresh workspaces without an index must still resolve cross-chapter clues cleanly.

## R5: LLM Execution Seam, Multi-Arm Runner, and Explicit Selection

- **Decision**:
  - Register backend flags on `who_is_who run` exclusively via `campaignlib.api.client.add_backend_args(parser, default_backend="anthropic")` plus `--model` and explicit arm selection `--arm {context,question_only,cross_chapter}` (repeatable; default all three when omitted on CLI, explicit checkbox set in UI with empty selection refused).
  - Construct clients through `campaignlib.api.client.client_from_args(args)` and invoke `call_api(...)` inside `pipelines/who_is_who/run.py`.
  - Support explicit chapter filtering (`--chapters 3 12 25`): if `--chapters` is supplied as empty or contains any chapter absent from `payload.json`, fail fast with exit code 2 (refusal) listing available chapters — never silently expanding to all chapters (Constitution Principle X).
  - Enforce one model call per `(chapter, arm)` with configurable `--workers` (default `4`), atomic writes to `<run>/<arm>/<chapter_key>.response.json` + `<chapter_key>.record.json`, automatic retention of already-completed pairs unless `--force` is passed, one retry on malformed JSON or question-coverage mismatch, and preservation of failed raw output under `<run>/<arm>/failed-attempts/`.
  - Build system prompt dynamically from `payload["party"]` and `payload["source_mode"]`. Require every evidence quote in `cross_chapter` (and allow optional chapter label in `context`, defaulting to the question's own chapter) to include `{"chapter": <int>, "quote": "<exact substring>"}`.
- **Rationale**: Honors Constitution Principles V, VIII, X, and XII, keeps compatibility with all CampaignGenerator backends (`anthropic`, `claude-code`, `codex-cli`, `agy`, `dgx`, `openrouter`), and preserves the proven experimental controls (`context` and `question_only`) alongside the new `cross_chapter` arm.
- **Alternatives considered**:
  - Hard-coding `--backend claude-code` and `--effort` as in the prototype `run_models.py`: rejected because it drifts from CampaignGenerator's unified backend/effort flag vocabulary (`--claude-code-effort`, `--codex-reasoning-effort`, `--agy-effort`) enforced by `add_backend_args`.

## R6: Private Runtime Guard (Keeping Campaign Prose Out of Git)

- **Decision**: Implement `pipelines/who_is_who/git_guard.py` used by `prepare`, `run`, `evaluate`, and `cards`:
  - Check whether the resolved `--run` directory lies inside a git working tree (`git rev-parse --show-toplevel`).
  - If inside a git working tree, verify via `git check-ignore -q <run_dir>` that the path is git-ignored. If NOT ignored (i.e. git would track campaign prose, payloads, prompts, or raw responses), refuse with exit code 2 and instruct the operator to choose a path outside git or inside a git-ignored directory (e.g., `private-runtime/` or a scratchpad outside the repo).
  - Never disable this guard silently; only outside-git or git-ignored paths are permitted.
- **Rationale**: Directly enforces FR-009 / SC-006 ("keeps campaign text, prompts and raw responses out of git") across both CLI and web UI invocations.
- **Alternatives considered**:
  - Relying solely on documentation or `.gitignore` templates: rejected because a single mistyped `--run ./out` inside a campaign repo could leak raw prompts and campaign prose into `git status`.

## R7: Deterministic Verification and Forward-Leak Classification (`evaluate`)

- **Decision**: Implement pure deterministic verification in `pipelines/who_is_who/evaluate.py` (zero LLM imports; guarded by unit tests):
  - **Typographic normalization**: Match `surface` and each `evidence[].quote` against the cited chapter's text in `payload.json` (the chapter's full text for the question's own chapter, or the frozen `cross_chapter_hits` excerpts and/or full chapter text stored for cited cross-chapters). Normalize only curly vs. straight quotes/apostrophes (`‘’`→`'`, `“”`→`"`) during matching, while recording the exact source substring from disk (`verbatim_quote`) — eliminating the 9/9 typographic false failures observed in the CoS experiment while still catching every real paraphrase or fabrication.
  - **Wrong-chapter detection**: If a quote is not found in its cited chapter, scan the other supplied chapters in the payload; if found elsewhere, report `quote found in chapter X, not cited chapter Y`.
  - **Temporal / forward-leak classification**: For every verified quote with `quote_chapter`, classify `temporal_relation`:
    - `quote_chapter < question_chapter` → `"earlier"`
    - `quote_chapter == question_chapter` → `"same"`
    - `quote_chapter > question_chapter` → `"later"`
    Set proposal-level `has_forward_leak: true` and record `forward_leak_chapters: [...]` whenever any evidence quote is `"later"`.
  - **Canon-note dependency flag**: Flag `canon_note_dependent: true` when the candidate's name does not appear in any verified evidence quote's chapter text (only in supplied canon/registry/known-additions notes), or when the model's reason explicitly cites a canon note / alias note rather than chapter prose.
  - **Arm summary**: Compute per-arm totals (referents judged, relation distribution, positive-by-confidence, error counts, forward-leak counts, canon-note counts, control abstention rate, and cross-chapter lift over `context`). Write atomically to `<run>/report.json` and `<run>/report.md`.
- **Rationale**: Directly implements FR-010, FR-011, FR-012, and SC-002/SC-003/SC-004, matching the exact lessons learned from `experiments/20261107-cos-identity-series/README.md` (curly-quote normalization, forward-leak separation, canon-note flagging).
- **Alternatives considered**:
  - Fuzzy/edit-distance quote matching: rejected because Constitution Principle IV forbids loosening verbatim traceability beyond typographic quote marks.

## R8: Review-Pages Card Emission (`cards`) and Rulings Persistence (`record`)

- **Decision**:
  - **`cards` subcommand**: Consumes `<run>/report.json` and `<run>/payload.json` to emit `review-pages`-compatible `<out>/review_items.json` and `<out>/review_map.json` (adhering strictly to `review-pages/references/inputs.md`):
    - Root `reviewKind: "decision"`, unique `reviewId`, clear `title`, `lede`, and `footer` (summarizing non-card items: `distinct_referents`, `ambiguous`, and errored referents so nothing is silently hidden).
    - Default filter: verified positive proposals (`same_referent`, `overlap_or_membership`) with zero verification errors, selecting `--arm` (default: `cross_chapter` if evaluated, else `context`), with `--include-distinct` / `--include-ambiguous` optional flags.
    - Each card shows: question + chapter + surface in context (`sourcePassage` = exact surrounding passage from the chapter), exact before → after identity outcome (`fullPassage`: `unidentified ("<surface>") -> <candidate>` or `<candidate> (member)`), chapter-cited verified quotes in `ev` with explicit badges (`[FORWARD CLUE — Ch. N; do not rewrite Ch. M summary]` and `[CANON NOTE DEPENDENT]`), `guess` (`approve` for grounded proposals, `reject` or `discuss` when canon-note-only or low confidence), `guessWhy`, and explicit `picks` (`["Keep unnamed (as-is)", "Distinct / not this character"]` plus `pickTexts` explaining exact non-edit ruling consequences; custom identity entered via Discuss/note or explicit custom-pick ruling).
    - If `--build-bundle` is passed (or when `review-pages`'s `build_pages.py` is located via `$SKILL_ROOT/review-pages/scripts/build_pages.py` or `--review-pages-dir`), optionally builds the offline HTML bundle in `<out>/bundle/` so the web UI can link directly to it. Always emits standalone `review_items.json` + `review_map.json` cleanly even without the external skill directory installed (so tests and CI stay 100% self-contained).
  - **`record` subcommand**: Consumes either `review-pages` `read_results.py` output JSON (`review-results.json`) or a direct decisions JSON + `<out>/review_map.json`, and deterministically updates `<campaign-dir>/docs/identity/identity_rulings.yaml`:
    - Preserves all unrelated existing rulings untouched (atomic YAML write).
    - Maps `approve` → approved identity (`status: "ruled"`), `Keep unnamed (as-is)` / `reject` → `status: "keep_unnamed"` or `"rejected"`, custom identity (explicit custom ruling field or structured override) → `status: "ruled"` with `source: "gm_custom"`, and refuses to auto-record unresolved `discuss` items without explicit resolution (reports them cleanly as pending).
    - Detects conflicts when an incoming ruling targets an existing `(question_id)` or `(chapter, surface)` already ruled with a different decision: refuses by default (exit 2) listing the conflicts unless `--force` is explicitly passed to supersede the prior entry (retaining a `supersedes` audit note).
    - Never touches `docs/chapters/`, `summaries/`, or `docs/entity_registry.yaml`.
- **Rationale**: Satisfies FR-013, FR-014, FR-015, SC-006, and SC-007 while cleanly integrating with the existing `review-pages` ecosystem without creating a duplicate HTML renderer or violating separation of concerns.
- **Alternatives considered**:
  - Building a bespoke HTML card viewer inside CampaignGenerator: rejected because `review-pages` already owns paginated mobile/Tailscale review, receipts, and save-conflict handling, and issue #712 explicitly asks to emit `review-pages` cards.

## R9: Web UI Parity Surface (Constitution Principle XI)

- **Decision**:
  - **Backend router (`server/routers/who_is_who.py`)**, mounted at `/api/who-is-who` in `server/main.py`:
    - `GET /api/who-is-who/status?run_dir=...&campaign_dir=...`: Pure disk discovery (no LLM, no mutation) returning run existence, source mode, frozen chapter list, per-arm completion matrix, verification summary from `report.json` (if present), card/bundle presence, and count of existing entries in `docs/identity/identity_rulings.yaml`.
    - `POST /api/who-is-who/prepare`: Validates request via strict Pydantic model (`extra="forbid"`), spawns `who_is_who prepare ...` via `server.subprocess_runner.stream_subprocess` (SSE).
    - `POST /api/who-is-who/run`: Resolves backend/model/effort/batch strictly through `server.platform_config_service.resolve_selection` + `selection_cli_args` (never assembling `--backend`/`--batch` literals in the router, satisfying `tests/test_backend_seam_guardrails.py`), refuses empty `arms` or empty `chapters` list with HTTP 422 (Constitution Principle X), and streams `who_is_who run ...` via SSE.
    - `POST /api/who-is-who/evaluate`: Streams `who_is_who evaluate ...` via SSE.
    - `POST /api/who-is-who/cards`: Streams `who_is_who cards ...` via SSE.
    - `POST /api/who-is-who/record`: Streams `who_is_who record ...` via SSE.
  - **Frontend view (`frontend/src/views/npcs/WhoIsWho.vue`)** + API client (`frontend/src/api/whoIsWho.ts`), routed at `/npcs/who-is-who` in `frontend/src/router.ts` and linked in `AppSidebar.vue` under the `NPCS` section (next to `NPC Dossiers` and `Shared review`):
    - Lets the GM configure campaign dir, questions file, run dir, source mode (`summaries` / `chapters`), arms (`context`, `question_only`, `cross_chapter`), explicit chapter selector (populated from disk after `prepare`, with explicit "Select all" / "Clear" buttons and refusal when empty), model/backend/effort (using existing platform/model selection patterns), and `--force`.
    - Displays disk-discovered stage progress, verification counts (errors, forward clues, canon-note flags, arm comparison table), and generated review-card / bundle paths, plus the trigger for `record` once GM review decisions are saved.
    - Never embeds inline autonomous approval or overrides GM judgment (Constitution Principle IX).
- **Rationale**: Satisfies Q2: B and Constitution Principles VI, VIII, IX, X, XI, and XII cleanly, mirroring the exact architecture of `server/routers/story.py`, `server/routers/narration_wiki.py`, and `frontend/src/views/setup/StoryMigration.vue`.
- **Alternatives considered**:
  - Placing the UI under `/setup/`: rejected because `who-is-who` is an ongoing NPC identity resolution workflow that feeds `docs/identity/identity_rulings.yaml` for summary-native NPC dossiers, so `/npcs/who-is-who` matches the GM's mental model better.
