import json

from entity_registry.registry import main


def test_reviewed_evidence_wins_over_ensemble(tmp_path, capsys):
    assert main(["init", str(tmp_path)]) == 0
    docs = tmp_path / "docs"
    ensemble = docs / "ensemble"
    ensemble.mkdir()
    (ensemble / "aliases.json").write_text('{"Stale Person":["Stale Alias"]}')
    (ensemble / "merged.json").write_text('[{"subject":"Stale Person","fact":"arrived before sunset."}]')
    evidence = docs / "npcs/summary_native/ch001-001/evidence"
    evidence.mkdir(parents=True)
    (evidence / "npc_known.md").write_text(
        "---\nsubject: New Person\nexclusion: not in registry\nn_entries: 1\nn_scenes: 2\n---\n"
        "- Source: docs/summaries/001-test.md (line 4)\n"
    )
    (docs / "aliases.json").write_text('{"Projection Person":["Projection Alias"]}')
    (docs / "entity_inventory.md").write_text(
        "<!-- GENERATED from docs/entity_registry.yaml -->\n- **Projection Person** / **Projection Alias**\n"
    )
    capsys.readouterr()
    assert main(["triage-candidates", str(tmp_path), "--min-count", "2"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["generated_from"] == ["docs/npcs/summary_native/*/evidence"]
    assert [(c["surface"], c["count"]) for c in report["candidates"]] == [("New Person", 3)]
    assert "docs/summaries/001-test.md (line 4)" in report["candidates"][0]["sources"]
    assert main(["triage-candidates", str(tmp_path), "--source", "ensemble"]) == 0
    forced = json.loads(capsys.readouterr().out)
    assert forced["generated_from"] == ["docs/ensemble/merged.json"]
    assert "Stale" in {candidate["surface"] for candidate in forced["candidates"]}
    assert main(["check", str(tmp_path)]) == 0
    output = capsys.readouterr().out
    assert "New Person" in output
    assert "Stale" not in output and "Projection" not in output


def test_module_inventory_divergence_and_distinct_aliases_are_informational(tmp_path, capsys):
    docs = tmp_path / "docs"
    background = docs / "background"
    background.mkdir(parents=True)
    (docs / "entity_registry.yaml").write_text(
        "version: 1\nentities:\n"
        "  - {name: Barthen, type: npc, aliases: [Elmina Barthen]}\n"
        "  - {name: Shop, type: location, aliases: [Elmina Barthens]}\n"
        "distinct:\n  - [Barthen, Shop]\n"
    )
    (background / "book-inventory.md").write_text("- **Barthen** / **Elmina Barthens**\n")
    assert main(["check", str(tmp_path)]) == 0
    output = capsys.readouterr().out
    assert "Departures from module inventories (informational)" in output
    assert "possible fragmentation" not in output


def test_summary_native_triage_includes_known_additions(tmp_path, capsys):
    assert main(["init", str(tmp_path)]) == 0
    evidence = tmp_path / "docs/npcs/summary_native/ch001-001/evidence"
    evidence.mkdir(parents=True)
    (evidence / "npc_new.md").write_text(
        "---\nsubject: New Person\nexclusion: not in registry\nn_entries: 1\nn_scenes: 1\n---\n"
        "- Source: docs/summaries/001-test.md (line 4)\n",
        encoding="utf-8",
    )
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "vtt_known_additions.md").write_text(
        "# Known additions\n\n- **Philemon** — mentioned on VTT\n- **New Person** — also heard on VTT\n",
        encoding="utf-8",
    )
    capsys.readouterr()
    assert main(["triage-candidates", str(tmp_path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert "docs/npcs/summary_native/*/evidence" in report["generated_from"]
    assert "notes/vtt_known_additions.md" in report["generated_from"]
    by_surface = {c["surface"]: c for c in report["candidates"]}
    assert by_surface["Philemon"]["count"] == 1
    assert by_surface["Philemon"]["sources"] == ["notes/vtt_known_additions.md:3"]
    assert by_surface["New Person"]["count"] == 3  # 2 from evidence + 1 from known_additions
    assert "notes/vtt_known_additions.md:4" in by_surface["New Person"]["sources"]

