---

description: "Actionable, dependency-ordered task list for Campaign-Agnostic Who-Is-Who Identity Resolution (062-who-is-who-cli)"
---

# Tasks: Campaign-Agnostic Who-Is-Who Identity Resolution

**Input**: Design documents from `/specs/062-who-is-who-cli/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/cli.md`, `contracts/http-api.md`, `quickstart.md`

**Tests**: Included per user story to satisfy CampaignGenerator's verification discipline, constitutional guardrails (`test_retrieve_render_isolation.py`, `test_layering.py`, `test_backend_seam_guardrails.py`, `test_cg_cli.py`), and `plan.md` test targets.

**Organization**: Tasks are grouped by user story (P1 → P2 → P3) so each story is independently implementable and testable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`[US1]`..`[US5]`) — omitted in Setup, Foundational, and Polish phases
- Every task includes exact repository file path(s)

## Path Conventions

- CLI engine package: `pipelines/who_is_who/` (must never import `server/`)
- FastAPI thin router: `server/routers/who_is_who.py` + `server/main.py`
- Vue 3 frontend: `frontend/src/api/whoIsWho.ts`, `frontend/src/views/npcs/WhoIsWho.vue`, `frontend/src/router.ts`, `frontend/src/components/layout/AppSidebar.vue`
- Python tests: `tests/test_who_is_who_*.py`
- Frontend tests: `frontend/src/views/npcs/WhoIsWho.test.ts`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Package skeleton and console-script / `cg` command-discovery registration

