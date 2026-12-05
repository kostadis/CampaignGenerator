# `#724` Range-Based Bulk `npc-publish` Bootstrap Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Note: per user Branch + PR workflow, work on branch `fix/724-npc-publish-bootstrap` (branched from `main`) and leave changes uncommitted in the working tree for user confirmation before committing.

**Goal:** Restore range-based bulk `summary_native npc-publish --since N --until M (--all | --authored-all | --name ...)` for campaigns without a designated remote publication branch, while keeping Spec 049/050 remote publication locked once `config/summary-native-publication.json` exists.

**Architecture:** `pipelines/summary_native/cli.py` dispatches `npc-publish` into either `delta.cli_npc_publish.direct_publish` (for `--plan`, `--lineage-plan`, or rangeless invocations) or the restored `_npc_publish` stage (for explicit `--since`/`--until` range builds). Before scanning or writing anything in range mode, CLI checks the one-way remote-authority latch (`config/summary-native-publication.json`). Existing `npc_publish.publish()` remains the sole write engine, preserving non-bypassable verification and exact-draft native sign-off checks and automatically unbreaking `/api/npcs/dossiers/run/publish`.

**Tech Stack:** Python 3.12+, `argparse`, `pytest`, `pipelines/summary_native/cli.py`, `pipelines/summary_native/npc_publish.py`, `pipelines/summary_native/delta/cli_npc_publish.py`, `pipelines/summary_native/delta/publication_remote.py`.

**Spec:** `docs/superpowers/specs/2026-12-05-npc-publish-bootstrap-design.md`

## Global Constraints

- **No bypass of Spec 049 FR-001:** If `config/summary-native-publication.json` exists (regular file OR symlink), range-based `npc-publish` MUST refuse with exit `1` without writing any files.
- **No bypass of GM sign-off or verification:** Range-based `npc-publish` MUST run through `npc_publish.publish()`, where `--force` never bypasses verification (`pass`) or exact-draft `signoff_freshness`.
- **Explicit range & selection (Principle X):** Range mode requires BOTH `--since` AND `--until`, AND explicit `--all`, `--authored-all`, or `--name`.
- **Preserve delta & lineage exclusivity:** Combining `--plan` or `--lineage-plan` with `--since`, `--until`, `--all`, `--authored-all`, `--source`, or `--force` MUST continue to refuse without writing (`tests/test_cli_npc_publish.py::test_legacy_overrides_refuse_without_writing` and `test_lineage_plan_flag_is_exclusive_with_a_delta_selection` stay green).
- **Preserve rangeless refusal:** `npc-publish --name NAME` with neither `--plan` nor `--since`/`--until` MUST continue to exit `2` with `"reviewed delta plan"` (`tests/test_cli_npc_publish.py::test_standalone_requires_reviewed_plan`).
- **Environment:** Run tests with `~/.venvs/main/bin/pytest`.

## Review Focus

1. **Mixed signed + unsigned/stale bulk publish (`todq` shape):** When 2 of 3 NPCs have fresh exact-draft sign-offs and 1 is unsigned or stale, the 2 signed NPCs MUST publish to `docs/npcs/<slug>.md` + `publish_log.json`, the 1 unsigned/stale NPC MUST be refused with its reason, and exit code MUST be `2` (never aborting the valid signed NPCs).
2. **One-way latch after `delta npc destination` (including symlinked destination file):** Once `config/summary-native-publication.json` exists (or is a symlink), `npc-publish --since 1 --until 3 --all` MUST refuse with exit `1` and zero file writes, both in text mode and `--json` mode.
3. **Half-specified range or mixed `--preview-sha`:** `--since 1` without `--until`, `--until 3` without `--since`, or `--since 1 --until 3 --all --preview-sha abc` MUST refuse with exit `2` (never silently defaulting the missing bound).
4. **Handoff continuity (bootstrap → commit → `delta npc destination`):** A campaign with zero prior published dossiers that publishes via `npc-publish --since 1 --until 3 --all`, commits to its remote branch, and runs `delta npc destination --remote origin --branch-ref ...` MUST succeed cleanly and pass `verify_local_baseline`.
5. **JSON stdout hygiene under `--json`:** When `--json` is passed to range-mode `npc-publish` (both success, partial refusal exit `2`, and error exit `1`/`2`), stdout MUST contain exactly one valid JSON object and nothing else.

---

### Task 1: Branch Setup & Range-Mode Dispatch + Latch Tests (TDD Red)

**Files:**
- Modify: `tests/test_cli_npc_publish.py`

