# Feature Specification: Antigravity CLI Subscription Backend

**Feature Branch**: `059-agy-backend` (worktree: `worktrees/059-agy-backend`)

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "https://github.com/kostadis/CampaignGenerator/issues/729 — Add Antigravity CLI (agy) as a supported --backend"

GitHub issue: [kostadis/CampaignGenerator#729](https://github.com/kostadis/CampaignGenerator/issues/729) — "Add Antigravity CLI (agy) as a supported `--backend`"

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Run Any Model-Bearing CampaignGenerator CLI Through Antigravity (Priority: P1)

As a campaign operator signed in to the Antigravity CLI, I can select the Antigravity backend on any CampaignGenerator command or dispatcher that runs language-model work so that sessions running from Antigravity can invoke CampaignGenerator directly through my Antigravity account instead of falling back to a metered API key or another CLI subscription.

**Why this priority**: This is the core user value of #729. Today, operators working inside Antigravity cannot route CampaignGenerator commands through the Antigravity CLI at all and must maintain separate metered credentials or a second CLI subscription.

**Independent Test**: With the Antigravity CLI authenticated and all metered provider API keys absent from the environment, invoke a representative direct command and a representative dispatcher using the Antigravity backend. Confirm that both produce their normal outputs, preserve their established prompt boundaries and human-review checkpoints, and require no metered credential.

**Acceptance Scenarios**:

1. **Given** an authenticated Antigravity CLI installation and no metered API keys in the environment, **When** the operator runs any model-bearing CampaignGenerator command with the Antigravity backend selected, **Then** the command completes its normal workflow and writes its standard outputs without requesting an API key.
2. **Given** a dispatcher or multi-stage workflow with the Antigravity backend selected, **When** the workflow runs, **Then** every applicable model-bearing child step inherits the selected Antigravity backend, compatible model choice, and effort setting without reverting to another provider.
3. **Given** a command's system instructions and assembled campaign user material, **When** the request is sent through Antigravity, **Then** the instruction-versus-user role distinction and the exact user content boundaries and ordering are preserved unchanged.
4. **Given** a missing Antigravity executable, unavailable login, unsupported model, timeout, non-zero exit, or empty response, **When** the command runs, **Then** it fails clearly with an actionable message, writes no successful artifact, and makes zero fallback attempts to another backend.

---

### User Story 2 - Keep Antigravity Runs Isolated, Unmetered, and Non-Interactive (Priority: P1)

As a campaign operator, I need every CampaignGenerator call routed through the Antigravity CLI to run strictly as a single-purpose, isolated, non-interactive text-generation turn so that campaign prompt text cannot trigger slash commands or skills, modify repository files, invoke external tools or plugins, inherit unrelated workspace instructions, or silently fall back to metered API billing.

**Why this priority**: Isolation and unmetered execution are part of a subscription backend's safety contract, not optional hardening. Campaign prompts routinely contain headings, quoted text, and slash-like fragments that would corrupt output or mutate files if treated as an interactive agent session.

**Independent Test**: Launch a mocked Antigravity-backed run from a workspace containing local instructions, skills, external-tool registrations, and metered API keys in the parent shell. Verify that the child runs non-interactively from an isolated temporary directory outside the repository, disables slash-command and skill expansion, strips metered API keys from the child environment, exposes no autonomous file-editing, shell, web, plugin, or subagent capabilities, and cleans up its temporary workspace on both success and failure.

**Acceptance Scenarios**:

1. **Given** metered API-key environment variables are set in the operator's shell, **When** an Antigravity-backed run starts, **Then** those metered keys are excluded from the child environment while the parent shell remains unchanged.
2. **Given** campaign prompt content containing text that resembles a slash command or skill invocation (such as `/plan` or `/swarm`), **When** the request runs through Antigravity, **Then** slash-command and skill expansion is disabled and the text is treated strictly as ordinary prompt content.
3. **Given** local workspace rules, plugins, or external-tool servers exist on the machine, **When** an Antigravity-backed run executes, **Then** the child runs from an isolated temporary location outside the repository with no autonomous write, shell, web, external-tool, or subagent execution, and temporary state is cleaned up afterward.
4. **Given** the application-controlled polish critique/edit workflow, **When** it is invoked with `--backend agy`, **Then** the Antigravity child proposes only declared polish operations via structured output and the application validates and executes them within the explicitly selected document scope, rejecting malformed, undeclared, or out-of-scope operations without granting autonomous tool access.

---

### User Story 3 - Select Models, Effort Levels, and Timeouts Predictably (Priority: P1)

As a campaign operator, I can explicitly choose any Antigravity-compatible model and reasoning effort level — or omit either to let my Antigravity defaults apply — and bound run duration with a configurable timeout, with clear, truthful reporting of what each run actually used.

**Why this priority**: Antigravity serves multiple model families (including both Gemini and Antigravity-hosted Claude models) and exposes five reasoning effort levels (`low`, `medium`, `high`, `xhigh`, `max`). Operators need predictable model compatibility, explicit effort control without silent overrides, and truthful run records so runs remain reproducible and comparable.

**Independent Test**: Exercise the resolution matrix across omitted model (with an inherited legacy CLI default), environment model override, explicit compatible model, explicit incompatible model, omitted effort, environment effort override, explicit valid effort, invalid effort, effort paired with a different backend, and timeout expiration. Confirm every outcome and inspect run output and recorded run metadata.

**Acceptance Scenarios**:

1. **Given** a command with an inherited legacy Anthropic API model default and no explicit model choice from the operator, **When** the operator selects the Antigravity backend, **Then** the inherited legacy default is not forwarded; the run uses the Antigravity-specific environment default if set, or omits the model so the Antigravity CLI's own default governs.
2. **Given** an operator explicitly selects an Antigravity-compatible model (whether a Gemini model or an Antigravity-hosted Claude model), **When** the run starts, **Then** that exact model identifier is forwarded verbatim and takes precedence over environment and CLI defaults.
3. **Given** an operator explicitly selects a provider-incompatible model identifier (such as a vendor-namespaced OpenRouter or HuggingFace path), **When** the command is validated, **Then** it is refused before any model work begins with a message explaining the mismatch.
4. **Given** an operator supplies an explicit Antigravity effort level from `low`, `medium`, `high`, `xhigh`, `max`, **When** the run starts, **Then** that level takes precedence over the environment fallback and is forwarded to Antigravity; if omitted everywhere, no effort override is sent and Antigravity's own default governs.
5. **Given** an invalid effort level, an explicitly empty effort value, or the Antigravity effort option paired with a different backend, **When** the command is validated, **Then** it is refused before any model work starts.
6. **Given** a run exceeds the configured Antigravity timeout, **When** the limit expires, **Then** the child process is terminated, temporary state is cleaned up, and the failure message names the exceeded duration.
7. **Given** any completed or failed run on a command that records run identity or telemetry, **When** the operator inspects the output or saved run metadata, **Then** it truthfully reports the backend, effective model (or CLI-inherited default), effective effort and its source, and how output-token limits were handled (`enforced`, `ignored`, or `unset`).

---

### User Story 4 - Choose and Persist Antigravity Settings Across the UI (Priority: P2)

As a campaign operator using the web UI, I can select the Antigravity backend, choose an Antigravity-compatible model, and optionally choose an Antigravity effort level anywhere another CLI subscription backend can be selected. My choices persist cleanly without disturbing stored settings for other backends and launch the exact same CLI engine as a manual invocation.

**Why this priority**: Constitution Principle XI requires bidirectional CLI/UI parity so no operator capability is orphaned in the CLI. Placing this at P2 allows the core CLI backend (US1–US3) to be independently verified before wiring UI profiles and controls, while still shipping together in the same feature.

**Independent Test**: On every UI surface that exposes backend selection (platform defaults, session-document editor, scene tools, grounding/party/planning/ensemble configuration), select the Antigravity backend and an effort level, reload the page, switch to another backend and back, and trigger a dry-run/mocked launch. Confirm the settings survive reloads and backend switches without overwriting other providers' stored effort or model preferences, and that the launched CLI command carries the exact selected flags.

**Acceptance Scenarios**:

1. **Given** any UI backend selector, **When** the operator opens the backend choices, **Then** the Antigravity backend appears alongside the existing backends with a consistent subscription-oriented label.
2. **Given** the Antigravity backend is active in a UI profile, **When** the operator configures its settings, **Then** they can leave effort at "Antigravity default" or select any of the five supported effort levels (`low`, `medium`, `high`, `xhigh`, `max`).
3. **Given** a persistent UI profile that already stores settings for other backends (such as Codex reasoning effort or Claude Code effort/thinking), **When** the operator saves Antigravity settings and switches between backends or reloads the page, **Then** each backend's settings remain stored independently and dormant while another backend is active.
4. **Given** an existing campaign or platform configuration written before this feature, **When** it is loaded and used, **Then** it remains valid without requiring any migration and is not silently rewritten.
5. **Given** a UI-launched operation with the Antigravity backend selected, **When** the operation starts, **Then** it invokes the underlying CLI with the same backend, model, and effort flags an equivalent manual command would pass.

---

### Edge Cases

- **Backend option spelling**: The canonical backend identifier is `agy` (`--backend agy`), paired with `--agy-effort` and persistent profile field `agy_effort`, used identically across every CLI, configuration schema, UI selector, and run record.
- **Executable not on default PATH**: If the Antigravity executable is missing or not discoverable, the failure must clearly name the missing prerequisite and how to configure/locate it rather than returning a generic subprocess error, and must never fall back to another backend.
- **Unauthenticated Antigravity session**: Missing or expired Antigravity authentication must surface an authentication-oriented failure with no silent fallback to metered API keys.
- **Provider message batching (`--batch`)**: Combining provider-level message batching with the Antigravity backend must be refused before model work begins, explaining that provider message batching is supported only by the Anthropic backend. Application-level grouping (such as batched scene extraction or local fan-out) remains unaffected.
- **Whitespace-only vs explicitly empty overrides**: Absent or whitespace-only environment variables for model or effort are treated as unset/omission; an explicitly empty CLI option value is rejected as invalid.
- **Partial output before failure**: Text written by a child process that subsequently exits non-zero or times out is diagnostic only and is never accepted as a valid model response or written to a target artifact.
- **Whitespace-only response on zero exit**: A zero exit code with empty or whitespace-only output is treated as an empty-result failure and writes no artifact.
- **Large multiline prompts**: Prompts containing markdown headings, code fences, quotes, and slash-prefixed lines must pass through transport intact without truncation or command-line length overflow.
- **Unsupported request shapes**: Image inputs or unsupported provider-specific flags (such as Anthropic-only thinking-budget overrides or non-Antigravity effort flags) must be refused clearly rather than silently ignored or approximated.
- **Output-token ceiling truthfulness**: Because the Antigravity CLI print mode does not enforce a caller-supplied maximum output-token count, run identity metadata must truthfully record output-token handling as `ignored` (or `unset` when no limit was supplied) rather than claiming it was enforced.
- **Concurrent fan-out and cleanup**: Multiple concurrent Antigravity runs (such as chunked extraction or multi-scene runs) must each get their own isolated temporary directory and clean it up independently on completion, error, or cancellation.
- **Legacy campaign configurations**: Existing configuration files lacking any Antigravity fields must continue loading and validating cleanly with zero behavioral change to existing backends (`anthropic`, `dgx`, `openrouter`, `claude-code`, `codex-cli`).

## Requirements *(mandatory)*

### Functional Requirements

**Shared vocabulary and CLI parity**

- **FR-001**: The system MUST add `agy` as the single canonical Antigravity CLI identifier in the shared backend vocabulary, recognized identically across every model-bearing command, dispatcher, configuration schema, UI selector, and run record.
- **FR-002**: Every production CLI command and orchestrator that accepts or forwards the shared backend selection MUST accept or faithfully forward the Antigravity backend, its model choice, and its effort option without creating per-command dialects or local defaults.
- **FR-003**: The Antigravity backend MUST authenticate using the operator's saved Antigravity CLI session and MUST NOT require any metered API key.
- **FR-004**: The system MUST provide one shared provider-scoped effort option (`--agy-effort`, persisted as `agy_effort`, with environment fallback `CG_AGY_EFFORT`) accepting exactly `low`, `medium`, `high`, `xhigh`, and `max`; precedence MUST be explicit CLI/UI selection, then environment fallback, then omission.
- **FR-005**: Pairing the Antigravity effort option with any other backend, supplying a value outside the accepted five-level vocabulary, or supplying an explicitly empty CLI value MUST fail validation before any model work begins.
- **FR-006**: Pairing provider message batching (`--batch`) with the Antigravity backend MUST fail validation before any model work begins, stating that provider message batching is Anthropic-only, while preserving application-level grouping modes.

**Execution, prompt fidelity, and isolation**

- **FR-007**: The Antigravity backend MUST execute in non-interactive single-prompt print mode and support all single-turn text-in/text-out request paths (both standard and streaming-shaped callers) used by CampaignGenerator commands.
- **FR-008**: The Antigravity backend MUST preserve the distinction between system instructions and user content as well as the exact byte-for-byte ordering and boundaries of user material, including large multiline prompts.
- **FR-009**: Every Antigravity child execution MUST disable slash-command and skill expansion so prompt text can never invoke commands or skills.
- **FR-010**: Every Antigravity child execution MUST run from an isolated temporary working directory outside the repository, prevent autonomous file edits, shell execution, web browsing, external-tool servers, plugins, and subagent delegation, and remove the temporary directory on success, error, timeout, or cancellation.
- **FR-011**: Every Antigravity child execution MUST strip metered provider API-key variables from the child environment without mutating the parent environment.
- **FR-012**: For application-brokered tool-loop workflows such as the critique/edit polish loop, the `agy` backend MUST support full parity using structured-output brokering so the application validates and executes only the workflow's declared operations within its explicit document scope, refusing malformed, undeclared, ambiguous, or out-of-scope operations while keeping the child process free of autonomous tools.
- **FR-013**: Requests using unsupported input shapes (such as images) MUST fail clearly rather than being silently dropped or approximated.

**Model resolution, timeout, failure handling, and telemetry**

- **FR-014**: When the Antigravity backend is selected without an explicit model choice, inherited legacy Anthropic API model defaults MUST NOT be forwarded; resolution MUST check the Antigravity-specific environment model override first and otherwise omit the model so the Antigravity CLI's own default governs.
- **FR-015**: When an explicit model is supplied for the Antigravity backend, compatible Antigravity model identifiers (including both Gemini and Antigravity-hosted Claude identifiers, without vendor-namespace slashes) MUST be forwarded verbatim, while clearly incompatible vendor-namespaced identifiers MUST be refused before model work starts.
- **FR-016**: Antigravity runs MUST enforce a configurable positive timeout (with a documented default matching sibling subscription backends) and reject invalid or non-positive timeout values before starting a child process.
- **FR-017**: Missing executable, authentication failure, model rejection, timeout, non-zero exit (even with partial output), and empty/whitespace-only output MUST each produce a distinct, actionable error, MUST NOT write a successful campaign artifact, and MUST NOT fall back to any other backend.
- **FR-018**: Before model work starts and in every existing run summary, sidecar, or telemetry record that captures backend run identity, Antigravity runs MUST truthfully record the backend identifier, effective model (or CLI-inherited default), effective effort and its source (`explicit`, `environment`, or `default`), and output-token handling (`ignored` or `unset`, never falsely `enforced`).

**UI parity and backward compatibility**

- **FR-019**: Every UI surface that exposes backend selection, model selection, or CLI launch configuration MUST expose the Antigravity backend and its optional effort selector ("Antigravity default" plus the five explicit levels) in this same feature, routing execution through the existing CLI engine.
- **FR-020**: Persistent configuration models MUST store the Antigravity effort selection independently of other backends' settings so switching backends or reloading preserves each backend's preferences without cross-contamination.
- **FR-021**: Adding the Antigravity backend and its optional effort field MUST be strictly additive to existing configuration files, requiring no out-of-band migration and causing zero behavioral changes for existing backends (`anthropic`, `dgx`, `openrouter`, `claude-code`, `codex-cli`).

### Scope Boundaries

- This feature adds the Antigravity CLI as a new subscription backend alongside the five existing backends; it does not alter the defaults, behavior, or stored settings of `anthropic`, `dgx`, `openrouter`, `claude-code`, or `codex-cli`.
- This feature does not add automatic backend or model fallback under any error condition (missing binary, quota, timeout, auth, or incompatible model).
- This feature does not grant Antigravity-backed CampaignGenerator runs interactive agent autonomy over the campaign workspace; all human checkpoints, approval gates, and disk-as-truth guarantees remain unchanged.
- This feature does not modify external Antigravity skills or user `~/.gemini/antigravity-cli/settings.json` files on disk.

### Key Entities

- **Antigravity Backend Selection**: A chosen backend identifier within the shared selection vocabulary, paired optionally with a compatible model identifier and an optional five-level Antigravity effort setting (`low`, `medium`, `high`, `xhigh`, `max`, or omitted for Antigravity default).
- **Antigravity Effort Intent**: The resolved effort state for a run, recording the requested CLI/UI value, environment fallback value, effective value (if any), and truthful provenance source (`explicit`, `environment`, or `default`).
- **Antigravity Run Identity**: The recorded metadata for an executed Antigravity turn — backend identifier, effective model (or inherited default), effort intent, timeout configuration, and `max_tokens_effect` (`ignored` or `unset`) — written consistently wherever sibling CLI subscription backends record run identity.
- **Isolated Run Environment**: The per-invocation ephemeral working directory and sanitized child environment created before launching a non-interactive Antigravity print turn and destroyed upon exit.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of production model-bearing CampaignGenerator CLI entry points and orchestrators recognize the canonical Antigravity backend identifier and effort option with identical spelling, validation, and forwarding behavior, verified by an automated CLI-family inventory check.
- **SC-002**: 100% of existing UI surfaces that expose backend selection expose the Antigravity backend and its effort control, persist selections across reloads and backend switches without modifying other backends' stored preferences, and launch the matching CLI options.
- **SC-003**: 100% of isolation and billing-safety test scenarios pass: metered API keys are absent from every child process, slash-command/skill-like prompt text triggers zero command/skill expansions, runs execute outside the repository with no unauthorized writes or external-tool calls, and temporary directories leave zero residual files after success, error, or timeout.
- **SC-004**: 100% of error conditions (missing executable, auth failure, incompatible model, invalid/mismatched effort, `--batch` combination, timeout, non-zero exit with partial output, empty output) fail cleanly before or without writing target artifacts and produce zero fallback calls to other backends.
- **SC-005**: 100% of existing regression tests for `anthropic`, `dgx`, `openrouter`, `claude-code`, and `codex-cli` continue to pass unchanged with existing campaign configuration files unmodified.
- **SC-006**: Every run record or diagnostic summary produced by an Antigravity-backed run accurately reports backend, model, effort provenance, and output-token effect without guessing or misrepresenting CLI-inherited defaults.

## Assumptions

- Operators using the Antigravity backend have installed and authenticated the Antigravity CLI (`agy`) on the host machine; CampaignGenerator invokes it as a local subprocess rather than re-implementing Antigravity authentication or transport.
- The installed Antigravity CLI supports non-interactive print execution, model and five-level reasoning effort selection, slash-command/skill suppression, configurable print timeouts, structured output enforcement, and session-scoped isolation controls; older installations lacking required isolation capabilities fail closed cleanly.
- Because the Antigravity CLI serves multiple model families (both Gemini and Antigravity-hosted Claude identifiers) without a single static prefix, model compatibility validation rejects vendor-namespaced slash paths (such as OpenRouter/HuggingFace IDs) and omits inherited legacy CLI defaults when `--model` is not explicitly provided, rather than maintaining a fragile hardcoded allowlist of model names.
- Environment variable naming follows the established CampaignGenerator convention (`CG_AGY_MODEL`, `CG_AGY_EFFORT`, `CG_AGY_TIMEOUT`, and optional `CG_AGY_BIN` override if needed when the binary is outside default PATH).
- Existing campaign and platform configuration schemas remain backward-compatible because adding a new backend enum value and an optional effort field is strictly additive (no out-of-band migration required under Constitution Principle XIII).
