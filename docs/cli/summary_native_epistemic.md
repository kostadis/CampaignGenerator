# Epistemic continuity ledger — how-to

**Command:** `cg summary_native epistemic {init,extract,approve,check,query}` · **Code:** `pipelines/summary_native/epistemic/` · **Specs:** `073`–`075` (`#824`: `#825`–`#827`)

This page is task-oriented: "I want to track who knows which secret, catch continuity contradictions before they become canon, and run session-prep asymmetry queries — what do I type?" Everything below was checked directly against the code in `pipelines/summary_native/epistemic/`.

---

## What this is, and what it deliberately is not

`summary_native epistemic` is an **advisory, closed-schema "Who Knows What?" continuity ledger** verified by the Lean 4 proof kernel (`leanprover/lean4:v4.37.1` / `lake 5.0.0`).

It tracks **four things** across reviewed session summaries:

1. **Mortality (`alive` / `dead`)** — irreversible once an actor dies (`died`).
2. **True knowledge (`knows`) with provenance** — how and when an actor learned a tracked plot secret (`initial`, `discovered` direct evidence, `revealed` by a living knower, or `speakWithDead` on a dead knower).
3. **Cover-story lies (`deceived`)** — verbatim false claims fed to a listener about a secret, automatically classified during queries as **active** (listener still does not know the truth) vs. **superseded** (listener later learned the real secret).
4. **Internal faction asymmetries** — where some members of a faction (`"The Party"` or any campaign faction) know a secret, hold an active cover story, or remain unaware while peers know.

It is deliberately **not**:

- **A world simulator.** It does not track spatial movement, HP/damage, spell slots, or inventory loot. A typical chapter emits `0` to `12` pure epistemic/mortality transitions.
- **Coupled to grounding promotion or NPC publication.** All state lives exclusively under `<campaign-dir>/docs/epistemic/`. Nothing in `promotion/`, `review/`, or `delta/` reads or depends on it.
- **A silent auto-updater.** `extract` is the *only* subcommand that ever calls a model, and it writes an **unlocked** candidate (`docs/epistemic/chapters/chNNN.json`) plus a human review sheet. Nothing becomes verified canon until you review it and run `approve`, and `query` refuses unapproved draft chapters or tampered locks by default.
- **A Web UI surface.** Under the recorded Principle XI 1-week live-trial exemption (`#824`), this command family is CLI-only.

---

## Prerequisites

- **Lean 4 toolchain (`v4.37.1` / Lake `5.0.0`)** installed via `elan` (`~/.elan/bin/lake` or on `PATH`, overridable via `EPISTEMIC_LAKE_BIN`).
- A campaign directory with `docs/entity_registry.yaml` (plus optional `config/party.yaml`, `config/planning.yaml`, and `config/config.yaml`).

---

## Workspace layout (`docs/epistemic/`)

Every file created by the epistemic ledger lives inside `<campaign-dir>/docs/epistemic/`:

```text
<campaign-dir>/docs/epistemic/
├── secrets.yaml                        # GM-curated tracked secrets & faction_members (locked)
├── vocab.json                          # Closed Actor/Faction/Secret manifest (locked)
├── locks.json                          # SHA-256 tamper-evident manifest + approved_chapters
├── chapters/
│   └── ch020.json                      # Per-chapter epistemic event records (locked after approve)
├── runs/
│   └── ch020-20261231T060000Z-a1b2c3d4/
│       ├── system_prompt.txt           # Exact system prompt sent (or dumped) by `extract`
│       ├── user_prompt.txt             # Verified pre-chapter state + vocab + summary prompt
│       ├── raw_response.txt            # Verbatim raw model output (when model was called)
│       └── run.json                    # Structured extraction run metadata
└── lean/
    ├── .gitignore                      # Ignores `.lake/`
    ├── lean-toolchain                  # Pinned `leanprover/lean4:v4.37.1` (locked)
    ├── lakefile.toml                   # Zero-external-package Lake manifest (locked)
    ├── lake-manifest.json              # Verified `packages: []`
    ├── Epistemic.lean                  # Root target importing Schema, Rules, Metatheory, History (locked)
    └── Epistemic/
        ├── Schema.lean                 # Generated inductive Actor, Faction, Secret & tables (locked)
        ├── Rules.lean                  # Transition kernel (`step`, `runHistory`, `collectViolations`) (locked)
        ├── Metatheory.lean             # 5 machine-checked universal safety theorems, 0 sorrys (locked)
        ├── History.lean                # `allApprovedEvents` + `theorem history_consistent` (locked)
        └── Chapters/
            └── Ch020.lean              # Transpiled Lean chapter events (locked after approve)
```

