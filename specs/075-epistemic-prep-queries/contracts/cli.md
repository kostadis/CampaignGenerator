# CLI Contract: `summary_native epistemic query` (Slice 3, `#827`)

## Invocation & Flags

```bash
cg summary_native epistemic query \
  (--secret SECRET_ID | --actor NAME | --faction NAME | --matrix) \
  [--allow-unapproved] \
  [--campaign-dir DIR] \
  [--config PATH] \
  [--json]
```

### Options
- `--secret SECRET_ID`: query who knows, who was deceived about, and which factions/actors remain unaware of `SECRET_ID`.
- `--actor NAME`: query everything `NAME` (canonical actor name or alias, case-insensitive) knows, active vs. superseded deceptions held, life status, faction memberships, and unknown secrets.
- `--faction NAME`: query collective knowledge, member-by-member breakdown, and internal asymmetries for `NAME` (canonical faction name or alias, case-insensitive, including `"The Party"`).
- `--matrix`: render compact Markdown `Secret × Faction` and `Secret × Knowers/Deceptions` prep tables across all tracked secrets.
- `--allow-unapproved` (optional): evaluate all on-disk `docs/epistemic/chapters/ch*.json` chapters against current on-disk vocabulary in an ephemeral read-only Lean package even if unapproved candidates exist or locked files drifted; marks output `UNAPPROVED PREVIEW` (`verified: false`).
- Common workspace/output flags: `--campaign-dir DIR`, `--config PATH`, `--json`.

Exactly one of `--secret`, `--actor`, `--faction`, or `--matrix` MUST be supplied.

---

## Exit Codes

- `0`: Query succeeded (`verified: true` in default mode, or `verified: false` when `--allow-unapproved` was explicitly requested).
- `1`: Ledger integrity or approval gate refusal (default mode without `--allow-unapproved`), or Lean kernel runtime failure:
  - `EPISTEMIC_UNAPPROVED_CHAPTERS`: One or more unapproved `docs/epistemic/chapters/ch*.json` files exist on disk.
  - `EPISTEMIC_LOCK_TAMPERED` / `EPISTEMIC_LOCK_MISSING`: A locked file in `docs/epistemic/locks.json` was modified, deleted, or accompanied by stray files under `docs/epistemic/lean/`.
  - `EPISTEMIC_VIOLATION` / `EPISTEMIC_KERNEL_FAILED`: `lake build` proof verification failed.
- `2`: Usage, configuration, symlink, schema, or vocabulary refusal:
  - `EPISTEMIC_CONFIG_ERROR`: Zero or multiple query mode flags (`--secret` / `--actor` / `--faction` / `--matrix`), invalid `--campaign-dir` / `--config`, or missing `docs/entity_registry.yaml`.
  - `EPISTEMIC_NOT_INITIALIZED`: Ledger not initialized (`locks.json` missing in default mode, or `docs/epistemic/secrets.yaml` missing in `--allow-unapproved` mode).
  - `EPISTEMIC_VOCAB_UNKNOWN`: Target `--secret`, `--actor`, or `--faction` is not in the closed vocabulary (or an unapproved chapter references an unknown actor/secret).
  - `EPISTEMIC_SCHEMA_INVALID`: Malformed JSON/YAML in an unapproved chapter or config file.
  - `EPISTEMIC_SYMLINK_FORBIDDEN` / `EPISTEMIC_TOOLCHAIN_MISSING`.

---

## Human Output Shapes (when `--json` is omitted)

When `--allow-unapproved` is active, human output begins with:
```text
WARNING: UNAPPROVED / UNVERIFIED PREVIEW (--allow-unapproved)
  Evaluated chapters: [16, 17, 19, 20] (unapproved: [20])
  Lock/continuity notes: ...
```

### 1. `--secret <id>`
Displays secret ID, summary, direct-discovery rule, ledger status (`VERIFIED` through chapters `[...]`), **Knowers** (grouped by faction + unaffiliated, with provenance and `[DEAD]` markers), **Active Deceptions** (listeners still fooled, with speaker, chapter/scene, and verbatim cover story), **Superseded Deceptions** (if any), and **Faction Asymmetries & Unaware Rollup**.

### 2. `--actor <name>`
Displays canonical actor name, life status (`ALIVE` / `DEAD`), factions, **Known Secrets** (with provenance and summaries), **Active False Beliefs (Deceptions)**, **Superseded Deceptions** (if any), and **Unknown Secrets**.

### 3. `--faction <name>`
Displays canonical faction name, member roster (with `[DEAD]` tags), **Internal Faction Asymmetries** (each asymmetric secret detailing knowing members, actively deceived members + cover stories, and unaware members), **Uniformly Known Secrets (`M/M`)**, and **Completely Unknown Secrets (`0/M`)**.

### 4. `--matrix`
Renders two compact Markdown tables:
1. **`Secret × Faction` Matrix**: rows = tracked secrets, columns = tracked factions (`Name (M)`), cells = `ALL (M/M)`, `ASYM k/M (...)`, `LIE 0/M (!Actor)`, `0/M`, or `0/0`.
2. **`Secret × Knowers & Active Deceptions`**: rows = tracked secrets, columns = `Knowers | Active Deceptions | Unaware Factions`, ensuring unaffiliated actors and cover-story victims are visible at a glance.

---

## JSON Envelope (`--json`)

Standard `epistemic` JSON envelope (`{"ok": true|false, "code": "...", "message": "...", "data": {...}}`) where `data` includes:
- `mode`, `target`, `verified`, `allow_unapproved`, `approved_chapters`, `evaluated_chapters`, `unapproved_chapters`, `drift_warnings`, `violations`, `rendered` (the human/Markdown text), plus mode-specific structured arrays (`knowers`, `active_deceptions`, `superseded_deceptions`, `factions`, `unaware_actors` for `secret`; `known_secrets`, `active_deceptions`, `superseded_deceptions`, `unknown_secrets` for `actor`; `members`, `asymmetries`, `uniformly_known`, `unknown_secrets` for `faction`; `factions`, `secrets`, `faction_matrix`, `secret_rollups` for `matrix`).
