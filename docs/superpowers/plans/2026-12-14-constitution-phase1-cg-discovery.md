# Constitution Phase 1 — Backend Seam Inventory & Principle XIV `cg` Discovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore green backend-seam guardrails (`#761`), retire the 5 dead July 2026 migrators and unify the 5 live ones under `cg migrate <name>` (`#763`), register `renumber_chapters` and `excerpt_misses` in `cg` with explicit descriptions and a Principle XIV guardrail (`#762`), and delete the stray `scabard_sdk/test_scabard_api.py` smoke script (`#764`).

**Architecture:** One thin lazy dispatcher `server/migrate_cli.py` (`migrate = "server.migrate_cli:main"`) mirrors `pipelines/cli.py`'s lazy dispatch pattern for the 5 live migrations (`grounding_bundle`, `wiring`, `npc_dossiers`, `players_config`, `narrate_genre`) while deleting the 5 dead `ui_state.yaml`/`backends.active` migrators and `server/migrate_common.py`. Runtime callers, refusal messages, and tests switch to the single canonical `cg migrate <name>` / `[console_script("migrate"), "<name>", ...]` spelling, and `tests/test_cg_cli.py` adds AST + `pyproject.toml` guardrails enforcing Principle XIV.

**Tech Stack:** Python 3.12 (`argparse`, `importlib`, `tomllib`, `ast`), `pytest`, `pyproject.toml` console scripts.

**Spec:** `docs/superpowers/specs/2026-12-14-constitution-phase1-cg-discovery-design.md`

## Global Constraints

- `cg migrate` must dispatch lazily (importing only the chosen migration module) and preserve `sys.argv`, stdio streams, `cwd`, and return/exit code identically to `cg` (`pipelines/cli.py`).
- Every live migration has one canonical spelling (`cg migrate <name>` for humans; `[console_script("migrate"), "<name>", ...]` for router subprocesses); retire top-level `migrate_wiring` and `migrate_grounding_bundle` scripts from `pyproject.toml` and `pipelines/cli.py`.
- All 5 dead July 2026 migrators, `server/migrate_common.py`, and their 5 test files are deleted cleanly without breaking `tests/test_no_ui_state.py`, `tests/test_session_editor_config_service.py`, or `tests/test_editor_service_integration.py`.
- Work stays uncommitted on branch `docs/constitution-cg-discovery` until final user confirmation (no premature `git commit` unless explicitly requested during review).

## Review Focus

1. **Lazy import & `sys.argv` restoration in `cg migrate`:** Running `cg migrate --help` or `cg migrate <unknown>` must not import any `server.migrate_*` module; dispatching a child that raises `SystemExit` must still restore `sys.argv` (pinned in Task 3).
2. **`cg migrate <name> --help` forwarding:** `cg migrate wiring --help` must forward `--help` to `server.migrate_wiring:main` rather than showing `cg migrate`'s own help (pinned in Task 3).
3. **`test_no_ui_state.py` after deleting `migrate_common.py`:** Removing `server/migrate_common.py` must not leave dangling allowlist entries or break `test_session_editor_config_service.py` / `test_editor_service_integration.py` (pinned in Task 2).
4. **Principle XIV guardrail catching both missing descriptions AND unregistered CLIs:** Adding a script to `pyproject.toml` without `_DESCRIPTIONS`/`_SERVER_HELP` or adding an unregistered `ArgumentParser`/`__main__` file under `pipelines/` must fail `tests/test_cg_cli.py` (pinned in Task 5).
5. **Router subprocess parity after replacing `migrate_grounding_bundle` and `migrate_wiring`:** Both `server/routers/summary_native.py` and `server/routers/config_routes.py` must pass `[console_script("migrate"), "<subcommand>", ...]` and keep all route/parity tests green (pinned in Task 4).

---

### Task 1: Fix `tests/test_backend_seam_guardrails.py` Inventory for `who_is_who` (#761)

**Files:**
- Modify: `tests/test_backend_seam_guardrails.py:93-132, 345-360, 580-635, 1005-1105`

**Interfaces:**
- Consumes: `pipelines/who_is_who/cli.py`, `server/routers/who_is_who.py`, `frontend/src/views/npcs/WhoIsWho.vue`
- Produces: Green `tests/test_backend_seam_guardrails.py` at 31 registrars / 33 command surfaces

- [ ] **Step 1: Confirm the 5 current failures on branch**