---

## Step-by-step operator workflow

### 1. Initialize the ledger (`epistemic init`)

```bash
cg summary_native epistemic init --campaign-dir ~/phandalin/Phandalin
```

On first run, `init`:
- Scaffolds `docs/epistemic/secrets.yaml` if you have not written one yet (`secrets: []`, `faction_members: {}`).
- Builds the closed `Actor` table (`npc` and `deity` entities from `docs/entity_registry.yaml` plus PCs from `config/party.yaml`) and `Faction` table (built-in `"The Party"` auto-populated from `config/party.yaml`, plus `faction` entities from `docs/entity_registry.yaml` and `config/planning.yaml`).
- Renders `vocab.json` and `Epistemic/Schema.lean`, compiles all 5 universal safety metatheorems in `Metatheory.lean` via `lake build`, and writes SHA-256 digests to `docs/epistemic/locks.json`.

### 2. Author `docs/epistemic/secrets.yaml` and sync (`epistemic init --sync`)

Edit `<campaign-dir>/docs/epistemic/secrets.yaml` to declare the high-signal intrigue secrets you want tracked and (optionally) map NPCs to factions under `faction_members`:

```yaml
version: 1
secrets:
  - id: temple_funded_by_kaella_blood_money
    summary: Sister Kaella secretly financed the shrine rebuild using the Carver's extortion silver.
    allow_direct_discovery: true
    initial_knowers:
      - Sister Kaella
      - The Carver
    tags: [shrine, intrigue]

  - id: carver_true_identity
    summary: The Carver's true civilian identity behind the mask.
    allow_direct_discovery: false
    initial_knowers:
      - The Carver
      - Sister Kaella

faction_members:
  "Carver's Gang":
    - The Carver
    - Borg the Hammer
    - Skippy
```

Field rules enforced by `vocab.py`:
- `id` must be snake_case ASCII matching `^[a-z][a-z0-9_]*$`.
- `allow_direct_discovery: false` means **no actor can ever learn this secret via `discovered`**; the Lean 4 kernel (`Metatheorem 5`) proves any new knower must acquire it through a valid `revealed` or `speakWithDead` causal chain from an existing knower.
- Every name in `initial_knowers` and `faction_members` resolves case-insensitively against canonical names and aliases in `entity_registry.yaml` / `party.yaml` (`"The Party"` automatically includes all PCs from `config/party.yaml`; listing extra allies under `"The Party"` appends them without duplicates).

Whenever you edit `secrets.yaml` — or add new NPCs/aliases/factions to `docs/entity_registry.yaml`, `config/party.yaml`, or `config/planning.yaml` — refresh the closed vocabulary and re-verify all locked chapters:

```bash
cg summary_native epistemic init --sync --campaign-dir ~/phandalin/Phandalin
```

`init --sync` refuses if an edit would delete a secret or actor still referenced by an approved chapter, or if an alias change would retroactively alter canonical attribution in locked history.

### 3. Extract candidate events from a reviewed chapter (`epistemic extract`)

