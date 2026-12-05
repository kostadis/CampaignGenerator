# `#598` Canonical Counter-Record for Worktree Transfer Bindings Plan

**Goal:** Prevent unbound copies from self-forging a `binding-<n>.json` with a recomputed unkeyed `record_sha256` by writing a matching canonical transfer grant under `<canonical>/docs/summaries/delta/transfer/grants/` during `transfer.bind` and requiring it in `transfer.bound_identity`.

**Spec:** `docs/superpowers/specs/2026-12-05-transfer-binding-counter-record-design.md`

## Files
- Modify: `pipelines/summary_native/delta/transfer.py` (add `grant_path()`, write canonical grant in `bind()`, verify canonical grant in `bound_identity()` after `verify()` so `CanonicalUnavailable` offline fallback stays intact)
- Modify: `tests/test_delta_transfer.py` (add regression tests for forged recomputed digest, missing canonical grant + idempotent re-bind recovery, tampered/symlinked grant, and offline `CanonicalUnavailable` preservation)

## Tasks
- [x] Write failing TDD tests in `tests/test_delta_transfer.py`.
- [x] Implement canonical grant write & verification in `pipelines/summary_native/delta/transfer.py`.
- [x] Run transfer and delta publication test suites.