Run: `pytest tests/test_backend_seam_guardrails.py -q`
Expected: FAIL with 5 failures (`assert 31 == 30`, `assert 33 == 32`).

- [ ] **Step 2: Update expected inventory and UI reachability in `tests/test_backend_seam_guardrails.py`**

1. Add `"pipelines/who_is_who/cli.py"` to `EXPECTED_REGISTRAR_FILES`.
2. Add `"who_is_who"` entry to `_UI_REACHABILITY`:
   ```python
   "who_is_who": _UIReachability(
       "direct",
       ("server/routers/who_is_who.py",),
       ("frontend/src/views/npcs/WhoIsWho.vue",),
       ("/api/who-is-who", "Who Is Who"),
   ),
   ```
3. Update inventory count assertions from `30` → `31` (`len(registrars)`) and `32` → `33` (`_command_count`, `len(_inventory_command_names())`, and the 4 effort/thinking tests: `test_all_32_*` → `test_all_33_*` or updated count assertions).

- [ ] **Step 3: Verify guardrail suite passes**

Run: `pytest tests/test_backend_seam_guardrails.py -q`
Expected: PASS (0 failures).

---

### Task 2: Retire 5 Dead July 2026 Migrators and `server/migrate_common.py` (#763 part 1)

**Files:**
- Delete: `server/migrate_default_backend.py`, `server/migrate_platform_config.py`, `server/migrate_session_doc.py`, `server/migrate_ensemble_config.py`, `server/migrate_grounding_config.py`, `server/migrate_common.py`
- Delete: `tests/test_migrate_default_backend.py`, `tests/test_migrate_platform_config.py`, `tests/test_migrate_session_doc.py`, `tests/test_migrate_ensemble_config.py`, `tests/test_migrate_grounding_config.py`
- Modify: `tests/test_no_ui_state.py:30-42`, `tests/test_session_editor_config_service.py:25-35`, `tests/test_editor_service_integration.py:40-52`

**Interfaces:**
- Produces: Zero dead `ui_state.yaml`/`backends.active` migrators; `tests/test_no_ui_state.py` allowlist reduced to `{"tests/test_no_ui_state.py"}`.

- [ ] **Step 1: Replace `server.migrate_common.UI_STATE_NAME` imports in the 2 session-editor tests**

In `tests/test_session_editor_config_service.py` and `tests/test_editor_service_integration.py`, replace `from server.migrate_common import UI_STATE_NAME` with `UI_STATE_NAME = "ui_state.yaml"`.

- [ ] **Step 2: Prune deleted migrators from `_ALLOWED` in `tests/test_no_ui_state.py`**

Reduce `_ALLOWED` in `tests/test_no_ui_state.py` to `{"tests/test_no_ui_state.py"}` and update the module docstring note accordingly.

- [ ] **Step 3: Delete the 6 dead migrator modules and 5 dead migrator test files**

Delete the 11 files listed above via `git rm` (or filesystem delete in working tree).

- [ ] **Step 4: Run affected test suites to verify clean retirement**

Run: `pytest tests/test_no_ui_state.py tests/test_session_editor_config_service.py tests/test_editor_service_integration.py tests/test_layering.py -q`
Expected: PASS (0 failures, 0 import errors).

---

### Task 3: Implement `server/migrate_cli.py` (`cg migrate <name>`) with TDD (#763 part 2)

**Files:**
- Create: `server/migrate_cli.py`
- Create: `tests/test_migrate_cli.py`

**Interfaces:**
- Produces:
  - `MIGRATIONS: dict[str, tuple[str, str]]` mapping each of the 5 names (`grounding_bundle`, `narrate_genre`, `npc_dossiers`, `players_config`, `wiring`) to `(module_path, one_line_description)`
  - `main(argv: Sequence[str] | None = None) -> int` in `server/migrate_cli.py`

- [ ] **Step 1: Write failing unit tests in `tests/test_migrate_cli.py`**

