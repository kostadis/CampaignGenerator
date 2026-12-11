# `party.yaml` Per-Character Aliases & Fail-Loud Loader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Note: per repo workflow, keep all changes in the working tree on `feat/party-yaml-aliases-722` without committing until the user confirms the final result.

**Goal:** Support optional per-character `aliases` in `party.yaml`, fail loudly on unknown keys via native Pydantic validation, exclude PC aliases from unknown-entity/NPC sets, and resolve + loudly report PC alias hits in `summary_native` party attribution as a safety net.

**Architecture:** `campaignlib/party_config.py` becomes the single strict schema owner by validating YAML through `PartyConfig.model_validate(raw)` with `mode="before"` validators for three-state `arc_score` and the retired `player` key. `campaignlib/party.py` separates canonical roster names (`load_party_names`) from PC exclusion forms (`load_pc_names`). `pipelines/summary_native` folds PC aliases into `state_sections.build_identity` and tracks + reports alias hits in `party_notes.Attribution`, `party_report.md`, and `synth.py` stderr without touching `pipelines/grounding/party.py`'s LLM prompts.

**Tech Stack:** Python 3.12+, Pydantic v2 (`ConfigDict(extra="forbid")`, `@model_validator`), PyYAML, pytest (`~/.venv/bin/python -m pytest`).

**Spec:** [docs/superpowers/specs/2026-12-11-party-yaml-aliases-design.md](../specs/2026-12-11-party-yaml-aliases-design.md)

## Global Constraints

- Existing `party.yaml` files without `aliases` must load and save unchanged.
- Three-state `arc_score` semantics (`absent` → `trackless=False`, `arc_score: null` → `trackless=True`, `arc_score: path` → path) and the retired `player` migration error (`migrate_players_config`) must be preserved.
- `load_party_config` must raise `ValueError` (never leak raw `pydantic.ValidationError`) on malformed YAML, non-mapping root, invalid fields, or unknown keys.
- `party_report.md` must remain byte-identical when there are zero alias hits.
- Never pass PC aliases into `pipelines/grounding/party.py`'s LLM prompts.
- Work in the working tree on `feat/party-yaml-aliases-722`; do not commit until user confirmation.

## Review Focus

1. **Unknown keys at either level:** An unrecognized key at top-level (e.g. `extra_root: 1`) or inside a character entry (e.g. `nickname: Bird`) raises `ValueError` naming the unknown key instead of being silently dropped (Task 1).
2. **Non-string / blank / scalar `aliases` in YAML:** `aliases: Kenku` (scalar), `aliases: [""]`, `aliases: ["  "]`, or YAML-parsed non-strings (`aliases: [No]`, `aliases: [0]`) raise `ValueError` instead of coercing to `"False"`/`"0"` (Task 1).
3. **Cross-PC and self collisions:** Case-insensitive collision between a PC's alias and another PC's `name`, `sheet_name`, or `aliases` — or the PC's own `name` — raises `ValueError` (Task 1).
4. **Roster vs exclusion split:** `load_party_names(path)` returns only canonical PC names by default (so `synthesise_world_state` does not list `"Kenku"` as a second PC), whereas `load_pc_names(campaign_dir)` includes aliases (so `facts_to_state` / `known_names` exclude `"Kenku"`) (Task 2).
5. **Leading-article match, substring non-match, and registry collision:** Subject `"the Kenku"` attributes to `"Whistler"` and surfaces in `party_report.md`'s `## Alias hits` section; `"Kenkushire"` stays unattributed; a PC alias that also belongs to a registry entity becomes `ambiguous` rather than silently winning; zero alias hits omit the `## Alias hits` section (Task 3).

---

### Task 1: `campaignlib/party_config.py` — `aliases` Field & Native Pydantic `model_validate` Loader

**Files:**
- Modify: `campaignlib/party_config.py:89-380,431-459`
- Test: `tests/test_party_config.py`

**Interfaces:**
- Consumes: existing `PartyCharacter`, `PartyConfig`, `ResolvedCharacter`, `ResolvedPartyConfig`, `load_party_config`, `save_party_config`, `resolve_party_config`.
- Produces:
  - `PartyCharacter.aliases: list[str] = Field(default_factory=list)`
  - `ResolvedCharacter.aliases: list[str] = Field(default_factory=list)`
  - `load_party_config(path: Path) -> PartyConfig` raising `ValueError` on unknown keys, invalid `aliases`, or collisions.

- [ ] **Step 1: Write failing tests in `tests/test_party_config.py`**

