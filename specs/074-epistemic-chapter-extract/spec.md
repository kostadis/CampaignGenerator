# Feature Specification: Epistemic Chapter Summary Extraction & GM Review Sheet

**Feature Branch**: `074-epistemic-chapter-extract`

**Created**: 2026-12-31

**Status**: Draft

**Input**: User description: "Sub-issue #826 (parent #824): LLM-assisted single-chapter epistemic extraction (`summary_native epistemic extract --chapter N`), kernel-verified pre-chapter state grounding, non-short-circuiting violation diagnostics, advisory `proposed_secrets` surfacing, and compact human review sheet behind the `approve` checkpoint."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Extract Candidate Epistemic Events & Review Sheet For One Chapter (Priority: P1)

As a Game Master (GM) reviewing a newly finished session summary, I want to extract a concise list of candidate epistemic events (`discovered`, `revealed`, `deceived`, `speakWithDead`, `died`) for one explicit chapter against the verified state of all locked prior chapters and view a compact review sheet—without automatically locking the chapter—so I can verify who learned or was lied to about what in under a minute before running `approve`.

**Why this priority**: Hand-authoring JSON for every chapter would create too much friction for a live 1-week trial, while auto-locking model output without human inspection would violate the human-checkpoint rule.

**Independent Test**: Can be fully tested on an initialized ledger with a reviewed chapter summary (`NNN-*.md`) by running `epistemic extract --chapter N` (with a deterministic fake/stand-in or live model), verifying that `docs/epistemic/chapters/chNNN.json` is written unlocked, `locks.json` and all frozen/prior chapter files remain byte-identical, and a clear review sheet is printed ready for `epistemic approve --chapter N`.

**Acceptance Scenarios**:

1. **Given** an initialized epistemic ledger with locked prior chapters `< N` and a reviewed summary `docs/summaries/NNN-*.md`, **When** the GM runs `epistemic extract --chapter N`, **Then** the system computes the verified pre-chapter epistemic state from locked chapters `< N`, extracts candidate closed-vocabulary events into `docs/epistemic/chapters/chNNN.json`, runs non-short-circuiting rule diagnostics against the candidate, and prints a compact review sheet while leaving `locks.json` unchanged.
2. **Given** an extracted candidate chapter `docs/epistemic/chapters/chNNN.json` with zero rule violations, **When** the GM inspects the review sheet and subsequently runs `epistemic approve --chapter N`, **Then** `approve` locks the extracted candidate cleanly with zero edits required.
3. **Given** an existing unlocked candidate `docs/epistemic/chapters/chNNN.json`, **When** the GM re-runs `epistemic extract --chapter N` without `--force`, **Then** the system refuses to overwrite the existing candidate (avoiding accidental loss of hand-edited draft events or wasted model spend) unless `--force` is explicitly supplied.

---

### User Story 2 - Surface Continuity Violations & Out-of-Vocabulary Rejections Before Approval (Priority: P2)

As a GM auditing a chapter summary that contains a continuity mistake (or an imperfect model extraction), I want `epistemic extract --chapter N` to evaluate the extracted candidate against the formal rule kernel and highlight every violation with its scene citation right on the review sheet so I can spot whether the prose has a genuine continuity bug or the draft JSON needs an edit before approving.

**Why this priority**: Surfacing formal kernel diagnostics immediately at extraction time turns the 5–12 line review sheet into an instant continuity check rather than waiting for a separate command to fail blindly.

**Independent Test**: Can be fully tested by feeding a model response containing two continuity violations (e.g., an unlearned secret revelation and a living target for `speakWithDead`) into `epistemic extract --chapter N` and confirming that the candidate JSON is saved unlocked for inspection/editing, `locks.json` is untouched, every violation appears on the review sheet with its scene citation, and the command exits with the domain-violation code (`1`).

**Acceptance Scenarios**:

1. **Given** a model extraction whose events violate one or more formal epistemic or mortality rules against the locked pre-chapter state, **When** `epistemic extract --chapter N` finishes, **Then** the system writes the unlocked `docs/epistemic/chapters/chNNN.json` for GM inspection/editing, removes any temporary unlocked `.lean` module, reports all violations on the review sheet without short-circuiting, and exits with code `1`.
2. **Given** a model response that hallucinates an out-of-vocabulary actor or secret ID or malformed JSON, **When** `epistemic extract --chapter N` validates the response, **Then** the system refuses to write invalid events into `chNNN.json`, saves the raw response artifact for debugging, and exits with a clear diagnostic naming the invalid items.

---

### User Story 3 - Propose New Plot Secrets & Inspect Prompts Offline (`--dump-only`) (Priority: P3)

