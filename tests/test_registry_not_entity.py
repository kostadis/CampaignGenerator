from campaignlib.registry import load_registry
from entity_registry.registry import main
from pipelines.summary_native.npc_forms import build_form_index


def test_mark_not_entity_records_ruling_and_distinguishes_other_types(tmp_path):
    path = tmp_path / "docs" / "entity_registry.yaml"
    path.parent.mkdir()
    path.write_text("entities:\n- name: Gray Ghosts\n  type: faction\n  aliases: [Ghosts]\n")
    assert main(["mark-not-entity", str(tmp_path), "Derro Patrol", "--reason", "group",
                 "--note", "GM ruling"]) == 0
    registry = load_registry(path)
    assert registry.not_entities == {"Derro Patrol": {"reason": "group", "note": "GM ruling"}}
    index = build_form_index(registry, [], frozenset(), {})
    assert index.global_status("Derro Patrol") == (False, "ruled not an entity")
    assert index.global_status("ghosts") == (False, "registered as faction")
    assert index.global_status("Unruled") == (False, "not in registry")
    saved = path.read_bytes()
    assert main(["mark-not-entity", str(tmp_path), "Ghosts", "--reason", "group"]) == 1
    assert path.read_bytes() == saved


def test_registry_check_reports_hand_edited_entity_conflict(tmp_path, capsys):
    path = tmp_path / "docs" / "entity_registry.yaml"
    path.parent.mkdir()
    path.write_text("entities:\n- name: Gray Ghosts\n  type: faction\n  aliases: [Ghosts]\n"
                    "not_entities:\n  Ghosts: {reason: group}\n")
    assert main(["check", str(tmp_path)]) == 1
    assert "ruled not an entity and registered as 'Gray Ghosts'" in capsys.readouterr().err


def test_mark_not_entity_acquires_exclusive_lock_with_authority_enabled(tmp_path):
    # Regression for #745: mark-not-entity must be in writers / exclusive lock list
    # so authority-enabled campaigns do not fail with AUTH_LOCK_UPGRADE.
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "authority.yaml").write_text("schema_version: 1\n", encoding="utf-8")
    (docs / "authority").mkdir()
    path = docs / "entity_registry.yaml"
    path.write_text("entities:\n- name: Gray Ghosts\n  type: faction\n", encoding="utf-8")
    assert main([
        "mark-not-entity", str(tmp_path), "Crazed Earth Elemental", "Basilisk",
        "--reason", "monster-type", "--note", "Generic combat encounter",
    ]) == 0
    registry = load_registry(path)
    assert set(registry.not_entities) == {"Crazed Earth Elemental", "Basilisk"}
