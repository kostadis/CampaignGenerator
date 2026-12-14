# CLI Contract: `who_is_who`

**Feature**: `062-who-is-who-cli`  
**Console Script**: `who_is_who` (also reachable via `cg who_is_who`)  
**Module**: `pipelines.who_is_who.cli:main`

## Shared Conventions (Constitution Principles X & XII)

- `--campaign-dir PATH`: Campaign workspace directory containing `config/party.yaml`, `docs/entity_registry.yaml`, and `summaries/` or `docs/chapters/`.
- `--run PATH`: Private/git-ignored run directory. Every writing subcommand checks `git_guard` and refuses (exit `2`) if `--run` (or `cards --out`) resolves inside a git working tree without gitignore protection.
- `--force`: Means "overwrite existing output / re-run completed pairs / supersede conflicting ruling" and never anything else.
- `--json`: Emit machine-readable JSON summary to stdout.
- LLM backend flags on `run` are registered exclusively via `campaignlib.api.client.add_backend_args(parser, default_backend="anthropic")` (`--backend`, `--endpoint`, `--batch`, `--codex-reasoning-effort`, `--claude-code-effort`, `--claude-code-thinking`, `--agy-effort`) plus `--model`.

## Exit Codes

| Code | Meaning |
| ---- | ------- |
| `0` | Success |
| `1` | Schema or content validation errors (malformed JSON/YAML, missing required question fields `id`/`chapter`/`surface`/`question`, invalid field types, duplicate question `id`, invalid decisions schema) |
| `2` | Policy refusal (empty questions list, unsafe git-tracked `--run` or `cards --out`, existing output without `--force`, empty/invalid `--chapters` or `--arm` selection, missing chapter in selected `--source`, unresolved ruling conflict without `--force`, incompatible backend/model/batch selection) |
| `3` | Partial execution failure (one or more chapter+arm LLM calls failed after retry; completed chapters retained) |

---

## Subcommands

### 1. `who_is_who prepare`

Freezes campaign party, canon candidates, source chapter texts, input hashes, and cross-chapter evidence hits into `--run`. Makes **zero** LLM calls.

```text
who_is_who prepare \
  --campaign-dir <dir> \
  --questions <path> \
  --run <dir> \
  [--source {summaries,chapters}]       # default: summaries
  [--summaries-dir <dir>]               # optional override when --source summaries
  [--known-additions <path>]            # optional override (default: <campaign-dir>/notes/vtt_known_additions.md if present)
  [--max-cross-hits <int>]              # default: 5 (0 disables cross-chapter hit retrieval)
  [--palace <alias-or-path>]            # optional MemPalace palace for summaries semantic retrieval
  [--no-index]                          # skip MemPalace index, use deterministic lexical search only
  [--force]                             # overwrite existing --run directory
  [--json]
```

**Validation errors (exit 1)**:
- Questions file is unreadable/malformed JSON/YAML, has duplicate IDs, invalid field types, or is missing required fields (`id`, `chapter`, `surface`, `question`).

**Refusals (exit 2)**:
- `--run` is inside a git repo and not git-ignored.
- `--run/payload.json` exists and `--force` is not set.
- Questions file has zero entries.
- Any question references a chapter absent from the selected `--source` layer (message names missing chapter and alternative `--source` if present; never falls back silently).

---

### 2. `who_is_who run`

Executes selected arms against the frozen `<run>/payload.json`. Never performs corpus retrieval (Principle III).

```text
who_is_who run \
  --run <dir> \
  [--arm {context,question_only,cross_chapter}]   # repeatable; if omitted on CLI, defaults to all arms enabled in payload.json (excludes cross_chapter when max_cross_hits == 0); empty/invalid explicit selection refused (exit 2)
  [--chapters N [N ...]]                          # explicit chapter filter; empty or unknown chapter refused (exit 2)
  [--workers <int>]                               # default: 4
  [--max-tokens <int>]                            # default: 16384
  [--model <model-id>]
  [--backend {anthropic,claude-code,codex-cli,agy,dgx,openrouter}]
  [--endpoint <url>]
  [--batch]
  [--claude-code-effort {low,medium,high,max}]
  [--claude-code-thinking | --no-claude-code-thinking]
  [--codex-reasoning-effort {minimal,low,medium,high,xhigh}]
  [--agy-effort {low,medium,high}]
  [--force]                                       # re-run already-completed (chapter, arm) pairs
  [--json]
```

