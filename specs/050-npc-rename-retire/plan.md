# Implementation Plan: Rename or Retire a Published NPC Dossier with Lineage

**Branch**: `050-npc-rename-retire` | **Date**: 2026-11-30 | **Spec**: [spec.md](./spec.md) (kostadis/CampaignGenerator#692)

**Input**: Feature specification from `/specs/050-npc-rename-retire/spec.md`

## Summary

Add two publication-bookkeeping operations to the summary-native NPC publisher: **rename** (publish a
signed draft under a new slug and retire the old slug in one all-or-nothing change) and **retire** (remove
a published dossier and its log entry, no successor). Both run as plan → GM signoff → publish. The plan
records the old target's exact bytes, so a live-patched dossier (bytes ≠ log digest, the campaigns#846
`khalessa-draga` case) is accepted only when the plan names those bytes. Lineage is kept on the
successor's log entry (`supersedes`, chained, not flattened) and on receipts (a retirement record).

One pure planner (`npc_lineage`) computes the exact change set `{path: bytes | None}`. Two appliers
consume it: locally, through the existing `authority_apply` v2 transaction journal (which already
supports `TransactionTarget.delete`); remotely, through `PublicationRemote.create_candidate`, which
already accepts `None` (delete) for a path and produces one Git commit. `_verify_baseline` learns to
validate `supersedes` records and to exempt exactly one old slug whose bytes a signed lineage plan
records, so the remote destination can be configured and the rename pushed. No model call anywhere.

## Technical Context

**Language/Version**: Python 3.12 (repo standard)

**Primary Dependencies**: stdlib only; existing modules `pipelines/summary_native/{npc_publish,npc_slug,authority,authority_apply,schema}.py`, `pipelines/summary_native/delta/{publication_remote,publication_service,publication_attempt,cli_npc_publish,review_binding,npc_update}.py`, `pipelines/summary_native/review/cli.py`

**Storage**: files: `docs/npcs/<slug>.md`, `docs/npcs/summary_native/publish_log.json`, new `docs/npcs/summary_native/lineage/<plan_id>.json` (plans) and `docs/npcs/summary_native/lineage/receipts/<plan_id>.json`; authority ledger + journals under `docs/authority/`; remote: a Git branch

**Testing**: pytest (`python -m pytest tests/`), fixtures from `tests/_delta_npc_support.py`, fault injection via `tests/support/delta_faults.py`

**Target Platform**: Linux CLI

**Project Type**: CLI pipeline (no UI; spec Assumptions)

**Performance Goals**: N/A (one NPC per operation)

**Constraints**: zero bytes changed on any refusal; byte-identical pre-state on any injected fault; never write `docs/npcs/authored/`; no LLM

**Scale/Scope**: one rename or retire per plan; campaigns with O(100) published NPCs

## Constitution Check

*GATE: checked before design and re-checked after.*

| Principle | Verdict | How |
|---|---|---|
| I. Disk is Truth, the Model is a Draft | PASS | No model. The plan, log and receipts are on disk; the old target's bytes are pinned by digest. |
| II. Human Checkpoint | PASS | Plan → GM signoff (new review items `signoff_npc_rename` / `signoff_npc_retire`, plus the existing `signoff_npc_draft` for the new draft) → publish. A signoff on the draft alone does not authorize the rename (FR-003). |
| III. Retrieval/Render separated | N/A | No retrieval, no render. |
| IV. Verbatim is Sacred | PASS | The new dossier is the signed draft's ordinary rendering; the old file is deleted whole, never edited. Lineage records copy the old log entry's fields verbatim. |
| V. One Seam per Boundary | PASS | One planner produces the change set; local journal and remote commit are the two existing write seams, not new ones. |
| VI. CLI is the Engine | PASS | CLI only; UI parity deferred (see XI). |
| VIII. State is Discoverable | PASS | `npc-lineage status` and receipts show lineage; refusals name a code and cause. |
| X. Selection is Explicit | PASS | One `--old` slug per plan, no `--all`. |
| XI. Parity / every CLI capability has a face | **DEVIATION (justified)** | Spec scopes UI out. A follow-up issue for a Publication-page face is filed per the "file issues for deferred gaps" rule (task T040). |
| XIII. Breaking state changes migrate | PASS | `supersedes` is an optional new key in log entries; old logs read unchanged. No migration needed. |