**Interfaces:**
- Consumes: `tests.conftest_npc.run_cli`, `pipelines.summary_native.cli.main`, `pipelines.summary_native.delta.publication_remote.DESTINATION_REL`, `pipelines.summary_native.npc_publish`
- Produces: Failing regression tests pinning all 5 Review Focus behaviors and happy-path `--all` / `--name` / `--authored-all` / `--json` range publication.

- [ ] **Step 1: Create feature branch `fix/724-npc-publish-bootstrap` from `main`**

Run: `git checkout -b fix/724-npc-publish-bootstrap main`
Expected: Switched to a new branch `'fix/724-npc-publish-bootstrap'` with untracked design/plan docs preserved.

- [ ] **Step 2: Write failing tests in `tests/test_cli_npc_publish.py`**

Add tests covering:
- `test_range_all_publishes_signed_and_refuses_unsigned`: campaign with 2 signed drafts + 1 unsigned draft (no `config/summary-native-publication.json`), runs `npc-publish --since 1 --until 3 --all` → exit `2`, writes the 2 signed `docs/npcs/<slug>.md` + `publish_log.json`, does not write the unsigned one, prints refusal reason for the unsigned one. Re-running with all 3 signed exits `0`.
- `test_range_all_json_output_is_single_json_object`: runs `npc-publish --since 1 --until 3 --all --json` → stdout parses as one JSON object with `mode == "range"`, `published`, `published_count`, `refused_count`, `results`, `exit_code`.
- `test_range_publish_refuses_when_remote_destination_is_designated`: writes `config/summary-native-publication.json` (and tests symlink case too), runs `npc-publish --since 1 --until 3 --all` (text and `--json`) → exit `1`, mentions `config/summary-native-publication.json`, writes zero dossiers.
- `test_range_publish_rejects_partial_range_and_preview_sha`: tests `--since 1 --all`, `--until 3 --all`, and `--since 1 --until 3 --all --preview-sha deadbeef` → exit `2` without writing.
- `test_range_bootstrap_hands_off_cleanly_to_remote_destination`: starts with 0 published NPCs in a git repo + bare remote, runs `npc-publish --since 1 --until 3 --all`, commits & pushes to remote, then runs `delta npc destination --remote origin --branch-ref refs/heads/main` → exit `0` and subsequent `npc-publish --since 1 --until 3 --all` refuses with exit `1`.

- [ ] **Step 3: Run tests to verify the new tests fail and existing tests still pass**

Run: `~/.venvs/main/bin/pytest tests/test_cli_npc_publish.py -v`
Expected: Existing 11 tests PASS; new tests FAIL (refused by `direct_publish`).

---

### Task 2: Restore Range-Mode `_npc_publish`, One-Way Latch, and `--json` Support in CLI

**Files:**
- Modify: `pipelines/summary_native/cli.py:180-191,392-396,427,473-475,619-640` (plus new `_npc_publish` and `_emit_range_publish_error` helper)
- Modify: `pipelines/summary_native/delta/cli_npc_publish.py:97-113` (clearer message when `--all`/`--authored-all` is passed without `--since`/`--until`)

**Interfaces:**
- Consumes: `pipelines.summary_native.npc_publish.publish`, `pipelines.summary_native.npc_publish.PublishRefusal`, `pipelines.summary_native.delta.publication_remote.DESTINATION_REL`, `pipelines.summary_native.delta.errors.EXIT_REFUSAL`, `EXIT_USAGE`
- Produces: `cli._npc_publish(args, root: Path, report, npc_range_dir: Path, aliases: dict[str, str], registry_npcs: tuple[str, ...]) -> int` and updated `cli.main` / `cli.build_parser` dispatch.

- [ ] **Step 1: Unhide range flags in `pipelines/summary_native/cli.py:build_parser`**

Replace `help=argparse.SUPPRESS` on `--all`, `--authored-all`, `--source`, `--force` for `npc-publish` with concise help strings noting they apply to initial/local range builds (`--since`/`--until`, before remote destination designation) and that `--force` only overrides foreign/hand-edited targets (never verification or sign-off).

- [ ] **Step 2: Implement dispatch and one-way remote-destination latch in `pipelines/summary_native/cli.py:main`**

