# Design: Publication Page View for `npc-lineage` Rename/Retire (#697)

**Date:** 2026-12-11  
**Issue:** [#697](https://github.com/kostadis/CampaignGenerator/issues/697)  
**Follow-up to:** Spec 050 (`specs/050-npc-rename-retire/`, task T040)  
**Branch / Worktree:** `feat/npc-lineage-ui-697` (`/home/kostadis/src/CampaignGenerator-697`)  
**Size:** Project

## Intent & Why

Spec 050 implemented `summary_native npc-lineage` (`plan rename|retire` → `review` → `sign` → `show` → `publish` → `status`) and remote `summary_native npc-publish --lineage-plan` to rename or retire published NPC dossiers without hand-editing published files or losing lineage. Spec 050 explicitly scoped the UI out as a justified deviation from Constitution Principle XI.

Issue #697 closes that deviation by adding a dedicated publication-page view in the Vue app so the GM can run the entire rename/retire lifecycle — plan, review/sign, inspect the old→new diff and predecessor lineage, publish (locally or through the remote destination preview→confirm flow), and view lineage status — while keeping files on disk as the single interchange with the CLI.

## Goals, Non-Goals, Anti-Goals

- **Goals:**
  - Close Constitution Principle XI completely for spec 050: every `summary_native npc-lineage` verb and flag, remote `npc-publish --lineage-plan` (preview + `--preview-sha` confirm), `delta npc destination --lineage-plan` (for designating a remote destination past a live-patched old dossier), and remote lineage retry (`unconfirmed` / `local_reconciliation_pending` via `delta npc retry --request-id`) are reachable from the UI.
  - Extend `summary_native npc-lineage` (`show --json` and `status --json`) so the CLI itself computes the old→new unified diff, predecessor lineage preview, published slugs list, and saved plans list — keeping CLI and UI in bidirectional parity (Principles VI and XI).
  - Add a thin FastAPI subprocess router (`server/routers/summary_native_lineage.py`) mounted at `/api/summary-native/npc-lineage` that imports nothing from `pipelines` and shells out via `server/subprocess_runner.py` (`console_script("summary_native")` + `run_bounded_json`), and extend `server/routers/summary_native_delta.py`'s `POST /npc/destination` with optional `lineage_plan`.
  - Add a dedicated Vue page `frontend/src/views/grounding/NpcLineage.vue` at `/grounding/npc-lineage`, linked from the Grounding sidebar and from `GroundingPromote.vue`.
  - Support both **local publish** (`apply_local` when no remote destination is configured) and **remote-destination publish** (two-step `preview` → `confirm` with `preview_sha256`, plus structured `unconfirmed`/`local_reconciliation_pending` recovery cards with `Retry`).
- **Non-Goals:**
  - Any LLM calls, spelling adjudication, or drafting of the replacement NPC dossier (the signed replacement draft already exists before rename planning).
  - Changing the on-disk schema of lineage plans, publish logs, or receipts from spec 050.
  - Embedding this workflow inside `GroundingPromote.vue` (it lives on its own `/grounding/npc-lineage` page with a cross-link from `GroundingPromote.vue`).
- **Anti-Goals:**
  - Never import `pipelines.*` inside `server/routers/summary_native_lineage.py` or reimplement validation/apply logic in the router (violates Principle VI).
  - Never persist plan selections, reviewer names, or preview SHAs in browser storage (violates Principle IX).
  - Never preselect an `old_slug`, rename/retire mode, or default reviewer name in the UI (violates Principle X).
  - Never skip the remote preview step or auto-confirm a `preview_sha256` without an explicit user click.

## Constraints & Constitution Check

| Principle | Compliance |
|---|---|
| **I. Disk is Truth** | All plans, reviews, sign-offs, logs, and receipts live on disk; every UI action re-reads state from disk. Zero LLM calls. |
| **II. Human Checkpoint** | Explicit GM `review` + `sign` (with named reviewer) on exact `plan_sha256`, plus explicit preview → confirm for remote publish. |
| **III / VII** | N/A (no retrieval, extraction, or rendering). |
| **IV. Verbatim is Sacred** | Old→new diff is computed deterministically from exact on-disk dossier/draft bytes via `difflib.unified_diff`. |
| **V. One Seam** | No new external integrations. |
| **VI. CLI is the Engine, UI is a Face** | Router imports nothing from `pipelines`; shells out to `console_script("summary_native")` via `run_bounded_json` (including `delta npc destination --lineage-plan` and `delta npc retry --request-id`). New diff/listing logic lives in `cli_lineage.py` first. |
| **VIII. State is Discoverable** | `status --json` exposes published slugs, saved plans, lineage chains, and retirements directly from disk; `unconfirmed` and `local_reconciliation_pending` remote publish outcomes render as structured status cards with their `request_id` and retry action. |
| **IX. UI Mechanizes; Claude Converses** | Zero browser storage; operator can create/review/sign/publish/retry at CLI or in UI interchangeably and reload via `?plan=<id>` or the saved-plans list. |
| **X. Selection is Explicit** | No preselected `old_slug`, no preselected rename/retire mode, required non-empty `reviewer` input on sign, required non-empty `reason` on retire, optional `lineage_plan` on destination designation never auto-filled, explicit `Retry` click on `request_id`. |
| **XI. Bidirectional Parity** | Closes all of spec 050's Principle XI gaps: every `npc-lineage` verb/flag, remote `--lineage-plan` preview/confirm, `delta npc destination --lineage-plan`, and remote retry are exposed in the UI; diff and listing are equally available in CLI `--json`. |
| **XII. One Spelling per Option** | Routers emit exact CLI flags in deterministic `_FLAG_ORDER`, omitting `None`/`False` sentinels (`--campaign-dir` for `npc-lineage`, `--config` for `npc-publish --lineage-plan`, `--lineage-plan` on `delta npc destination`). |
| **XIII. Migrations** | No on-disk schema changes; no migration needed. |

## Approaches Considered

1. **In-process FastAPI router calling `npc_lineage` / `npc_lineage_apply` / `publication_lineage` directly** — rejected during Constitution review because importing `pipelines.*` in a FastAPI router violates Principle VI (*CLI is the Engine, UI is a Face*).
2. **CLI-first extensions + thin subprocess router (`server/routers/summary_native_lineage.py`) + dedicated `NpcLineage.vue` page (Picked)** — mirrors `server/routers/summary_native_delta.py` and `SourceRebase.vue`: extends `cli_lineage.py` with the old→new diff and plan/slug listings, wraps `npc-lineage` and `npc-publish --lineage-plan` via `run_bounded_json`, and builds a clean disk-first Vue view at `/grounding/npc-lineage`.

## Decided Design

### 1. CLI Extensions (`pipelines/summary_native/cli_lineage.py` & `npc_lineage.py`)

1. **JSON error parity (`cli_lineage.py:run`):**
   - Currently `DeltaRefusal` emits `{"error": ..., "exit_code": ...}` when `args.json` is set, while `(npc_publish.PublishRefusal, AuthorityError, ReviewStoreError)` only print to stderr. Emit the same JSON error object to stdout when `args.json` is set so `run_bounded_json` always receives structured error payloads.
2. **`show --plan ID --json` additions:**
   - Keep all existing fields (`plan.record()`, `checks`, `plan_sha256`).
   - Add `lineage_preview`: the current predecessor chain of `plan.old_slug` from `parse_log(disk_reader(root))` (via `npc_lineage.chain(entry)` if present, else `[]`).
   - Add `diff` *(builder-check call)*: unified diff string (`difflib.unified_diff`) comparing the old published dossier (`npc_lineage.npc_path(plan.old_slug)` = `docs/npcs/<old_slug>.md`) against:
     - For **rename**: the rendered replacement dossier (`npc_publish.render_published(...)` built from `npc_lineage.successor_item(root, plan, signoff_checker=...)` with a read-only preview fallback that bypasses the draft sign-off gate so the diff is visible *before* signing, and compares `## Secrets` and `[GM]` citations apples-to-apples).
     - For **retire**: empty sequence `[]` (showing the full old dossier being removed).
   - If either file is unreadable/missing (e.g., already published/retired, or stale file missing), return `diff: null` and `diff_error: "<short reason>"` instead of failing `show`.
3. **`status [--slug SLUG] --json` additions:**
   - Keep existing `lineage` and `retired` fields.
   - *(Builder-check call)* When `--slug` is passed, match `slug` against published log entries, predecessor chains in `lineage`, **and** `retired` receipts — filtering `lineage` and `retired` to matching records without refusing retired/predecessor slugs (only a slug absent from both the log and all receipts refuses with `NPC_LINEAGE_NOT_PUBLISHED`).
   - Add `published_slugs` (always unfiltered, so UI pickers stay populated): sorted list of `{slug, range, run, live_patched, has_predecessor}` built from `parse_log(disk_reader(root))` (where `live_patched` compares on-disk `docs/npcs/<slug>.md` sha256 against `published_sha256`, or `null` if file missing).
   - Add `plans` (always unfiltered): sorted list of saved plans in `docs/npcs/summary_native/lineage/plans/*.json`, each with `{plan_id, kind, old_slug, new_slug, new_name, reason, applied}` (where `applied` is true when a matching receipt exists in `docs/npcs/summary_native/lineage/receipts/<plan_id>.json`). Unparseable plan files are skipped safely.
   - Add `destination_configured`: boolean from `npc_lineage_apply.destination_configured(root)`.

### 2. HTTP Routers (`server/routers/summary_native_lineage.py` & `summary_native_delta.py`)

Mounted in `server/main.py` at `prefix="/api/summary-native/npc-lineage"`, `tags=["summary-native-npc-lineage"]`. Imports nothing from `pipelines`; resolves campaign root via `_authority_campaign_dir(request)` and shells out via `console_script("summary_native")` + `run_bounded_json`.

- **Deterministic argv builders *(builder-check call)*:**
  - `build_lineage_argv(command: list[str], **flags)` → `[console_script("summary_native"), "npc-lineage", *command, *ordered_flags]` with `_LINEAGE_FLAG_ORDER = ("campaign_dir", "plan", "old", "name", "since", "until", "npc_root", "reason", "reviewer", "slug", "json")`.
  - `build_remote_publish_argv(**flags)` → `[console_script("summary_native"), "npc-publish", *ordered_flags]` with `_REMOTE_FLAG_ORDER = ("config", "lineage_plan", "preview_sha", "json")`. Passes `--config` from `request.app.state.platform_config.config_yaml` when present (plus `cwd=campaign_dir`), matching `pipelines/summary_native/cli.py`'s `npc-publish` parser (which takes `--config`, not `--campaign-dir`).
  - `None` / `False` omitted from argv in both builders.
- **Routes on `/api/summary-native/npc-lineage`:**
  - `GET /status` (query `slug: str | None = None`) → `npc-lineage status [--slug ...] --json`
  - `POST /plans/rename` (body `{old, name, since, until, npc_root?, reason?}`) → `npc-lineage plan rename ... --json`
  - `POST /plans/retire` (body `{old, reason}`) → `npc-lineage plan retire ... --json`
  - `GET /plans/{plan_id}` → `npc-lineage show --plan {plan_id} --json`
  - `POST /plans/{plan_id}/review` → `npc-lineage review --plan {plan_id} --json`
  - `POST /plans/{plan_id}/sign` (body `{reviewer}` — non-empty string required; blank returns HTTP 400 per Principle X) → `npc-lineage sign --plan {plan_id} --reviewer {reviewer} --json`
  - `POST /plans/{plan_id}/publish` → `npc-lineage publish --plan {plan_id} --json` (local publish)
  - `POST /plans/{plan_id}/remote/preview` → `npc-publish --lineage-plan {plan_id} --json` (timeout 120s)
  - `POST /plans/{plan_id}/remote/confirm` (body `{preview_sha}` — non-empty string required; blank returns HTTP 400) → `npc-publish --lineage-plan {plan_id} --preview-sha {preview_sha} --json` (timeout 900s, matching `summary_native_delta.py`)
- **Extension on `/api/summary-native/delta` (`server/routers/summary_native_delta.py`):**
  - Add `"lineage_plan"` to `_FLAG_ORDER` and optional `lineage_plan: str | None = None` to `DestinationBody` on `POST /npc/destination`, forwarding `--lineage-plan` to `summary_native delta npc destination` so a campaign blocked by a live-patched old dossier (`campaigns#846`) can designate its remote destination from the UI.
  - Reuse the existing `POST /api/summary-native/delta/npc/publication/{request_id}/retry` route (`delta npc retry --request-id`) for remote lineage recovery.
- **HTTP status mapping:** `exit 2 -> 400`, `exit 1 -> 422`, `exit 3 -> 409`, `exit 5 -> 409`, other non-zero -> `500`, returning the CLI's JSON error/status payload verbatim (so `409` `unconfirmed` with `request_id` reaches the UI intact).

### 3. Frontend (`frontend/src/api/npcLineage.ts` & `frontend/src/views/grounding/NpcLineage.vue`)

- **Navigation & routing:**
  - Route `/grounding/npc-lineage` (`name: 'grounding-npc-lineage'`) in `frontend/src/router.ts`.
  - Sidebar entry `{ label: 'NPC lineage', path: '/grounding/npc-lineage' }` in `frontend/src/components/layout/AppSidebar.vue` (and add `'/grounding/npc-lineage'` to `matchPrefixes`).
  - Cross-link in `frontend/src/views/grounding/GroundingPromote.vue` subtitle to `/grounding/npc-lineage`.
- **Page layout (text sketch):**
  ```text
  NPC Lineage (Rename / Retire)                       [Refresh status]
  --------------------------------------------------------------------
  [Error banner if any]

  1. Plan
     Saved plans: [ Select saved plan... v ] [Load]
     New plan:    ( ) Rename   ( ) Retire        <-- neither preselected
     [When Rename selected]
       Old slug: [ Select published slug... v ]  New name: [         ]
       Since: [   ]  Until: [   ]  NPC root (optional): [            ]
       Reason (optional): [                                          ]
       [Create rename plan]
     [When Retire selected]
       Old slug: [ Select published slug... v ]
       Reason (required): [                                          ]
       [Create retire plan]

  2. Active Plan (<plan_id>)                          [Reload plan]
     Kind: rename | old_slug -> new_slug (New Name)   [LIVE-PATCHED]
     Plan SHA: <plan_sha256>
     Checks:
       - bytes_and_log: ok | <refusal>
       - lineage_signoff: ok | <refusal>
       - draft_signoff: ok | <refusal>
       - destination_configured: true | false
     Predecessor lineage: old_slug <- prev_slug <- ... (or none)
     Old -> New Diff:
       [unified diff <pre> with added/removed line styling]
     Review & Sign:
       [Create review]   Reviewer: [          ] [Sign plan]
     Publish:
       [If local]  [Publish locally] -> shows receipt
                   (optional collapsible: Designate remote destination
                    with remote, branch_ref, optional lineage_plan)
       [If remote] [Preview remote publish]
                   -> Destination / Branch / Baseline / preview_sha256
                   -> [Confirm remote publish]
                   -> Receipt OR structured status card for `unconfirmed`
                      / `local_reconciliation_pending` with [Retry] button

  3. Published Lineage & Retirements
     Filter by slug: [          ] [Filter] [Clear]
     - Rename chains: new_slug <- old_slug <- ...
     - Retired dossiers: slug (reason, range, plan_id)
  ```
- **State discipline:** No `localStorage`/`sessionStorage`; loads `GET /status` on mount (and `GET /plans/{id}` if `?plan=<id>` query param is present); re-reads `GET /plans/{id}` after review/sign/publish/retry and `GET /status` after plan creation or publish; Section 3's `[Filter]` updates only Section 3's `lineage`/`retired` display without touching Section 1's `published_slugs`/`plans` pickers; clears any stale remote `preview` whenever the active plan changes or is reloaded.

## Left to the Builder

- Exact CSS class styling and unified diff line-coloring in `NpcLineage.vue` (consistent with `SourceRebase.vue` / `DeltaRun.vue`).
- Exact helper factoring for `plan_diff` inside `pipelines/summary_native/npc_lineage.py` vs `cli_lineage.py`.
- Exact FastAPI `TestClient` + pytest CLI tests + Vitest component tests covering rename, retire, live-patched badge, diff display, review/sign gating, local publish, remote preview→confirm, and refusal rendering.
