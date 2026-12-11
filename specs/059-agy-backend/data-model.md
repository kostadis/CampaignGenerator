# Data Model: Antigravity CLI Subscription Backend (`059-agy-backend`)

**Feature**: `specs/059-agy-backend/spec.md` | **Date**: 2026-12-10

All schema changes are strictly additive (`extra="forbid"` models gain one optional nullable field with `None` default). Existing YAML configuration files on disk require no migration (Constitution Principle XIII).

---

## 1. Shared Selection Vocabulary (`campaignlib/selection.py`)

### `Backend` / `BACKENDS`
- Extended literal/tuple:
  `("anthropic", "dgx", "openrouter", "claude-code", "codex-cli", "agy")`

### `AgyEffort` / `AGY_EFFORTS`
- New literal/tuple:
  `AgyEffort = Literal["low", "medium", "high", "xhigh", "max"]`
  `AGY_EFFORTS = ("low", "medium", "high", "xhigh", "max")`
- Matches `agy --effort` verbatim; intentionally separate from `CodexReasoningEffort` (no `"minimal"`) and `ClaudeCodeEffort` (independent per-provider storage).

### `ModelSelection` (Pydantic model)
Additive field:
| Field | Type | Default | Semantics |
|---|---|---|---|
| `agy_effort` | `AgyEffort \| None` | `None` | Optional effort override for `backend == "agy"`. `None` defers to higher tier or environment/omission. Dormant while another backend is active. |

**Validation & emptiness rules**:
- `is_empty()` MUST include `and self.agy_effort is None` so an `agy_effort`-only service override survives save/resolve checks.
- `compatible(model, backend)` for `backend == "agy"`:
  - `None` or whitespace-only → `True` (vacuously compatible; omission uses `CG_AGY_MODEL` or Antigravity default).
  - `"/" not in model` → `True` (accepts both Gemini and Antigravity-hosted Claude bare IDs).
  - `"/" in model` → `False` (rejects vendor-namespaced OpenRouter/HuggingFace IDs).
- Incompatible pairs remain storable on `ModelSelection` (consistent with Feature `003`), and are refused at resolution/run time with HTTP 409 (`IncompatibleSelection`) or CLI validation error.

---

## 2. CLI Resolution Intent (`campaignlib/api/client.py`)

### `AgyEffortIntent` (frozen dataclass)
Mirrors `CLIReasoningIntent` and `ClaudeCodeEffortIntent`:

| Field | Type | Values / Semantics |
|---|---|---|
| `backend` | `str` | Effective resolved backend |
| `requested_effort` | `AgyEffort \| None` | Validated explicit `--agy-effort` value, if any |
| `environment_effort` | `AgyEffort \| None` | Validated `CG_AGY_EFFORT` value when `backend == "agy"` and no explicit value |
| `effective_effort` | `AgyEffort \| None` | Value to send to `agy --effort`, or `None` for omission |
| `source` | `str` | `"explicit" \| "environment" \| "omitted"` |
| `emit_override` | `bool` | `True` when `effective_effort is not None` |

**State / Precedence rules**:
1. Explicit `--agy-effort` supplied:
   - Validate against `AGY_EFFORTS`; reject empty/invalid values with `ValueError`.
   - If `backend != "agy"`, reject with `ValueError("--agy-effort applies only to --backend agy; ...")`.
   - Return `source="explicit"`, `emit_override=True`.
2. No explicit value, `backend != "agy"`:
   - Ignore ambient `CG_AGY_EFFORT`; return `effective_effort=None`, `source="omitted"`, `emit_override=False`.
3. No explicit value, `backend == "agy"`:
   - Read `CG_AGY_EFFORT`; absent or whitespace-only → `source="omitted"`, `emit_override=False`.
   - Non-empty → validate against `AGY_EFFORTS` (reject invalid with `ValueError`); return `source="environment"`, `emit_override=True`.
