# Data Model: Epistemic Continuity Ledger (`073-epistemic-lean-kernel`)

## On-Disk Workspace Layout (`<campaign-dir>/docs/epistemic/`)

```text
<campaign-dir>/docs/epistemic/
├── secrets.yaml                          # GM-authored secrets & optional faction_members
├── vocab.json                            # Deterministic canonical <-> Lean constructor map (locked)
├── locks.json                            # SHA-256 integrity map of frozen & approved files
├── chapters/
│   └── ch016.json                        # Structured chapter epistemic event record (source of truth)
└── lean/
    ├── lakefile.toml                     # Minimal Lean 4 package config (locked)
    ├── lean-toolchain                    # Pinned Lean 4 toolchain identifier (locked)
    ├── Epistemic.lean                    # Root module importing Schema, Rules, Metatheory, History
    └── Epistemic/
        ├── Schema.lean                   # Generated closed Actor, Faction, Secret, Event types (locked)
        ├── Rules.lean                    # Bundled flat-state transition kernel & diagnostics (locked)
        ├── Metatheory.lean               # Bundled universally quantified safety proofs, 0 sorrys (locked)
        ├── History.lean                  # Generated concatenation & `by decide` theorem over approved chapters
        └── Chapters/
            └── Ch016.lean                # Deterministically transpiled from chapters/ch016.json (locked on approve)
```

---

## 1. `docs/epistemic/secrets.yaml` (Human-Authored Truth)

```yaml
version: 1
secrets:
  - id: kaella_is_carver_spymaster
    summary: "Sister Kaella runs the Carver's spy network inside Phandalin."
    allow_direct_discovery: false
    initial_knowers:
      - Sister Kaella
      - The Carver
      - Skippy
      - Borg the Hammer
    tags: [carver, phandalin]
  - id: temple_funded_by_kaella_blood_money
    summary: "Tresendar Manor's Lathander temple transfer was paid with 50 gp of Sister Kaella's 200 gp blood money."
    allow_direct_discovery: true
    initial_knowers: []
faction_members:
  Carver's Gang:
    - The Carver
    - Sister Kaella
    - Borg the Hammer
    - Skippy
```

### Validation Rules
- `version`: MUST equal `1`.
- `secrets`: list (may be empty on initial scaffold).
  - `id`: non-empty snake_case ASCII identifier (`^[a-z][a-z0-9_]*$`), unique across `secrets`.
  - `summary`: non-empty human-readable description.
  - `allow_direct_discovery`: boolean (required; controls whether `discovered` is legal for this secret).
  - `initial_knowers`: list of actor names/aliases; every entry MUST resolve to a canonical `Actor` in `entity_registry.yaml` (`npc`/`deity`) or `config/party.yaml` (`characters`).
  - `tags`: optional list of strings.
- `faction_members`: optional mapping `<faction_name_or_alias>: [<actor_name_or_alias>, ...]`; keys MUST resolve to a canonical `Faction` (`entity_registry.yaml` `type == "faction"`, `config/planning.yaml` `factions`, or `"The Party"`), and values MUST resolve to canonical `Actor`s.

---

## 2. `docs/epistemic/chapters/chNNN.json` (Structured Chapter Record)

```json
{
  "version": 1,
  "chapter": 17,
  "events": [
    {
      "scene": "017.03",
      "kind": "revealed",
      "speaker": "Skippy",
      "listener": "Vukradin",
      "secret": "kaella_is_carver_spymaster"
    },
    {
      "scene": "018.10",
      "kind": "died",
      "actor": "Borg the Hammer"
    }
  ],
  "proposed_secrets": []
}
```

### Allowed Event Kinds & Transition Rules
1. `died`: `{"scene": str, "kind": "died", "actor": Actor}`
   - Precondition: `life(actor) == alive` (else `AlreadyDead`).
   - Effect: `life(actor) := dead`.
