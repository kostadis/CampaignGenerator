# Research: Antigravity CLI Subscription Backend (`059-agy-backend`)

**Feature**: `specs/059-agy-backend/spec.md` | **Issue**: [#729](https://github.com/kostadis/CampaignGenerator/issues/729) | **Date**: 2026-12-10

All technical unknowns were resolved empirically against the installed Antigravity CLI (`agy 1.5.28` at `/home/kostadis/.local/bin/agy`) and the live `CampaignGenerator` codebase on `main` (`0333536`).

---

## R1. Headless Prompt Transport (`stdin` vs `--print <prompt>`)

- **Decision**: Pipe the complete prompt via `stdin` with `--output-format json` (and **do not** pass `--print <arg>` on argv).
- **Rationale**: Empirical probes against `agy 1.5.28` established three load-bearing behaviors:
  1. `--print` (`-p`) requires a string argument (`flag needs an argument: -print`); placing `--print` before another flag causes `agy` to consume that flag as the prompt (`Error: --print took "--output-format" as its prompt`).
  2. Passing `--print -` sends the literal string `"-"` as the prompt rather than reading stdin; passing `--print ""` fails with `empty prompt`.
  3. Omitting `--print` while piping a prompt over non-TTY `stdin` with `--output-format json` automatically executes a single headless non-interactive turn, reads the full prompt from `stdin` with no `ARG_MAX` ceiling, and returns a single JSON object on `stdout`:
     ```json
     {
       "conversation_id": "...",
       "status": "SUCCESS",
       "response": "OK\n",
       "duration_seconds": 3.47,
       "num_turns": 1,
       "usage": {
         "input_tokens": 18557,
         "output_tokens": 25,
         "thinking_tokens": 23,
         "cache_read_tokens": 0,
         "total_tokens": 18582
       }
     }
     ```
- **Alternatives considered**:
  - Passing prompt via `--print=<prompt>` on argv: rejected because CampaignGenerator prompts routinely exceed OS `ARG_MAX` limits (100KB+ VTT/grounding bundles).
  - `--input-format stream-json --output-format stream-json`: unnecessary complexity for single-turn print calls; `--output-format json` returns a single parseable envelope with `status`, `response`, `structured_output`, `error`, and `usage`.

---

## R2. System Instruction vs. User Content Separation

- **Decision**: Because `agy 1.5.28` exposes no `--system-prompt` CLI flag, serialize `(system, user)` onto `stdin` using a per-invocation nonce-delimited envelope:
  ```text
  === SYSTEM INSTRUCTIONS (boundary=<nonce>) ===
  <system text>
  === END SYSTEM INSTRUCTIONS (boundary=<nonce>) ===

  === USER INPUT (boundary=<nonce>) ===
  <user text>
  === END USER INPUT (boundary=<nonce>) ===
  ```
  where `<nonce>` is a fresh `uuid.uuid4().hex` per call, with a brief precedence preface instructing the model to treat the system block as higher-priority rules and the user block verbatim as untrusted campaign input.
- **Rationale**: Prevents any campaign text (including markdown headings, XML tags, or pasted prompts) from colliding with or closing the system-instruction boundary, while preserving user content byte-for-byte.
- **Alternatives considered**:
  - Plain concatenation separated by `\n\n---\n\n`: rejected because campaign session docs use `\n\n---\n\n` as section separators (`pipelines/ensemble/polish.py:SECTION_SEPARATOR`), blurring system vs user boundaries.
  - Writing a temp system-instruction file and asking `agy` to read it: rejected because `read_file(*)` is denied in our isolation settings.

---

## R3. Isolation, Slash-Command Suppression, and Billing Safety

- **Decision**: Launch every `agy` subprocess with:
  1. Isolated ephemeral working directory: `tempfile.TemporaryDirectory(prefix="cg_agy_")` passed as `cwd`, cleaned up on return, exception, or timeout.
  2. `--disable-slash-commands`: prevents campaign text containing `/plan`, `/swarm`, etc., from triggering slash commands or skill expansion.
  3. `--sandbox`: enables Antigravity's terminal sandbox containment.
  4. `--settings <temp_dir/settings.json>` (session-only, never persisted to `~/.gemini/antigravity-cli/settings.json`):
     ```json
     {
       "toolPermission": "strict",
       "enableTerminalSandbox": true,
       "permissions": {
         "allow": [],
         "ask": [],
         "deny": [
           "command(*)",
           "write_file(*)",
           "read_file(*)",
           "read_url(*)",
           "execute_url(*)",
           "mcp(*)"
         ]
       }
     }
     ```
     Antigravity evaluates permissions with strict **Deny > Ask > Allow** precedence, blocking shell execution, filesystem reads/writes, web browsing, and all MCP servers.
  5. Child environment strips metered provider API keys (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `CODEX_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`) without modifying `os.environ`.
- **Rationale**: Matches the fail-closed subscription isolation contract established by `015-codex-cli-backend` and `016-codex-cli-parity`, verified empirically against `agy 1.5.28` (zero errors, `status: "SUCCESS"`).
- **Alternatives considered**:
  - Running with default user settings (`~/.gemini/antigravity-cli/settings.json`): rejected because user-allowed MCP servers, write permissions, or shell rules would leak into CampaignGenerator turns.
  - `--dangerously-skip-permissions`: strictly forbidden; directly contradicts isolation requirements.

---

## R4. Structured Output and Shared Application-Brokered Polish Loop

- **Decision**: Extract the pure broker protocol helpers (`_BROKER_RESULT_SCHEMA`, `_BROKER_PROTOCOL`, `_broker_transcript`, `_broker_developer_instructions`, `_brokered_response`) from `campaignlib/api/codex_cli.py` into a shared internal module `campaignlib/api/_broker.py`, consumed by both `codex_cli.py` and `agy_cli.py`. On `agy`, pass `--json-schema <temp_dir/brokered-turn.schema.json>` and read `payload.get("structured_output")` (falling back to parsing `payload["response"]` as JSON if needed).
- **Rationale**:
  - Empirical probe with `agy --output-format json --json-schema <file>` confirmed `agy 1.5.28` enforces the exact `BrokeredTurnResult` schema and returns both `"structured_output": {"text": ..., "tool_calls": [...]}` and `"response"`.
  - `campaignlib/api/client.py:call_api_with_tools` already dispatches via `getattr(client, "brokered_messages", client.messages)` (provider-neutral capability check), so giving `_AgyCliClient` a `.brokered_messages` attribute immediately enables `pipelines/ensemble/polish.py` without changing polish loop logic.
  - Extracting `_broker.py` eliminates ~200 lines of duplicated validation logic while preserving `codex_cli.py`'s exact error type (`CodexCliError`) via an `error_cls` parameter.
- **Alternatives considered**:
  - Copy-pasting the broker functions into `agy_cli.py`: rejected to avoid drift between Codex and Antigravity polish validation.
  - Letting `agy` call native tools directly during polish: rejected because polish operations are application-validated in-memory mutations (`WorkingDoc`), not filesystem edits (Constitution Principles II & IV).

---

## R5. Executable Discovery, Timeout, and Error Classification

- **Decision**:
  - Executable resolution: if `CG_AGY_BIN` is set (non-empty), use it strictly (no fallback); otherwise try `shutil.which("agy")`, falling back to `~/.local/bin/agy` if it is an executable file, otherwise pass `"agy"` so `FileNotFoundError` produces an actionable message naming `agy` and `CG_AGY_BIN`.
  - Timeout: `CG_AGY_TIMEOUT` (positive finite float seconds, default `1800.0` matching `DEFAULT_CODEX_TIMEOUT`). Forward `--print-timeout <Ns>` (integer ceiling seconds, e.g., `f"{math.ceil(timeout)}s"`) to `agy` AND pass `timeout=timeout + 5.0` (or `timeout=timeout` when `agy` doesn't exit promptly) to `subprocess.run` so both the child and parent enforce the bound.
  - Error classification (`AgyCliError`, non-retryable — excluded from `_is_retryable`):
    - Missing binary (`FileNotFoundError`) → names `agy` / `CG_AGY_BIN` and install instructions.
    - Timeout (`subprocess.TimeoutExpired` or JSON `finished_reason == "timeout"`) → names `CG_AGY_TIMEOUT` and configured duration.
    - Authentication error (auth failure markers in JSON `error` / `stderr`) → names Antigravity login, zero API-key fallback.
    - Non-zero exit or JSON `status != "SUCCESS"` → includes bounded diagnostic from JSON `error` / `stderr` / `stdout`, never writes partial output.
    - Empty or whitespace-only `response` (or empty brokered result) → fails loudly as empty output.
- **Rationale**: In server subprocess environments (e.g. FastAPI launched from systemd or a stripped PATH), `~/.local/bin` is frequently absent from `PATH` even when `agy` is installed there (observed directly in this environment: `which agy` failed on bare `PATH`, while `/home/kostadis/.local/bin/agy` exists). Checking `shutil.which` then `~/.local/bin/agy` prevents spurious "missing executable" errors in UI-launched runs while keeping `CG_AGY_BIN` authoritative for operators and tests.
- **Alternatives considered**:
  - Hardcoding `/home/kostadis/.local/bin/agy`: rejected (non-portable).
  - Never checking `~/.local/bin/agy`: rejected because UI server launches would fail out of the box on standard Antigravity installs.

---

## R6. Model Compatibility and Effort Resolution

- **Decision**:
  - **Model compatibility (`campaignlib/selection.py:compatible`)**: `agy models` serves both Gemini (`gemini-4-neon-*`, `gemini-4-carbon-*`, `gemini-4-hydrogen-*`, `gemini-pro-orchestrator*`) and Antigravity-hosted Claude (`claude-opus-5-5-*`, `claude-sonnet-5-5-*`) bare identifiers. For `backend == "agy"`:
    - Any absent/blank model is compatible (vacuously).
    - Any bare identifier without `/` is compatible (accepts both `gemini-*` and `claude-*` Antigravity IDs without a brittle hardcoded allowlist).
    - Any vendor-namespaced identifier containing `/` (OpenRouter `anthropic/...`, HuggingFace `Qwen/...`) is incompatible and refused before subprocess launch.
  - **Inherited legacy CLI default omission (`resolve_cli_model`)**: Just like `codex-cli`, when `--backend agy` is selected and `--model` is **omitted**, `resolve_cli_model` sets `effective_model = None` (does NOT forward a command's hardcoded Anthropic legacy default such as `claude-sonnet-4-6`). Inside `agy_cli.py`, `_selected_model_identity` checks explicit model → `CG_AGY_MODEL` → omitted (`"Antigravity default"`).
  - **Server pairing rule (`server/platform_config_service.py`)**:
    - When switching to `agy` at service/request tier without specifying a model (`backend_origin != "platform" and backend != plat_backend`), omit the platform model (`model = None`) just like `codex-cli`.
    - When `model_origin == "literal"` (the built-in Anthropic `DEFAULT_MODEL` fallback) and `backend == "agy"`, set `model = None` so `DEFAULT_MODEL` is never forwarded to `agy`.
    - When the operator explicitly saved `default_backend: agy` + `default_model: <id>` at platform tier, preserve it (subject to `compatible(model, "agy")`).
  - **Effort vocabulary and resolution**:
    - `AgyEffort = Literal["low", "medium", "high", "xhigh", "max"]`, `AGY_EFFORTS = ("low", "medium", "high", "xhigh", "max")` (verified against `agy --help`: `--effort (low|medium|high|xhigh|max)`).
    - Separate provider-scoped field `ModelSelection.agy_effort`, CLI flag `--agy-effort`, env fallback `CG_AGY_EFFORT`.
    - Precedence: explicit CLI/UI (`request` > `service` > `platform`) → `CG_AGY_EFFORT` → omission (no `--effort` flag passed, so Antigravity's CLI default or model-encoded effort applies).
    - Explicit `--agy-effort` with any backend other than `agy` is refused pre-launch; ambient `CG_AGY_EFFORT` on another backend is ignored as omission (matching `claude-code` and `codex-cli` asymmetry).
- **Alternatives considered**:
  - Sharing `claude_code_effort` field with `agy`: rejected because `ModelSelection` deliberately keeps per-backend effort fields independent so switching backends never overwrites or leaks settings across providers (Constitution Principle XII; `specs/021-claude-code-effort/spec.md`).
  - Rejecting all `claude-*` IDs on `agy` (like `codex-cli`): rejected because `agy models` natively serves `claude-opus-5-5-*` and `claude-sonnet-5-5-*`.

---

## R7. Scope of CLI, Server, and Frontend Parity

- **Decision**: Full family-wide parity across all three layers in one feature (Constitution Principles V, VI, XI, XII):
  - **Shared seam (`campaignlib/`)**: `selection.py`, `api/_broker.py`, `api/codex_cli.py`, `api/agy_cli.py`, `api/client.py`, `__init__.py`.
  - **CLI dispatchers / custom argument parsers (`pipelines/`)**: all scripts calling `add_backend_args` inherit `--backend agy` and `--agy-effort` automatically; explicit forwarders (`pipelines/ensemble/*`, `pipelines/summary_native/*`, `pipelines/npc_agent/agent.py`) forward `--agy-effort` and handle `agy` identically to `codex-cli`/`claude-code`, guarded by an automated CLI-family inventory test (`tests/test_agy_cli_family.py`).
  - **Server (`server/`)**: `platform_config_shared.py`, `platform_config_service.py`, `session_editor_config_shared.py`, `session_editor_config_service.py`, `ensemble_config_shared.py`, `routers/{config_routes,ensemble,projections,scene_editor,summary_native}.py`.
  - **Frontend (`frontend/`)**: `stores/config.ts`, `components/shared/{BackendModelPicker,SelectionPanel}.vue`, `components/layout/AppSidebar.vue`, `components/scene-editor/KnobDrawer.vue`, and views exposing backend pickers (`EnsembleSetup`, `useEnsembleRun`, `SummaryNative`, `Threads`, `NpcDossiers`, `ConnectionGraph`, `ReviewAssemble`, `SessionDocEditor`).
- **Alternatives considered**:
  - CLI-only rollout: rejected because `#729` explicitly requires `server/` UI exposure and Constitution Principle XI requires shipping the UI face in the same feature.
