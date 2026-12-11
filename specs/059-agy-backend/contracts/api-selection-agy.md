# Contract: Server Selection API, Config Persistence, and UI Parity

**Feature**: `specs/059-agy-backend/spec.md` | **Modules**: `server/platform_config_*.py`, `server/routers/*.py`, `frontend/src/**`

---

## 1. Platform & Service Selection Endpoints

### `GET /api/config` & `PUT /api/config/runtime` (`server/routers/config_routes.py`)
- `runtime.default_backend` accepts `"agy"` alongside existing `BACKENDS`.
- `runtime.default_agy_effort` accepts `null | "low" | "medium" | "high" | "xhigh" | "max"`.
- Omitting `default_agy_effort` in existing `platform.yaml` loads as `None` (no migration, no silent rewrite).

### `GET /api/{service}/selection` & `PUT /api/{service}/selection`
Applies to every config-backed service (`grounding`, `party`, `planning`, `ensemble`, `editor`, `session_doc`, etc.):
- Request/response JSON body includes `agy_effort: "low" | "medium" | "high" | "xhigh" | "max" | null`.
- `PUT` preserves `agy_effort` alongside `codex_reasoning_effort`, `claude_code_effort`, and `claude_code_thinking` so editing one backend never overwrites or clears another backend's stored settings.
- `DELETE /api/{service}/selection` clears `agy_effort` back to `null` (defer) together with the other service overrides.

### `GET /api/{service}/selection/resolved`
Response payload extends `ResolvedSelection.as_dict()` with:
```json
{
  "backend": "agy",
  "model": null,
  "agy_effort": "high",
  "agy_effort_origin": "service",
  "agy_effort_override": true,
  "compatible": true,
  "refusal": null
}
```
**Resolution & Refusal Rules**:
1. When `backend == "agy"`:
   - `agy_effort` resolves in order: `request` → `service` → `platform` (`runtime.default_agy_effort`) → `CG_AGY_EFFORT` (`origin="environment"`, `override=False`) → `null` (`origin="omitted"`, `override=False`).
   - Invalid effort value → HTTP `409` (`IncompatibleSelection`) naming the source and valid choices.
   - Switching to `agy` at service/request tier without an explicit model omits the platform model (`model=null`); built-in Anthropic literal fallback `DEFAULT_MODEL` is also omitted (`model=null`).
   - Explicit slash-namespaced model (`"anthropic/claude-..."`, `"Qwen/..."`) → HTTP `409` (`IncompatibleSelection`).
   - `batch=true` with `backend="agy"` → HTTP `409` (`IncompatibleSelection`) stating batch is Anthropic-only.
2. When `backend != "agy"`:
   - `agy_effort` is `null`, `agy_effort_origin="omitted"`, `agy_effort_override=false`.
   - Stored `service.agy_effort` or `runtime.default_agy_effort` stays dormant (no refusal).
   - Explicit `request_agy_effort` on a non-`agy` run → HTTP `409` (`IncompatibleSelection`).

---

## 2. Subprocess CLI Forwarding (`selection_cli_args` & Router `_build_*_cmd`)

- `selection_cli_args(resolved)` appends:
  - `--backend agy` when `resolved.backend == "agy"`.
  - `--model <resolved.model>` ONLY when `resolved.model` is non-empty (omitted when `None`).
  - `--agy-effort <resolved.agy_effort>` ONLY when `resolved.backend == "agy"` and `resolved.agy_effort_override` is `True` (so environment-previewed values are not mislabeled as explicit CLI overrides!).
- Every router accepting per-run backend/model overrides (`config_routes`, `ensemble`, `projections`, `scene_editor`, `summary_native`, `connections`) accepts `agy` and optional `agy_effort`, validates through `resolve_selection` (or `resolve_cli_agy_effort`), and forwards `--backend agy` and `--agy-effort` to the underlying CLI engine (Constitution Principles VI & XI).

---

## 3. Frontend UI Surfaces (`frontend/src/`)

Every backend-aware UI surface exposes `agy` consistently:
1. **`AppSidebar.vue` & `stores/config.ts`**:
   - Adds `agy` option to the platform backend selector (`Antigravity CLI (agy)` / `agy`).
   - Shows the Antigravity effort dropdown ("Antigravity default" + `low`, `medium`, `high`, `xhigh`, `max`) when `agy` is active.
   - Preserves per-backend model memory when switching between `anthropic`, `dgx`, `openrouter`, `claude-code`, `codex-cli`, and `agy`.
2. **`SelectionPanel.vue`**:
   - Reads, displays (with origin label), edits, saves, and clears `agy_effort` alongside `codex_reasoning_effort` / `claude_code_effort`.
   - `clearBatchSelection()` preserves `agy_effort` unchanged when forcing `batch=false`.
   - Shows the `agy` effort dropdown only when the draft/effective backend is `agy`.
3. **`BackendModelPicker.vue` & per-page controls** (`KnobDrawer.vue`, `EnsembleSetup.vue`, `useEnsembleRun.ts`, `SummaryNative.vue`, `Threads.vue`, `NpcDossiers.vue`, `ConnectionGraph.vue`, `ReviewAssemble.vue`, `SessionDocEditor.vue`):
   - Adds `'agy'` to `BACKENDS` and forwards per-run `agy_effort` where effort selectors are exposed.
   - Treats `agy` as a keyless subscription backend (never blocks launch on missing `ANTHROPIC_API_KEY`).
