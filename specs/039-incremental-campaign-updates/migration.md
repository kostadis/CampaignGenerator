# Migration: Canonical Transfer Binding Counter-Record (`#598`)

## What Changed Shape

`summary_native delta transfer bind` now writes a paired proof across both checkouts:

1. Worktree binding (unchanged schema):
   `<worktree>/docs/summaries/delta/transfer/binding-<n>.json`
2. Canonical counter-record grant (new):
   `<canonical>/docs/summaries/delta/transfer/grants/<sha256(resolved_worktree_root)[:16]>.json`

`transfer.bound_identity()` (and `review/store.load_campaign_identity()`) now verifies the canonical grant matches the worktree's latest `binding-<n>.json` (`version`, `campaign_id`, `canonical_root`, `worktree_root`, `identity_sha256`, `binding_file`, and `record_sha256`) whenever the canonical checkout is reachable. No secret key is added and `docs/reviews/campaign.json` is untouched.

## Which Workspaces Are Affected

Any existing campaign worktree or copied checkout that was bound with `summary_native delta transfer bind` **before** `#598` (it has `docs/summaries/delta/transfer/binding-*.json` in the worktree, but no matching grant file under `<canonical>/docs/summaries/delta/transfer/grants/`).

Canonical checkouts themselves and freshly bound worktrees are unaffected. Offline NPC-publication worktrees whose canonical checkout is unreachable continue to use the designated branch fallback (`CanonicalUnavailable`).

## Exact Command to Run

Re-run `delta transfer bind` once per previously bound worktree:

```bash
summary_native delta transfer bind \
  --canonical /path/to/canonical \
  --campaign-dir /path/to/worktree
```

This is idempotent: if the worktree's latest `binding-<n>.json` already matches the canonical identity, it reuses that binding file and writes the matching canonical grant under `<canonical>/docs/summaries/delta/transfer/grants/`.

## What Happens to a Workspace That Never Runs It

Read-side checks (`bound_identity`, `review/store.load_campaign_identity`, and delta review/handoff commands in the worktree) refuse cleanly with exit code `1` and print the exact recovery command:

```
no canonical transfer grant for <worktree>; run `summary_native delta transfer bind --campaign-dir <worktree> --canonical <canonical>`
```

No canonical files are silently created or mutated during read operations.

## How to Verify It Worked

1. Confirm `delta transfer bind` prints both `bound: <worktree>/.../binding-N.json (grant: <canonical>/docs/summaries/delta/transfer/grants/<hash>.json)`.
2. Confirm the grant file exists under `<canonical>/docs/summaries/delta/transfer/grants/` and `summary_native delta transfer verify --canonical /path/to/canonical --campaign-dir /path/to/worktree` exits `0`.
3. Run any review-identity-checked delta command in the worktree (e.g., `summary_native delta baseline status --campaign-dir /path/to/worktree`) and confirm it succeeds without a transfer refusal.
