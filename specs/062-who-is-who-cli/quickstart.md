# Quickstart Validation Guide: Campaign-Agnostic Who-Is-Who Identity Resolution

**Feature**: `062-who-is-who-cli`  
**Spec**: [spec.md](./spec.md) | **CLI Contract**: [contracts/cli.md](./contracts/cli.md) | **HTTP Contract**: [contracts/http-api.md](./contracts/http-api.md) | **Data Model**: [data-model.md](./data-model.md)

Use these runnable scenarios to validate the feature end-to-end once implemented.

## Prerequisites

- Working tree on branch `062-who-is-who-cli`
- Python environment with CampaignGenerator installed (`~/.venv/bin/pytest`, `who_is_who` console script)
- Frontend build toolchain in `frontend/` (`npm test` / Vitest)
- A disposable private runtime directory outside any git repo (e.g., `/tmp/who-is-who-validation`)

---

## Scenario 1: Campaign-Agnostic Prepare + Git Safety Guard (US1, FR-001..005, FR-009)

1. Point `who_is_who prepare` at a fixture campaign workspace (not Curse of the Hags, with its own `config/party.yaml`, `docs/entity_registry.yaml`, `summaries/`, and no `notes/vtt_known_additions.md`) and a questions file containing `{id, chapter, surface, question}` entries plus an optional `reviewer_evidence` field.
2. First attempt `--run <inside-git-repo>/unignored-run` → **Expected**: exit code `2` refusing to write campaign text into a tracked path.
3. Re-run with `--run /tmp/who-is-who-validation/run-summaries --json` → **Expected**:
   - Exit `0`; creates `payload.json`, `input_hashes.json`, `registration.json`.
   - `payload.json` contains `source_mode: "summaries"`, the fixture campaign's party roster (zero Curse of Strahd names), matched canon candidates, and cross-chapter hits.
   - Re-running without `--force` exits `2` (refuses clobber).

## Scenario 2: Explicit `--source chapters` with No Silent Fallback (US1, Q1: B, FR-002)

1. Point `who_is_who prepare` at an unrecorded fixture campaign that has `docs/chapters/chapter_03.md` and `docs/chapters/chapter_25.md` and no `summaries/`.
2. Run without `--source` (default `summaries`) → **Expected**: exit `2` naming the missing summaries and pointing to `--source chapters` (no silent fallback).
3. Re-run with `--source chapters` → **Expected**: exit `0`; `payload.json` has `source_mode: "chapters"` and chapter 25's `cross_chapter_hits` includes the matching passage from chapter 3.

## Scenario 3: Multi-Arm Run, Resumability, and Retrieval Isolation (US1, US2, FR-007, FR-008)

1. Run `who_is_who run --run /tmp/who-is-who-validation/run-chapters --arm context --arm question_only --arm cross_chapter --chapters 25 --backend <chosen> --model <chosen>`.
2. **Expected**:
   - Passing `--chapters` with an unknown chapter exits `2` (refusal).
   - System prompt names the fixture campaign's party (never CoS).
   - `reviewer_evidence` is absent from every prompt sent to the model.
   - Re-running the exact same command without `--force` makes **zero** model calls and reports all `(chapter, arm)` pairs retained.
   - `pytest tests/test_retrieve_render_isolation.py` passes with `pipelines/who_is_who/` in the repo.

## Scenario 4: Deterministic Evaluation, Curly-Quote Normalization, and Forward-Leak Flagging (US2, US3, FR-010..012)

1. Run `who_is_who evaluate --run <fixture-run-with-synthetic-responses> --json` covering:
   - exact quote in same chapter;
   - quote differing only in curly vs. straight apostrophes/quotes;
   - paraphrased/fabricated quote;
   - cross-chapter quote citing wrong chapter number;
   - earlier-chapter cross-chapter quote (Ch. 3 supporting Ch. 25);
   - later-chapter cross-chapter quote (Ch. 18 supporting Ch. 5);
   - positive ID with zero evidence;
   - canon-note-dependent positive ID.
2. **Expected**:
   - Curly-quote variant passes with exact source substring stored.
   - Fabricated quote, wrong-chapter quote (naming actual chapter where found), and evidenceless positive ID are flagged in `errors`.
   - Later-chapter quote has `temporal_relation: "later"` and row has `has_forward_leak: true`, `forward_leak_chapters: [18]`.
   - `report.json` and `report.md` report per-arm distributions, control abstention rate, and cross-chapter lift.

## Scenario 5: Review-Pages Cards and Durable Rulings Recording (US4, FR-013..015)

1. Run `who_is_who cards --run <evaluated-run> --out /tmp/who-is-who-validation/cards --json`.
2. **Expected**:
   - Emits valid `review_items.json` (`reviewKind: "decision"`) and `review_map.json` with verified quotes, chapter citations, forward-clue and canon-note badges, `Keep unnamed (as-is)` / `Distinct` picks, and footer summarizing non-card rows.
3. Supply a fixture `review-results.json` containing an approval, a keep-unnamed pick, a custom identity, and a `discuss` item, and run `who_is_who record --campaign-dir <fixture-campaign> --decisions <results> --map <review_map.json> --json`.
4. **Expected**:
   - Appends new rulings to `<fixture-campaign>/docs/identity/identity_rulings.yaml` with `summary_rewrite_allowed: false` on forward-leak entries.
   - Preserves all pre-existing rulings verbatim; reports the `discuss` item as pending without auto-applying it.
   - Re-running with a conflicting decision for the same question ID refuses (exit `2`) unless `--force` is passed.
   - Zero changes to `summaries/`, `docs/chapters/`, or `docs/entity_registry.yaml`.

## Scenario 6: Web UI Parity & Disk-Discoverable Handoff (US5, Q2: B, FR-017)

1. Run backend router tests (`pytest tests/test_who_is_who_router.py tests/test_backend_seam_guardrails.py tests/test_layering.py`) and frontend tests (`cd frontend && npm test`).
2. **Expected**:
   - `GET /api/who-is-who/status` discovers a CLI-prepared run from disk and displays its chapters, arms, evaluation counts, and card paths.
   - `POST /api/who-is-who/run` rejects empty `arms: []` or empty `chapters: []` with HTTP `422`, rejects incompatible backend/batch combinations with HTTP `409`, and streams SSE output from `console_script("who_is_who")`.
   - `/npcs/who-is-who` exposes every stage and option from the CLI parity matrix in [contracts/http-api.md](./contracts/http-api.md).
