# Phase 0 Research: Epistemic Continuity Ledger Foundation (`073-epistemic-lean-kernel`)

## Decision 1: Canonical Actor & Faction Discovery Without Modifying `entity_registry.yaml`

- **Decision**: Build the closed `Actor` vocabulary from the union of:
  1. `docs/entity_registry.yaml` entities with `type in {"npc", "deity"}` (via `campaignlib.registry.load_registry`), and
  2. `config/party.yaml` player characters (`characters[*].name`), if `config/party.yaml` exists.
  Build the closed `Faction` vocabulary from `docs/entity_registry.yaml` entities with `type == "faction"`, plus `config/planning.yaml` `factions[*].name` (if present), plus a built-in `"The Party"` faction holding all PCs from `config/party.yaml`. Allow `docs/epistemic/secrets.yaml` to declare an optional `faction_members: { <canonical_faction>: [<canonical_actor_or_alias>, ...] }` mapping (resolved strictly through `entity_registry.yaml` + `party.yaml`, refusing unknown names).
- **Rationale**: Inspection of live *Phandalin* workspace files confirmed that PCs (`Brewbarry`, `Valphine Sotorra`, `Soma`, `Vukradin`) live in `config/party.yaml` rather than `docs/entity_registry.yaml`, and `campaignlib.registry.Entity` does not carry a structured `factions` field (only free-text `note`). Combining `entity_registry.yaml` + `party.yaml` + validated `faction_members` in `secrets.yaml` gives 100% canonical identity resolution with zero breaking schema migration on `entity_registry.yaml` (Constitution Principle XIII).
- **Alternatives considered**:
  - *Extend `entity_registry.yaml` schema with `factions: [...]`*: Rejected for Slice 1 because changing `entity_registry.yaml`'s schema across all campaigns would trigger a Principle XIII cross-campaign migration out of proportion to a 1-week advisory trial.
  - *Only read `entity_registry.yaml`*: Rejected because it omits all PCs in *Phandalin*.

## Decision 2: Pure-Epistemic Lean 4 State Representation & Metatheory

- **Decision**: Represent `EpistemicState` in Lean 4 (`v4.37.1`, Lake `5.0.0`) using flat association lists (`List (Actor × LifeState)`, `List (KnowRecord)`, `List (DeceptionRecord)`) rather than nested function closures, and bundle five universally quantified safety theorems in `Metatheory.lean` (compiled during `init` and `check` with zero `sorry`s) alongside per-history kernel verification (`by decide` with `set_option maxRecDepth 50000`).
- **Rationale**: In our 10-chapter *Neverwinter* benchmark (`kostadis/dgx-fun` PRs #58 & #60), nested function closures hit Lean's default `maxRecDepth` (512) at ~115 events, whereas flat association lists scaled smoothly to 268 events in 1.70 s of pure kernel `decide`. Dropping `.travel` / `Loc` shrinks per-chapter volume ~3× (to ~5–12 epistemic events/chapter), keeping 20-chapter builds well under 2 seconds. Bundling universally quantified metatheorems (`dead_is_irreversible_history`, `reveal_requires_speaker_knowledge`, `speakWithDead_requires_dead_knower`, `undiscoverable_secret_requires_causal_chain`, `deceived_does_not_grant_knowledge`) proves rule-engine soundness across *all* event traces.
- **Alternatives considered**:
  - *Nested function closures for state maps*: Rejected due to $O(N)$ closure recursion depth in kernel `decide`.
  - *Plain Python state machine without Lean 4*: Rejected because the trial specifically evaluates zero-trust Lean 4 kernel verification + machine-checked rule metatheory.

## Decision 3: Deterministic Identifier Mangling & JSON-to-Lean Transpilation

- **Decision**: Map canonical display names (`"Valphine Sotorra"`, `"Alfonse \"Big Al\" Kalazorn"`) and secret IDs (`"kaella_is_spymaster"`) to collision-free Lean 4 constructors via deterministic ASCII slug mangling (`a_<slug>` for actors, `f_<slug>` for factions, `s_<slug>` for secrets, raising an explicit refusal if two distinct canonical entities collide), while storing the exact bidirectional slug↔canonical table in `docs/epistemic/vocab.json` (also SHA-256 locked). Candidate chapters are stored exclusively as validated JSON (`docs/epistemic/chapters/chNNN.json`, accepting canonical names or registered aliases and normalizing to canonical names on load) and deterministically transpiled into `lean/Epistemic/Chapters/ChNNN.lean`.
- **Rationale**: In `dgx-fun` PR #58, raw LLM-emitted Lean syntax caused a 10% chapter failure rate (`Ch058` missing comma), whereas `dgx-fun` PR #60's deterministic JSON-to-Lean transpiler achieved **0/60** syntax errors across 60 trials. Prefixing Lean constructors (`a_`, `f_`, `s_`) guarantees zero collision with Lean 4 reserved keywords (`end`, `def`, `match`, `in`, `where`, `open`).
- **Alternatives considered**:
  - *Guillemet-quoted Lean identifiers (`«Valphine Sotorra»`)*: Valid in Lean 4, but ASCII `a_<slug>` constructors + `vocab.json` mapping avoid Unicode/quote escaping edge cases across CLI shells and JSON dumps.

## Decision 4: Lean Toolchain Discovery & Fast Failure

- **Decision**: Resolve `lake` and `lean` via `shutil.which("lake")` falling back to `~/.elan/bin/lake` (and `EPISTEMIC_LAKE_BIN` env override for hermetic tests). When missing, raise a structured `EpistemicError(code="EPISTEMIC_TOOLCHAIN_MISSING")` (exit code 2) with exact `elan` installation instructions.
- **Rationale**: `elan` installs by default into `~/.elan/bin`, which may not be on non-interactive subprocess `PATH`s. Checking `PATH` then `~/.elan/bin` works out of the box on developer workstations while remaining overrideable in tests.
- **Alternatives considered**:
  - *Silently skip `lake build` when `lake` is absent*: Rejected — violates `FR-008`, `SC-003`, and Constitution Principle I (*Kills: Optimistic Lies*).

## Decision 5: Explicit GM Exemption for CLI-Only 1-Week Trial (Constitution Principle XI)

- **Decision**: Ship `summary_native epistemic` (`#824`: `#825`–`#827`) as CLI-only with no FastAPI routes or Vue components, per the GM's explicit Option A ruling during `/speckit-specify`.
- **Rationale**: Constitution Principle XI (*Parity is Bidirectional; Every CLI Capability Has a Face*) permits CLI-only delivery when *"the human explicitly asked for no UI"* and requires recording who decided and why in `plan.md`'s `## Constitution Check`. Recording this explicitly keeps the 1-week trial lightweight and easily reversible.
- **Alternatives considered**:
  - *Full FastAPI SSE router + Vue panel + Playwright resize E2E*: Rejected by GM for the 1-week trial (`Option A` selected 2026-12-27).
