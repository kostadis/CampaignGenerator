# Publication Page View for `npc-lineage` Rename/Retire Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Note: worktree editable-install shadowing applies in `/home/kostadis/src/CampaignGenerator-697` — always run pytest with `PYTHONPATH=. ~/.venv/bin/python -m pytest`. Keep all changes in the working tree on `feat/npc-lineage-ui-697` without committing until user confirmation.

**Goal:** Deliver the `/grounding/npc-lineage` publication page view for spec 050 NPC rename/retire — extending `summary_native npc-lineage` with old→new unified diff and plan/slug discovery, adding a thin Principle-VI subprocess router, extending `delta`'s destination route with optional `--lineage-plan`, and building `NpcLineage.vue` with local publish, remote preview→confirm, and remote retry support.

**Architecture:** All domain logic stays in the CLI (`pipelines/summary_native/npc_lineage.py` + `cli_lineage.py`). `server/routers/summary_native_lineage.py` imports nothing from `pipelines` and shells out via `console_script("summary_native")` + `run_bounded_json`, mounted at `/api/summary-native/npc-lineage`. `frontend/src/views/grounding/NpcLineage.vue` is a disk-first Vue view (zero browser storage, explicit selections, re-reads disk state after every mutation) linked from `AppSidebar.vue` and `GroundingPromote.vue`.

**Tech Stack:** Python 3.12+, FastAPI, `server/subprocess_runner.py`, `difflib`, pytest, Vue 3 + TypeScript + Vitest (`npm test` in `frontend/`).

**Spec:** [docs/superpowers/specs/2026-12-11-npc-lineage-publication-ui-design.md](../specs/2026-12-11-npc-lineage-publication-ui-design.md)

## Global Constraints

- **Principle VI:** `server/routers/summary_native_lineage.py` must import **nothing** from `pipelines`.
- **Principle IX:** Zero `localStorage`/`sessionStorage`; every mutation re-reads disk state via `GET /plans/{id}` and/or `GET /status`.
- **Principle X:** No preselected `old_slug`, no preselected Rename/Retire mode, required non-empty `reviewer` input on sign, required non-empty `reason` on retire, optional `lineage_plan` on destination designation never auto-filled, explicit `Retry` click on `request_id`.
- **Principle XII:** Exact CLI flags in deterministic `_FLAG_ORDER`, omitting `None`/`False` sentinels (`--campaign-dir` for `npc-lineage`, `--config` + `cwd=campaign_dir` for `npc-publish --lineage-plan`, `--lineage-plan` on `delta npc destination`).
- **Worktree pytest command:** Always prefix with `PYTHONPATH=.` so Python imports this worktree instead of the main checkout.
- Do not commit until the user confirms the final result.

## Review Focus

1. **Pre-signoff rename diff accuracy:** `show --plan ID --json` on an unsigned rename plan must still produce a unified diff comparing `docs/npcs/<old_slug>.md` against the rendered replacement dossier (preserving `## Secrets` and `[GM]` citations rather than diffing raw `draft/<stem>.md`), and gracefully return `diff: null, diff_error: "..."` after the old dossier has been retired/deleted (Task 1).
2. **Retired & predecessor slug filtering without clobbering dropdowns:** `status --slug <retired_or_old_slug> --json` must return matching `lineage`/`retired` entries without raising `NPC_LINEAGE_NOT_PUBLISHED`, while keeping `published_slugs` and `plans` unfiltered so Section 1 pickers never vanish (Task 1 & Task 4).
3. **Principle VI & `npc-publish` `--config` routing:** `summary_native_lineage.py` must have zero `pipelines` imports, and `build_remote_publish_argv` must emit `--config` (never `--campaign-dir`) so `summary_native npc-publish --lineage-plan` never fails argparse exit 2 (Task 2).
4. **Structured `409 unconfirmed` and `local_reconciliation_pending` recovery:** When `POST /plans/{id}/remote/confirm` returns HTTP `409` with `{publication_status: "unconfirmed", request_id: "..."}` or HTTP `200` with `local_reconciliation_pending: true`, `NpcLineage.vue` must render a structured recovery card with a working `Retry` button calling `POST /api/summary-native/delta/npc/publication/{request_id}/retry` (Task 2, Task 3, Task 4, Task 5).
5. **Stale preview invalidation & explicit gates:** Switching plans, reloading a plan, or editing mode/inputs must clear any cached remote `preview_sha256`; `Sign plan` must stay disabled when `reviewer` is blank; `Confirm remote publish` must stay disabled until previewed (Task 4 & Task 5).