Add tests covering:
```python
def test_aliases_round_trip_and_resolve(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "Whistler.md").write_text("x", encoding="utf-8")
    path = tmp_path / "party.yaml"
    save_party_config(path, PartyConfig(characters=[
        PartyCharacter(name="Whistler", sheet="docs/Whistler.md", aliases=["Kenku"]),
        PartyCharacter(name="Daz", sheet="docs/Whistler.md"),
    ]))
    written = path.read_text(encoding="utf-8")
    assert "aliases:" in written
    assert "Kenku" in written
    reloaded = load_party_config(path)
    assert reloaded.characters[0].aliases == ["Kenku"]
    assert reloaded.characters[1].aliases == []
    resolved = resolve_party_config(reloaded, tmp_path)
    assert resolved.characters[0].aliases == ["Kenku"]

def test_unknown_character_and_root_keys_fail_loudly(tmp_path):
    path = tmp_path / "party.yaml"
    path.write_text("characters:\n- name: Whistler\n  sheet: w.md\n  nickname: Bird\n", encoding="utf-8")
    with pytest.raises(ValueError, match="nickname"):
        load_party_config(path)
    path.write_text("characters:\n- name: Whistler\n  sheet: w.md\nrogue_root: true\n", encoding="utf-8")
    with pytest.raises(ValueError, match="rogue_root"):
        load_party_config(path)

@pytest.mark.parametrize("raw_aliases", ['"Kenku"', '[""]', '["  "]', "[No]", "[0]"])
def test_invalid_aliases_rejected(tmp_path, raw_aliases):
    path = tmp_path / "party.yaml"
    path.write_text(f"characters:\n- name: Whistler\n  sheet: w.md\n  aliases: {raw_aliases}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="aliases"):
        load_party_config(path)

def test_alias_collisions_rejected(tmp_path):
    # Collides with another PC's name (case-insensitive)
    path = tmp_path / "party.yaml"
    path.write_text(
        "characters:\n"
        "- name: Whistler\n  sheet: w.md\n  aliases: [daz]\n"
        "- name: Daz\n  sheet: d.md\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Whistler.*Daz"):
        load_party_config(path)

    # Collides with another PC's alias
    path.write_text(
        "characters:\n"
        "- name: Whistler\n  sheet: w.md\n  aliases: [Kenku]\n"
        "- name: Daz\n  sheet: d.md\n  aliases: [kenku]\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Daz.*Whistler"):
        load_party_config(path)

    # Collides with own name or duplicate within same PC
    with pytest.raises(ValueError, match="aliases"):
        PartyConfig(characters=[PartyCharacter(name="Whistler", sheet="w.md", aliases=["whistler"])])
    with pytest.raises(ValueError, match="aliases"):
        PartyConfig(characters=[PartyCharacter(name="Whistler", sheet="w.md", aliases=["Kenku", "kenku"])])
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `~/.venv/bin/python -m pytest tests/test_party_config.py -v`
Expected: New tests FAIL (`PartyCharacter` has no `aliases` field; unknown keys silently dropped).

- [ ] **Step 3: Implement `aliases` and `PartyConfig.model_validate` in `campaignlib/party_config.py`**

1. Add `aliases: list[str] = Field(default_factory=list)` to `PartyCharacter` and `ResolvedCharacter`.
2. Add a `@model_validator(mode="before")` on `PartyCharacter` that operates on raw dict input when coming from YAML/dict:
   - Rejects retired `player` key with the exact migration error (`migrate_players_config`).
   - Refuses missing/empty `name` or `sheet` with a clear `ValueError`.
   - Rejects raw `trackless` key when passed alongside YAML (or keeps internal `trackless` working for Python construction) and decodes three-state `arc_score`: if `"arc_score"` is in the dict and `entry["arc_score"] is None`, sets `trackless = True` and `arc_score = None`; otherwise leaves `trackless` default `False`.
   - Validates `sheet_name` when present in YAML dict (non-str or blank raises `ValueError` mentioning `sheet_name` so `No`/`0`/`""` are rejected as before).
   - Validates `aliases` when present: must be a `list` (or `None` treated as `[]` only if omitted; explicit non-list or non-`str` item or blank string raises `ValueError` mentioning `aliases`), strips each item, and rejects case-insensitive duplicates within the character or matching the character's own `name`.
3. Add a `@model_validator(mode="before")` on `PartyConfig` that validates `characters` and `shared_examples` are lists (when non-null) and coerces `None` values to `[]`/`{}` while preserving `extra="forbid"` on unknown top-level keys.
4. Extend `PartyConfig._validate_sheet_aliases` (or rename/keep `_validate_sheet_aliases` calling `_validate_aliases`) to check cross-PC collisions across all PCs' `name`, `sheet_name`, and `aliases` (case-insensitive), raising `ValueError` naming both PCs.
5. Replace the hand-built loop in `load_party_config(path: Path) -> PartyConfig` with `PartyConfig.model_validate(raw)`, catching `pydantic.ValidationError` and re-raising as `ValueError(f"{path}: {exc}") from exc`.
6. Update `save_party_config` to write `entry["aliases"] = list(pc.aliases)` when non-empty, and `resolve_party_config` to pass `aliases=list(pc.aliases)` into `ResolvedCharacter`.

- [ ] **Step 4: Run party_config and party_config_service tests**

Run: `~/.venv/bin/python -m pytest tests/test_party_config.py tests/test_party_config_service.py tests/test_party_routes.py -v`
Expected: All PASS.

---

### Task 2: `campaignlib/party.py` — Separate Canonical Roster Names from PC Exclusion Forms

**Files:**
- Modify: `campaignlib/party.py:26-55`
- Test: `tests/test_party_config.py`

**Interfaces:**
- Consumes: `PartyConfig`, `load_party_config` from Task 1.
- Produces:
  - `load_party_names(path: Path | None, *, include_aliases: bool = False) -> list[str]`
  - `load_pc_names(campaign_dir: Path | str, *, include_aliases: bool = True) -> list[str]`

- [ ] **Step 1: Write failing tests in `tests/test_party_config.py`**

```python
from campaignlib.party import load_party_names, load_pc_names