Repo CLAUDE.md rules: `authored/` never written (AST guard extended, T005); only the publisher writes
`docs/npcs/<slug>.md` (the new module is part of the publisher and is added to the writer allowlist);
no-LLM AST guard extended to `npc_lineage` (T004). **Rule change to document**: `npc_publish`'s
docstring and CLAUDE.md say the publisher "never deletes". Rename/retire is the one sanctioned delete,
of a slug the publish log proves the publisher wrote. CLAUDE.md's `docs/npcs/` section is updated (T041).

## Project Structure

### Documentation (this feature)

```text
specs/050-npc-rename-retire/
├── spec.md
├── plan.md      # this file
└── tasks.md
```

### Source Code (repository root)

```text
pipelines/summary_native/
├── npc_lineage.py              # NEW: plan model, build, validate, refusal codes, change-set (pure, no LLM, no I/O writes except the plan file)
├── npc_lineage_apply.py        # NEW: local applier over authority_apply journal
├── npc_publish.py              # CHANGE: publication_entry(..., supersedes=None); docstring "never deletes" amended; export helpers used by npc_lineage
├── cli.py                      # CHANGE: register `npc-lineage` subcommand
├── review/cli.py               # CHANGE: lineage signoff review items (signoff_npc_rename / signoff_npc_retire)
└── delta/
    ├── publication_remote.py   # CHANGE: _verify_baseline(read, label, *, lineage_exempt=None) validates `supersedes`, exempts one planned old slug; configure_destination(..., lineage_plan=None)
    ├── publication_service.py  # CHANGE: lineage request through preview/_prepare/_submit (old path → None in changes)
    ├── review_binding.py       # CHANGE: recognize lineage signoff actions as bound decisions
    └── cli_npc_publish.py      # CHANGE: `--lineage-plan ID` on publish/configure

tests/
├── test_npc_lineage_plan.py           # NEW: plan building + every refusal
├── test_npc_lineage_local.py          # NEW: US1/US3 local apply, idempotence, chain
├── test_npc_lineage_faults.py         # NEW: fault injection at every journal step
├── test_npc_lineage_remote.py         # NEW: US2 through a bare-repo destination + sparse checkout
├── test_publication_remote_adapter.py # CHANGE: _verify_baseline lineage cases
├── test_summary_native_no_llm.py      # CHANGE: add npc_lineage, npc_lineage_apply
└── test_no_writes_to_authored.py      # CHANGE: cover new modules
```

**Structure Decision**: Keep the existing per-member `npc_publish.publish` untouched in behaviour (spec
039 FR-019 says members are independent with no group atomicity; a rename is a different operation that
*requires* group atomicity, so it gets its own applier rather than bending `publish`).

## Data Model

### Lineage plan — `docs/npcs/summary_native/lineage/<plan_id>.json` (generated, immutable once written)

```json
{
  "version": 1,
  "kind": "rename" | "retire",
  "plan_id": "<sha256 of the canonical JSON of every field below except plan_id, first 16 hex>",
  "campaign_id": "<docs/reviews/campaign.json uuid>",
  "old": {
    "slug": "khalessa-draga",
    "log_entry": { ...verbatim publish_log.json entry, including any `supersedes` },
    "file_sha256": "<sha256 of the whole old target file bytes>",
    "body_sha256": "<published_body_sha of the old target as observed>",
    "live_patched": true
  },
  "new": {                                   // rename only
    "slug": "khelessa-draga",
    "name": "Khelessa Draga",
    "range": "ch002-076",
    "draft_path": "docs/npcs/summary_native/ch002-076/draft/npc_khelessa_draga.md",
    "draft_sha256": "<sha256>",
    "body_sha256": "<sha256 of the reviewed GM body to be published>"
  },
  "reason": "string, required for retire, optional for rename",
  "built_at": "ISO-8601"
}
```

`live_patched` is derived (`body_sha256 != log_entry.published_sha256`) and recorded so the GM sees it on
review (FR-005). The plan pins the **whole file** digest, not just the body digest, so a header-only edit
is also caught.

### Log entry extension — `publish_log.json`

The successor entry is the ordinary `publication_entry` plus:

```json
"supersedes": {
  "slug": "khalessa-draga",
  "published_sha256": "<old log digest>",
  "observed_sha256": "<old body digest actually retired; differs when live-patched>",
  "run": "<old run>", "range": "ch002-076", "published_at": "<old>",
  "lineage_plan": "<plan_id>",
  "supersedes": { ...the old entry's own supersedes, or null }
}
```

Nested, so a chain of renames is preserved (edge case "history is not flattened").