As a GM running an evolving intrigue campaign across local and cloud model backends, I want `extract` to list newly introduced plot secrets in an advisory `proposed_secrets` section (never auto-adding them to the closed schema) and support `--dump-only` prompt inspection so I can audit prompts without spending tokens and consciously decide which new secrets deserve tracking in `secrets.yaml`.

**Why this priority**: Every few chapters introduce a new major secret; surfacing advisory `proposed_secrets` keeps the formal schema closed while eliminating manual hunting for new intrigue threads.

**Independent Test**: Can be fully tested by running `epistemic extract --chapter N --dump-only` (verifying zero model calls are made and prompt/context artifacts are written) and running `extract` with a response containing `proposed_secrets` (verifying they appear on the review sheet and in `chNNN.json` while `secrets.yaml` and `Schema.lean` remain untouched).

**Acceptance Scenarios**:

1. **Given** a chapter introducing a new plot secret not in `secrets.yaml`, **When** `epistemic extract --chapter N` runs, **Then** any suggested new secrets are recorded strictly inside `chNNN.json`'s advisory `proposed_secrets` list and displayed on the review sheet with instructions for adding approved ones to `secrets.yaml` + `epistemic init --sync`, leaving `secrets.yaml` and `Schema.lean` byte-identical.
2. **Given** `--dump-only` passed to `epistemic extract --chapter N`, **When** the command runs, **Then** it verifies locks, resolves the chapter summary and pre-chapter state, writes the rendered prompt and run metadata under `docs/epistemic/runs/`, makes zero model calls, and leaves `chapters/chNNN.json` and `locks.json` untouched.

---

### Edge Cases

- **Already-locked chapter**: Running `epistemic extract --chapter N` when Chapter `N` is already in `locks.json` (`approved_chapters`) MUST refuse immediately (exit `2`, `EPISTEMIC_CHAPTER_ALREADY_LOCKED`) even if `--force` is passed—locked history is immutable.
- **Tampered ledger before extraction**: If any locked file in `docs/epistemic/` was tampered with or an unlocked `.lean` file exists under `docs/epistemic/lean/`, `extract` MUST fail fast before making any model call (`EPISTEMIC_LOCK_TAMPERED`, exit `1`), preventing wasted tokens on corrupted state.
- **Missing or ambiguous chapter summary file**: If zero files match `NNN-*.md` (or `NNN.md`) in `--summaries-dir` (default `docs/summaries`), or if multiple files match chapter `N` without an explicit `--summary PATH` disambiguator, `extract` MUST refuse before calling any model (exit `2`).
- **Empty tracked secrets (`secrets: []`)**: If `secrets.yaml` currently defines zero tracked secrets, `extract` MUST still work cleanly—allowing `died` events and advisory `proposed_secrets` discovery while prohibiting invented `Secret` references.
- **Later locked chapters exist when extracting an earlier gap chapter**: When extracting gap chapter `N` while some chapter `M > N` is already locked, the pre-chapter state fed to the model MUST reflect only locked chapters `< N`, while candidate violation checking MUST evaluate the full sorted timeline `approved_chapters ∪ {N}` so downstream conflicts with locked chapter `M` are surfaced immediately on the review sheet.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST provide `summary_native epistemic extract --chapter N` to extract candidate pure-epistemic events for a single explicitly specified chapter `N` (no implicit "all" or range default, per Constitution Principle X).
- **FR-002**: System MUST verify ledger initialization, all SHA-256 locks, and projection integrity (`verify_locks` + `verify_ledger_projections`), and confirm Chapter `N` is not already locked, **before** making any model call.
- **FR-003**: System MUST locate the reviewed chapter summary for Chapter `N` from `--summary PATH` (when explicitly passed) or `--summaries-dir DIR` (defaulting to `<campaign-dir>/docs/summaries`, matching zero-padded `NNN-*.md` or `NNN.md`), refusing on zero or ambiguous matches before spending tokens.
- **FR-004**: System MUST deterministically compute the verified pre-chapter epistemic state over locked chapters `< N` (which actors are dead, which actors know each tracked secret with provenance, and active deceptions) and include that verified state, the closed `Actor` (with aliases) and `Secret` vocabularies, and the chapter summary in the extraction prompt.
- **FR-005**: System MUST route all model selection and execution exclusively through CampaignGenerator's unified backend seam (`add_backend_args`, `resolve_cli_model`, `client_from_args`, `call_api` / `stream_api` in `campaignlib.api.client`), honoring explicit `--backend`, `--model`, `--endpoint`, reasoning/effort flags, and `--max-tokens` without private backend flags or direct SDK imports (Constitution Principles V & XII).
- **FR-006**: System MUST support `--dump-only` (writing rendered system/user prompts and run metadata under `docs/epistemic/runs/` and making zero model calls) and `--force` (required to overwrite an existing unlocked `docs/epistemic/chapters/chNNN.json`, while never overwriting an already-locked chapter).
- **FR-007**: System MUST parse and strictly validate the model's JSON output against the closed `vocab.json` (`Actor` canonical names/aliases normalized to canonical names, `Secret` IDs, 5 allowed event kinds, non-empty verbatim `scene` citations and deception `claim` strings) and advisory `proposed_secrets` schema (`suggested_id`, `summary`, `scene`, `initial_knowers`, `allow_direct_discovery`, `rationale`), saving raw output to `docs/epistemic/runs/` and refusing with exit `4` (model/output failure) if the model call fails or emits malformed/out-of-vocabulary JSON without writing a corrupt `chNNN.json`.
- **FR-008**: System MUST evaluate every schema-valid extracted `chNNN.json` against the formal Lean 4 rule kernel (`collectViolations` across `sorted(approved_chapters ∪ {N})`), removing temporary unlocked `ChNNN.lean` / reverting `History.lean` afterward so `epistemic check` remains clean while the candidate awaits `epistemic approve --chapter N`.
- **FR-009**: System MUST render a compact human review sheet (and structured `--json` envelope) displaying: chapter & summary source path, model/backend provenance, extracted events (`5–12` typical lines with scene, event kind, actors, secret/claim), kernel check verdict (or all non-short-circuited violations with scene citations), advisory `proposed_secrets` (never modifying `secrets.yaml` or `Schema.lean`), and the exact next CLI command (`cg summary_native epistemic approve --chapter N`), exiting `0` when zero violations occur and `1` when candidate violations are present.
- **FR-010**: System MUST keep Slice 1's deterministic kernel/lock modules (`errors.py`, `models.py`, `lean_assets.py`, `locks.py`, `lean_runner.py`, `vocab.py`, `transpile.py`, `service.py`) free of model-call imports, isolating prompt construction and `campaignlib.api.client` calls inside a dedicated extraction module (`pipelines/summary_native/epistemic/extract.py`) and keeping all CLI/seam guardrail suites (`test_backend_seam_guardrails.py`, `test_codex_cli_family.py`, `test_cg_cli.py`, `test_retrieve_render_isolation.py`, `test_architecture_doc.py`) green.
- **FR-011**: System MUST remain CLI-only per the GM's recorded Constitution Principle XI 1-week trial exemption (`#824`: `#825`–`#827`).