**Behavior**:
- Retains already-completed `<run>/<arm>/<chapter_key>.response.json` + `.record.json` pairs unless `--force`.
- Retries malformed JSON or question-ID coverage mismatches once; preserves failed raw responses under `<run>/<arm>/failed-attempts/` and returns exit `3` if any pair failed.

---

### 3. `who_is_who evaluate`

Deterministically verifies all completed arms in `--run` against `payload.json` without calling any model.

```text
who_is_who evaluate \
  --run <dir> \
  [--json]
```

**Outputs**:
- `<run>/report.json` — full per-arm summaries and per-referent `VerificationRow` list
- `<run>/report.md` — concise human-readable verification report (arm table, error list, forward-leak list, canon-note list, cross-chapter lift)

---

### 4. `who_is_who cards`

Emits `review-pages`-compatible review cards from `<run>/report.json` and `<run>/payload.json`. Read-only on the campaign workspace.

```text
who_is_who cards \
  --run <dir> \
  [--out <dir>]                         # default: <run>/cards
  [--arm {cross_chapter,context}]       # default: cross_chapter if evaluated, else context
  [--review-id <id>]                    # default: derived from campaign + run folder name
  [--include-distinct]                  # include verified distinct_referents rows as cards
  [--include-ambiguous]                 # include ambiguous rows as cards
  [--build-bundle]                      # invoke review-pages build_pages.py into <out>/bundle/
  [--review-pages-dir <dir>]            # explicit path to review-pages skill dir for --build-bundle
  [--force]                             # overwrite existing review_items.json / review_map.json
  [--json]
```

**Outputs**:
- `<out>/review_items.json` (checked by `git_guard` on `--out`, refusing unignored git-tracked paths with exit `2`)
- `<out>/review_map.json`
- `<out>/bundle/` (only when `--build-bundle` is passed)

---

### 5. `who_is_who record`

Deterministically records GM decisions from completed review pages into `<campaign-dir>/docs/identity/identity_rulings.yaml`.

```text
who_is_who record \
  --campaign-dir <dir> \
  --decisions <path>                    # read_results.py output JSON or direct decisions JSON
  --map <path>                          # review_map.json emitted by `cards`
  [--dry-run]                           # print planned additions/conflicts without writing
  [--force]                             # supersede conflicting existing rulings (recording `supersedes`)
  [--json]
```

**Behavior**:
- Preserves all unrelated entries in `docs/identity/identity_rulings.yaml`.
- Refuses (exit `2`) on conflicting rulings for the same question ID or `(chapter, surface)` unless `--force`.
- Leaves `discuss` items unapplied and reports them in `pending_discuss` so no unresolved item is silently dropped or auto-approved.
- Never modifies `summaries/`, `docs/chapters/`, or `docs/entity_registry.yaml`.

---

### 6. `who_is_who status`

Pure read-only disk inspection shared by CLI operators and the web UI (`GET /api/who-is-who/status`).

```text
who_is_who status \
  --run <dir> \
  [--campaign-dir <dir>]
  [--json]
```

**Output fields (`--json`)**:
- `exists`: `bool`
- `stage`: `"unprepared" | "prepared" | "partial" | "executed" | "evaluated" | "cards_emitted"` (reflects `--run` directory artifacts; recorded campaign rulings are tracked via `rulings_count` and `recorded_review_ids`)
- `source_mode`: `"summaries" | "chapters" | null`
- `chapters`: `list[int]` (frozen chapters from `payload.json`)
- `question_count`: `int`
- `arms`: `dict[arm, {completed: list[int], failed: list[int], missing: list[int]}]`
- `evaluation`: summary object from `report.json` (or `null`)
- `cards`: `{items_path, map_path, bundle_index_path, item_count}` (or `null`)
- `rulings_count`: `int | null` (existing entries in `<campaign-dir>/docs/identity/identity_rulings.yaml`)
- `recorded_review_ids`: `list[str]` (distinct `review_id` values already recorded in `identity_rulings.yaml` when `--campaign-dir` is supplied)
