# `#724` — Restore Range-Based Bulk `npc-publish` for Initial Campaign Imports

**Date:** 2026-12-05  
**Issue:** `#724` (`npc-publish`: no one-shot / full-build publication path since `4ef4516`; `--all` refused)  
**Size:** Small-to-medium change (approved 2026-12-05)

---

## Intent & Why

When importing or backfilling an older campaign (e.g., `todq` ch 1–73 with ~150 signed NPCs across 4 native reviews, or `drow-empire` PR #716), there is no prior published baseline and no delta plan. Commit `4ef4516` (Spec 049) routed all `summary_native npc-publish` invocations through `delta/cli_npc_publish.py:direct_publish`, which refuses `--since`, `--until`, `--all`, `--authored-all`, `--source`, and `--force` and requires `--plan ID --name NAME`.

This simultaneously broke:
1. Initial full-build CLI publication (`summary_native npc-publish --since 1 --until 73 --all`), and
2. The existing `/npcs/dossiers` Web UI Publish button (`frontend/src/views/npcs/NpcDossiers.vue:565` → `server/routers/npc_dossiers.py:170-185, 526-555`), which still invokes `summary_native npc-publish --summaries-dir ... --since ... --until ... --all/--authored-all/--name`.

Furthermore, `publication_remote.py:_verify_baseline` (lines 483–489) requires a non-empty `publish_log.json` and matching `docs/npcs/<slug>.md` files to already exist on both local and remote before `summary_native delta npc destination` can even designate a remote publication branch. Local range-based bulk publication is therefore the required **bootstrap stage** before transferring publication authority to the shared Git remote.

---

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Restore `summary_native npc-publish --since N --until M` with explicit selection (`--all`, `--authored-all`, or `--name NAME...`, plus `--source`, `--force`, `--json`) for campaigns that have not yet designated a remote publication branch.
  - Enforce all existing `npc_publish.publish()` gates: blocking-free validation report, composition freshness, `verify == "pass"`, exact-draft native GM sign-off freshness (`signoff_freshness` across all reviews in `docs/authority.yaml`), retired-slug checks, foreign/hand-edited target protection, and `authority_lock`.
  - Enforce a **one-way latch**: once `config/summary-native-publication.json` exists (remote publication authority designated), refuse local range publication cleanly so remote-managed campaigns can never silently bypass Spec 049 FR-001.
  - Unbreak the existing `/npcs/dossiers` UI publish flow without changing its route contract.
  - Document both the bootstrap bulk-publish flow and the one-way handoff to `delta npc destination` in `docs/cli/npc_dossiers_howto.md`.
- **Non-Goals:**
  - Building a new remote atomic bulk-publish service (`publication_bulk.py`).
  - Changing `--plan ID` or `--lineage-plan ID` behavior or weakening any Spec 049/050 guard.
  - Allowing `--force` to bypass verification or GM sign-off (`_plan_summary_native` never accepts `force`; `--force` remains limited to foreign/hand-edited target overwrite).
- **Anti-Goals:**
  - Allowing `npc-publish --name X` without `--plan` AND without `--since`/`--until` to infer an implicit chapter range (violates Principle X and `test_standalone_requires_reviewed_plan`).
  - Allowing `--plan` or `--lineage-plan` to be mixed with range/bulk flags (`--since`, `--until`, `--all`, `--authored-all`, `--source`, `--force`).
  - Allowing local writes when `config/summary-native-publication.json` is present (would create Split-Brain against the designated remote branch).

---

## Approaches Considered

1. **Build a new remote atomic bulk-publication service (`publication_bulk.py`, modeled on `publication_lineage.py`)** — rejected: requires configuring & committing `config/summary-native-publication.json` on the remote branch *before* importing (which `_verify_baseline` currently forbids on an empty log anyway), prevents staging a normal Git import PR like `drow-empire` #716, and requires refactoring `NpcDossiers.vue` for two-step preview/confirm.
2. **Restore range-based local bulk `npc-publish` with a one-way remote-destination guard (Picked)** — cleanly serves the initial bulk-import / PR workflow, unbreaks `/npcs/dossiers` UI immediately, preserves every sign-off and verification invariant, and hands off cleanly to Spec 049 remote authority via `summary_native delta npc destination` once the initial import is pushed.

---

## Design Decisions

1. **Mode Dispatch (`pipelines/summary_native/cli.py`):**
   - `--lineage-plan ID` or `--plan ID` → existing `delta.cli_npc_publish.direct_publish(args, root)` unchanged (still refuses all range/bulk flags when combined with `--plan` or `--lineage-plan`).
   - Explicit range mode (`args.since is not None or args.until is not None`) with neither `--plan` nor `--lineage-plan`:
     - Refuse if `--preview-sha` is supplied (exit 2).
     - Refuse if only one of `--since` / `--until` is supplied (exit 2: both `--since` and `--until` are required for range publication).
     - **One-way remote-authority latch:** if `(root / DESTINATION_REL)` exists or is a symlink (`config/summary-native-publication.json`), refuse with exit 1 before touching any files:
       `"this campaign uses a designated remote publication branch (config/summary-native-publication.json); local range publication is disabled. Use delta review handoff, then npc-publish --plan ID --name NAME."`
     - Otherwise proceed through normal corpus scan (`scan(...)` → `_after_scan` → `_npc_stage` → `_npc_publish`), loading `reg_obj` for `npc-publish` as before `4ef4516`.
   - No `--plan`, no `--lineage-plan`, and no `--since`/`--until`:
     - Route to `direct_publish(args, root)` as today:
       - `npc-publish --name X` without `--plan` or `--since`/`--until` continues to exit 2 (`"a reviewed delta plan is required..."`, keeping `test_standalone_requires_reviewed_plan` green).
       - `npc-publish --all` or `--authored-all` without `--since`/`--until` refuses cleanly (guiding the caller to either pass `--since N --until M` for a local/initial range build or `--plan ID --name NAME` for a delta plan).

2. **Range Execution (`_npc_publish` in `pipelines/summary_native/cli.py`):**
   - If `report.blocking_count`: print report to stderr (and JSON error if `--json`), exit 1.
   - Call `npc_publish.publish(root, npc_range_dir, names=args.name or (), all_=args.all_, authored_all=args.authored_all, source=args.source, force=args.force, aliases=aliases, registry_npcs=registry_npcs)`.
   - Catch `npc_publish.PublishRefusal` → emit error (respecting `--json`), exit 1.
   - Output:
     - Default text: print `r.line()` per result (matching `docs/cli/npc_dossiers_howto.md`).
     - `--json`: emit one JSON object on stdout with `mode: "range"`, `range`, `published: all(r.published for r in results)`, `published_count`, `refused_count`, `results` (per-NPC `name`, `slug`, `source`, `published`, `outcome`, `reason`, `forced`), and `exit_code` (`0` if all published, `2` if any refused).
   - Exit `0` if all selected NPCs published, else `2`.

3. **CLI Help & Docs:**
   - Unhide `--all`, `--authored-all`, `--source`, `--force` on `npc-publish` in `cli.py:build_parser()` with clear help text noting range/bootstrap usage (before remote publication destination is designated) and that `--force` never bypasses verification or GM sign-off.
   - Update `docs/cli/npc_dossiers_howto.md` Step 5 to document:
     - Exact-draft GM sign-off requirement (`review create` / `review cards decide --write` or `review npc sign`) alongside verification.
     - Initial/local range publication (`--since N --until M --all/--authored-all/--name`) and how to transfer authority to the shared Git remote afterward via `summary_native delta npc destination --remote ... --branch-ref ...`, after which local range publish is locked out.

---

## Constitution Check (All 13 Principles)

- **I. Disk is Truth:** Pass — reads verified drafts, `docs/authority.yaml` sign-offs, and `config/summary-native-publication.json` directly from disk; writes `docs/npcs/<slug>.md` + `publish_log.json` atomically under `authority_lock`.
- **II. Human Checkpoint:** Pass — every `summary_native` dossier requires a current, exact-draft GM sign-off; `--force` cannot bypass sign-off or verification.
- **III. Retrieval/Render Separated:** N/A (zero LLM calls).
- **IV. Verbatim is Sacred:** Pass — provenance headers and body hashes preserved verbatim.
- **V. One Seam per Boundary:** Pass — reuses existing `npc_publish.publish` and `DESTINATION_REL`.
- **VI. CLI is the Engine, UI is a Face:** Pass — restores CLI engine that `server/routers/npc_dossiers.py` already shells out to.
- **VII. Extract Once, Synthesize Deliberately:** N/A.
- **VIII. State is Discoverable:** Pass — `config/summary-native-publication.json` on disk clearly governs whether the campaign is in local bootstrap mode vs remote-designated mode, and refusal messages name the exact file and next command.
- **IX. UI Mechanizes; Files are Interchange:** Pass — identical files written via CLI or `/npcs/dossiers` UI.
- **X. Selection is Explicit; No Silent "All":** Pass — both chapter range (`--since` AND `--until`) AND NPC selection (`--all`, `--authored-all`, or `--name`) must be explicitly supplied.
- **XI. Parity is Bidirectional:** Pass — immediately restores parity with the existing `/npcs/dossiers` UI (`NpcDossiers.vue` → `server/routers/npc_dossiers.py:/run/publish`).
- **XII. One Spelling per Option:** Pass — restores documented flags (`--since`, `--until`, `--all`, `--authored-all`, `--source`, `--force`) and adds `--json` support consistently with delta mode.
- **XIII. Breaking State Changes Migrate Out of Band:** Pass — zero state schema break; `delta npc destination` is already the explicit one-shot handoff from local bootstrap to remote authority.

---

## Left to the Builder

- Verify `tests/test_cli_npc_publish.py`, `tests/test_npc_dossiers_routes.py`, `tests/test_summary_native_npc_publish.py`, and `tests/test_summary_native_npc_publish_custody.py` all pass.
- Add end-to-end tests covering: (a) full-build `npc-publish --since 1 --until N --all` publishing all signed NPCs and refusing unsigned/stale ones (exit 2) while writing the signed ones; (b) one-way latch refusing local range publish once `config/summary-native-publication.json` exists (including symlink check); (c) `--json` output shape on range publish; (d) `--since` without `--until` and `--preview-sha` with range refused with exit 2; (e) `/api/npcs/dossiers/run/publish` end-to-end compatibility; (f) `configure_destination` succeeding right after a local range bootstrap publish + commit to remote.
