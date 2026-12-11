# Design: `party.yaml` Per-Character Aliases & Fail-Loud Loader (#722)

**Date:** 2026-12-11  
**Issue:** [#722](https://github.com/kostadis/CampaignGenerator/issues/722)  
**Branch:** `feat/party-yaml-aliases-722`  
**Size:** Small change

## Intent & Why

Some campaigns refer to a PC by an epithet or alternate name (e.g., `"Kenku"` for Whistler in `todq`). Today, `campaignlib.party_config.load_party_config` hand-constructs `PartyCharacter(...)` from `entry.get(...)`, bypassing Pydantic's `extra="forbid"` and silently dropping unknown keys like `aliases`. Meanwhile `campaignlib.party.load_party_names` / `load_pc_names` only read `name`, so epithets can surface as unknown entities or drop out of party attribution.

Per the GM's 2026-12-05 ruling, summaries must still be complete on their own and name PCs directly — this feature is a **safety net**, never a downstream LLM attribution patch.

## Goals, Non-Goals, Anti-Goals

- **Goals:**
  - Support optional `aliases: list[str]` on `PartyCharacter` and `ResolvedCharacter`, round-tripped through `load_party_config`, `save_party_config`, `resolve_party_config`, and `PartyConfigService`.
  - Fail loudly (`ValueError`) on unknown keys in `party.yaml` (top-level and per-character) via native Pydantic `extra="forbid"` validation.
  - Validate `aliases`: non-empty strings, no duplicates, and no collision (case-insensitive) with another PC's `name`, `sheet_name`, or `aliases`.
  - Exclude PC aliases from unknown-entity / NPC surfaces (`load_pc_names`, `facts_to_state`, `registry` / `triage-candidates`, `summary_native` NPC exclusion) without turning aliases into extra PCs in roster listings (`synthesise_world_state`).
  - In `summary_native` deterministic party attribution (`state_sections` + `party_notes`), resolve PC aliases (case-insensitive, whole-word / optional leading `"the "`) as a safety net, and loudly report every alias hit in `party_report.md` and stderr so the GM can fix the summary at source.
  - Document in the `party.yaml` reference that `aliases` are GM-approved alternate names, never misspellings (matching the entity registry's alias rule).
- **Non-Goals:**
  - Adding an aliases editor control to the Vue Party page UI (API round-trip via `PartyCharacter` is sufficient here).
  - Resolving #317's broader unification of `party.yaml` contracts beyond this safety net.
- **Anti-Goals:**
  - Never pass PC aliases into `pipelines/grounding/party.py`'s LLM prompts to ask a model to patch missing attribution.
  - Never silently drop unknown keys or coerce empty/invalid alias entries.
  - Never record misspellings as aliases.

## Constraints

- Existing `party.yaml` files without `aliases` must continue to load unchanged.
- Three-state `arc_score` semantics (`absent` → `trackless=False`, `arc_score: null` → `trackless=True`, `arc_score: path` → path) and the retired `player` field's migration error message must be preserved.
- `load_party_config` must continue to raise `ValueError` on malformed YAML, non-mapping root, missing required fields, or unknown keys (so `PartyConfigService` continues returning HTTP 400 and CLI wrappers continue exiting cleanly).
- `party_report.md` output must remain unchanged when there are zero alias hits.

## Approaches Considered

1. **Derive allowed keys from `model_fields` while keeping `load_party_config`'s hand-built parser** — minimal churn and preserves existing custom error messages, but keeps a parallel hand-built parser that still requires manual field wiring.
2. **Replace `load_party_config`'s hand-built parser with `PartyConfig.model_validate(raw)` (Picked)** — moves the three-state `arc_score` decoding and retired `player` error into Pydantic `mode="before"` validators so `extra="forbid"` enforces unknown keys natively at every level. Chosen because future fields can never be silently dropped again.

## Decided Design

1. **`campaignlib/party_config.py`:**
   - Add `aliases: list[str] = Field(default_factory=list)` to `PartyCharacter` and `ResolvedCharacter`.
   - Use Pydantic `mode="before"` validators on `PartyConfig` / `PartyCharacter` so `load_party_config` calls `PartyConfig.model_validate(raw)` directly (converting `ValidationError` to `ValueError` with clear context), preserving:
     - Three-state `arc_score` → `trackless` decoding (rejecting raw `trackless` in YAML if needed, or keeping `trackless` internal to the model).
     - Friendly migration error if retired `player` key is present.
     - Existing `sheet_name` blank-string validation.
   - Validate `aliases`: must be a list of non-empty strings (stripped, no duplicates within a PC, and no case-insensitive collision with any other PC's `name`, `sheet_name`, or `aliases`, nor with the PC's own `name`).
   - Persist non-empty `aliases` in `save_party_config` and carry `aliases` through `resolve_party_config`.
2. **`campaignlib/party.py`:**
   - Keep `load_party_names(path, *, include_aliases: bool = False) -> list[str]` returning canonical names by default so roster displays (`synthesise_world_state`) don't list an alias as a second PC.
   - Have `load_pc_names(campaign_dir, *, include_aliases: bool = True) -> list[str]` include PC aliases so `facts_to_state` and registry `known_names` / `triage-candidates` never surface a PC epithet as an unknown entity.
3. **`pipelines/summary_native/state_sections.py` & `party_notes.py` & `synth.py`:**
   - In `load_identity_with_npc_exclusions`, pass PC `(pc.name, list(pc.aliases))` into `build_identity` so PC aliases live in `forms` (and any collision with a registry entity surfaces as `ambiguous`).
   - In `party_notes._resolve` / `attribute`, match a PC on canonical name or alias (case-insensitive, whole-word, handling an optional leading `"the "` such as `"the Kenku"`). Track every alias match on `Attribution.alias_hits: tuple[tuple[str, str], ...]`.
   - In `party_notes.report_md`, when any `alias_hits` exist, emit an `## Alias hits (N)` section listing each matched form → canonical PC and the note text/citation so the GM can fix the summary at source. Log a concise summary line to stderr in `synth.py` when alias hits occur.
   - Do not modify `pipelines/grounding/party.py` prompts.
4. **Docs:**
   - Update the `party.yaml` reference doc(s) to document `aliases` and state that an alias is a GM-approved alternate name, never a misspelling.

## Left to the Builder

- Exact Pydantic validator factoring and `ValidationError` → `ValueError` formatting in `campaignlib/party_config.py` so existing `tests/test_party_config.py` error assertions pass.
- Exact wording and formatting of the `## Alias hits` section in `party_report.md` and stderr notice.
- Unit tests covering: `aliases` round-trip, unknown-key rejection, empty/duplicate/cross-PC alias collision rejection, `load_party_names` vs `load_pc_names`, `summary_native` attribution on `"the Kenku"` with alias-hit reporting, and zero-hit backwards compatibility.