- [X] T001 Create package initializer and module structure in `pipelines/who_is_who/__init__.py`
- [X] T002 [P] Register console script `who_is_who = "pipelines.who_is_who.cli:main"` in `pyproject.toml`
- [X] T003 [P] Register `who_is_who` description and `"Sources and entities"` group mapping in `pipelines/cli.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared schemas, git-safety guard, single-source campaign loaders, and CLI dispatch skeleton required by all user stories

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T004 Implement closed vocabularies (`SOURCE_MODES`, `ARMS`, `RELATIONS`, `CONFIDENCES`, `TEMPORAL_RELATIONS`, `RULING_STATUSES`), exit codes (`0`/`1`/`2`/`3`), and data models (`IdentityQuestion`, `PartyMember`, `CanonCandidate`, `CrossChapterHit`, `FrozenRunPackage`, `IdentityProposal`, `VerificationRow`, `IdentityRuling`) in `pipelines/who_is_who/schema.py`
- [X] T005 [P] Implement private-runtime git safety guard (`require_safe_run_dir` verifying non-repo or `git check-ignore -q`, refusing tracked unignored paths with exit 2) in `pipelines/who_is_who/git_guard.py`
- [X] T006 [P] Implement campaign loaders (`load_questions_file`, `load_party_roster` via `campaignlib.party_config.load_party_config`, `load_canon_candidates` via `campaignlib.registry.load_registry` + optional `notes/vtt_known_additions.md`, and single-source chapter resolvers for flat `*.md` under `summaries/`/`--summaries-dir` via `pipelines.summary_native.parse`/`schema` and `docs/chapters/chapter_*.md` with strict no-fallback refusal) in `pipelines/who_is_who/sources.py`
- [X] T007 Implement top-level `argparse` skeleton and unified exit-code / `--json` error handling (`prepare | run | evaluate | cards | record | status`) in `pipelines/who_is_who/cli.py`

**Checkpoint**: Foundation ready — user story phases can now proceed

---

## Phase 3: User Story 1 - Prepare and Run Unnamed-Character Proposals for Any Campaign (Priority: P1) 🎯 MVP

**Goal**: Enable any campaign (not Curse of the Hags) to freeze a campaign-agnostic question package using dynamic `party.yaml` + `entity_registry.yaml` (with `summaries/` default and explicit `--source chapters` opt-in, no silent fallback) and execute `context` and `question_only` arms through `campaignlib.api.client` with resumability and private-runtime git safety.

**Independent Test**: Run `who_is_who prepare` and `who_is_who run` against a non-CoS fixture campaign (without `vtt_known_additions.md`) using both `summaries` and `--source chapters`, verifying dynamic party prompts, withheld `reviewer_evidence`, git-guard refusal, resume retention, and zero Curse of Strahd assumptions.

### Tests for User Story 1 ⚠️

> **NOTE: Write these tests FIRST and confirm they FAIL before implementing US1 modules**

- [X] T008 [P] [US1] Write unit and contract tests for `prepare` (default `summaries/`, explicit `--source chapters`, strict no-fallback refusal, dynamic `party.yaml` & `entity_registry.yaml`, optional `vtt_known_additions.md` absent/present, `git_guard` refusal, `--force` overwrite guard, duplicate/empty/malformed question validation) in `tests/test_who_is_who_prepare.py`
- [X] T009 [P] [US1] Write unit and contract tests for `run` (`context` and `question_only` arms, default arm selection honoring `cross_chapter_enabled`, dynamic party system prompt, `reviewer_evidence` excluded from prompts, explicit `--chapters`/`--arm` empty/unknown refusal, resumable pair retention, retry-once + `failed-attempts/` preservation, `--force` re-run) in `tests/test_who_is_who_run.py`

### Implementation for User Story 1

- [X] T010 [US1] Implement `prepare` pipeline (question validation, single-source chapter loading, canon candidate word-boundary matching, SHA-256 `input_hashes.json`, atomic `payload.json` & `registration.json` writes, `git_guard` & `--force` enforcement, zero LLM imports) in `pipelines/who_is_who/prepare.py`
- [X] T011 [US1] Implement dynamic party prompt builder and resumable multi-arm runner for `context` and `question_only` via `campaignlib.api.client` (`client_from_args`, `resolve_cli_model`, `call_api`, concurrent workers, retry-once, `failed-attempts/`, zero retrieval imports) in `pipelines/who_is_who/run.py`
- [X] T012 [US1] Wire `prepare` and `run` subcommands (`--campaign-dir`, `--questions`, `--run`, `--source`, `--summaries-dir`, `--known-additions`, `--arm`, `--chapters`, `--workers`, `--max-tokens`, `--model`, `add_backend_args`, `--force`, `--json`) in `pipelines/who_is_who/cli.py`
- [X] T013 [US1] Implement read-only disk state discovery (`inspect_run_status` returning stage, `source_mode`, frozen chapters, per-arm completed/failed/missing counts) in `pipelines/who_is_who/status.py` and wire `status` subcommand in `pipelines/who_is_who/cli.py`

**Checkpoint**: User Story 1 (MVP) is independently functional and testable via `pytest tests/test_who_is_who_prepare.py tests/test_who_is_who_run.py`

---

## Phase 4: User Story 2 - Resolve Cross-Chapter Clues with Forward-Leak Marking (Priority: P2)

**Goal**: Freeze top-K chapter-labelled cross-chapter evidence hits during `prepare` (keeping retrieval strictly separate from model invocation) and execute the `cross_chapter` arm requiring every evidence quote to cite its chapter number.

**Independent Test**: Prepare and run a fixture with same-chapter, earlier-chapter (Ch. 25 → Ch. 3), and later-chapter (Ch. 5 → Ch. 18) clues, confirming frozen hits in `payload.json`, chapter-cited quotes in `cross_chapter` responses, zero hits handled cleanly, and strict retrieve/render isolation.

### Tests for User Story 2 ⚠️

- [X] T014 [P] [US2] Add cross-chapter retrieval tests (distinctive cue extraction, deterministic lexical scoring across `summaries/` and `docs/chapters/`, optional `MempalaceClient` stub with disk-verbatim verification and `--no-index` fallback, `--max-cross-hits` including `0` setting `cross_chapter_enabled: false`, zero-hit graceful behavior, `cross_chapter_sources` snapshots and hashes, plus synthetic 100-chapter lexical `prepare` latency check under 2s) in `tests/test_who_is_who_prepare.py`
- [X] T015 [P] [US2] Add `cross_chapter` arm tests (chapter-labelled hits passed in prompt, required `evidence[].chapter` validation, `cross_chapter` alongside `context` and `question_only` controls) in `tests/test_who_is_who_run.py`

### Implementation for User Story 2

- [X] T016 [US2] Implement pure cross-chapter retrieval module (distinctive cue extractor, deterministic lexical scorer over single source layer, optional `pipelines.rlm.mempalace_client.MempalaceClient` query in `summaries` mode verified verbatim against disk, bounded paragraph/window slicing, zero LLM imports) in `pipelines/who_is_who/retrieval.py`
- [X] T017 [US2] Integrate cross-chapter hit freezing (`--max-cross-hits`, `--palace`, `--no-index`, `cross_chapter_sources` snapshots and SHA-256 hashes) into `pipelines/who_is_who/prepare.py` and `pipelines/who_is_who/cli.py`
- [X] T018 [US2] Extend `pipelines/who_is_who/run.py` prompt builder and response validator for the `cross_chapter` arm (supplying frozen chapter-labelled hits and requiring `{"chapter": int, "quote": str}` on every evidence item)

**Checkpoint**: User Stories 1 and 2 are independently functional and testable

---

## Phase 5: User Story 3 - Deterministically Verify Proposals and Control Abstention (Priority: P2)

**Goal**: Deterministically verify all completed arms without model calls — checking coverage, verbatim quote traceability (with typographic curly-vs-straight normalization storing exact disk substrings), wrong-chapter citations, candidate grounding, forward-leak temporal classification (`earlier` / `same` / `later`), canon-note dependency, control abstention, and cross-chapter lift.

**Independent Test**: Run `who_is_who evaluate` over synthetic fixture outputs covering all 8 verification cases (exact, curly-quote, fabricated, wrong-chapter, earlier cross-chapter, later forward-leak, evidenceless positive, canon-note dependent) and confirm exact `report.json` and `report.md` output with zero LLM calls.

### Tests for User Story 3 ⚠️

- [X] T019 [P] [US3] Write deterministic evaluator unit and contract tests (exact and curly-quote normalization preserving exact source wording, fabricated quote error, wrong-chapter detection naming actual chapter, positive-without-evidence error, ungrounded candidate error, `earlier`/`same`/`later` + `has_forward_leak`/`forward_leak_chapters`, `canon_note_dependent` flag, control abstention rate, cross-chapter lift on `SC-004` fixture, `report.md` summary, plus synthetic 100-question × 3-arm latency check under 1s) in `tests/test_who_is_who_evaluate.py`

### Implementation for User Story 3

- [X] T020 [US3] Implement deterministic verifier (`normalize_typographic_quotes`, exact verbatim locator with wrong-chapter scan, candidate grounder, temporal/forward-leak classifier, canon-note detector, arm summaries & cross-chapter lift, atomic `report.json` + `report.md` writers, zero LLM imports) in `pipelines/who_is_who/evaluate.py`
- [X] T021 [US3] Wire `evaluate` subcommand (`--run`, `--json`) in `pipelines/who_is_who/cli.py`
- [X] T022 [US3] Extend `pipelines/who_is_who/status.py` to load and expose per-arm verification metrics from `report.json` when present

**Checkpoint**: User Stories 1, 2, and 3 are independently functional and testable

---

## Phase 6: User Story 4 - Review Proposals on Cards and Record Durable GM Rulings (Priority: P3)

**Goal**: Emit `review-pages`-compatible review cards (`review_items.json` + `review_map.json`, plus optional bundle build) and deterministically record GM-approved rulings into `<campaign-dir>/docs/identity/identity_rulings.yaml` while preserving unrelated rulings, surfacing conflicts explicitly, leaving `discuss` items pending, and never altering chapters, summaries, or `entity_registry.yaml`.

**Independent Test**: Run `who_is_who cards` on an evaluated fixture run, feed saved decisions (approve, keep-unnamed, custom identity, discuss) to `who_is_who record` against a fixture campaign containing pre-existing rulings, and verify `identity_rulings.yaml` provenance, `summary_rewrite_allowed: false` on forward leaks, conflict refusal without `--force`, and untouched source/registry files.

### Tests for User Story 4 ⚠️

- [X] T023 [P] [US4] Write contract and integration tests for `cards` (`reviewKind: "decision"`, exact before→after mapping, `sourcePassage`, chapter-cited quotes, forward-clue & canon-note warnings, `Keep unnamed (as-is)` / `Distinct` picks, non-card footer summary, `git_guard` refusal on tracked custom `--out`, `--arm`/`--include-distinct`/`--include-ambiguous`/`--build-bundle`) and `record` (append/preserve rulings, `summary_rewrite_allowed: false`, explicit `decision: "custom"` + `custom_candidate`, `discuss` pending, conflict refusal vs `--force` `supersedes`, `--dry-run`, untouched source/registry files) in `tests/test_who_is_who_cards_record.py`

### Implementation for User Story 4

- [X] T024 [P] [US4] Implement `review-pages` card emitter (`review_items.json` + `review_map.json` adhering to `review-pages/references/inputs.md`, `git_guard` check on `--out`, surrounding context extractor, warning badges, non-card footer ledger, optional `build_pages.py` invocation for `--build-bundle`) in `pipelines/who_is_who/cards.py`
- [X] T025 [P] [US4] Implement GM rulings recorder (ingest `read_results.py` or direct decisions JSON including explicit `decision: "custom"` + `custom_candidate` with `review_map.json`, validate against map IDs, leave `discuss` pending without heuristic parsing, detect `(id)` / `(chapter, surface)` conflicts, atomically write `<campaign-dir>/docs/identity/identity_rulings.yaml`) in `pipelines/who_is_who/record.py`
- [X] T026 [US4] Wire `cards` (`--run`, `--out`, `--arm`, `--review-id`, `--include-distinct`, `--include-ambiguous`, `--build-bundle`, `--review-pages-dir`, `--force`, `--json`) and `record` (`--campaign-dir`, `--decisions`, `--map`, `--dry-run`, `--force`, `--json`) subcommands in `pipelines/who_is_who/cli.py`
- [X] T027 [US4] Extend `pipelines/who_is_who/status.py` to discover emitted card/bundle paths, item count, and existing ruling count in `<campaign-dir>/docs/identity/identity_rulings.yaml`
- [X] T028 [US4] Add `review-pages` schema conformance assertions (non-empty `scope`, `reviewKind: "decision"`, unique IDs, matching `picks`/`pickTexts` and `review_map.json` keys) in `tests/test_who_is_who_cards_record.py`

**Checkpoint**: Full CLI lifecycle (`prepare → run → evaluate → cards → record`) is independently functional and testable

---

## Phase 7: User Story 5 - Configure, Trigger, and Monitor Stages from the Web Interface (Priority: P3)

**Goal**: Deliver full Constitution Principle XI bidirectional parity via a thin FastAPI SSE router (`/api/who-is-who/*`) delegating to `console_script("who_is_who")` + `platform_config_service.selection_cli_args`, and a Vue 3 view (`/npcs/who-is-who`) that discovers disk state, enforces explicit chapter/arm selection, streams execution output, displays verification metrics, links to generated cards/bundles, and triggers `record`.

**Independent Test**: Run `pytest tests/test_who_is_who_router.py` and `cd frontend && npm test` to verify status discovery on CLI-created runs, HTTP 422 on empty `arms`/`chapters`, HTTP 409 on incompatible backend/batch selection, SSE command forwarding parity for all CLI flags, and Vue UI stage controls.

### Tests for User Story 5 ⚠️

- [X] T029 [P] [US5] Write FastAPI router tests (`GET /api/who-is-who/status`, SSE `POST /prepare`, `/run`, `/evaluate`, `/cards`, `/record`, HTTP 422 on empty `arms` or `chapters`, HTTP 409 on incompatible backend/batch selection, full CLI flag parity including `claude_code_thinking` and `review_pages_dir` without router-side `--backend`/`--batch` literals) in `tests/test_who_is_who_router.py`
- [X] T030 [P] [US5] Write Vitest component tests for `WhoIsWho.vue` (status discovery rendering, explicit "Select all"/"Clear" chapter selection with empty-selection refusal, stage POST payloads matching `contracts/http-api.md`, card/bundle link display, `record` trigger) in `frontend/src/views/npcs/WhoIsWho.test.ts`

### Implementation for User Story 5

- [X] T031 [US5] Implement thin FastAPI router (`GET /status`, SSE `POST /prepare`, `/run`, `/evaluate`, `/cards`, `/record` with `extra="forbid"` Pydantic models including `claude_code_thinking` and `review_pages_dir`, `resolve_selection` + `selection_cli_args`, `console_script("who_is_who")` + `stream_subprocess`) in `server/routers/who_is_who.py`
- [X] T032 [US5] Mount `who_is_who.router` at `/api/who-is-who` in `server/main.py`
- [X] T033 [P] [US5] Implement TypeScript API client (`fetchWhoIsWhoStatus`, SSE POST helpers for `prepare`, `run`, `evaluate`, `cards`, `record`) in `frontend/src/api/whoIsWho.ts`
- [X] T034 [US5] Implement Vue 3 Who-Is-Who view (stage forms covering every flag in `contracts/http-api.md` parity matrix including `claude_code_thinking` and `review_pages_dir`, disk-discovered status & arm matrix, explicit chapter picker with "Select all"/"Clear", SSE `StreamOutput`, verification summary table, card/bundle paths, `record` panel) in `frontend/src/views/npcs/WhoIsWho.vue`
- [X] T035 [US5] Register `/npcs/who-is-who` route in `frontend/src/router.ts` and add `"Who Is Who"` item under the `NPCS` section in `frontend/src/components/layout/AppSidebar.vue`

**Checkpoint**: All 5 user stories (CLI + Web UI parity) are complete and independently testable

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Constitutional guardrail enforcement, documentation sync, and end-to-end validation

- [X] T036 [P] Add directory-level AST retrieve/render isolation check for `pipelines/who_is_who/` (catching both tracked and untracked files) in `tests/test_retrieve_render_isolation.py`
- [X] T037 [P] Update `docs/design/WhoIsWho.md` to document the promoted `who_is_who` CLI subcommands, `--source summaries|chapters`, cross-chapter arm, forward-leak marking, and `/npcs/who-is-who` web UI
- [X] T038 Run feature and constitutional guardrail test suites (`pytest tests/test_who_is_who_*.py tests/test_retrieve_render_isolation.py tests/test_layering.py tests/test_backend_seam_guardrails.py tests/test_cg_cli.py`) from worktree root
- [X] T039 [P] Run frontend tests and production build (`cd frontend && npm test && npm run build`)
- [X] T040 Execute all 6 validation scenarios in `specs/062-who-is-who-cli/quickstart.md` against disposable fixtures and verify clean `git status` (zero campaign prose or runtime artifacts inside repo)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: No dependencies — starts immediately (`T001`, then `T002`/`T003` in parallel)
- **Phase 2 (Foundational)**: Depends on Phase 1 — BLOCKS all user stories (`T004`, `T005`, `T006` parallelizable after `T004`, then `T007`)
- **Phase 3 (US1 — P1, MVP)**: Depends on Phase 2 — no dependency on other user stories
- **Phase 4 (US2 — P2)**: Depends on Phase 3 (`prepare.py` and `run.py` exist to extend with `retrieval.py` and `cross_chapter` arm)
- **Phase 5 (US3 — P2)**: Depends on Phase 2 (and uses `cross_chapter` schema from US2 for forward-leak rows; can start in parallel with US2 once `schema.py` is frozen)
- **Phase 6 (US4 — P3)**: Depends on Phase 5 (`report.json` shape from `evaluate.py`)
- **Phase 7 (US5 — P3)**: Backend router (`T029`–`T032`) and frontend (`T033`–`T035`) depend on CLI contract (`T007` + `T012`/`T013`/`T021`/`T026`)
- **Phase 8 (Polish)**: Depends on all desired user stories being complete

### Parallel Opportunities

- **Setup**: `T002` (`pyproject.toml`) and `T003` (`pipelines/cli.py`) run in parallel
- **Foundational**: `T005` (`git_guard.py`) and `T006` (`sources.py`) run in parallel once `T004` (`schema.py`) is written
- **US1**: `T008` and `T009` (tests) run in parallel; `T010` (`prepare.py`) and `T011` (`run.py`) touch different files and can proceed concurrently
- **US2**: `T014` and `T015` (tests) run in parallel; `T016` (`retrieval.py`) runs independently before wiring into `prepare.py` (`T017`)
- **US4**: `T023` (tests), `T024` (`cards.py`), and `T025` (`record.py`) touch distinct files and parallelize cleanly
- **US5**: `T029` (router tests) + `T030` (Vitest tests) + `T033` (`whoIsWho.ts`) run in parallel; backend (`T031`–`T032`) and frontend (`T033`–`T035`) can proceed concurrently against `contracts/http-api.md`
- **Polish**: `T036`, `T037`, and `T039` run in parallel

---

## Parallel Example: User Story 4

```bash
# Write tests and build the two independent modules (cards vs. record) in parallel:
Task: "T023 [P] [US4] Write cards & record tests in tests/test_who_is_who_cards_record.py"
Task: "T024 [P] [US4] Implement cards emitter in pipelines/who_is_who/cards.py"
Task: "T025 [P] [US4] Implement rulings recorder in pipelines/who_is_who/record.py"
```

## Parallel Example: User Story 5

```bash
# Backend router and frontend client/tests in parallel against contracts/http-api.md:
Task: "T029 [P] [US5] Write FastAPI router tests in tests/test_who_is_who_router.py"
Task: "T030 [P] [US5] Write Vitest tests in frontend/src/views/npcs/WhoIsWho.test.ts"
Task: "T033 [P] [US5] Implement TypeScript API client in frontend/src/api/whoIsWho.ts"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1 (Setup: `T001`–`T003`)
2. Complete Phase 2 (Foundational: `T004`–`T007`)
3. Complete Phase 3 (US1: `T008`–`T013`)
4. **STOP and VALIDATE**: Verify campaign-agnostic `prepare`, `run` (`context` + `question_only`), `status`, `--source summaries|chapters`, and `git_guard` independently

### Incremental Delivery

1. **MVP (Phases 1–3)**: Campaign-agnostic prepare + 2-arm run + disk status + git guard
2. **Cross-Chapter Lift (Phase 4)**: Frozen cross-chapter retrieval + `cross_chapter` arm
3. **Deterministic Gate (Phase 5)**: Quote verification, curly-quote normalization, forward-leak & canon-note flagging
4. **Human Checkpoint Loop (Phase 6)**: `review-pages` cards + durable `docs/identity/identity_rulings.yaml` recording
5. **Web UI Parity (Phase 7)**: FastAPI SSE router + Vue `/npcs/who-is-who` view (Principle XI)
6. **Hardening (Phase 8)**: AST isolation guardrail, docs sync, full Python + Vitest + quickstart validation

---

## Notes

- Remember CampaignGenerator worktree pitfall (`reference_worktree_editable_install_shadowing`): run `pytest` from the worktree root and verify `campaignlib.__file__` resolves inside `/home/kostadis/src/CampaignGenerator/worktrees/062-who-is-who-cli` (never re-run `uv pip install -e .` from the worktree).
- Keep all work uncommitted in the worktree until final review and explicit user confirmation before committing or opening a PR.
