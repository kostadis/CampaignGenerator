# Quickstart & Validation Guide: `summary_native epistemic` (Slice 1)

## Prerequisites

- Lean 4 toolchain (`lean` / `lake` `v4.37.1`, installed via `elan` under `~/.elan/bin` or on `PATH`).
- A campaign directory containing `docs/entity_registry.yaml` (and optional `config/party.yaml`).

## 1. Initialize the Epistemic Ledger (`US1`)

```bash
cg summary_native epistemic init --campaign-dir /path/to/campaign --json
```

Expected result (exit `0`):
- Creates `docs/epistemic/secrets.yaml` (if absent), `vocab.json`, `lean/` package (`Schema.lean`, `Rules.lean`, `Metatheory.lean`, `History.lean`), and `locks.json`.
- Compiles all 5 metatheorems in `Metatheory.lean` via `lake build` with zero `sorry`s.

## 2. Add Secrets & Refresh Vocabulary (`US1` / `US3`)

Edit `docs/epistemic/secrets.yaml` to add plot secrets (see [data-model.md](data-model.md)), then sync:

```bash
cg summary_native epistemic init --sync --campaign-dir /path/to/campaign --json
```

Expected result (exit `0`):
- Regenerates `vocab.json` and `Schema.lean`, re-verifies via `lake build`, and updates `locks.json`.

## 3. Validate & Approve a Chapter Event Record (`US2`)

Write `docs/epistemic/chapters/ch017.json` (see [data-model.md](data-model.md)) and run:

```bash
cg summary_native epistemic approve --chapter 17 --campaign-dir /path/to/campaign --json
```

Expected result:
- Valid chapter: exit `0`, transpiles `Ch017.lean`, proves `history_consistent` via `lake build`, and pins `ch017.json` + `Ch017.lean` in `locks.json`.
- Invalid chapter (e.g., multiple violations): exit `1` (`EPISTEMIC_VIOLATION`), lists **all** violations with scene citations, leaves `locks.json` untouched.

## 4. Audit Integrity & Detect Tampering (`US3`)

```bash
cg summary_native epistemic check --campaign-dir /path/to/campaign --json
```

Expected result:
- Untouched files: exit `0`, `ok: true`.
- If any byte of a locked file (`Rules.lean`, `Ch017.lean`, `ch017.json`, etc.) is modified: exit `1` (`EPISTEMIC_LOCK_TAMPERED`) naming the modified file.

## 5. Run Automated Test Suite

```bash
PATH="$HOME/.elan/bin:$HOME/.local/bin:$PATH" PYTHONPATH=/home/kostadis/src/CampaignGenerator-073 \
  /home/kostadis/.venv/bin/python -m pytest -q \
  tests/test_summary_native_epistemic.py \
  tests/test_cg_cli.py \
  tests/test_architecture_doc.py
```
