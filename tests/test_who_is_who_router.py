"""FastAPI router tests for /api/who-is-who/* (US5 / Principle XI parity)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.routers import who_is_who as router_mod


def _make_client(monkeypatch, captured: list[list[str]]) -> TestClient:
    app = FastAPI()
    app.include_router(router_mod.router, prefix="/api/who-is-who")

    async def fake_stream(cmd, **kwargs):
        captured.append(list(cmd))
        yield 'event: done\ndata: {"returncode": 0}\n\n'

    monkeypatch.setattr(router_mod, "stream_subprocess", fake_stream)
    monkeypatch.setattr(router_mod, "console_script", lambda name: f"/bin/{name}")
    return TestClient(app)


def test_status_discovers_cli_prepared_run(tmp_path: Path, monkeypatch):
    captured: list[list[str]] = []
    client = _make_client(monkeypatch, captured)

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "payload.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "campaign_name": "TestCamp",
                "source_mode": "summaries",
                "cross_chapter_enabled": True,
                "chapters": {
                    "03": {"chapter": 3, "file": "summaries/003.md", "text": "x", "questions": [{"id": "q1"}]},
                    "25": {"chapter": 25, "file": "summaries/025.md", "text": "y", "questions": [{"id": "q2"}]},
                },
            }
        ),
        encoding="utf-8",
    )
    resp = client.get("/api/who-is-who/status", params={"run_dir": str(run_dir)})
    assert resp.status_code == 200
    body = resp.json()
    assert body["exists"] is True
    assert body["stage"] == "prepared"
    assert body["chapters"] == [3, 25]
    assert body["question_count"] == 2


def test_run_refuses_empty_arms_or_chapters_422(tmp_path: Path, monkeypatch):
    captured: list[list[str]] = []
    client = _make_client(monkeypatch, captured)

    r1 = client.post(
        "/api/who-is-who/run",
        json={"run_dir": str(tmp_path / "run"), "arms": [], "chapters": [25]},
    )
    assert r1.status_code == 422

    r2 = client.post(
        "/api/who-is-who/run",
        json={"run_dir": str(tmp_path / "run"), "arms": ["context"], "chapters": []},
    )
    assert r2.status_code == 422
    assert captured == []


def test_run_refuses_incompatible_backend_batch_409(tmp_path: Path, monkeypatch):
    captured: list[list[str]] = []
    client = _make_client(monkeypatch, captured)

    resp = client.post(
        "/api/who-is-who/run",
        json={
            "run_dir": str(tmp_path / "run"),
            "arms": ["context"],
            "chapters": [25],
            "backend": "dgx",
            "model": "qwen3-next",
            "batch": True,
        },
    )
    assert resp.status_code == 409
    assert captured == []


def test_full_cli_flag_parity_across_all_endpoints(tmp_path: Path, monkeypatch):
    captured: list[list[str]] = []
    client = _make_client(monkeypatch, captured)

    # 1. prepare
    r_prep = client.post(
        "/api/who-is-who/prepare",
        json={
            "campaign_dir": str(tmp_path / "camp"),
            "questions": str(tmp_path / "q.json"),
            "run_dir": str(tmp_path / "run"),
            "source": "chapters",
            "max_cross_hits": 3,
            "no_index": True,
            "force": True,
        },
    )
    assert r_prep.status_code == 200
    cmd_prep = captured[-1]
    assert cmd_prep[:2] == ["/bin/who_is_who", "prepare"]
    assert "--source" in cmd_prep and "chapters" in cmd_prep
    assert "--max-cross-hits" in cmd_prep and "3" in cmd_prep
    assert "--no-index" in cmd_prep and "--force" in cmd_prep

    # 2. run (including claude_code_thinking & claude_code_effort!)
    r_run = client.post(
        "/api/who-is-who/run",
        json={
            "run_dir": str(tmp_path / "run"),
            "arms": ["context", "cross_chapter"],
            "chapters": [3, 25],
            "workers": 2,
            "max_tokens": 8192,
            "backend": "claude-code",
            "model": "claude-sonnet-4-6",
            "claude_code_effort": "medium",
            "claude_code_thinking": False,
            "force": True,
        },
    )
    assert r_run.status_code == 200
    cmd_run = captured[-1]
    assert cmd_run[:2] == ["/bin/who_is_who", "run"]
    assert "--arm" in cmd_run and "cross_chapter" in cmd_run
    assert "--chapters" in cmd_run and "3" in cmd_run and "25" in cmd_run
    assert "--backend" in cmd_run and "claude-code" in cmd_run
    assert "--claude-code-effort" in cmd_run and "medium" in cmd_run
    assert "--no-claude-code-thinking" in cmd_run
    assert "--force" in cmd_run

    # 3. evaluate
    r_eval = client.post("/api/who-is-who/evaluate", json={"run_dir": str(tmp_path / "run")})
    assert r_eval.status_code == 200
    assert captured[-1][:2] == ["/bin/who_is_who", "evaluate"]

    # 4. cards (including review_pages_dir!)
    r_cards = client.post(
        "/api/who-is-who/cards",
        json={
            "run_dir": str(tmp_path / "run"),
            "out_dir": str(tmp_path / "cards"),
            "arm": "cross_chapter",
            "review_id": "rev-1",
            "include_distinct": True,
            "build_bundle": True,
            "review_pages_dir": str(tmp_path / "rp-skill"),
            "force": True,
        },
    )
    assert r_cards.status_code == 200
    cmd_cards = captured[-1]
    assert cmd_cards[:2] == ["/bin/who_is_who", "cards"]
    assert "--review-pages-dir" in cmd_cards
    assert "--build-bundle" in cmd_cards and "--include-distinct" in cmd_cards

    # 5. record
    r_rec = client.post(
        "/api/who-is-who/record",
        json={
            "campaign_dir": str(tmp_path / "camp"),
            "decisions": str(tmp_path / "dec.json"),
            "map_path": str(tmp_path / "map.json"),
            "dry_run": True,
            "force": True,
        },
    )
    assert r_rec.status_code == 200
    cmd_rec = captured[-1]
    assert cmd_rec[:2] == ["/bin/who_is_who", "record"]
    assert "--dry-run" in cmd_rec and "--force" in cmd_rec
