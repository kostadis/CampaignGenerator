"""Verify that the web and terminal expose the same decision operations."""
import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI


def post(application, data):
    async def send():
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post("/decisions/run", json=data)

    return asyncio.run(send())


@pytest.mark.parametrize(
    "operation, fields, expected_flags",
    [
        (
            "init",
            {"snapshot": "/snapshot", "reviewed_bundle": "/bundle.yml"},
            ["--snapshot", "/snapshot", "--reviewed-bundle", "/bundle.yml"],
        ),
        (
            "preview",
            {"proposal": "/proposal.yml", "output": "/preview.yml"},
            ["--proposal", "/proposal.yml", "--output", "/preview.yml"],
        ),
        (
            "verdict",
            {"preview": "/preview.yml"},
            ["--preview", "/preview.yml"],
        ),
        (
            "verdict",
            {"preview": "/preview.yml", "verdict": "/verdict.yml"},
            ["--preview", "/preview.yml", "--verdict", "/verdict.yml"],
        ),
        (
            "apply",
            {"preview": "/preview.yml", "verdict": "/verdict.yml"},
            ["--preview", "/preview.yml", "--verdict", "/verdict.yml"],
        ),
        ("rebuild", {"output": "/views"}, ["--output", "/views"]),
        ("status", {"output": "/views"}, ["--output", "/views"]),
        (
            "answered",
            {"move_id": "maerimydra.mother.1", "prep_date": "2026-11-27"},
            ["--move-id", "maerimydra.mother.1", "--prep-date", "2026-11-27"],
        ),
    ],
)
def test_web_invokes_equivalent_cli_and_forwards_result(monkeypatch, operation, fields, expected_flags):
    from server.routers import story

    calls = []
    result = json.dumps({"status": "refused", "error": "stale_preview: preview again"})
    result_frame = f"data: {json.dumps(result)}\n\n"

    async def stream(command, **kwargs):
        calls.append((command, kwargs))
        yield result_frame
        yield 'event: done\ndata: {"returncode": 1}\n\n'

    monkeypatch.setattr(story, "console_script", lambda name: name)
    monkeypatch.setattr(story, "stream_subprocess", stream)
    application = FastAPI()
    application.include_router(story.router)
    response = post(application, {"operation": operation, "campaign_dir": "/campaign", **fields})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert result_frame in response.text
    assert '"returncode": 1' in response.text
    assert calls == [
        (["story_decision", operation, "--campaign-dir", "/campaign", *expected_flags, "--json"],
         {"save_run_log": False}),
    ]


def test_web_rejects_invalid_decision_requests(monkeypatch):
    from server.routers import story

    def unexpected(*args, **kwargs):
        pytest.fail("invalid request spawned a subprocess")

    monkeypatch.setattr(story, "stream_subprocess", unexpected)
    application = FastAPI()
    application.include_router(story.router)
    for data in [
        {"operation": "apply", "preview": "/preview.yml"},
        {"operation": "verdict", "preview": "/preview.yml", "verdict": " "},
        {"operation": "status", "output": "/views", "snapshot": "/unrelated"},
        {"operation": "preview", "proposal": "/propo\x00sal", "output": "/preview.yml"},
    ]:
        assert post(application, {"campaign_dir": "/campaign", **data}).status_code == 422


def test_cli_verdict_omission_and_refusal(monkeypatch, capsys):
    from pipelines.story import decision_cli

    def verdict(campaign_dir, preview_file, verdict_file):
        assert campaign_dir == Path("/campaign")
        assert preview_file == Path("/preview.yml")
        if verdict_file is None:
            return {"status": "open_review"}
        assert verdict_file == Path("/verdict.yml")
        raise ValueError("stale_preview: preview again")

    monkeypatch.setattr(decision_cli.decision_workflow, "verdict", verdict)
    argv = ["verdict", "--campaign-dir", "/campaign", "--preview", "/preview.yml", "--json"]
    assert decision_cli.main(argv) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "open_review"}
    assert decision_cli.main([*argv, "--verdict", "/verdict.yml"]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "status": "refused",
        "error": "stale_preview: preview again",
    }