---

### Task 1: CLI Extensions in `pipelines/summary_native/npc_lineage.py` & `cli_lineage.py`

**Files:**
- Modify: `pipelines/summary_native/npc_lineage.py`
- Modify: `pipelines/summary_native/cli_lineage.py:118-174`
- Create: `tests/test_npc_lineage_cli_view.py`

**Interfaces:**
- Consumes: existing `npc_lineage` (`LineagePlan`, `npc_path`, `parse_log`, `disk_reader`, `chain`, `successor_item`, `PLANS_REL`, `RECEIPTS_REL`), `npc_publish.render_published`, `npc_lineage_apply.destination_configured`.
- Produces:
  - `npc_lineage.plan_diff(root: Path, plan: LineagePlan) -> tuple[str | None, str | None]`
  - `cli_lineage._show` `--json` keys: existing fields + `lineage_preview: list[dict]`, `diff: str | None`, `diff_error: str | None`
  - `cli_lineage._status` `--json` keys: existing `lineage`, `retired` + `published_slugs: list[dict]`, `plans: list[dict]`, `destination_configured: bool`
  - `cli_lineage.run`: emits `{"error": str(exc), "exit_code": EXIT_REFUSAL}` to stdout when `--json` is set on `(PublishRefusal, AuthorityError, ReviewStoreError)`.

- [ ] **Step 1: Write failing tests in `tests/test_npc_lineage_cli_view.py`**