`extract` evaluates the verified pre-chapter epistemic state over locked chapters `< N` via Lean `#eval`, pairs it with the closed vocabulary and `<campaign-dir>/docs/summaries/NNN-*.md`, calls your chosen model backend through `campaignlib`, validates closed-vocabulary conformance, checks Lean 4 continuity rules without dirtying `docs/epistemic/lean/`, saves an **unlocked** candidate `docs/epistemic/chapters/chNNN.json`, and prints a compact GM review sheet.

#### Local DGX Spark (`--backend dgx`)

```bash
# Uses DGX_ENDPOINT / DGX_MODEL from environment or wiring config when omitted,
# or pass explicit --endpoint and --model:
cg summary_native epistemic extract \
  --campaign-dir ~/phandalin/Phandalin \
  --chapter 20 \
  --backend dgx \
  --endpoint http://spark1:8000/v1 \
  --model Qwen/Qwen3-235B-A22B-Instruct-2507-FP8
```

#### Cloud API & CLI subscription backends

```bash
# Claude API (add --batch for 50%-cost Anthropic Message Batches)
cg summary_native epistemic extract \
  --campaign-dir ~/phandalin/Phandalin \
  --chapter 20 \
  --backend anthropic \
  --model claude-sonnet-4-6

# OpenRouter
cg summary_native epistemic extract \
  --campaign-dir ~/phandalin/Phandalin \
  --chapter 20 \
  --backend openrouter \
  --model deepseek/deepseek-v3.2

# Local CLI subscription harnesses (claude-code, codex-cli, agy)
cg summary_native epistemic extract \
  --campaign-dir ~/phandalin/Phandalin \
  --chapter 20 \
  --backend claude-code \
  --claude-code-effort high
```

#### Offline prompt inspection (`--dump-only`)

To inspect the exact verified pre-chapter state and prompts under `docs/epistemic/runs/<run_id>/` with **zero model calls** and **zero writes to `docs/epistemic/chapters/`**:

```bash
cg summary_native epistemic extract \
  --campaign-dir ~/phandalin/Phandalin \
  --chapter 20 \
  --dump-only
```

Other useful `extract` flags:
- `--summary PATH` — explicit summary markdown file (use when multiple files match chapter `N`).
- `--summaries-dir DIR` — custom summaries directory (default: `<campaign-dir>/docs/summaries`).
- `--force` — overwrite an existing **unlocked** `docs/epistemic/chapters/chNNN.json` (locked chapters are immutable and always refused).
- `--max-tokens TOKENS` — maximum model output tokens (default: `4096`).

### 4. Human checkpoint: review candidate events & `proposed_secrets`, then lock (`epistemic approve`)

Read the printed review sheet (and inspect/edit `docs/epistemic/chapters/ch020.json` if you want to add, trim, or refine an event):

- **If `extract` reported `Proposed New Secrets` that matter in this chapter:**
  1. Copy the secret(s) you want to ratify into `docs/epistemic/secrets.yaml`.
  2. Run `cg summary_native epistemic init --sync --campaign-dir <dir>`.
  3. Re-run `cg summary_native epistemic extract --chapter 20 --force ...` (or edit `ch020.json` directly).
- **If `extract` reported Lean 4 continuity violations (exit `1`):**
  - Every violation cites the exact `[chNNN scene]` (for example `speakerDoesNotKnow`, `directDiscoveryForbidden`, `deadCannotAct`, `alreadyDead`, `notDeadForSpeakWithDead`). Either fix the misextracted candidate event in `docs/epistemic/chapters/ch020.json` or investigate a genuine continuity bug in the chapter summary!
- **Preview how the candidate changes campaign knowledge before locking (optional):**
  ```bash
  cg summary_native epistemic query \
    --campaign-dir ~/phandalin/Phandalin \
    --faction "The Party" \
    --allow-unapproved
  ```

Once satisfied, formally verify `history_consistent` in Lean 4 and pin the chapter's SHA-256 locks:

```bash
cg summary_native epistemic approve \
  --campaign-dir ~/phandalin/Phandalin \
  --chapter 20
```

