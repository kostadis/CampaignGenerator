# `#598` — Canonical Counter-Record for Worktree Transfer Bindings

**Date:** 2026-12-05  
**Issue:** `#598` (`P1`, `needs-design`)  
**Size:** Small change (short design — approved 2026-12-05)

---

## Intent & Why

Spec 039 (FR-022, User Story 5 acceptance 2) requires deliberate, verified worktree transfers that preserve canonical campaign identity without editing `docs/reviews/campaign.json` or disabling the moved-campaign guard.

- **Part 1 of `#598` is already resolved on `main`:** `pipelines/summary_native/review/store.py:207-237` (`load_campaign_identity`) delegates moved roots to `transfer.npc_review_identity` → `transfer.bound_identity`, `delta/cli_plan.py:65-74` routes through `load_campaign_identity`, and `tests/test_delta_transfer.py:168` covers worktree handoff and native review.
- **Part 2 remains open:** In `pipelines/summary_native/delta/transfer.py:129-186`, `record_sha256` is an unkeyed SHA-256 of the JSON body. Any copied checkout can rewrite `worktree_root` and recompute `record_sha256` in `binding-1.json` to self-authorize without ever running `delta transfer bind` against canonical.

---

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Make it impossible for an unbound copy to self-forge a valid transfer binding when canonical is reachable.
  - Keep authorized worktrees discoverable as plain files on disk, with zero secret-key management.
  - Preserve `npc_review_identity`'s existing offline fallback to the designated remote publication branch when canonical is unreachable.
- **Non-Goals:**
  - Adding new CLI subcommands (`transfer list`/`revoke`) — keeping `verify` and `bind` preserves full CLI/UI parity via existing `POST /transfer/verify` and `POST /transfer/bind`.
  - Editing `docs/reviews/campaign.json` in either root.
- **Anti-Goals:**
  - Secret-key HMAC files inside the canonical directory (copied along with `cp -r` / `shutil.copytree`).
  - Silent fallback accepting legacy bindings that lack a canonical grant (violates Principle XIII).
  - Lazy in-place creation of the canonical grant inside `bound_identity()` (violates Principle XIII).

---

## Approaches Considered

1. **Keyed HMAC secret in canonical** — rejected: copying canonical with `cp -r` copies the secret too, defeating the copy guard, and adds secret-lifecycle state.
2. **Close Part 2 as accidental-edit detection only** — rejected: leaves `transfer.py:175`'s tamper-detection wording misleading (Principle I tension) and allows copied checkouts or scripts to self-forge bindings.
3. **Canonical counter-record (Picked)** — `transfer.bind` writes a matching grant file in canonical (`<canonical>/docs/summaries/delta/transfer/grants/<worktree_hash>.json`), and `bound_identity` requires that canonical grant to exist and match.

---

## Design Decisions

1. **Write-side (`transfer.bind(canonical_dir, worktree_dir)`):**
   - Runs `verify(canonical_dir, worktree_dir)` as today.
   - Writes `<worktree>/docs/summaries/delta/transfer/binding-<n>.json` (unchanged schema, idempotent when unchanged).
   - Writes (or verifies idempotently) a matching grant file in canonical at:
     `<canonical>/docs/summaries/delta/transfer/grants/<sha256(worktree_root)[:16]>.json`
     containing:
     ```json
     {
       "version": 1,
       "campaign_id": "...",
       "canonical_root": "...",
       "worktree_root": "...",
       "identity_sha256": "...",
       "binding_file": "binding-1.json",
       "record_sha256": "..."
     }
     ```
   - Never writes `docs/reviews/campaign.json` in either checkout.

2. **Read-side (`transfer.bound_identity(worktree_dir)`):**
   - Validates worktree's latest `binding-<n>.json` (`record_sha256`, `version`, `worktree_root`, `identity_sha256`, `campaign_id`) and runs `verify(rec["canonical_root"], worktree)` as today.
   - Additionally loads `<canonical>/docs/summaries/delta/transfer/grants/<sha256(worktree_root)[:16]>.json`:
     - If missing: refuse (`EXIT_REFUSAL`) with explicit recovery command:
       `"no canonical transfer grant for <worktree>; run \`summary_native delta transfer bind --campaign-dir <worktree> --canonical <canonical>\`"`
     - If unreadable or any of `(version, campaign_id, canonical_root, worktree_root, identity_sha256, record_sha256)` disagrees with the worktree binding: refuse (`EXIT_REFUSAL`) as tampered/mismatched binding.
   - `npc_review_identity`'s offline fallback (`CanonicalUnavailable` → designated remote publication branch) remains unchanged.

3. **Migration Note (Principle XIII):**
   - **What changed:** Valid local worktree bindings now require a matching grant file in `<canonical>/docs/summaries/delta/transfer/grants/`.
   - **Affected workspaces:** Any previously bound worktree created before this change.
   - **Action to run:** `summary_native delta transfer bind --campaign-dir <worktree> --canonical <canonical>` (idempotent; reuses existing `binding-<n>.json` and writes the canonical grant).
   - **If not run:** `bound_identity` refuses with `EXIT_REFUSAL` and prints the exact command above; never silently falls back or writes canonical on read.

---

## Constitution Check (All 13 Principles)

- **I. Disk is Truth:** Pass — plain JSON grant files on disk; removes Optimistic Lie of self-forgable `record_sha256`.
- **II. Human Checkpoint:** Pass — enforces that the explicit `delta transfer bind` checkpoint was actually recorded at canonical.
- **III, IV, V, VII, X, XII:** N/A / Pass.
- **VI. CLI is the Engine, UI is a Face:** Pass — logic lives solely in `pipelines/summary_native/delta/transfer.py`; router delegates to CLI.
- **VIII. State is Discoverable:** Pass — authorized worktrees are directly inspectable in `<canonical>/docs/summaries/delta/transfer/grants/`; `publication_remote.py` uses `git commit-tree` and is unaffected by untracked transfer files.
- **IX. UI Mechanizes; Files are Interchange:** Pass — files on disk are the sole interchange.
- **XI. Parity is Bidirectional:** Pass — no new CLI subcommands; existing `verify`/`bind` already have router endpoints (`POST /transfer/verify`, `POST /transfer/bind`).
- **XIII. Breaking State Changes Migrate Out of Band:** Pass — refuses pre-change bindings with exact `delta transfer bind` command; no dual-mode probe, no lazy in-place write.

---

## Left to the Builder

- Exact grant filename hash length / collision check (verify `worktree_root` matches inside the grant JSON, or handle collision cleanly).
- Extending `tests/test_delta_transfer.py` to test: forged worktree binding with recomputed `record_sha256` refuses; missing canonical grant refuses with the exact re-bind command; idempotent re-bind writes the missing canonical grant; offline canonical still falls back via `npc_review_identity`.