In `main()` when `args.command == "npc-publish"`:
- If `args.lineage_plan` or `args.plan`: delegate to `direct_publish(args, root)` (unchanged).
- Else if `args.since is not None or args.until is not None`:
  - If `args.preview_sha`: emit usage error (honoring `--json`) and return `2`.
  - If `args.since is None or args.until is None`: emit usage error (`"range publication requires both --since and --until"`, honoring `--json`) and return `2`.
  - Check `dest = root / DESTINATION_REL`: if `dest.is_symlink() or dest.exists()`: emit refusal (`"this campaign uses a designated remote publication branch (config/summary-native-publication.json); local range publication is disabled. Use delta review handoff, then npc-publish --plan ID --name NAME."`, honoring `--json`) and return `1`.
  - Fall through to normal config/registry/scan/`_after_scan` → `_npc_stage` → `_npc_publish`.
- Else (no `--plan`, no `--lineage-plan`, no `--since`/`--until`): delegate to `direct_publish(args, root)` (and in `direct_publish`, if `args.all_` or `args.authored_all` is set with no `--plan`, mention `--since N --until M` for initial/local range builds alongside `--plan ID --name NAME` for delta plans).

- [ ] **Step 3: Wire `"npc-publish"` into `reg_obj` loading, `_after_scan`, `_npc_stage`, and add `_npc_publish`**

- Add `"npc-publish"` to the `reg_obj` load list (`cli.py:427`) and `_after_scan` `_npc_stage` tuple (`cli.py:473`).
- In `_npc_stage`, dispatch `if args.command == "npc-publish": return _npc_publish(args, root, report, npc_range_dir, aliases, registry_npcs)`.
- Implement `_npc_publish(...)`:
  - If `report.blocking_count`: emit blocking validation refusal (to stderr, and JSON on stdout when `--json`), return `1`.
  - Call `npc_publish.publish(root, npc_range_dir, names=args.name or (), all_=args.all_, authored_all=args.authored_all, source=args.source, force=args.force, aliases=aliases, registry_npcs=registry_npcs)`.
  - Catch `npc_publish.PublishRefusal` → emit error (honoring `--json`), return `1`.
  - Compute `exit_code = 0 if all(r.published for r in results) else 2`.
  - If `args.json`: print one JSON object on stdout with `mode`, `range`, `published`, `published_count`, `refused_count`, `results`, `exit_code`.
  - Else: `for r in results: print(r.line())`.
  - Return `exit_code`.
- Ensure scan/config/registry errors in `main()` when `args.command == "npc-publish" and args.json` also emit clean JSON on stdout so stdout stays machine-readable.

- [ ] **Step 4: Run targeted test suites**

Run: `~/.venvs/main/bin/pytest tests/test_cli_npc_publish.py tests/test_summary_native_npc_publish.py tests/test_summary_native_npc_publish_custody.py tests/test_npc_dossiers_routes.py -v`
Expected: ALL PASS.

---

### Task 3: Update Operator Documentation & Run Broader Verification

**Files:**
- Modify: `docs/cli/npc_dossiers_howto.md:628-675`

**Interfaces:**
- Consumes: Finalized CLI flags, refusal messages, and handoff sequence from Task 2.
- Produces: Accurate operator documentation for Step 5 (`npc-publish`) and transferring authority to the shared Git remote.

- [ ] **Step 1: Update `docs/cli/npc_dossiers_howto.md` Step 5**

Document clearly:
1. Initial / full-build range publication (`summary_native npc-publish --since N --until M --all`, `--authored-all`, `--name`, optional `--json`) requires passing verification **and** a current exact-draft native GM sign-off (`review create` / `review cards decide --write` or `review npc sign`); `--force` only overrides foreign/hand-edited targets, never verification or sign-off.
2. Once the initial import is committed and pushed to the campaign's shared Git remote, transfer publication authority with `summary_native delta npc destination --remote <remote> --branch-ref <ref>` and commit `config/summary-native-publication.json`.
3. Once `config/summary-native-publication.json` is present, local range publication refuses so all subsequent updates go through the designated remote branch (`delta review handoff` → `npc-publish --plan ID --name NAME`).

- [ ] **Step 2: Run full NPC / delta publication regression test suite**

Run: `~/.venvs/main/bin/pytest tests/test_cli_npc_publish.py tests/test_summary_native_npc_publish.py tests/test_summary_native_npc_publish_custody.py tests/test_npc_dossiers_routes.py tests/test_npc_remote_publication.py tests/test_npc_publication_attempt.py tests/test_delta_npc_e2e.py -v`
Expected: ALL PASS with zero failures.

- [ ] **Step 3: Review `git diff` and present working tree to user (no early commit)**

Run: `git status` and `git diff --stat`
Confirm clean diff scoped strictly to `#724`, then report results and wait for user confirmation before committing.