### Retirement record — `docs/npcs/summary_native/lineage/receipts/<plan_id>.json`

Written for both kinds (it is the operation receipt; spec "Retirement Record" is the retire form):

```json
{"plan_id", "kind", "outcome": "applied" | "refused",
 "retired": {"slug", "published_sha256", "observed_sha256", "run", "range", "published_at", "reason", "supersedes"},
 "successor": {"slug", "published_sha256"} | null,
 "transaction_id" | "publication_request_id", "signoff_item_ids": [...], "at"}
```

The new slug's ordinary member receipt (`delta/receipts/<slug>.json` on the remote path) carries the same
`supersedes` object. No tombstone file in `docs/npcs/` (spec Assumption).

### Signoff review items (reuse the existing ledger)

`review/cli.py` gains `_npc_lineage_signoff_item(plan)`: one `ReviewItem` per plan with
`proposed_action.action = "signoff_npc_rename" | "signoff_npc_retire"`, `details = {plan_id, old_slug,
new_slug, reason}`, `input_bindings = [{path: <plan file>, custody_sha256: <plan file sha>}, {path:
docs/npcs/<old>.md, custody_sha256: old.file_sha256}]`, scope `document`. Recorded as a `document_signoff`
`ReviewDecisionRecord`, the same path `signoff_npc_draft` uses. A rename needs **both** a current
`signoff_npc_draft` for `new.draft_sha256` (existing `_current_draft_signoff`) **and** a current
`signoff_npc_rename` for the plan's bytes.

## CLI Surface

New `summary_native npc-lineage` subcommand (registered in `pipelines/summary_native/cli.py`):

| Command | Effect |
|---|---|
| `npc-lineage plan rename --old SLUG --name "New Name" --since N --until M [--reason TEXT]` | Validate, write plan file, print plan id and a summary (old/new slug, live_patched, digests). Writes only the plan file. |
| `npc-lineage plan retire --old SLUG --reason TEXT` | Same for retire. `--reason` required. |
| `npc-lineage review --plan PLAN_ID` | Create the review carrying the lineage signoff item (and, for rename, the draft signoff item if none is current). |
| `npc-lineage show --plan PLAN_ID [--json]` | Print the plan and its current checks (no writes). |
| `npc-lineage publish --plan PLAN_ID [--json]` | Local apply via journal. Refuses if a publication destination is configured (use the remote path). |
| `npc-lineage status [--slug SLUG] [--json]` | Print lineage chain for a slug from the log and receipts. |
| `npc-publish --lineage-plan PLAN_ID [--preview-sha SHA]` | Remote path: preview, then confirm, same two-step as today. |
| `npc-publish --configure-destination ... --lineage-plan PLAN_ID` | Designate a destination whose baseline is blocked only by the plan's old slug (see below). |

Exit codes reuse `delta/errors.py`: 0 ok, `EXIT_REFUSAL` refused, `EXIT_STALE` stale bytes, `EXIT_RECOVERY` pending/unconfirmed.

## Refusal Codes

Each refusal is a `PublishRefusal`/`DeltaRefusal` whose message starts with the code and names the cause
(FR-011). All are raised before any write.

| Code | Exit | Cause |
|---|---|---|
| `NPC_LINEAGE_NOT_PUBLISHED` | refusal | old slug absent from `publish_log.json` |
| `NPC_LINEAGE_TARGET_MISSING` | refusal | old slug in log but `docs/npcs/<old>.md` missing (names the inconsistency; entry not dropped) |
| `NPC_LINEAGE_AUTHORED_SLUG` | refusal | old or new slug has `docs/npcs/authored/<slug>.md` or `<slug>.authored.yaml`-only hand-built owner |
| `NPC_LINEAGE_HAND_BUILT` | refusal | old or new slug's log entry `source == "hand-built"` |
| `NPC_RENAME_SAME_SLUG` | refusal | `slug_for(new name) == old slug` (ordinary republish) |
| `NPC_RENAME_TARGET_OCCUPIED` | refusal | new slug in the log or `docs/npcs/<new>.md` exists |
| `NPC_RENAME_SLUG_COLLISION` | refusal | new name collides with another registry NPC (`npc_slug.slug_collisions`) |
| `NPC_RENAME_DRAFT_NOT_READY` | refusal | new draft fails the ordinary `_plan_summary_native` checks (verdict, composition) |
| `NPC_RETIRE_NO_REASON` | usage | retire plan without `--reason` |
| `NPC_LINEAGE_PLAN_INVALID` | refusal | plan file unreadable, wrong version, `plan_id` mismatch, wrong campaign |
| `NPC_LINEAGE_OLD_BYTES_CHANGED` | stale | old target's file digest ≠ plan `old.file_sha256` **and** its body ≠ log digest (FR-004) |
| `NPC_LINEAGE_LIVE_PATCH_UNRECORDED` | stale | old body ≠ log digest and plan does not record those bytes (FR-005) |
| `NPC_LINEAGE_LOG_CHANGED` | stale | old log entry ≠ plan `old.log_entry` |
| `NPC_LINEAGE_NO_SIGNOFF` | refusal | no current `signoff_npc_rename`/`signoff_npc_retire` for the plan bytes |
| `NPC_RENAME_DRAFT_SIGNOFF_MISSING` | refusal | rename signed but new draft has no current `signoff_npc_draft` |
| `NPC_LINEAGE_DESTINATION_CONFIGURED` | usage | local `publish` on a campaign with a destination |
| `NPC_LINEAGE_PENDING_TRANSACTION` | recovery | an authority transaction is pending (wraps `require_no_pending_transaction`) |