4. Ambient server preview guard (matching `resolve_cli_reasoning`):
   - When `getattr(args, "agy_effort_override", None) is False` and `getattr(args, "agy_effort_origin", None) in {"environment", "omitted"}`, treat `requested` as `None` so in-process server callers retain `"environment"` provenance.

### `CLIModelIntent` (`resolve_cli_model`)
Updated behavior for `backend == "agy"`:
- Explicit incompatible model (`not compatible(requested, "agy")`) → raise `ValueError`.
- Omitted `--model` → `effective_model = None` (never forwards an inherited Anthropic `legacy_default`).
- Explicit compatible model → `effective_model = requested` verbatim.

---

## 3. Child Boundary Run Identity (`campaignlib/api/agy_cli.py`)

### `AgyRunIdentity` (frozen dataclass)
Mirrors `CodexRunIdentity` / `ClaudeCodeRunIdentity`:

| Field | Type | Semantics |
|---|---|---|
| `backend` | `str` | Always `"agy"` |
| `model` | `str` | Selected model id, or `"Antigravity default"` when omitted |
| `model_source` | `str` | `"explicit" \| "environment" \| "omitted"` |
| `agy_effort` | `str` | Selected effort level, or `"Antigravity default"` when omitted |
| `agy_effort_source` | `str` | `"explicit" \| "environment" \| "omitted"` |
| `agy_effort_override` | `bool` | `True` iff `--effort` was forwarded to `agy` |
| `max_tokens_requested` | `int \| None` | Caller's `max_tokens` if supplied (> 0), else `None` |
| `max_tokens_effect` | `MaxTokensEffect` | `"ignored"` when `max_tokens_requested` is set, else `"unset"` |
| `max_tokens_channel` | `str \| None` | Always `None` (`agy` exposes no max-output-tokens flag) |

Methods:
- `as_dict() -> dict[str, object]`: serializable record for run logs, sidecars, and render records.
- `status_line() -> str`: single-line human-readable banner printed before child execution, explicitly noting `max_tokens=<N> IGNORED (agy print mode exposes no output-token limit)` when `max_tokens_effect == "ignored"`.

### `_AgyUsage` (response usage facade)
Populated from `agy --output-format json`'s `"usage"` object when present:
- `input_tokens: int | None`
- `output_tokens: int | None`
- `thinking_tokens: int | None`
- `cache_read_tokens: int | None`

---

## 4. Server & Persistent Configuration Extensions (`server/`)

### `PlatformRuntime` (`server/platform_config_shared.py`)
Additive field:
- `default_agy_effort: AgyEffort | None = None` (persisted in `<config>/platform.yaml`, omitted when `None`).

### `ResolvedSelection` (`server/platform_config_service.py`)
Additive fields (included in `as_dict()`):
| Field | Type | Default | Semantics |
|---|---|---|---|
| `agy_effort` | `AgyEffort \| None` | `None` | Resolved Antigravity effort (or env preview when active) |
| `agy_effort_origin` | `str` | `"omitted"` | `"request" \| "service" \| "platform" \| "environment" \| "omitted"` |
| `agy_effort_override` | `bool` | `False` | `True` iff chosen at request/service/platform tier (controls whether `selection_cli_args` emits `--agy-effort`) |

**Resolution precedence** (active only when `backend == "agy"`):
`request_agy_effort` → `service.agy_effort` → `runtime.default_agy_effort` → `os.environ["CG_AGY_EFFORT"]` (preview only, `override=False`) → `"omitted"`.
If `request_agy_effort is not None` when `backend != "agy"`, populate `refusal` (HTTP 409).

### Per-Service Profiles (`server/session_editor_config_shared.py`, `server/ensemble_config_shared.py`)
- Inherit `agy_effort` from `ModelSelection` (or add optional `agy_effort: AgyEffort | None = None` where profiles mirror `ModelSelection` fields).
- Switching backends in the UI stores/restores `agy_effort` independently without clearing `codex_reasoning_effort`, `claude_code_effort`, or `claude_code_thinking`.