def test_load_party_names_vs_load_pc_names_with_aliases(tmp_path):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    party_yaml = cfg_dir / "party.yaml"
    party_yaml.write_text(
        "characters:\n"
        "- name: Whistler\n  sheet: w.md\n  aliases: [Kenku, The Bird]\n"
        "- name: Daz\n  sheet: d.md\n",
        encoding="utf-8",
    )
    assert load_party_names(party_yaml) == ["Whistler", "Daz"]
    assert load_party_names(party_yaml, include_aliases=True) == ["Whistler", "Kenku", "The Bird", "Daz"]
    assert load_pc_names(tmp_path) == ["Whistler", "Kenku", "The Bird", "Daz"]
    assert load_pc_names(tmp_path, include_aliases=False) == ["Whistler", "Daz"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `~/.venv/bin/python -m pytest tests/test_party_config.py::test_load_party_names_vs_load_pc_names_with_aliases -v`
Expected: FAIL (`TypeError: load_party_names() got an unexpected keyword argument 'include_aliases'`).

- [ ] **Step 3: Update `load_party_names` and `load_pc_names` in `campaignlib/party.py`**

- Add `*, include_aliases: bool = False` to `load_party_names(path: Path | None, *, include_aliases: bool = False) -> list[str]`. Keep raw YAML tolerance for legacy name-only files without `sheet:` (referenced by #317 / `migrate_players_config`), reading `c.get("aliases") or []` when `include_aliases=True` (only non-empty strings, deduplicated case-insensitively while preserving order).
- Add `*, include_aliases: bool = True` to `load_pc_names(campaign_dir: Path | str, *, include_aliases: bool = True) -> list[str]`, forwarding `include_aliases=include_aliases` to `load_party_names`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `~/.venv/bin/python -m pytest tests/test_party_config.py tests/test_facts_to_state.py -v`
Expected: All PASS.

---

### Task 3: `pipelines/summary_native/` — PC Alias Identity, Whole-Word Attribution, and Alias-Hit Reporting

**Files:**
- Modify: `pipelines/summary_native/state_sections.py:228-259`
- Modify: `pipelines/summary_native/party_notes.py:47-143,174-200,391-432`
- Modify: `pipelines/summary_native/synth.py:970-975`
- Test: `tests/test_summary_native_party.py`

**Interfaces:**
- Consumes: `PartyCharacter.aliases` from Task 1.
- Produces:
  - `state_sections.load_identity_with_npc_exclusions(...)` folds `[(c.name, list(c.aliases)) for c in party.characters]` into `build_identity` entities (merging with registry entities so collisions become `ambiguous`).
  - `party_notes.Attribution.alias_hits: tuple[tuple[str, str], ...] = ()` — pairs `(raw_subject_piece, canonical_pc_name)` whenever a PC was resolved via an alias (including optional leading `"the "` / `"a "` / `"an "`).
  - `party_notes.report_md(...)` emits `## Alias hits (N)` only when `alias_hits` exist across `attributions`.

- [ ] **Step 1: Write failing tests in `tests/test_summary_native_party.py`**

Add tests covering:
1. `test_pc_alias_attributes_the_kenku_and_reports_alias_hit`:
   - `party.yaml` with Whistler (`aliases: [Kenku]`) and a note with `subject="the Kenku"`, plus a note with `subject="Kenkushire"` (substring — must stay `UNATTRIBUTED`) and `subject="Whistler"` (canonical — zero alias hit).
   - `load_identity` maps `"kenku"` → `"Whistler"` and includes `"Whistler"` in `pcs`.
   - `party_notes.attribute` attributes `"the Kenku"` to `("Whistler",)` with `alias_hits == (("the Kenku", "Whistler"),)`, leaves `"Kenkushire"` as `UNATTRIBUTED`, and leaves `"Whistler"` with `alias_hits == ()`.
   - `party_notes.report_md` contains `## Alias hits (1)` naming `"the Kenku"` → `"Whistler"` and the note text.
2. `test_zero_alias_hits_omits_alias_hits_section`:
   - When all notes use canonical PC names, `## Alias hits` does not appear in `party_notes.report_md`.
3. `test_pc_alias_colliding_with_registry_entity_is_ambiguous`:
   - When `entity_registry.yaml` has an NPC `"Kenku"` and `party.yaml` has Whistler with `aliases: [Kenku]`, `load_identity` puts `"kenku"` in `ambiguous` and `party_notes.attribute` marks a note with subject `"Kenku"` as `UNATTRIBUTED` (ambiguous).

- [ ] **Step 2: Run tests to verify they fail**

Run: `~/.venv/bin/python -m pytest tests/test_summary_native_party.py -k "alias" -v`
Expected: FAIL (`"the Kenku"` is `UNATTRIBUTED`, `Attribution` has no `alias_hits`).

- [ ] **Step 3: Implement in `state_sections.py`, `party_notes.py`, and `synth.py`**

1. In `pipelines/summary_native/state_sections.py:load_identity_with_npc_exclusions`:
   - Append `[(c.name, list(c.aliases)) for c in party.characters if c.aliases]` to `entities` before calling `build_identity(entities, party_names)`. (If a PC already exists in `registry.entities` under the same canonical name, `build_identity` deduplicates the claim set `{name}` cleanly; if a different registry entity claims the alias, `len(c) > 1` puts it in `ambiguous`.)
2. In `pipelines/summary_native/party_notes.py`:
   - Add `alias_hits: tuple[tuple[str, str], ...] = ()` to `Attribution`.
   - Add `_LEADING_ARTICLE_RE = re.compile(r"^(?:the|a|an)\s+", re.I)`.
   - Update `_resolve(piece, lookup, identity)` (or a helper `_resolve_with_alias`) to:
     - Check exact `piece.strip().casefold()` first; if it resolves via `lookup` (canonical PC name), `via_alias = False`; if it resolves via `forms` to a PC (`canon.casefold() in lookup`), `via_alias = (key != canon.casefold())`.
     - If exact lookup misses, strip a leading article (`_LEADING_ARTICLE_RE.sub("", piece.strip())`) and retry exact lookup against `forms`/`lookup` (whole-word only — never substring); if that resolves to a PC, `via_alias = True`.
   - Thread `alias_hits` through `_attribute_subject` and `attribute`, recording `(piece.strip(), canonical_pc)` whenever `via_alias` is `True`.
   - In `report_md(...)`, collect all `(a, raw, canon)` hits; if non-empty, append:
     ```markdown
     ## Alias hits (N) — summaries used a PC alias instead of the canonical name; fix at source

     - <raw> → <canon>: <note text>
     ```
3. In `pipelines/summary_native/synth.py`:
   - Right after `attributions = party_notes.attribute(...)`, if any `a.alias_hits` exist, print a concise warning to `sys.stderr` reporting the hit count and matched forms so the GM sees them during a CLI run.

- [ ] **Step 4: Run summary_native party & state_sections tests**

Run: `~/.venv/bin/python -m pytest tests/test_summary_native_party.py tests/test_summary_native_state_sections.py -v`
Expected: All PASS.

---

### Task 4: Docs — Document `party.yaml` `aliases` and Fail-Loud Contract

**Files:**
- Modify: `docs/config/schema.md`
- Modify: `docs/config/master.md:45`

**Interfaces:**
- Consumes: final `PartyCharacter` / `PartyConfig` contract from Task 1.
- Produces: user-facing reference docs for `party.yaml`.

- [ ] **Step 1: Update `docs/config/schema.md` and `docs/config/master.md`**

- Add a concise `## party.yaml → PartyConfig (strict)` section to `docs/config/schema.md` documenting the `characters[]` fields (`name`, `sheet`, `sheet_name`, `aliases`, `pronouns`, `backstory`, `dossier`, `arc_score`, `voice`, `examples`) and root fields (`shared_examples`, `selection`), explicitly stating:
  - `aliases` is a list of **GM-approved alternate names / epithets** (never misspellings, matching the entity registry's alias rule).
  - Unknown keys at top-level or per-character are rejected (`extra="forbid"`).
- Update `docs/config/master.md` row 3e to mention `aliases` alongside the existing fields.

- [ ] **Step 2: Run full targeted test suite for #722**

Run: `~/.venv/bin/python -m pytest tests/test_party_config.py tests/test_party_config_service.py tests/test_party_routes.py tests/test_party.py tests/test_facts_to_state.py tests/test_summary_native_party.py tests/test_summary_native_state_sections.py -q`
Expected: All PASS with 0 failures.