FR-004 reading: accept when current file digest == `old.file_sha256` (the plan's recorded bytes, which may
be live-patched) **or** current body digest == logged digest with `live_patched == false`. A live-patched
file is accepted only via the first branch, which is the explicit record FR-005 requires.

## Atomicity

### Local — reuse the `authority_apply` v2 journal

`npc_lineage_apply.apply_local(root, plan_id)`:

1. Take `authority_lock(root, exclusive=True)`; `require_no_pending_transaction(root)`.
2. Re-run every check in `npc_lineage.validate(plan, current_disk)` under the lock (no TOCTOU).
3. `changes = npc_lineage.change_set(plan, log, stamp)` → `{rel_path: bytes | None}`:
   new `docs/npcs/<new>.md` (create), old `docs/npcs/<old>.md` (delete), `publish_log.json` (replace),
   lineage receipt (create).
4. Map to `TransactionTarget.create/delete/replace` and call `_prepare_transaction_locked(root,
   proposal_id=f"npc-lineage-{plan_id}", proposal_sha256=<plan file sha>, targets=...)`. Preparation
   already re-checks every before-state and snapshots before writing anything.
5. `recover_transaction(root, journal["id"], _already_locked=True)` drives the writes and commits.

A crash leaves a pending journal; `summary_native authority recover <tx>` (existing) rolls it to the
committed state, and every other writer (`npc_publish.publish`) already refuses while a transaction is
pending. **Open question Q2** covers whether interrupted-means-roll-forward satisfies SC-005's
"byte-identical pre-operation state".

### Remote — reuse the publication attempt + Git candidate

`publication_service` gains a lineage branch of `_prepare`: changes = the same `change_set`, keyed by
the same relative paths, with the old target mapped to `None`; the manifest and member receipt are the
ordinary ones plus `supersedes`. `create_candidate` already writes `None` as a deletion in a private
index, and the allowlist (`allowed_paths`) is extended with the old target path. One commit, one
`--force-with-lease` push, so the destination sees all-or-nothing (US2-AS1). Recovery uses the existing
`PublicationAttempt` journal (`publication_attempt.py`) unchanged. After the remote confirms, local
reconciliation applies the same change set locally through the local journal (step 4 above), so a local
crash after the push is recovered the same way.

## How `_verify_baseline` learns lineage

`_verify_baseline(read, label, *, lineage_exempt: LineageExempt | None = None)`:

1. For every entry with `supersedes`: validate shape recursively (slug well-formed, 64-hex digests,
   `run`/`range` strings), and require that `supersedes.slug` is **not** a log key and that
   `docs/npcs/<supersedes.slug>.md` reads as `None` (a retired slug that reappears is a split-brain,
   refused). Retired slugs are therefore never "missing": they are not keys.
2. `lineage_exempt = (old_slug, file_sha256, log_entry)`: the one slug may fail the body ≠ digest check
   iff its whole file sha equals `file_sha256` and its entry equals `log_entry`. Used only by preview,
   `_prepare` and `configure_destination` when a signed lineage plan is supplied.
3. An empty log after retiring the last NPC: see Q3.

`verify_local_baseline` passes `lineage_exempt` through for both reads, so `configure_destination
--lineage-plan` can designate the #846 destination before the rename is pushed.

## Test Strategy