Using `tests/_lineage_support.py`'s `LineageWorld` fixture, write tests asserting:
1. `test_show_json_includes_rendered_rename_diff_before_signoff_and_lineage_preview`: creates a rename plan (before signing), runs `npc-lineage show --plan <id> --json`, asserts `diff` is a non-empty unified diff containing `--- docs/npcs/<old>.md` and `+++ docs/npcs/<new>.md`, does NOT falsely delete `## Secrets` or revert `[GM]` citations, `diff_error is None`, and `lineage_preview` is a list.
2. `test_show_json_retire_diff_and_missing_old_after_publish`: creates a retire plan, checks `show --json` shows `-` lines for the old dossier; after signing & publishing, `show --json` succeeds with `diff is None` and non-empty `diff_error`.
3. `test_status_json_lists_published_slugs_plans_and_filters_retired_slug`: after creating a rename plan and publishing a retire plan, `status --json` returns `published_slugs` (each with `slug`, `range`, `run`, `live_patched`, `has_predecessor`), `plans` (each with `plan_id`, `kind`, `old_slug`, `new_slug`, `new_name`, `reason`, `applied`), and `destination_configured: False`. Calling `status --slug <retired_slug> --json` exits 0, returns the matching `retired` record, and keeps `published_slugs` and `plans` unfiltered; calling `status --slug nonexistent --json` exits 1 with JSON `{"error": ..., "exit_code": 1}`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=. ~/.venv/bin/python -m pytest tests/test_npc_lineage_cli_view.py -v --tb=short`
Expected: FAIL (`diff` missing from `show --json`; `published_slugs`/`plans` missing from `status --json`; retired slug raises exit 1).

- [ ] **Step 3: Implement `plan_diff` in `npc_lineage.py` and update `cli_lineage.py`**

1. In `pipelines/summary_native/npc_lineage.py`, add `plan_diff(root: Path, plan: LineagePlan) -> tuple[str | None, str | None]`:
   - Reads old file at `root / npc_path(plan.old_slug)`; if missing/unreadable, return `(None, f"old dossier missing: {npc_path(plan.old_slug)}")`.
   - For retire (`plan.new is None`): `new_lines = []`, `tofile = "/dev/null"`.
   - For rename: call `successor_item(root, plan, signoff_checker=lambda *_: (True, ""))` and render with `npc_publish.render_published(item, published_at="PREVIEW")` (or matching `render_published` signature in `npc_publish.py`), splitting into lines; on `LineageRefusal` or `OSError`, return `(None, str(exc))`.
   - Return `("".join(difflib.unified_diff(old_lines, new_lines, fromfile=npc_path(plan.old_slug), tofile=tofile)), None)`.
2. In `pipelines/summary_native/cli_lineage.py`:
   - In `_show`: compute `log = npc_lineage.parse_log(npc_lineage.disk_reader(root))`, `entry = log.get(plan.old_slug)`, `lineage_preview = npc_lineage.chain(entry) if entry else []`, `diff, diff_error = npc_lineage.plan_diff(root, plan)`. Add `lineage_preview`, `diff`, `diff_error` to the emitted JSON dict.
   - In `_status`:
     - Build `published_slugs` from `log` (sorted by slug, checking on-disk sha256 vs `published_sha256` for `live_patched`).
     - Build `plans` by scanning `root / npc_lineage.PLANS_REL` (`*.json`, sorted by `plan_id`), skipping malformed files, checking `(root / npc_lineage.RECEIPTS_REL / f"{plan.plan_id}.json").is_file()` for `applied`.
     - When `args.slug` is provided: match `args.slug` against `log` keys, any predecessor slug in `npc_lineage.chain(entry)`, and `retired` entries; filter `rows` and `retired` to matches; raise `NPC_LINEAGE_NOT_PUBLISHED` only when neither `rows` nor `retired` matched.
     - Include `published_slugs`, `plans`, and `destination_configured` in the emitted JSON dict.
   - In `run()`: on `(npc_publish.PublishRefusal, AuthorityError, ReviewStoreError)`, emit `json.dumps({"error": str(exc), "exit_code": EXIT_REFUSAL})` to stdout when `args.json` is set.

- [ ] **Step 4: Run CLI view tests and existing spec 050 tests**

Run: `PYTHONPATH=. ~/.venv/bin/python -m pytest tests/test_npc_lineage_cli_view.py tests/test_npc_lineage_republish.py tests/test_publication_baseline_lineage.py -v --tb=short`
Expected: All PASS.

---

### Task 2: Subprocess Router `server/routers/summary_native_lineage.py` + `summary_native_delta.py` Destination `--lineage-plan` + `server/main.py` Mount

**Files:**
- Create: `server/routers/summary_native_lineage.py`
- Modify: `server/routers/summary_native_delta.py:31-37,155-198,287-293`
- Modify: `server/main.py:19,64`
- Create: `tests/test_summary_native_lineage_routes.py`

**Interfaces:**
- Consumes: CLI JSON contracts from Task 1; `server.subprocess_runner.console_script`, `run_bounded_json`, `BoundedJSONError`; `server.routers.summary_native._authority_campaign_dir`.
- Produces:
  - FastAPI router mounted at `/api/summary-native/npc-lineage` with routes:
    - `GET /status` (`?slug=`)
    - `POST /plans/rename` (`{old, name, since, until, npc_root?, reason?}`)
    - `POST /plans/retire` (`{old, reason}`)
    - `GET /plans/{plan_id}`
    - `POST /plans/{plan_id}/review`
    - `POST /plans/{plan_id}/sign` (`{reviewer}`)
    - `POST /plans/{plan_id}/publish`
    - `POST /plans/{plan_id}/remote/preview`
    - `POST /plans/{plan_id}/remote/confirm` (`{preview_sha}`)
  - `POST /api/summary-native/delta/npc/destination` accepts optional `lineage_plan: str | None = None`.

- [ ] **Step 1: Write failing tests in `tests/test_summary_native_lineage_routes.py`**

Write tests asserting:
1. `test_router_imports_nothing_from_pipelines`: AST-parses `server/routers/summary_native_lineage.py` and asserts zero `pipelines` imports (Principle VI).
2. `test_build_argv_flag_order_and_remote_uses_config`: asserts `build_lineage_argv` emits `--campaign-dir` in `_LINEAGE_FLAG_ORDER` omitting `None`/`False`, and `build_remote_publish_argv` emits `--config` (never `--campaign-dir`), `--lineage-plan`, `--preview-sha`, `--json`.
3. `test_sign_requires_reviewer_and_remote_confirm_requires_preview_sha`: `POST /plans/p1/sign` with `{"reviewer": "  "}` returns 400; `POST /plans/p1/remote/confirm` with `{"preview_sha": ""}` returns 400.
4. `test_full_local_rename_lifecycle_via_http`: mounts router on FastAPI `TestClient` against a `LineageWorld` fixture and runs `GET /status` → `POST /plans/rename` → `GET /plans/{id}` (checks `diff` present) → `POST /plans/{id}/review` → `POST /plans/{id}/sign` → `POST /plans/{id}/publish` → `GET /status` (checks lineage chain).
5. `test_remote_confirm_409_unconfirmed_preserves_payload`: mocks `run_bounded_json` raising `BoundedJSONError(returncode=5, payload={"publication_status": "unconfirmed", "request_id": "req-1", "message": "ack lost"})` and asserts HTTP `409` with `request_id == "req-1"` preserved.
6. `test_delta_destination_forwards_lineage_plan`: verifies `build_delta_argv(["npc", "destination"], remote="origin", branch_ref="refs/heads/main", lineage_plan="p1", json=True)` includes `["--lineage-plan", "p1"]` and `POST /api/summary-native/delta/npc/destination` accepts `lineage_plan`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=. ~/.venv/bin/python -m pytest tests/test_summary_native_lineage_routes.py -v --tb=short`
Expected: FAIL (`ModuleNotFoundError: No module named 'server.routers.summary_native_lineage'`).