Test all of:
- `test_help_lists_all_5_live_migrations_without_importing_children`: `main([])` and `main(["--help"])` return `0`, print all 5 names (`grounding_bundle`, `narrate_genre`, `npc_dossiers`, `players_config`, `wiring`) with descriptions, and do not import any target module.
- `test_forwards_args_including_help_and_preserves_argv_on_return_and_exit`: `main(["wiring", "--help"])` forwards `["--help"]` to the child's `main()` (not `migrate_cli`'s own help), sets `sys.argv = ["cg migrate wiring", "--help"]`, returns child's exit code, and restores original `sys.argv` even when child raises `SystemExit(2)`.
- `test_unknown_migration_refuses_nonzero_with_hint`: `main(["unknown"])` returns `2` and prints available migrations / `cg migrate --help` to stderr without importing any child.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_migrate_cli.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'server.migrate_cli'`).

- [ ] **Step 3: Implement `server/migrate_cli.py`**

Define `MIGRATIONS` with the 5 live migrations (`grounding_bundle`, `narrate_genre`, `npc_dossiers`, `players_config`, `wiring`), implement `_show_index()`, and implement `main(argv: Sequence[str] | None = None) -> int` using `importlib.import_module(module_path)` lazily only after validating the subcommand name, saving/restoring `sys.argv` in a `try/finally` block, and invoking `mod.main()` (handling `int | None` return values).

- [ ] **Step 4: Verify `tests/test_migrate_cli.py` passes**

Run: `pytest tests/test_migrate_cli.py -v`
Expected: PASS (all tests green).

---

### Task 4: Switch Live Migration Callers & Refusal Messages to `cg migrate <name>` (#763 part 3)

**Files:**
- Modify: `pyproject.toml:30-40` (replace `migrate_wiring` and `migrate_grounding_bundle` with `migrate = "server.migrate_cli:main"`)
- Modify: `server/routers/summary_native.py:440-455` (`[console_script("migrate"), "grounding_bundle", ...]`)
- Modify: `server/routers/config_routes.py:50-65` (`[console_script("migrate"), "wiring", ...]`)
- Modify: `server/routers/ensemble.py:740-750` (hint string → `cg migrate grounding_bundle`)
- Modify: `campaignlib/grounding_bundle.py:170-180` (`cg migrate grounding_bundle --recover`)
- Modify: `campaignlib/wiring.py:45-55` (`cg migrate wiring --source-checkout ...`)
- Modify: `campaignlib/npc.py:12-20` (`MIGRATE_COMMAND = "cg migrate npc_dossiers --campaign-dir DIR"`)
- Modify: `campaignlib/party_config.py:164-175` (`cg migrate players_config`)
- Modify: `campaignlib/players_config.py:400-425` (`cg migrate players_config --campaign-dir DIR`)
- Modify: `server/session_editor_config_shared.py:318-326` (`cg migrate narrate_genre --campaign-dir <DIR>`)
- Modify: `server/migrate_grounding_bundle.py:884-920` (`prog="cg migrate grounding_bundle"` and preview hint)
- Modify: `server/migrate_npc_dossiers.py:468-475` (`prog="cg migrate npc_dossiers"`)
- Modify: `pipelines/summary_native/promotion/errors.py:20-45` (`MIGRATION_COMMAND = "cg migrate grounding_bundle --campaign-dir {campaign} --dry-run --json"`)
- Modify: `pipelines/workspace/new_workspace.py:160-175` (`cg migrate grounding_bundle ...`)
- Modify affected tests asserting exact command strings: `tests/test_wiring_migration_route.py`, `tests/test_summary_native_promotion_parity.py`, `tests/test_summary_native_promotion_routes.py`, `tests/test_summary_native_findings_548_bundle.py`, `tests/test_summary_native_findings_548_promotion.py`, `tests/test_planning.py`, `tests/test_no_loose_dossier_reads.py`, `tests/test_cli_dossier_layout_refusal.py` (plus any `test_migrate_*.py` / `test_party_config.py` / `test_players_config.py` assertions discovered on run).

**Interfaces:**
- Consumes: `server/migrate_cli.py:main` registered as `migrate` in `pyproject.toml`
- Produces: Single canonical `cg migrate <name>` spelling across all routers, refusal messages, and tests

- [ ] **Step 1: Update `pyproject.toml`, routers, runtime refusal strings, and migration `prog` values**

Apply the exact replacements listed in **Files** above so no runtime caller references `migrate_grounding_bundle`, `migrate_wiring`, or `python -m server.migrate_*`.

- [ ] **Step 2: Update command-string assertions in the affected test files**

Update the listed test files to expect `[console_script("migrate"), "<name>", ...]` and `cg migrate <name>`.

- [ ] **Step 3: Run all migration, router, and refusal test suites**

Run:
```bash
pytest \
  tests/test_migrate_*.py \
  tests/test_wiring*.py \
  tests/test_summary_native_promotion_parity.py \
  tests/test_summary_native_promotion_routes.py \
  tests/test_summary_native_findings_548_bundle.py \
  tests/test_summary_native_findings_548_promotion.py \
  tests/test_planning.py \
  tests/test_no_loose_dossier_reads.py \
  tests/test_cli_dossier_layout_refusal.py \
  tests/test_party_config.py \
  tests/test_players_config.py \
  tests/test_session_editor_config_service.py \
  -q
