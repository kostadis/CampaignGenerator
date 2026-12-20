"""Round-trip tests for campaignlib/party_config.py's roster model.

These exist for one specific failure mode, documented in that module's own
source: the loader, the saver and the resolver all **hand-build** their output
instead of dumping the model, so a newly added field is silently dropped unless
it is named in all three. When feature 003 added ``selection`` it hit exactly
that — the write returned success and persisted nothing.

Feature 009 sent three more fields through the same door — ``voice`` and
``examples`` on a character, ``shared_examples`` on the campaign — and took one
away. ``player`` is not merely absent now: a document still carrying it is
**refused by name**, because a retired location that still parses is a split
brain waiting to happen.
"""

import sys
import textwrap
from pathlib import Path

import pytest

# D12 — see tests/test_sheet_naming.py.
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from campaignlib.party_config import (  # noqa: E402
    PATH_FIELDS,
    PartyCharacter,
    PartyConfig,
    load_party_config,
    missing_files,
    resolve_party_config,
    save_party_config,
)


# ── the retired player field ────────────────────────────────────────────────


def test_a_roster_still_carrying_player_is_refused(tmp_path):
    """FR-013. Ignoring it would leave two places recording the same fact, one
    of them silently unread — the shape feature 009 exists to remove."""
    path = tmp_path / "party.yaml"
    path.write_text(textwrap.dedent("""\
        characters:
        - name: Soma
          sheet: docs/party/Soma.md
          player: Wade Brown
    """), encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        load_party_config(path)
    msg = str(exc.value)
    assert "Soma" in msg
    assert "player" in msg
    # The message has to say what to run, not only what is wrong.
    assert "cg migrate players_config" in msg


def test_the_model_does_not_accept_a_player_field():
    with pytest.raises(ValueError):
        PartyCharacter(name="Soma", sheet="docs/Soma.md", player="Wade")


# ── the two declared file fields ────────────────────────────────────────────


def test_voice_and_examples_are_path_fields():
    """Joining PATH_FIELDS is the whole mechanism: missing_files walks it, the
    API reports it, the Party page renders it. No new machinery."""
    assert "voice" in PATH_FIELDS
    assert "examples" in PATH_FIELDS


def test_voice_and_examples_survive_a_save_load_round_trip(tmp_path):
    path = tmp_path / "party.yaml"
    save_party_config(path, PartyConfig(characters=[
        PartyCharacter(name="Gyrgum", sheet="docs/Gyrgum.md",
                       voice="voice/gyrgum_voice.md",
                       examples="examples/gyrgum.md"),
        PartyCharacter(name="Daz", sheet="docs/Daz.md"),
    ]))
    written = path.read_text(encoding="utf-8")
    assert "voice: voice/gyrgum_voice.md" in written
    assert "examples: examples/gyrgum.md" in written

    reloaded = load_party_config(path)
    assert reloaded.characters[0].voice == "voice/gyrgum_voice.md"
    assert reloaded.characters[0].examples == "examples/gyrgum.md"
    assert reloaded.characters[1].voice is None
    assert reloaded.characters[1].examples is None


def test_a_roster_declaring_neither_does_not_grow_empty_keys(tmp_path):
    path = tmp_path / "party.yaml"
    save_party_config(path, PartyConfig(characters=[
        PartyCharacter(name="Daz", sheet="docs/Daz.md"),
    ]))
    written = path.read_text(encoding="utf-8")
    assert "voice" not in written
    assert "examples" not in written


def test_declared_files_reach_the_resolved_config(tmp_path):
    """The resolver hand-builds too, and it is what the render pipelines
    actually consume — a field missing there is a field the renderer never
    sees, however faithfully the loader read it."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "voice").mkdir()
    (tmp_path / "examples").mkdir()
    for rel in ("docs/Gyrgum.md", "voice/gyrgum_voice.md", "examples/gyrgum.md"):
        (tmp_path / rel).write_text("x", encoding="utf-8")
    cfg = PartyConfig(characters=[
        PartyCharacter(name="Gyrgum", sheet="docs/Gyrgum.md",
                       voice="voice/gyrgum_voice.md",
                       examples="examples/gyrgum.md"),
    ])
    resolved = resolve_party_config(cfg, tmp_path)
    assert resolved.characters[0].voice == (tmp_path / "voice/gyrgum_voice.md")
    assert resolved.characters[0].examples == (tmp_path / "examples/gyrgum.md")


def test_a_declared_file_that_is_absent_is_reported(tmp_path):
    """The Gyrgum case, as a missing file rather than as silence."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "Gyrgum.md").write_text("x", encoding="utf-8")
    cfg = PartyConfig(characters=[
        PartyCharacter(name="Gyrgum", sheet="docs/Gyrgum.md",
                       voice="voice/grygum_voice.md"),
    ])
    assert missing_files(cfg, tmp_path) == {"Gyrgum": ["voice"]}


# ── shared_examples ─────────────────────────────────────────────────────────


def test_shared_examples_round_trips(tmp_path):
    """toee's six house-style files. They reach every narrator — the change is
    that a human wrote down that they should."""
    path = tmp_path / "party.yaml"
    save_party_config(path, PartyConfig(
        characters=[PartyCharacter(name="Zinnia", sheet="docs/zinnia.md")],
        shared_examples=["examples/combat_and_consequences.md",
                         "examples/political_maneuvering.md"],
    ))
    assert "shared_examples:" in path.read_text(encoding="utf-8")
    assert load_party_config(path).shared_examples == [
        "examples/combat_and_consequences.md",
        "examples/political_maneuvering.md",
    ]


def test_no_shared_examples_writes_no_key(tmp_path):
    path = tmp_path / "party.yaml"
    save_party_config(path, PartyConfig(characters=[
        PartyCharacter(name="Daz", sheet="docs/Daz.md"),
    ]))
    assert "shared_examples" not in path.read_text(encoding="utf-8")


def test_shared_examples_reach_the_resolved_config(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "examples").mkdir()
    (tmp_path / "docs" / "Zinnia.md").write_text("x", encoding="utf-8")
    (tmp_path / "examples" / "house.md").write_text("x", encoding="utf-8")
    cfg = PartyConfig(
        characters=[PartyCharacter(name="Zinnia", sheet="docs/Zinnia.md")],
        shared_examples=["examples/house.md"],
    )
    resolved = resolve_party_config(cfg, tmp_path)
    assert resolved.shared_examples == [tmp_path / "examples" / "house.md"]


def test_shared_examples_must_be_a_list(tmp_path):
    path = tmp_path / "party.yaml"
    path.write_text(
        "characters:\n- name: A\n  sheet: a.md\nshared_examples: examples/x.md\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="must be a list"):
        load_party_config(path)


# ── unchanged behaviour that the new fields must not disturb ────────────────


def test_a_plain_roster_still_loads_and_saves(tmp_path):
    path = tmp_path / "party.yaml"
    path.write_text(textwrap.dedent("""\
        characters:
        - name: Brewbarry
          sheet: ../docs/party/Brewbarry.md
          arc_score: ../docs/tracking/brewbarry-score.md
        - name: Vukradin
          sheet: ../docs/party/Vukradin.md
          arc_score: null
    """), encoding="utf-8")

    cfg = load_party_config(path)
    save_party_config(path, cfg)
    again = load_party_config(path)
    # The three-state arc_score encoding still round-trips beside the new keys.
    assert again.characters[1].trackless is True
    assert again.characters[0].arc_score == "../docs/tracking/brewbarry-score.md"


def test_declared_pronouns_round_trip(tmp_path):
    path = tmp_path / "party.yaml"
    path.write_text("characters:\n- {name: Zinnia, sheet: zinnia.md, pronouns: he/him}\n")
    roster = load_party_config(path)
    assert roster.characters[0].pronouns == "he/him"
    save_party_config(path, roster)
    assert load_party_config(path).characters[0].pronouns == "he/him"


@pytest.mark.parametrize("value", ["No", "0", '""'])
def test_invalid_sheet_alias_does_not_disappear(tmp_path, value):
    path = tmp_path / "party.yaml"
    path.write_text(f"characters:\n- name: Soma\n  sheet: Soma.md\n  sheet_name: {value}\n")
    with pytest.raises(ValueError, match="sheet_name"):
        load_party_config(path)


def test_sheet_alias_cannot_collide_with_another_roster_name(tmp_path):
    path = tmp_path / "party.yaml"
    path.write_text("""characters:
- name: Daein
  sheet: Daein.md
  sheet_name: Daien
- name: DAIEN
  sheet: DAIEN.md
""")
    with pytest.raises(ValueError, match="sheet_name.*DAIEN"):
        load_party_config(path)


# ── per-character aliases & strict unknown-key rejection (#722) ──────────────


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
    assert resolved.characters[1].aliases == []


def test_empty_aliases_writes_no_key(tmp_path):
    path = tmp_path / "party.yaml"
    save_party_config(path, PartyConfig(characters=[
        PartyCharacter(name="Daz", sheet="docs/Daz.md"),
    ]))
    assert "aliases" not in path.read_text(encoding="utf-8")


def test_unknown_character_and_root_keys_fail_loudly(tmp_path):
    path = tmp_path / "party.yaml"
    path.write_text(
        "characters:\n- name: Whistler\n  sheet: w.md\n  nickname: Bird\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="nickname"):
        load_party_config(path)

    path.write_text(
        "characters:\n- name: Whistler\n  sheet: w.md\nrogue_root: true\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="rogue_root"):
        load_party_config(path)


@pytest.mark.parametrize("raw_aliases", ['"Kenku"', '[""]', '["  "]', "[No]", "[0]"])
def test_invalid_aliases_rejected(tmp_path, raw_aliases):
    path = tmp_path / "party.yaml"
    path.write_text(
        f"characters:\n- name: Whistler\n  sheet: w.md\n  aliases: {raw_aliases}\n",
        encoding="utf-8",
    )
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

    # Collides with another PC's sheet_name
    path.write_text(
        "characters:\n"
        "- name: Daein\n  sheet: d.md\n  sheet_name: Daien\n"
        "- name: Whistler\n  sheet: w.md\n  aliases: [daien]\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Whistler.*Daein"):
        load_party_config(path)

    # Collides with own name or duplicate within same PC
    with pytest.raises(ValueError, match="aliases"):
        PartyConfig(characters=[PartyCharacter(name="Whistler", sheet="w.md", aliases=["whistler"])])
    with pytest.raises(ValueError, match="aliases"):
        PartyConfig(characters=[PartyCharacter(name="Whistler", sheet="w.md", aliases=["Kenku", "kenku"])])


def test_load_party_names_vs_load_pc_names_with_aliases(tmp_path):
    from campaignlib.party import load_party_names, load_pc_names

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




@pytest.mark.parametrize("authored", ['"000123"', '"123"', '123', 'null', None])
def test_dndbeyond_id_round_trips_as_canonical_text(tmp_path, authored):
    path = tmp_path / "party.yaml"
    text = "characters:\n- name: Soma\n  sheet: docs/Soma.md\n  sheet_name: Somma\n  aliases: [Hero]\n"
    if authored is not None:
        text += f"  dndbeyond_id: {authored}\n"
    path.write_text(text)
    config = load_party_config(path)
    expected = None if authored in ("null", None) else "123"
    assert config.characters[0].dndbeyond_id == expected

    save_party_config(path, config)
    assert load_party_config(path) == config
    assert config.characters[0].aliases == ["Hero"]
    assert config.characters[0].sheet_name == "Somma"
    if expected is None:
        assert "dndbeyond_id" not in path.read_text()
    else:
        assert "dndbeyond_id: '123'" in path.read_text()


@pytest.mark.parametrize("authored", ["true", "0", "-1", "1.2", '"12a"', '"１２"', '""'])
def test_invalid_dndbeyond_id_names_character_and_key(tmp_path, authored):
    path = tmp_path / "party.yaml"
    path.write_text(f"characters:\n- name: Soma\n  sheet: docs/Soma.md\n  dndbeyond_id: {authored}\n")
    with pytest.raises(ValueError, match=r"Soma.*dndbeyond_id.*positive decimal"):
        load_party_config(path)
