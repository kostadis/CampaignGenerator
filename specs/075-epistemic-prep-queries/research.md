# Research & Design Decisions: Epistemic Prep Queries & Operator Guide (`075`)

## Decision 1: Keep `RULES_LEAN` Byte-Identical and Reuse Lean `#eval` State Snapshot

- **Decision**: Leave `pipelines/summary_native/epistemic/lean_assets.py` untouched (byte-identical to Slices 1 & 2) and extend `lean_runner.py` with `eval_epistemic_snapshot` (reusing `_SAFE_LEAN_JSON_HELPERS` and `STATE_SENTINEL` / `collectViolations`) to return typed `KnowEntry` (`actor`, `secret`, `chapter`, `scene`, `via_kind`, `via_actor`), `DeceptionSnapshot`, `dead_actors`, and `ViolationReport` tuples.
- **Rationale**: Modifying frozen `RULES_LEAN` would invalidate `locks.json` SHA-256 digests on existing initialized campaign ledgers (Constitution Principle XIII). Evaluating state through `lake build` + temporary `#eval` scripts outside `docs/epistemic/lean/` guarantees 100% fidelity to the Lean 4 transition semantics with zero mutation of `<campaign-dir>` (`SC-003`).
- **Alternatives considered**:
  - *Re-implementing `step` in Python*: Rejected (Split-Brain risk between Python query projection and Lean 4 kernel).
  - *Adding query formatters inside `Rules.lean`*: Rejected (breaks SHA-256 lock compatibility on initialized ledgers).

## Decision 2: Default Verified Gate vs. Non-Mutating `--allow-unapproved` Preview

- **Decision**:
  - **Default (`--allow-unapproved` omitted)**: Scan `docs/epistemic/chapters/` (symlink-safe) for any unapproved `chNNN.json` or unexpected files (`EPISTEMIC_UNAPPROVED_CHAPTERS`, exit `1`), then run full `check_epistemic_ledger(campaign_dir)` (`verify_locks` + `verify_ledger_projections` + `lake build` across `Epistemic.lean`, including `History.lean` `history_consistent` and `Metatheory.lean`), and evaluate state over `locks.approved_chapters`.
  - **Preview (`--allow-unapproved` passed)**: Enforce symlink checks (`EPISTEMIC_SYMLINK_FORBIDDEN`, exit `2`), build current vocabulary in-memory from disk (`build_vocab_manifest`), parse and schema-validate all `docs/epistemic/chapters/ch*.json` files (`exit 2` on malformed JSON or out-of-vocabulary actors/secrets), record any lock-drift warnings and unapproved chapter numbers, and evaluate `(collectViolations initialState allEvents)` inside an ephemeral `tempfile.TemporaryDirectory(prefix="epistemic_query_preview_")` Lean package—mutating zero bytes in `<campaign-dir>` and stamping output `verified: false` with a prominent preview banner.
- **Rationale**: Satisfies Principle I (*Disk is Truth*), Principle II (*The Human Checkpoint*), and Principle VIII (*State is Discoverable*): default queries never silently omit an unapproved draft chapter or serve tampered data, while `--allow-unapproved` gives the GM an explicit, read-only "what-if" preview even before running `init --sync` or `approve`.
- **Alternatives considered**:
  - *Silently ignoring unapproved `chNNN.json` files on default `query`*: Rejected because a GM who extracted Chapter 20 and forgot to approve it could read Chapter 19 answers thinking Chapter 20 was included.

## Decision 3: Active vs. Superseded Deceptions & Faction Asymmetry Rule

- **Decision**:
  - Classify a recorded `DeceptionSnapshot` on `(listener, secret)` as **`active`** when `listener` does **not** hold a `KnowEntry` for `secret` in the evaluated state, and **`superseded`** when `listener` does hold a `KnowEntry` for `secret`.
  - Mark a `(faction, secret)` pair as **`asymmetric`** whenever `(0 < len(knowing_members) < len(total_members))` **or** `len(actively_deceived_members) > 0`.
- **Rationale**: Directly models tabletop intrigue tension: a faction where 1 of 4 members was fed a false cover story (even if `0/4` know the real truth) has an actionable internal belief asymmetry at the table just as much as a faction where `2/4` know the truth.
- **Alternatives considered**:
  - *Defining asymmetry strictly as `0 < knowers < total`*: Rejected because it misses single-member cover-story deceptions (`0/4` know truth, `1/4` actively believes a lie).

## Decision 4: Handler-Level Query Mode Validation for `--json` Envelope Parity

- **Decision**: Register `--secret`, `--actor`, `--faction`, and `--matrix` as optional flags on `epistemic query` and enforce "exactly one mode flag selected" inside `run(args)` (`EPISTEMIC_CONFIG_ERROR`, exit `2`) rather than `argparse.add_mutually_exclusive_group(required=True)`.
- **Rationale**: `argparse` parser errors exit directly on `stderr` without honoring `--json`; validating mode selection in `run(args)` ensures `epistemic query --json` and `epistemic query --secret a --actor b --json` emit the standard JSON error envelope with exit `2`.
- **Alternatives considered**:
  - *`argparse` `mutually_exclusive_group(required=True)`*: Rejected because it bypasses `--json` envelope formatting on usage errors.
