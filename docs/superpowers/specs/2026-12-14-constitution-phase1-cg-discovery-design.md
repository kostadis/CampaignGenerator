# Design: Constitution Phase 1 — Backend Seam Inventory & Principle XIV `cg` Command Discovery

**Date:** 2026-12-14  
**Issues:** Master [#760](https://github.com/kostadis/CampaignGenerator/issues/760) ([#761](https://github.com/kostadis/CampaignGenerator/issues/761), [#762](https://github.com/kostadis/CampaignGenerator/issues/762), [#763](https://github.com/kostadis/CampaignGenerator/issues/763), [#764](https://github.com/kostadis/CampaignGenerator/issues/764))  
**Constitution:** `.specify/memory/constitution.md` v2.1.0 (Principles V, XII, XIII, XIV)

## Intent & Why

The 2026-12-14 constitutional survey surfaced four small, mechanical defects on `main` right after landing `062-who-is-who-cli` (PR #759) and drafting Principle XIV (*Every CLI Command Is Discoverable Through `cg`*):

1. Five hardcoded inventory assertions in `tests/test_backend_seam_guardrails.py` are red on `main` because `pipelines/who_is_who/cli.py` legitimately increased the unified backend-seam count from 30→31 registrars (32→33 command surfaces).
2. `summary_pronouns` lacks an explicit `_DESCRIPTIONS` entry in `pipelines/cli.py`, and `tests/test_cg_cli.py` does not yet guard Principle XIV automatically.
3. Ten standalone `argparse` CLIs (`renumber_chapters.py`, `excerpt_misses.py`, and 8 of 10 `server/migrate_*.py` scripts) are invisible to `cg --help`, while five of the migrators are dead July 2026 `ui_state.yaml` / `backends.active` one-shots.
4. `scabard_sdk/test_scabard_api.py` is an unreferenced manual live-API smoke script sitting inside a production package.

Closing all four restores a green guardrail baseline and makes Principle XIV mechanically enforced.

## Goals, Non-Goals, and Anti-Goals

- **Goals:**
  - Restore green `tests/test_backend_seam_guardrails.py` for `who_is_who` (`#761`).
  - Give every registered `cg` command an explicit description and named group, enforced by `tests/test_cg_cli.py` (`#762`).
  - Retire the 5 dead July 2026 migrators, expose the 5 live migrators behind one `cg migrate <name>` hub (`migrate = "server.migrate_cli:main"`), and register `renumber_chapters` and `excerpt_misses` directly in `cg` (`#763`).
  - Remove `scabard_sdk/test_scabard_api.py` (`#764`).
  - Land alongside the v2.1.0 constitution amendment (Principle XIV).
- **Non-Goals:**
  - Phase 2 architectural items in `#765` (`connections.py` extraction, `sd_narrate.py` gate, `--aliases` removal, Principle XI 38-command UI triage).
  - Changing the internal behavior or flags of any kept migration script.
- **Anti-Goals:**
  - Leaving duplicate top-level `migrate_*` spellings alongside `cg migrate <name>` (violates Principles XII & XIII).
  - Keeping historical migrators around "just in case" after all active campaigns have migrated, or letting future unregistered CLIs slip past `tests/test_cg_cli.py`.

## Constraints

- `cg migrate` must dispatch lazily (importing only the chosen migration module), preserve `argv`, stdio, `cwd`, and exit code identically to `cg` (`pipelines/cli.py`).
- All runtime error messages and router subprocess calls pointing to the 5 kept migrators must update to the single canonical spelling (`cg migrate <name>` / `[console_script("migrate"), "<name>", ...]`), and existing tests asserting on those strings must stay green.
- `tests/test_no_ui_state.py`, `tests/test_session_editor_config_service.py`, and `tests/test_editor_service_integration.py` currently reference `server/migrate_common.py` (`UI_STATE_NAME`); removing `migrate_common.py` must clean up those test references cleanly.
- Work proceeds on a branch without committing until verified and approved.

## Approaches Considered

1. **Top-level `cg migrate_*` for all 10 migrators (Option 1):** Zero caller updates, but adds 8 historical commands to `cg --help` (88 total) including dead July 2026 `ui_state.yaml` scripts. Rejected to keep `cg --help` clean.
2. **Unified `cg migrate <name>` keeping all 10 migrators (Approach 2A):** Clean `cg --help`, preserves dead migrators indefinitely. Rejected because the 5 July 2026 `ui_state.yaml` / `backends.active` migrations have zero live runtime callers and every local campaign already uses the isolated `config/*.yaml` layout.
3. **Retire the 5 dead migrators, unify the 5 live ones under `cg migrate <name>` (Approach 2B — Chosen):** Removes dead single-user migration code (Principle XIII) and gives every live migration one discoverable spelling under `cg migrate`.

## Decided Design

1. **Backend-seam guardrails (`#761`):**
   - Update `tests/test_backend_seam_guardrails.py` expected registrar inventory (`30 → 31`, adding `pipelines/who_is_who/cli.py`) and total command surface counts (`32 → 33` across codex, claude-code effort/thinking, and agy assertions).
2. **`cg` discovery descriptions & Principle XIV guardrail (`#762`):**
   - Add explicit `_DESCRIPTIONS` entries in `pipelines/cli.py` for `summary_pronouns`, `renumber_chapters`, `excerpt_misses`, and `migrate`, removing the retired top-level `migrate_wiring` and `migrate_grounding_bundle` keys.
   - Add two guardrail tests in `tests/test_cg_cli.py`:
     - Every entry in `pyproject.toml` `[project.scripts]` (excluding `cg`) has an explicit `_DESCRIPTIONS` or `_SERVER_HELP` entry and resolves to a named `_GROUPS` section (never `"Other commands"`).
     - Every `.py` module under `pipelines/`, `session_doc/`, `entity_registry/`, `provenance/`, `server/`, `scabard_sdk/` with `if __name__ == "__main__"` or `ArgumentParser(` is registered in `[project.scripts]`, registered in `server.migrate_cli`, or in a tiny explicit internal-only allowlist (e.g., `server/main.py`, `pipelines/summary_native/claims/cli.py` subcommand, `pipelines/integrations/kanka/kanka_client.py` demo guard if present).
3. **Retire 5 dead migrators & ship `cg migrate <name>` (`#763`):**
   - **Delete** the 5 dead migrators, `server/migrate_common.py`, and their 5 test files:
     - `server/migrate_default_backend.py` + `tests/test_migrate_default_backend.py`
     - `server/migrate_platform_config.py` + `tests/test_migrate_platform_config.py`
     - `server/migrate_session_doc.py` + `tests/test_migrate_session_doc.py`
     - `server/migrate_ensemble_config.py` + `tests/test_migrate_ensemble_config.py`
     - `server/migrate_grounding_config.py` + `tests/test_migrate_grounding_config.py`
     - `server/migrate_common.py` (inlining `UI_STATE_NAME = "ui_state.yaml"` in the two session-editor tests and pruning retired paths from `tests/test_no_ui_state.py`).
   - **Create `server/migrate_cli.py`** registered as `migrate = "server.migrate_cli:main"` in `pyproject.toml` (replacing `migrate_wiring` and `migrate_grounding_bundle` top-level scripts). Lazy dispatch table for the 5 live migrations:
     - `grounding_bundle` → `server.migrate_grounding_bundle:main`
     - `wiring` → `server.migrate_wiring:main`
     - `npc_dossiers` → `server.migrate_npc_dossiers:main`
     - `players_config` → `server.migrate_players_config:main`
     - `narrate_genre` → `server.migrate_narrate_genre:main`
   - **Update callers & error strings** to `cg migrate <name>` / `[console_script("migrate"), "<name>", ...]`:
     - `server/routers/summary_native.py` (`grounding_bundle`), `server/routers/config_routes.py` (`wiring`), `server/routers/ensemble.py`, `campaignlib/grounding_bundle.py`, `campaignlib/wiring.py`, `campaignlib/npc.py`, `campaignlib/players_config.py`, `campaignlib/party_config.py`, `server/session_editor_config_shared.py`, `pipelines/summary_native/promotion/errors.py`, `pipelines/workspace/new_workspace.py`, and affected tests.
   - **Register direct CLIs** in `pyproject.toml` & `pipelines/cli.py` under `"Grounding"`:
     - `renumber_chapters = "pipelines.ensemble.renumber_chapters:main"`
     - `excerpt_misses = "pipelines.summary_native.excerpt_misses:main"`
4. **Remove stray smoke script (`#764`):**
   - Delete `scabard_sdk/test_scabard_api.py`.

## Left to the Builder

- Exact wording of one-line `_DESCRIPTIONS` strings and `cg migrate --help` output formatting.
- Exact allowlist entries for non-CLI helper modules (`server/main.py`, `pipelines/rlm/mempalace_client.py`, `pipelines/integrations/kanka/kanka_client.py`, `pipelines/summary_native/claims/cli.py`) in the new `tests/test_cg_cli.py` Principle XIV AST guard.
- Any test assertions in `tests/test_migrate_*.py`, `tests/test_grounding_promotion.py`, `tests/test_party_config.py`, `tests/test_players_config.py`, `tests/test_wiring*.py`, or `tests/test_chapter_identity.py` that assert on the old migration command strings.