2. `discovered`: `{"scene": str, "kind": "discovered", "actor": Actor, "secret": Secret}`
   - Preconditions: `life(actor) == alive` (else `DeadCannotAct`); `allowDirectDiscovery(secret) == true` (else `DirectDiscoveryForbidden`).
   - Effect: records `knows(actor, secret)` with provenance `(chapter, scene, via=direct)` if not already known.
3. `revealed`: `{"scene": str, "kind": "revealed", "speaker": Actor, "listener": Actor, "secret": Secret}`
   - Preconditions: `life(speaker) == alive` (else `DeadCannotAct`); `life(listener) == alive` (else `DeadCannotAct`); `knows(speaker, secret) == true` (else `SpeakerDoesNotKnow`).
   - Effect: records `knows(listener, secret)` with provenance `(chapter, scene, via=revealed_by(speaker))` if not already known.
4. `deceived`: `{"scene": str, "kind": "deceived", "speaker": Actor, "listener": Actor, "secret": Secret, "claim": str}`
   - Preconditions: `life(speaker) == alive` (else `DeadCannotAct`); `life(listener) == alive` (else `DeadCannotAct`); `claim` non-empty.
   - Effect: appends `DeceptionRecord(listener, secret, speaker, chapter, scene, claim)` **without** granting `knows(listener, secret)`.
5. `speakWithDead`: `{"scene": str, "kind": "speakWithDead", "caster": Actor, "corpse": Actor, "secret": Secret}`
   - Preconditions: `life(caster) == alive` (else `DeadCannotAct`); `life(corpse) == dead` (else `NotDeadForSpeakWithDead`); `knows(corpse, secret) == true` (else `SpeakerDoesNotKnow`).
   - Effect: records `knows(caster, secret)` with provenance `(chapter, scene, via=speak_with_dead(corpse))` if not already known.

---

## 3. `docs/epistemic/locks.json` (Integrity Lock Record)

```json
{
  "version": 1,
  "approved_chapters": [16, 17],
  "files": {
    "docs/epistemic/chapters/ch016.json": "<sha256>",
    "docs/epistemic/chapters/ch017.json": "<sha256>",
    "docs/epistemic/lean/Epistemic.lean": "<sha256>",
    "docs/epistemic/lean/Epistemic/Chapters/Ch016.lean": "<sha256>",
    "docs/epistemic/lean/Epistemic/Chapters/Ch017.lean": "<sha256>",
    "docs/epistemic/lean/Epistemic/History.lean": "<sha256>",
    "docs/epistemic/lean/Epistemic/Metatheory.lean": "<sha256>",
    "docs/epistemic/lean/Epistemic/Rules.lean": "<sha256>",
    "docs/epistemic/lean/Epistemic/Schema.lean": "<sha256>",
    "docs/epistemic/lean/lakefile.toml": "<sha256>",
    "docs/epistemic/lean/lean-toolchain": "<sha256>",
    "docs/epistemic/secrets.yaml": "<sha256>",
    "docs/epistemic/vocab.json": "<sha256>"
  }
}
```

### Invariants
- Every path in `files` is relative to `<campaign-dir>` using POSIX slashes.
- `check` verifies every SHA-256 in `files` **before** invoking `lake build`, failing immediately with `EPISTEMIC_LOCK_TAMPERED` or `EPISTEMIC_LOCK_MISSING` if any locked file was modified or deleted.
- `approve --chapter N` verifies all currently locked files first, transpiles `chapters/chNNN.json` → `ChNNN.lean`, regenerates `History.lean` over `sorted(approved_chapters ∪ {N})`, runs non-short-circuiting `collectViolations` + `lake build Epistemic`, and updates `locks.json` atomically **only** if zero violations occur and `lake build` exits `0`.
- `init --sync` (vocabulary refresh after GM edits `secrets.yaml` or `entity_registry.yaml`) verifies that all existing `approved_chapters` JSON and `.lean` files match their locks, regenerates `vocab.json`, `Schema.lean`, approved `ChNNN.lean` (re-transpiled against updated enum constructors), and `History.lean`, re-runs `lake build Epistemic`, and atomically updates `locks.json` only if all previously approved chapters still verify cleanly.