```
Expected: PASS (0 failures).

---

### Task 5: Register `renumber_chapters` & `excerpt_misses`, Add `summary_pronouns` Description, Add Principle XIV Guardrails, and Delete `scabard_sdk/test_scabard_api.py` (#762, #763 part 4, #764)

**Files:**
- Modify: `pyproject.toml:30-112` (add `renumber_chapters = "pipelines.ensemble.renumber_chapters:main"` and `excerpt_misses = "pipelines.summary_native.excerpt_misses:main"`)
- Modify: `pipelines/cli.py:35-115` (remove `migrate_grounding_bundle` & `migrate_wiring`; add explicit `_DESCRIPTIONS` for `migrate`, `summary_pronouns`, `renumber_chapters`, `excerpt_misses`)
- Modify: `pipelines/summary_native/excerpt_misses.py:135-138` (`prog="cg excerpt_misses"`)
- Delete: `scabard_sdk/test_scabard_api.py`
- Modify: `tests/test_cg_cli.py` (add Principle XIV guardrail tests)

**Interfaces:**
- Consumes: `pyproject.toml` `[project.scripts]`, `pipelines/cli.py` (`_DESCRIPTIONS`, `_SERVER_HELP`, `_GROUPS`), `server/migrate_cli.py` (`MIGRATIONS`)
- Produces: Mechanical Principle XIV enforcement in `tests/test_cg_cli.py`

- [ ] **Step 1: Write failing Principle XIV guardrail tests in `tests/test_cg_cli.py`**

Add two tests reading `pyproject.toml` directly from `REPO_ROOT`:
1. `test_every_registered_script_has_explicit_description_and_named_group`: For every `(name, target)` in `[project.scripts]` (excluding `cg`), assert `name in cli._DESCRIPTIONS or name in cli._SERVER_HELP` AND `cli._group(Entry(name, module=target.partition(":")[0])) != "Other commands"`.
2. `test_every_standalone_cli_module_is_registered_in_cg_or_migrate`: Walk `pipelines/`, `session_doc/`, `entity_registry/`, `provenance/`, `server/`, `scabard_sdk/`; for every `.py` containing `if __name__ == "__main__"` or `ArgumentParser(`, assert its module path is in `[project.scripts]` targets, `server.migrate_cli.MIGRATIONS` targets, or an explicit small `_NON_CLI_ALLOWLIST` (`server.main`, `pipelines.summary_native.claims.cli`, `pipelines.rlm.mempalace_client`, `pipelines.integrations.kanka.kanka_client`).

- [ ] **Step 2: Run `tests/test_cg_cli.py` to verify the new tests fail before fixes**

Run: `pytest tests/test_cg_cli.py -v`
Expected: FAIL naming `summary_pronouns`, `renumber_chapters`, `excerpt_misses`, and `scabard_sdk.test_scabard_api`.

- [ ] **Step 3: Apply the registrations, descriptions, and smoke-script deletion**

1. Add `renumber_chapters` and `excerpt_misses` to `pyproject.toml` `[project.scripts]`.
2. Update `pipelines/cli.py` `_DESCRIPTIONS` (add `migrate`, `summary_pronouns`, `renumber_chapters`, `excerpt_misses`; remove `migrate_wiring`, `migrate_grounding_bundle`).
3. Update `pipelines/summary_native/excerpt_misses.py` `prog="cg excerpt_misses"`.
4. Delete `scabard_sdk/test_scabard_api.py`.

- [ ] **Step 4: Run full constitutional guardrail verification**

Run:
```bash
pytest \
  tests/test_cg_cli.py \
  tests/test_migrate_cli.py \
  tests/test_backend_seam_guardrails.py \
  tests/test_retrieve_render_isolation.py \
  tests/test_layering.py \
  tests/test_no_ui_state.py \
  tests/test_summary_native_no_llm.py \
  tests/test_summary_native_excerpt_misses.py \
  tests/test_chapter_identity.py \
  -q
```
Expected: PASS (0 failures across all constitutional guardrail suites and affected CLI tests).
