# CLI Contract: `summary_native epistemic` (Slice 1: `init`, `approve`, `check`)

## Invocation & Discovery

Reachable via both `cg summary_native epistemic <subcommand>` and `summary_native epistemic <subcommand>`.

Common workspace-resolution flags on every subcommand (Constitution Principle XII):
- `--campaign-dir DIR` (optional): explicit campaign root directory.
- `--config PATH` (optional): path to `config/config.yaml` (when both `--campaign-dir` and `--config` are omitted, auto-detected from current working directory via `find_default_config()`).
- `--json` (optional): emit stable JSON envelope on stdout (`{"ok": bool, "code": str, "message": str, "data": {...}}`).

## Exit Codes

- `0`: Operation succeeded (`locks.json` intact and Lean 4 kernel `lake build` verified).
- `1`: Domain validation or continuity violation (e.g., `collectViolations` reported one or more epistemic/mortality rule violations, or `locks.json` detected tampering).
- `2`: Usage / precondition / configuration refusal (e.g., ledger not initialized, unknown entity/secret in `secrets.yaml` or `chNNN.json`, missing `docs/entity_registry.yaml`, or missing Lean 4 `lake` toolchain).

---

## Subcommands

### 1. `summary_native epistemic init [--sync] [--campaign-dir DIR] [--config PATH] [--json]`

- **Default (`init` without `--sync`)**:
  - Refuses with `EPISTEMIC_ALREADY_INITIALIZED` (exit `2`) if `docs/epistemic/locks.json` already exists (instructing the operator to pass `--sync` to intentionally refresh vocabulary).
  - Scaffolds `docs/epistemic/secrets.yaml` (if absent) with an empty `version: 1` template, builds `vocab.json`, writes `lakefile.toml`, `lean-toolchain`, `Epistemic.lean`, `Schema.lean`, `Rules.lean`, `Metatheory.lean`, and empty `History.lean`, runs `lake build Epistemic` (verifying all metatheorems compile with 0 `sorry`s), and writes `docs/epistemic/locks.json`.
- **Vocabulary refresh (`init --sync`)**:
  - Requires an existing initialized ledger; verifies locks on `Rules.lean`, `Metatheory.lean`, and all previously approved chapter files (`chapters/chNNN.json` and `Chapters/ChNNN.lean`) before touching anything (refusing with exit `1` `EPISTEMIC_LOCK_TAMPERED` if any approved chapter or rule file was hand-edited).
  - Reloads `docs/entity_registry.yaml`, `config/party.yaml`, and `docs/epistemic/secrets.yaml`, regenerates `vocab.json`, `Schema.lean`, re-transpiles approved `ChNNN.lean` files and `History.lean`, runs `lake build Epistemic`, and atomically updates `locks.json` on pass.

### 2. `summary_native epistemic approve --chapter N [--file PATH] [--campaign-dir DIR] [--config PATH] [--json]`

- `--chapter N` (required, positive integer): chapter number to validate and lock.
- `--file PATH` (optional): path to candidate JSON file; if provided and different from `docs/epistemic/chapters/chNNN.json`, copies/normalizes into `docs/epistemic/chapters/chNNN.json` before validation (refusing if Chapter `N` is already locked in `locks.json` unless `--force` is NOT supported on locked history — already-locked chapters are immutable and return exit `2` `EPISTEMIC_CHAPTER_ALREADY_LOCKED`).
- Steps:
  1. Verify all existing entries in `locks.json` (`EPISTEMIC_LOCK_TAMPERED` / `EPISTEMIC_LOCK_MISSING` → exit `1`).
  2. Validate `docs/epistemic/chapters/chNNN.json` schema and vocabulary against `vocab.json` (`EPISTEMIC_VOCAB_UNKNOWN` / `EPISTEMIC_SCHEMA_INVALID` → exit `2`, listing all invalid references).
  3. Transpile `chNNN.json` → `lean/Epistemic/Chapters/ChNNN.lean` and write candidate `History.lean` over `sorted(approved_chapters ∪ {N})`.
  4. Evaluate non-short-circuiting `collectViolations` across the candidate history; if non-empty, revert candidate `History.lean` (and remove unlocked `ChNNN.lean`), report **all** violations with chapter/scene citations (`EPISTEMIC_VIOLATION` → exit `1`), and leave `locks.json` untouched.
  5. Run `lake build Epistemic`; on `0` exit, atomically add `N`, `chapters/chNNN.json`, `Chapters/ChNNN.lean`, and updated `History.lean` to `locks.json`.

### 3. `summary_native epistemic check [--campaign-dir DIR] [--config PATH] [--json]`

- Steps:
  1. Verify `docs/epistemic/locks.json` exists (`EPISTEMIC_NOT_INITIALIZED` → exit `2`).
  2. Verify every SHA-256 digest in `locks.json` matches disk (`EPISTEMIC_LOCK_TAMPERED` / `EPISTEMIC_LOCK_MISSING` → exit `1`).
  3. Run `lake build Epistemic` to re-verify metatheorems and `theorem history_consistent := by decide` across all approved chapters (`EPISTEMIC_KERNEL_FAILED` → exit `1`).
  4. Report `ok: true` with counts of tracked actors, factions, secrets, approved chapters, and verified events.