- [ ] **Step 3: Implement `server/routers/summary_native_lineage.py`, update `summary_native_delta.py` and `server/main.py`**

1. Create `server/routers/summary_native_lineage.py` following `summary_native_delta.py`'s exact pattern (`console_script("summary_native")`, `run_bounded_json`, `_status_for`, Pydantic request models, `_config_yaml(request)` helper reading `getattr(request.app.state, "platform_config", None)` for `--config` on `build_remote_publish_argv`).
2. Update `server/routers/summary_native_delta.py`: add `"lineage_plan"` to `_FLAG_ORDER`, `lineage_plan: str | None = None` to `_Body`, and pass `lineage_plan=body.lineage_plan` in `npc_designate_destination`.
3. Register `summary_native_lineage.router` in `server/main.py` at `/api/summary-native/npc-lineage`.

- [ ] **Step 4: Run router tests and existing delta router tests**

Run: `PYTHONPATH=. ~/.venv/bin/python -m pytest tests/test_summary_native_lineage_routes.py tests/test_delta_router*.py -v --tb=short`
Expected: All PASS.

---

### Task 3: Frontend API Client `frontend/src/api/npcLineage.ts` & `delta.ts` Update

**Files:**
- Create: `frontend/src/api/npcLineage.ts`
- Modify: `frontend/src/api/delta.ts:264-265`

**Interfaces:**
- Consumes: HTTP routes from Task 2 (`/api/summary-native/npc-lineage/*`, `/api/summary-native/delta/npc/destination`, `/api/summary-native/delta/npc/publication/{request_id}/retry`).
- Produces: typed API client functions (`fetchLineageStatus`, `createRenamePlan`, `createRetirePlan`, `fetchLineagePlan`, `createLineageReview`, `signLineagePlan`, `publishLineageLocal`, `previewLineageRemote`, `confirmLineageRemote`) and updated `designateNpcDestination(remote, branchRef, lineagePlan?)`.

- [ ] **Step 1: Create `frontend/src/api/npcLineage.ts` and update `frontend/src/api/delta.ts`**

- In `frontend/src/api/npcLineage.ts`, define `LINEAGE_BASE = '/api/summary-native/npc-lineage'`, TypeScript interfaces matching Task 1 & Task 2 JSON payloads, and helper functions using `apiFetch`.
- For `confirmLineageRemote(planId, previewSha)`: catch `ApiError` when `error.data` is an object containing `publication_status` (e.g. HTTP 409 `unconfirmed` with `request_id`), returning it as a structured `RemotePublishResult` (matching `delta.ts:publicationResult`).
- In `frontend/src/api/delta.ts`, extend `designateNpcDestination(remote: string, branchRef: string, lineagePlan?: string)` to send `lineage_plan` when non-empty.

- [ ] **Step 2: Typecheck frontend**

Run: `cd frontend && npx vue-tsc --noEmit`
Expected: Exit 0 with no TypeScript errors.

---

### Task 4: Frontend `NpcLineage.vue` Page & Navigation Wiring

**Files:**
- Create: `frontend/src/views/grounding/NpcLineage.vue`
- Modify: `frontend/src/router.ts:105-111`
- Modify: `frontend/src/components/layout/AppSidebar.vue:281-289`
- Modify: `frontend/src/views/grounding/GroundingPromote.vue:68-73`

**Interfaces:**
- Consumes: `frontend/src/api/npcLineage.ts`, `designateNpcDestination` and `retryNpcPublication` from `frontend/src/api/delta.ts`.
- Produces: `/grounding/npc-lineage` route (`name: 'grounding-npc-lineage'`), `NpcLineage.vue` view, sidebar item, and cross-link from `GroundingPromote.vue`.

- [ ] **Step 1: Create `frontend/src/views/grounding/NpcLineage.vue`**

