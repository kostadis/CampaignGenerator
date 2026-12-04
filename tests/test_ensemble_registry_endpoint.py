"""GET /api/ensemble/registry — the entity-registry status probe for the
Setup page's registry-migration UI.

Always 200, like /status: "no registry yet" and "registry is invalid" are
both states the frontend needs to *render*, not errors it needs to catch.
Mirrors tests/test_ensemble_gates.py's TestClient/monkeypatch.chdir style.
"""

from fastapi.testclient import TestClient

from server.main import app

client = TestClient(app)


def _write(path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def test_no_registry_reports_found_false(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    r = client.get("/api/ensemble/registry")
    assert r.status_code == 200
    body = r.json()
    assert body == {
        "found": False,
        "path": None,
        "error": "no entity registry at docs/entity_registry.yaml — run `registry init .`",
    }


def test_valid_registry_reports_counts_types_and_clean_check(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write(tmp_path / "docs" / "entity_registry.yaml", """\
version: 1
campaign: test
entities:
  - name: Grundar
    type: npc
    aliases: [Gru]
  - name: Kazryn Nyantani
    type: npc
    aliases: [Kazryn]
  - name: Velkynvelve
    type: location
""")

    r = client.get("/api/ensemble/registry")
    assert r.status_code == 200
    body = r.json()
    assert body["found"] is True
    assert body["path"] == "docs/entity_registry.yaml"
    assert body["error"] is None
    assert body["entity_count"] == 3
    assert body["alias_count"] == 2  # Gru + Kazryn; Velkynvelve has none
    assert body["types"] == {"npc": 2, "location": 1}
    assert body["check"]["grouping"] == []
    assert body["check"]["fuzzy"] == []
    assert body["check"]["clean"] is True


def test_reviewed_drift_and_skipped_map_surface_separately(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write(tmp_path / "docs" / "entity_registry.yaml", """\
version: 1
entities:
  - name: Grundar
    type: npc
  - name: Kazryn Nyantani
    type: npc
""")
    _write(tmp_path / "docs/ensemble/aliases.json", '{"Grundar": ["Unregistered Garble"]}')
    url = "/api/ensemble/registry"
    check = client.get(url).json()["check"]
    assert check["grouping"] == [] and check["clean"] is True
    assert check["missing_from_registry"] == []
    assert [notice["path"] for notice in check["source_notices"]] == ["docs/ensemble/aliases.json"]

    _write(tmp_path / "docs/ensemble/.alias_decisions.json",
           '{"decisions":[{"status":"approved","canonical":"Grundar","candidates":["Grundar","Kazryn Nyantani"]}]}')
    changed = client.get(url).json()["check"]
    assert len(changed["grouping"]) == 1 and "alias-decisions" in changed["grouping"][0]
    assert changed["clean"] is False
    assert changed["source_notices"] == check["source_notices"]


def test_invalid_registry_reports_error_with_no_counts(tmp_path, monkeypatch):
    """An identity collision (two entities claiming the same normalized name)
    fails campaignlib.registry.validate() — load_registry raises ValueError.
    The endpoint must still answer 200 and found:true (the file IS there),
    just with an error and no counts/check computed off a Registry that was
    never actually returned."""
    monkeypatch.chdir(tmp_path)
    _write(tmp_path / "docs" / "entity_registry.yaml", """\
version: 1
entities:
  - name: Grundar
    type: npc
    aliases: [Gru]
  - name: Gru
    type: npc
""")

    r = client.get("/api/ensemble/registry")
    assert r.status_code == 200
    body = r.json()
    assert body["found"] is True
    assert body["path"] == "docs/entity_registry.yaml"
    assert body["error"]
    assert "identity collision" in body["error"]
    assert "entity_count" not in body
    assert "check" not in body
