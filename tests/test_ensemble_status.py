"""Integration tests for /api/ensemble/status — disk-derived stage state (FR-002)."""

import json

from fastapi.testclient import TestClient

from server.main import app

client = TestClient(app)


def test_status_extract_current_then_complete(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "docs/chapters").mkdir(parents=True)
    (tmp_path / "docs/chapters/chapter_01.md").write_text("# ch1")

    # No run yet → extract is the current stage.
    r = client.get("/api/ensemble/status")
    assert r.status_code == 200
    body = r.json()
    assert body["current_stage"] == "extract"
    assert [s["id"] for s in body["stages"]] == ["extract", "bundle", "synthesize"]
    assert next(s for s in body["stages"] if s["id"] == "extract")["status"] == "not_started"

    # Extraction artifacts appear on disk → status flips to complete with no caching.
    pc = tmp_path / "docs/ensemble/per_chapter/chapter_01"
    pc.mkdir(parents=True)
    (pc / "merged.json").write_text(json.dumps({"facts": []}))

    body2 = client.get("/api/ensemble/status").json()
    extract = next(s for s in body2["stages"] if s["id"] == "extract")
    assert extract["status"] == "complete"
    assert extract["artifacts"] == 1
    assert body2["current_stage"] == "bundle"


def test_status_retires_mtime_review_stage(tmp_path, monkeypatch):
    """#137: /api/ensemble/status no longer reports a mtime-derived review/promoted stage."""
    monkeypatch.chdir(tmp_path)
    pc = tmp_path / "docs/ensemble/per_chapter/chapter_01"
    pc.mkdir(parents=True)
    (pc / "merged.json").write_text(json.dumps({"facts": []}))
    dossiers = tmp_path / "docs/ensemble/state_dossiers"
    dossiers.mkdir(parents=True)
    (dossiers / "npc_foo.md").write_text("# Foo")
    drafts = tmp_path / "docs/ensemble/drafts"
    drafts.mkdir(parents=True)
    (drafts / "world_state_draft.md").write_text("# draft")
    (tmp_path / "docs/world_state.md").write_text("# live")

    body = client.get("/api/ensemble/status").json()
    assert [s["id"] for s in body["stages"]] == ["extract", "bundle", "synthesize"]
    assert body["current_stage"] == "synthesize"
    assert all("promoted" not in s for s in body["stages"])
    synth = next(s for s in body["stages"] if s["id"] == "synthesize")
    assert synth["status"] == "complete"
    assert synth["drafts"] == ["world_state"]