Implement the 3-section layout from the spec:
1. **Plan section:** Saved plans `<select>` + Load button; explicit Rename / Retire radio (neither preselected); `old_slug` `<select>` populated from `published_slugs` (no preselection); mode-specific fields (`new_name`, `since`, `until`, optional `npc_root`, optional `reason` for Rename; required `reason` for Retire).
2. **Active Plan section:** Summary metadata (`plan_id`, `plan_sha256`, `LIVE-PATCHED` badge), checks table (`bytes_and_log`, `lineage_signoff`, `draft_signoff`, `destination_configured`), predecessor lineage chain, unified diff `<pre>` with added/removed line classes (or `diff_error` notice), `Create review` button, explicit `Reviewer` input (no default) + `Sign plan` button (disabled when blank), and Publish controls:
   - Local (`!destination_configured`): `Publish locally` button (enabled when required checks are `"ok"`) + receipt display + collapsible `Designate remote destination` form (`remote`, `branch_ref`, optional `lineage_plan` never auto-filled).
   - Remote (`destination_configured`): `Preview remote publish` → displays destination endpoint/branch/baseline/`preview_sha256` → `Confirm remote publish` → displays receipt OR structured status card for `unconfirmed` / `local_reconciliation_pending` with explicit `Retry` button (`retryNpcPublication(request_id)`).
   - Clears `remotePreview` whenever active plan changes or reloads.
3. **Published Lineage & Retirements section:** `Filter by slug` input + `Filter` + `Clear` buttons calling `fetchLineageStatus(slug)` and updating only Section 3 (`lineage` and `retired`) without touching Section 1's `published_slugs` / `plans`.

- [ ] **Step 2: Wire route, sidebar, and `GroundingPromote.vue` link**

- `frontend/src/router.ts`: add `{ path: 'npc-lineage', name: 'grounding-npc-lineage', component: () => import('./views/grounding/NpcLineage.vue') }`.
- `frontend/src/components/layout/AppSidebar.vue`: add `'/grounding/npc-lineage'` to `matchPrefixes` and `{ label: 'NPC lineage', path: '/grounding/npc-lineage' }` to `items`.
- `frontend/src/views/grounding/GroundingPromote.vue`: add `<RouterLink to="/grounding/npc-lineage">NPC lineage</RouterLink>` note in the page subtitle.

- [ ] **Step 3: Typecheck & build frontend**

Run: `cd frontend && npx vue-tsc --noEmit`
Expected: Exit 0.

---

### Task 5: Frontend Vitest Tests `frontend/src/views/grounding/NpcLineage.test.ts` & Full Verification

**Files:**
- Create: `frontend/src/views/grounding/NpcLineage.test.ts`

**Interfaces:**
- Consumes: `NpcLineage.vue`, `frontend/src/api/npcLineage.ts`, `frontend/src/api/delta.ts`.
- Produces: Vitest coverage of all Review Focus behaviors on the UI.

- [ ] **Step 1: Write `frontend/src/views/grounding/NpcLineage.test.ts`**

Test cases:
1. Mounts, loads `GET /status` (and `?plan=` query when present), verifies neither Rename/Retire nor `old_slug` is preselected.
2. Creating a rename plan posts to `createRenamePlan`, loads active plan with `LIVE-PATCHED` badge, predecessor lineage, and unified diff.
3. `Sign plan` is disabled until `reviewer` is typed; clicking `Create review` and `Sign plan` reloads plan checks.
4. Local publish calls `publishLineageLocal`, displays receipt, and refreshes status.
5. Remote preview→confirm flow: `Confirm` disabled until previewed; reload clears stale `preview_sha256`; `unconfirmed` 409 result renders structured recovery card with `Retry` button calling `retryNpcPublication(request_id)`.
6. Collapsible destination designation submits `designateNpcDestination(remote, branchRef, lineagePlan)`.
7. Section 3 `Filter by slug` calls `fetchLineageStatus(slug)` and updates lineage/retired without clearing Section 1's `published_slugs` / `plans`.

- [ ] **Step 2: Run full frontend Vitest suite + Python test suite**

Run:
- `cd frontend && npm test`
- `PYTHONPATH=. ~/.venv/bin/python -m pytest tests/test_npc_lineage_cli_view.py tests/test_summary_native_lineage_routes.py tests/test_npc_lineage_republish.py tests/test_publication_baseline_lineage.py -q`
Expected: All PASS with 0 failures.
