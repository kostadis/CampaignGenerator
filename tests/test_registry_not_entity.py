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
