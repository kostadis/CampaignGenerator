# HTTP API & Web UI Contract: `/api/who-is-who`

**Feature**: `062-who-is-who-cli`  
**Router**: `server/routers/who_is_who.py` (mounted at `/api/who-is-who` in `server/main.py`)  
**Frontend View**: `frontend/src/views/npcs/WhoIsWho.vue` (routed at `/npcs/who-is-who`)

## Constitutional Invariants

1. **CLI is the Engine (Principle VI)**: Every mutation/execution endpoint shells out to `console_script("who_is_who")` via `server.subprocess_runner.stream_subprocess` and streams Server-Sent Events (`text/event-stream`). Zero pipeline logic is reimplemented in the router.
2. **One Backend Seam (Principle V & XII)**: `POST /api/who-is-who/run` resolves model/backend/endpoint/batch/effort exclusively through `server.platform_config_service.resolve_selection` + `selection_cli_args`. Incompatible combinations return HTTP `409` before spawning any subprocess.
3. **Explicit Selection (Principle X)**: `POST /api/who-is-who/run` requires non-empty `arms` and non-empty `chapters` lists — empty arrays are rejected with HTTP `422` and never expanded to "all".
4. **Disk is Truth (Principle I & VIII)**: `GET /api/who-is-who/status` discovers all state from disk via `who_is_who status --json` (or direct read-only inspection matching its schema), so CLI runs and UI runs share identical state.
5. **UI Mechanizes; GM Adjudicates Outside (Principle IX)**: The web UI exposes configuration, execution, verification tables, card/bundle links, and the `record` trigger; GM card adjudication stays in standalone `review-pages` (or CLI/chat).

---

## Endpoints

### `GET /api/who-is-who/status`

Query parameters:
- `run_dir: str` (required, non-empty path)
- `campaign_dir: str | None = None`

Returns HTTP `200` JSON matching `who_is_who status --json`:
```json
{
  "exists": true,
  "stage": "evaluated",
  "source_mode": "summaries",
  "chapters": [3, 12, 25],
  "question_count": 7,
  "arms": {
    "context": { "completed": [3, 12, 25], "failed": [], "missing": [] },
    "question_only": { "completed": [3, 12, 25], "failed": [], "missing": [] },
    "cross_chapter": { "completed": [3, 12, 25], "failed": [], "missing": [] }
  },
  "evaluation": {
    "context": { "referents": 7, "rows_with_errors": 0, "forward_leak_positives": 0 },
    "question_only": { "referents": 7, "rows_with_errors": 0, "control_abstention_rate": 1.0 },
    "cross_chapter": { "referents": 7, "rows_with_errors": 0, "forward_leak_positives": 1 }
  },
  "cards": {
    "items_path": "/private/runs/todq/cards/review_items.json",
    "map_path": "/private/runs/todq/cards/review_map.json",
    "bundle_index_path": "/private/runs/todq/cards/bundle/index.html",
    "item_count": 4
  },
  "rulings_count": 0,
  "recorded_review_ids": []
}
```

### `POST /api/who-is-who/prepare` (SSE)

Request body (`extra="forbid"`):
```json
{
  "campaign_dir": "/path/to/campaign",
  "questions": "/path/to/questions.json",
  "run_dir": "/path/to/private-run",
  "source": "summaries",
  "summaries_dir": null,
  "known_additions": null,
  "max_cross_hits": 5,
  "palace": null,
  "no_index": false,
  "force": false
}
```

### `POST /api/who-is-who/run` (SSE)

Request body (`extra="forbid"`):
```json
{
  "run_dir": "/path/to/private-run",
  "arms": ["context", "question_only", "cross_chapter"],
  "chapters": [12, 25],
  "workers": 4,
  "max_tokens": 16384,
  "backend": null,
  "model": null,
  "endpoint": null,
  "batch": false,
  "claude_code_effort": null,
  "claude_code_thinking": null,
  "codex_reasoning_effort": null,
  "agy_effort": null,
  "force": false
}
```
Validation:
- `arms`: `min_length=1`, each ∈ `{"context", "question_only", "cross_chapter"}`. Empty → HTTP `422`.
- `chapters`: `min_length=1`, positive integers. Empty → HTTP `422`.
- Backend/model/batch/effort/thinking compatibility resolved via `resolve_selection(..., request_claude_code_thinking=request.claude_code_thinking)` + `selection_cli_args` → incompatible returns HTTP `409`.

### `POST /api/who-is-who/evaluate` (SSE)

Request body (`extra="forbid"`):
```json
{
  "run_dir": "/path/to/private-run"
}
```

### `POST /api/who-is-who/cards` (SSE)

Request body (`extra="forbid"`):
```json
{
  "run_dir": "/path/to/private-run",
  "out_dir": null,
  "arm": null,
  "review_id": null,
  "include_distinct": false,
  "include_ambiguous": false,
  "build_bundle": false,
  "review_pages_dir": null,
  "force": false
}
```

### `POST /api/who-is-who/record` (SSE)

Request body (`extra="forbid"`):
```json
{
  "campaign_dir": "/path/to/campaign",
  "decisions": "/path/to/review-results.json",
  "map_path": "/path/to/review_map.json",
  "dry_run": false,
  "force": false
}
```

---

## CLI ↔ UI Parity Matrix (Principle XI)

| CLI Capability / Flag | API Endpoint & Field | Web UI Control (`/npcs/who-is-who`) |
| --------------------- | -------------------- | ----------------------------------- |
| `prepare --campaign-dir` | `POST /prepare` `campaign_dir` | Campaign directory field (pre-filled from active workspace) |
| `prepare --questions` | `POST /prepare` `questions` | Questions file `PathField` |
| `prepare --run` | `POST /prepare` `run_dir` | Private run directory `PathField` (with git-safety hint) |
| `prepare --source {summaries,chapters}` | `POST /prepare` `source` | Source layer selector (`Summaries (default)` / `Chapters`) |
| `prepare --summaries-dir`, `--known-additions`, `--palace`, `--no-index`, `--max-cross-hits`, `--force` | `POST /prepare` matching fields | Advanced prepare options panel + overwrite checkbox |
| `run --arm` | `POST /run` `arms[]` | Arm checkboxes (`context`, `question_only`, `cross_chapter`); empty refused |
| `run --chapters` | `POST /run` `chapters[]` | Chapter picker populated from `GET /status` with explicit "Select all" / "Clear"; empty refused |
| `run --backend/--model/--endpoint/--batch/--*-effort/--[no-]claude-code-thinking` | `POST /run` via `resolve_selection` + `selection_cli_args` | Shared model/backend/effort/thinking controls |
| `run --workers`, `--max-tokens`, `--force` | `POST /run` matching fields | Concurrency + overwrite controls |
| `evaluate --run` | `POST /evaluate` `run_dir` | "Evaluate run" action + rendered per-arm / forward-leak / error summary table |
| `cards --arm/--out/--review-id/--include-distinct/--include-ambiguous/--build-bundle/--review-pages-dir/--force` | `POST /cards` matching fields | Card generation form (including optional review-pages skill path) + emitted `review_items.json` / `bundle/index.html` links |
| `record --campaign-dir/--decisions/--map/--dry-run/--force` | `POST /record` matching fields | Record rulings form with dry-run preview and conflict overwrite checkbox |
| `status --run` | `GET /status` | Automatic refresh on run-dir change and after each stage finishes |