### Key Entities

- **Pre-Chapter Epistemic Snapshot**: Deterministic projection of the locked history `< N` listing deceased actors, current knowers per tracked secret, and recorded deceptions entering Chapter `N`.
- **Proposed Secret Candidate**: An advisory, unratified secret suggestion (`suggested_id`, `summary`, `scene`, `initial_knowers`, `allow_direct_discovery`, `rationale`) stored inside `chNNN.json` for human consideration, never active in `Schema.lean` until manually added to `secrets.yaml` and synced.
- **Extraction Run Artifact**: Diagnostic record written under `docs/epistemic/runs/` capturing prompt text, resolved model/backend provenance, and raw response for auditability and `--dump-only` inspection.
- **Candidate Review Sheet**: The concise human-facing summary of `chNNN.json`, formal kernel diagnostics, and proposed secrets presented at the Principle II human checkpoint prior to `approve`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a chapter summary of up to 60 KB, deterministic pre-flight (lock check, pre-chapter state evaluation, prompt assembly) and post-model Lean 4 candidate verification add less than 3 seconds of overhead outside the model call itself.
- **SC-002**: 100% of candidate extractions leave `locks.json`, `secrets.yaml`, `Schema.lean`, and all locked prior chapter files byte-identical, and `epistemic check` continues to pass immediately after `epistemic extract --chapter N` runs (whether the candidate had `0` or `>0` violations).
- **SC-003**: 100% of model responses containing out-of-vocabulary actors/secrets or malformed JSON are rejected without writing a broken `chapters/chNNN.json`, while preserving the raw model output in `docs/epistemic/runs/` for inspection.
- **SC-004**: A clean candidate produced by `epistemic extract --chapter N` can be locked directly by `epistemic approve --chapter N` with zero manual format conversion.

## Assumptions

- Target campaigns store reviewed chapter summaries in `docs/summaries/` using zero-padded chapter prefixes (`016-session-....md`), matching existing `summary_native` conventions, with `--summaries-dir` and `--summary` available for overrides.
- When `--backend` / `--model` are omitted, `extract` resolves model/backend provenance through `CampaignGenerator`'s shared `resolve_cli_model` / `client_from_args` seam (supporting `CG_BACKEND`, `dgx` local DGX Spark endpoints, `anthropic`, `claude-code`, `codex-cli`, `agy`, and `openrouter`).