- **Fixtures**: extend `tests/_delta_npc_support.py` with `published_campaign(tmp, slugs=..., live_patch=...)`
  building a campaign with `publish_log.json`, rendered dossiers, a signed draft for the new name, and an
  authority ledger; a `khalessa-draga` → `khelessa-draga` fixture mirrors campaigns#846 (live-patched).
  Remote fixtures reuse the bare-repo + sparse-checkout helpers in `tests/test_npc_remote_publication.py`.
- **Refusals**: one parametrized test per code above, each asserting a byte snapshot of the campaign
  (and the remote ref) is unchanged (SC-003).
- **Fault injection**: add boundaries `lineage_prepare`, `lineage_target_write[i]` (patch
  `atomic_write_bytes` / `Path.unlink` inside `recover_transaction` to raise `InjectedFault` at the i-th
  call) to `tests/support/delta_faults.py`; for every i, assert either pre-state byte-identical (fault
  before the journal leaves `prepared`) or post-recovery state equal to the successful outcome, and that
  `npc_publish.publish` refuses while pending (SC-005, US1-AS4). Remote: reuse `before_submission` and
  `accepted_before_ack`.
- **Baseline**: `_verify_baseline` passes after rename and retire (SC-002), refuses a resurrected
  retired slug, refuses an exempt slug whose bytes differ from the plan.
- **Guards**: add `npc_lineage`, `npc_lineage_apply` to `tests/test_summary_native_no_llm.py` (FR-012);
  extend `tests/test_no_writes_to_authored.py` to scan the new modules and `publication_service`'s
  lineage path (FR-009), plus a runtime test that `authored/` mtimes/bytes are unchanged.
- **Chain**: rename A→B then B→C; C's entry nests B's which nests A's.

## Open Questions

**Resolved by the GM (2026-11-30)**: Q1 keep the separate local `npc-lineage publish` as well as `npc-publish --lineage-plan`. Q2 roll-forward recovery is acceptable; no rollback mode (T020 dropped). Q3 retiring the last NPC stays refused (`NPC_RETIRE_LAST_NPC`); the empty-log rule is unchanged. Q4 amend CLAUDE.md: `npc-publish` never deletes except through a signed lineage plan. Q5 implement the `configure_destination --lineage-plan` exemption; do not touch any real campaign checkout. The original questions follow for the record.

- **Q1 — "local" path vs. today's CLI.** `summary_native npc-publish` (`delta/cli_npc_publish.direct_publish`)
  already requires a delta plan and a configured remote destination (`store_preview` → `PublicationRemote.load`).
  A purely local publish exists only as `npc_publish.publish` called from `delta/npc_update.publish`. This plan
  adds a separate local `npc-lineage publish` for campaigns with **no** destination (needed for #846, which
  cannot configure one), and refuses it when a destination exists. Confirm that is the intended split.
- **Q2 — SC-005 vs. roll-forward recovery.** The authority journal recovers an interrupted transaction
  forward (to the after-state) or flags `attention_required`; it does not restore the pre-state on its own.
  US1-AS4 says "the new dossier is not written, and the old remains". Plan: a fault *before* the journal is
  saved is byte-identical; a fault after leaves a pending journal and every writer refuses until recovery.
  If strict roll-back is required, `recover_transaction` would need a rollback mode (it has the before
  snapshots). Needs a decision.
- **Q3 — Retiring the last NPC.** `_verify_baseline` refuses an empty log ("no NPC publication log").
  Plan: keep the refusal unless the lineage receipts show every prior slug retired. Unlikely in practice.
- **Q4 — "Never deletes".** `npc_publish`'s docstring and repo CLAUDE.md say the publisher never deletes.
  This feature is an explicit exception (spec FR-001/002); CLAUDE.md is amended (T041). Confirm.
- **Q5 — #846 bootstrap order.** The remote branch likely holds the same live-patched file, so
  `configure_destination` refuses today. The plan's `--lineage-plan` exemption on configure, followed by a
  remote rename, is the route; the alternative (local rename first) would leave local ≠ remote and
  `verify_local_baseline` would refuse as stale. Confirm against the actual #846 checkout before T030.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| Deletion in the publisher | Retiring a slug is the feature | Keeping old files violates SC-001 and leaves `_verify_baseline` blocked |
| Baseline exemption for one slug | #846 cannot configure a destination otherwise | Hand-editing the log/file is what the spec forbids (SC-004) |
| No UI face (Constitution XI) | Spec scopes UI out | Follow-up issue filed (T040) |
