"""Verify transport parity without needing a real campaign or a model."""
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
            return await client.post("/run", json=data)

    return asyncio.run(send())


@pytest.mark.parametrize(
    "operation, fields, expected",
    [
        (
            "preview",
            {"campaign_dir": "/campaign", "selection": "/selected.yml", "output": "/preview"},
            ["--campaign-dir", "/campaign", "--selection", "/selected.yml", "--output", "/preview"],
        ),
        (
            "prepare",
            {
                "campaign_dir": "/campaign", "preview": "/preview/preview.yml",
                "output": "/candidate", "dispositions": "/rulings.yml",
            },
            [
                "--campaign-dir", "/campaign", "--preview", "/preview/preview.yml",
                "--output", "/candidate", "--dispositions", "/rulings.yml",
            ],
        ),
        (
            "rebuild",
            {"snapshot": "/candidate", "output": "/views"},
            ["--snapshot", "/candidate", "--output", "/views"],
        ),
        (
            "rehearse",
            {"sandbox_dir": "/disposable", "snapshot": "/candidate"},
            ["--sandbox-dir", "/disposable", "--snapshot", "/candidate"],
        ),
    ],
)
def test_web_invokes_equivalent_cli_and_forwards_result(monkeypatch, operation, fields, expected):
    from server.routers import story

    calls = []
    result = {"status": "refused", "error": "Re-preview changed inputs"}
    result_frame = f"data: {json.dumps(json.dumps(result))}\n\n"

    async def stream(command, **kwargs):
        calls.append((command, kwargs))
        yield result_frame
        yield 'event: done\ndata: {"returncode": 1}\n\n'

    monkeypatch.setattr(story, "console_script", lambda name: name)
    monkeypatch.setattr(story, "stream_subprocess", stream)
    application = FastAPI()
    application.include_router(story.router)
    response = post(application, {"operation": operation, **fields})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert result_frame in response.text
    assert '"returncode": 1' in response.text
    assert calls == [(["story_migration", operation, *expected, "--json"], {"save_run_log": False})]


def test_web_rejects_missing_and_out_of_scope_operation_fields(monkeypatch):
    from server.routers import story

    def unexpected(*args, **kwargs):
        pytest.fail("invalid request spawned a subprocess")

    monkeypatch.setattr(story, "stream_subprocess", unexpected)
    application = FastAPI()
    application.include_router(story.router)
    assert post(application, {"operation": "preview", "campaign_dir": "/campaign"}).status_code == 422
    assert post(application, {
        "operation": "rehearse", "sandbox_dir": "", "snapshot": "/candidate",
    }).status_code == 422
    assert post(application, {
        "operation": "rebuild", "snapshot": "/candidate", "output": "/views",
        "campaign_dir": "/campaign",
    }).status_code == 422


def test_cli_serializes_results_and_refusals(monkeypatch, capsys):
    from pipelines.story import cli

    def rebuild(snapshot, output):
        assert snapshot == Path("/candidate")
        if output == Path("/existing"):
            raise ValueError("output already exists")
        return {"status": "ready", "reviews": [{"status": "unresolved"}]}

    monkeypatch.setattr(cli.migration, "rebuild", rebuild)
    argv = ["rebuild", "--snapshot", "/candidate", "--json"]
    assert cli.main([*argv, "--output", "/views"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "status": "ready", "reviews": [{"status": "unresolved"}],
    }
    assert cli.main([*argv, "--output", "/existing"]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "status": "refused", "error": "output already exists",
    }