You can also validate and import an external hand-authored JSON file into `docs/epistemic/chapters/ch020.json` via `--file PATH`. If Lean proof verification fails, `approve` rolls back all changes cleanly so the ledger stays verified.

### 5. Re-verify ledger integrity at any time (`epistemic check`)

```bash
cg summary_native epistemic check --campaign-dir ~/phandalin/Phandalin
```

`check` verifies every SHA-256 digest in `docs/epistemic/locks.json`, rejects any stray unlocked files or symlinks under `docs/epistemic/lean/`, checks byte-for-byte projection fidelity (`vocab.json` ↔ `Schema.lean`, `chNNN.json` ↔ `ChNNN.lean`, `History.lean`), and runs `lake build Epistemic`.

---

## Running session-prep queries (`epistemic query`)

`epistemic query` is **100% deterministic, offline, and read-only** — it makes zero model calls and never modifies any tracked or locked campaign files (default verified queries reuse Lake's gitignored `docs/epistemic/lean/.lake/` build cache like `epistemic check`, while `--allow-unapproved` compiles and evaluates inside an ephemeral `$TMPDIR` Lean package without touching `docs/epistemic/` or `.lake/`).

Per Principle X, you must select **exactly one** query mode flag (`--secret`, `--actor`, `--faction`, or `--matrix`):

### 1. Query one secret (`--secret SECRET_ID`)

```bash
cg summary_native epistemic query \
  --campaign-dir ~/phandalin/Phandalin \
  --secret temple_funded_by_kaella_blood_money
```

Reports:
- Secret summary, direct-discovery rule (`allowed` vs. `forbidden`), and ledger verification status.
- **Knowers** grouped by faction plus unaffiliated knowers, with exact acquisition provenance (`initial`, `ch020 020.02, direct discovery`, `ch020 020.03, revealed by Valphine Sotorra`, `ch021 021.04, speakWithDead on Skippy`) and `[DEAD]` markers.
- **Active Deceptions** — listeners who were fed a cover story and *still do not know the truth*, showing speaker, `[chNNN scene]`, and verbatim claim.
- **Superseded Deceptions** — historical lies where the listener subsequently learned the truth (with provenance of how they learned it, so you never roleplay them as still fooled).
- **Faction Asymmetries & Unaware Rollup** across all registered factions and unaffiliated actors.

### 2. Query one character (`--actor NAME`)

```bash
cg summary_native epistemic query \
  --campaign-dir ~/phandalin/Phandalin \
  --actor Vukradin
```

Resolves canonical names and declared aliases case-insensitively (e.g. `"Kaella"` → `"Sister Kaella"`, `"Big Al"` → `'Alfonse "Big Al" Kalazorn'`). Reports life status (`ALIVE` / `DEAD [DEAD]`), faction memberships, **Known Secrets** (with provenance), **Active False Beliefs / Deceptions**, **Superseded Deceptions**, and **Unknown Secrets**.

### 3. Query one faction & internal asymmetries (`--faction NAME`)

```bash
cg summary_native epistemic query \
  --campaign-dir ~/phandalin/Phandalin \
  --faction "The Party"
```

Resolves `"The Party"` or any canonical faction name/alias case-insensitively. Reports:
- Full member roster with `[DEAD]` markers (or an explicit `0/0` empty state when no members are mapped).
- **Internal Faction Asymmetries** — secrets where `0 < knowers < total_members` **or** where any member holds an active false cover story (even `0/M` truth knowers with `1` deceived member!), listing knowing members, active cover stories, and unaware peers side by side.
- **Uniformly Known Secrets (`M/M`)** and **Completely Unknown Secrets (`0/M`)**.

### 4. Render the full campaign prep matrix (`--matrix`)

```bash
cg summary_native epistemic query \
  --campaign-dir ~/phandalin/Phandalin \
  --matrix
```

Prints two compact Markdown tables ready to paste into session prep notes:
1. **`Secret × Faction Matrix`** — cells show `ALL (M/M)`, `ASYM k/M (+Knower, !Deceived)`, `LIE 0/M (!Deceived)`, `0/M`, or `0/0`.
2. **`Secret × Knowers & Active Deceptions`** — lists all knowers (highlighting `[unaffiliated]` and `[DEAD]` actors), active cover-story victims, and unaware factions per secret.

### Default verified gate vs. `--allow-unapproved` preview

- **Default (strict verified canon):** Refuses with exit `1` (`EPISTEMIC_UNAPPROVED_CHAPTERS`) if any unlocked `docs/epistemic/chapters/chNNN.json` draft sits on disk, or (`EPISTEMIC_LOCK_TAMPERED` / `EPISTEMIC_LOCK_MISSING`) if `secrets.yaml` or any locked file was modified after `init`/`approve`, then runs full lock + `lake build` verification (reusing `docs/epistemic/lean/.lake/` without modifying any tracked or locked campaign files). You can never accidentally read stale answers or mistake an unapproved extraction draft for locked canon.
- **`--allow-unapproved` (ephemeral read-only preview):** Rebuilds the live vocabulary in memory from `entity_registry.yaml` + `party.yaml` + `planning.yaml` + `secrets.yaml`, validates all `docs/epistemic/chapters/chNNN.json` files on disk, evaluates them inside an ephemeral `$TMPDIR` Lean package (without touching `docs/epistemic/` or `.lake/`), stamps output with `WARNING: UNAPPROVED / UNVERIFIED PREVIEW` (`"verified": false` in `--json`), and lists any lock-drift warnings and non-short-circuited continuity violations alongside the query view. Symlinks, malformed JSON/YAML, and out-of-vocabulary actors/secrets are still refused with exit `2`.

### Machine-readable JSON output (`--json`)

Every subcommand (`init`, `extract`, `approve`, `check`, `query`) supports `--json`, emitting a single sorted-key JSON envelope on `stdout`:

```json
{
  "code": "OK",
  "data": { "...": "..." },
  "message": "...",
  "ok": true
}
```

---

## Chapter JSON schema reference (`docs/epistemic/chapters/chNNN.json`)

```json
{
  "version": 1,
  "chapter": 20,
  "events": [
    {"scene": "020.01", "kind": "discovered", "actor": "Soma", "secret": "temple_funded_by_kaella_blood_money"},
    {"scene": "020.02", "kind": "revealed", "speaker": "Soma", "listener": "Vukradin", "secret": "temple_funded_by_kaella_blood_money"},
    {"scene": "020.03", "kind": "deceived", "speaker": "Sister Kaella", "listener": "Brewbarry", "secret": "carver_true_identity", "claim": "The Carver perished in Neverwinter ten winters ago."},
    {"scene": "020.04", "kind": "died", "actor": "Skippy"},
    {"scene": "020.05", "kind": "speakWithDead", "caster": "Soma", "corpse": "Skippy", "secret": "carver_true_identity"}
  ],
  "proposed_secrets": []
}
```

---

## Exit codes and error codes

| Exit | Error Code | When it happens |
|---|---|---|
| `0` | `OK` | Command succeeded (`check`/`approve`/`query` verified clean, `extract` had 0 violations or `--dump-only`, or `query --allow-unapproved` preview succeeded). |
| `1` | `EPISTEMIC_VIOLATION` | Lean 4 kernel caught one or more continuity rule violations (`deadCannotAct`, `alreadyDead`, `notDeadForSpeakWithDead`, `directDiscoveryForbidden`, `speakerDoesNotKnow`). |
| `1` | `EPISTEMIC_UNAPPROVED_CHAPTERS` | Default `epistemic query` found unapproved `chNNN.json` draft(s) or unexpected files in `docs/epistemic/chapters/`. Approve first or pass `--allow-unapproved`. |
| `1` | `EPISTEMIC_LOCK_TAMPERED` | A locked file in `docs/epistemic/locks.json` was edited, a projection drifted, an unlocked file appeared under `docs/epistemic/lean/`, or a symlink was detected inside `docs/epistemic/` during `verify_locks` (`check`, `approve`, `init --sync`, `extract` pre-flight). |
| `1` | `EPISTEMIC_LOCK_MISSING` | A file listed in `docs/epistemic/locks.json` is missing on disk. |
| `1` | `EPISTEMIC_KERNEL_FAILED` | `lake build` or Lean `#eval` failed, timed out, or encountered a forbidden bypass token (`sorry`, `admit`, `axiom`, `unsafe`, `extern`, `implemented_by`). |
| `2` | `EPISTEMIC_CONFIG_ERROR` | Missing/mismatched `--campaign-dir` or `--config` (including symlinks on `--campaign-dir`, `--config`, or `init` paths), missing `docs/entity_registry.yaml`, zero or multiple `query` mode flags, or incompatible `--backend`/`--model`/`--batch`. |
| `2` | `EPISTEMIC_NOT_INITIALIZED` | Ledger not initialized (`docs/epistemic/locks.json` missing, or `docs/epistemic/secrets.yaml` missing under `query --allow-unapproved`). |
| `2` | `EPISTEMIC_ALREADY_INITIALIZED` | `epistemic init` called without `--sync` when `docs/epistemic/locks.json` already exists. |
| `2` | `EPISTEMIC_TOOLCHAIN_MISSING` | Lean 4 `lake` binary not found via `EPISTEMIC_LAKE_BIN`, `PATH`, or `~/.elan/bin/lake`. |
| `2` | `EPISTEMIC_SYMLINK_FORBIDDEN` | Symlink detected by `query` (anywhere under `docs/epistemic/`) or `extract` (`docs/epistemic/runs/`, candidate destination, or `--summary` / `--summaries-dir`). |
| `2` | `EPISTEMIC_VOCAB_UNKNOWN` | Unknown secret ID, actor name, faction name, or event kind in `secrets.yaml`, `chNNN.json`, or `epistemic query`. |
| `2` | `EPISTEMIC_VOCAB_COLLISION` | Colliding alias/constructor across distinct entities, reserved `"The Party"` collision, or `init --sync` retroactive attribution change. |
| `2` | `EPISTEMIC_SCHEMA_INVALID` | Malformed YAML/JSON, duplicate keys, forbidden control/surrogate codepoints, or chapter number mismatch. |
| `2` | `EPISTEMIC_CHAPTER_ALREADY_LOCKED` | `extract` or `approve` targeted a chapter already locked in `docs/epistemic/locks.json`. |
| `2` | `EPISTEMIC_CANDIDATE_EXISTS` | `extract` found an existing unlocked `docs/epistemic/chapters/chNNN.json` without `--force`. |
| `2` | `EPISTEMIC_SUMMARY_NOT_FOUND` | `extract` could not find a matching `NNN-*.md` / `NNN.md` chapter summary (or `--summary` file). |
| `2` | `EPISTEMIC_SUMMARY_AMBIGUOUS` | Multiple summary files matched chapter `N`; disambiguate with `--summary PATH`. |
| `4` | `EPISTEMIC_MODEL_CALL_FAILED` | `extract` backend/API transport call failed (prompts and error record preserved under `docs/epistemic/runs/<run_id>/`). |
| `4` | `EPISTEMIC_MODEL_OUTPUT_INVALID` | `extract` model response was non-JSON, schema-invalid, or referenced out-of-vocabulary actors/secrets (raw response preserved in `raw_response.txt`). |

---

## Clean post-trial removal

Because `summary_native epistemic` writes **exclusively** inside `<campaign-dir>/docs/epistemic/` and has zero hooks in grounding promotion, review, delta, or MCP servers, retiring or resetting a trial ledger on any campaign is a single directory delete:

```bash
rm -rf <campaign-dir>/docs/epistemic/
```

Zero residual state remains anywhere else in the campaign workspace.
