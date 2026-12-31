# Phase 0 Research: Epistemic Chapter Summary Extraction (`074-epistemic-chapter-extract`)

## Decision 1: Unified Backend & Model Seam Compliance (`test_backend_seam_guardrails.py` & `test_codex_cli_family.py`)

- **Decision**: Register `--model` (`default=None`) and `add_backend_args(extract_parser, default_backend=None)` on the `epistemic extract` subparser in `pipelines/summary_native/epistemic/cli.py`, resolve model intent via `campaignlib.api.client.resolve_cli_model(args, DEFAULT_MODEL)` in `epistemic/cli.py`, build the client exclusively via `client_from_args(args, model=...)` in `pipelines/summary_native/epistemic/extract.py`, and register `"pipelines/summary_native/epistemic/cli.py"` in `EXPECTED_REGISTRAR_FILES` and `_SUBCOMMAND_PARSERS` (`-> "summary_native"`) in `tests/test_backend_seam_guardrails.py` (updating the registrar file count in `tests/test_codex_cli_family.py`).
- **Rationale**: `tests/test_backend_seam_guardrails.py` and `tests/test_codex_cli_family.py` statically audit every file in the repo that registers `--model` or `add_backend_args`, requiring `--model` to default to `None`, `resolve_cli_model` to be called in the registrar file, and `make_client` never to be called outside `campaignlib/api/client.py`. Following the exact pattern of `pipelines/summary_native/delta/cli.py` supports every CG backend (`dgx` local DGX Spark `qwen4-35b-a3b-basalt`, `anthropic`, `claude-code`, `codex-cli`, `agy`, `openrouter`) through a single seam (Constitution Principle V & XII).
- **Alternatives considered**:
  - *Bespoke `--spark-url` or direct `urllib.request` to DGX Spark*: Rejected — violates Principle V (*One Seam per Boundary*) and `test_backend_seam_guardrails.py`.

## Decision 2: Computing Pre-Chapter Verified State in Lean vs. Python

- **Decision**: Add a pure-Lean `#eval` state-dump helper in `lean_runner.py` (evaluating `runHistory initialState priorEvents` over locked chapters `< N` in a temporary scratch `.lean` file that is unlinked in `finally`, with `EPISTEMIC_STATE_JSON:` sentinel prefix) AND expose a matching deterministic Python projection helper for unit tests/formatting, using Lean's kernel evaluation as the authoritative pre-chapter snapshot when running `extract`.
- **Rationale**: Evaluating `runHistory` directly through Lean guarantees zero drift between what Lean's kernel considers the true pre-chapter state (`dead` actors, `knows` per secret, `deceived` records) and what is injected into the extraction prompt, while cleaning up the temporary eval module in `finally` ensures `docs/epistemic/lean/` never retains unlocked `.lean` files (`SC-002`).
- **Alternatives considered**:
  - *Reimplementing `step` separately in Python only*: Risk of subtle divergence from `Rules.lean`; using Lean `#eval` keeps `Rules.lean` the single formal authority (and takes ~120 ms).

## Decision 3: Candidate Validation Without Dirtying Locked Lean Workspace

- **Decision**: After validating the model's JSON response against `vocab.json` and writing `docs/epistemic/chapters/chNNN.json` (which is **not** inside `docs/epistemic/lean/` and not in `locks.json` until `approve`), evaluate candidate violations via an inline candidate Lean block inside `eval_violations`'s external temporary file (leaving `docs/epistemic/lean/` and `.lake/build/` completely untouched).
- **Rationale**: Slice 1's `C3` security guard (`_verify_no_unlocked_lean_files` + `verify_ledger_projections`) rightly rejects any stray unlocked `.lean` file under `docs/epistemic/lean/` during `epistemic check`. Restoring `History.lean` and unlinking the temporary `ChNNN.lean` after running `eval_violations` guarantees `epistemic check` passes immediately after `extract` (`SC-002`), while `docs/epistemic/chapters/chNNN.json` sits cleanly on disk ready for GM inspection/editing and `epistemic approve --chapter N` (`SC-004`).
- **Alternatives considered**:
  - *Leaving `ChNNN.lean` on disk after `extract`*: Rejected because `epistemic check` would fail with `EPISTEMIC_LOCK_TAMPERED` while a candidate is awaiting review.

## Decision 4: Chapter Summary Discovery

- **Decision**: Discover Chapter `N`'s summary in `--summaries-dir` (default `<campaign-dir>/docs/summaries`) by matching regular non-symlink `.md` files whose filename starts with zero-padded `f"{chapter:03d}-"` or equals `f"{chapter:03d}.md"` (plus explicit `--summary PATH` override). Refuse with `EPISTEMIC_SUMMARY_NOT_FOUND` or `EPISTEMIC_SUMMARY_AMBIGUOUS` (exit `2`) before any model call if `0` or `>1` files match.
- **Rationale**: Matches `002-session-untitled.md` … `066-session-....md` in *Phandalin* and all structured summary directories in *ToEE*, *Hillsfar*, and *OotA*.
- **Alternatives considered**:
  - *Unpadded prefix matching (`1-*.md` matching `10-*.md`)*: Rejected as bug-prone; strict integer prefix parsing (`^0*{N}(?:[-.].*)?\.md$` where the leading digit run parses to `int == N`) handles both `016-foo.md` and `16-foo.md` unambiguously without ever matching `160-foo.md`!
