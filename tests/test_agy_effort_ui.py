"""FastAPI router forwarding and static UI parity guardrails for ``agy`` (Feature 059).

Covers Constitution Principle XI: every FastAPI config/selection endpoint,
router command builder, and backend-aware Vue UI surface exposes ``agy`` and
``agy_effort`` with independent per-backend persistence.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from campaignlib.selection import AGY_EFFORTS, BACKENDS
from server.main import app
from server.platform_config_service import PlatformConfigService, TRACKED_CONFIG_NAME
from server.session_editor_config_shared import (
    BackendProfile,
    Backends,
    SessionEditorConfig,
)


ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


# ── FastAPI /config/models & router command builders ───────────────────────


def _platform(tmp_path: Path) -> PlatformConfigService:
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / TRACKED_CONFIG_NAME).write_text(
        "documents:\n  - label: world_state\n    path: docs/world_state.md\n",
        encoding="utf-8",
    )
    return PlatformConfigService(tmp_path)


def test_config_models_route_publishes_agy_backend_and_efforts(monkeypatch, tmp_path):
    platform = _platform(tmp_path)
    monkeypatch.setattr(app.state, "platform", platform, raising=False)
    r = client.get("/api/config/models")
    assert r.status_code == 200
    body = r.json()
    assert "agy" in body["backends"]
    assert body["backends"] == list(BACKENDS)
    assert body["agy_efforts"] == list(AGY_EFFORTS)


def test_editor_config_persists_agy_profile_independently():
    cfg = SessionEditorConfig(
        backends=Backends(
            active="agy",
            agy=BackendProfile(model="gemini-4-neon-high", agy_effort="high"),
            codex_cli=BackendProfile(model="gpt-5-codex", codex_reasoning_effort="max"),
            claude_code=BackendProfile(claude_code_effort="low"),
        )
    )
    assert cfg.backends.profile_for("agy").model == "gemini-4-neon-high"
    assert cfg.backends.profile_for("agy").agy_effort == "high"
    assert cfg.backends.profile_for("codex-cli").codex_reasoning_effort == "max"
    assert cfg.backends.profile_for("claude-code").claude_code_effort == "low"
    assert BackendProfile(agy_effort="medium").is_empty() is False


def test_grounding_route_forwards_agy_and_agy_effort(monkeypatch, tmp_path):
    platform = _platform(tmp_path)
    platform.update_runtime({
        "default_backend": "agy",
        "default_model": "gemini-4-neon-high",
        "default_agy_effort": "xhigh",
    })
    monkeypatch.setattr(app.state, "platform", platform, raising=False)
    captured: dict = {}

    async def fake_stream(cmd, cwd=None, env_extra=None, on_complete=None):
        captured["cmd"] = cmd
        if on_complete:
            on_complete(0)
        return
        yield

    monkeypatch.setattr("server.routers.grounding.stream_subprocess", fake_stream)
    r = client.get("/api/grounding/run/campaign-state", params={"input": "docs/x.md"})
    assert r.status_code == 200, r.text
    _ = r.text
    cmd = captured["cmd"]
    assert "--backend" in cmd and cmd[cmd.index("--backend") + 1] == "agy"
    assert "--model" in cmd and cmd[cmd.index("--model") + 1] == "gemini-4-neon-high"
    assert "--agy-effort" in cmd and cmd[cmd.index("--agy-effort") + 1] == "xhigh"


def test_ensemble_backend_args_forwards_agy_effort(tmp_path):
    from server.routers import ensemble as ens

    platform = _platform(tmp_path)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(platform=platform)))
    args = ens._backend_args(
        "agy", "gemini-4-neon-medium", req, agy_effort="high"
    )
    assert args == [
        "--backend", "agy", "--model", "gemini-4-neon-medium", "--agy-effort", "high",
    ]


def test_scene_editor_selection_args_forwards_agy_profile(tmp_path):
    from server.routers import scene_editor as se

    platform = _platform(tmp_path)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(platform=platform)))
    cfg = SimpleNamespace(
        backends=Backends(
            active="agy",
            agy=BackendProfile(model="gemini-4-neon-high", agy_effort="max"),
        )
    )
    args = se._selection_args(req, cfg)
    assert args == [
        "--backend", "agy", "--model", "gemini-4-neon-high", "--agy-effort", "max",
    ]


# ── Static UI parity guardrails (Principle XI) ─────────────────────────────


SELECTOR_OWNERS = (
    "frontend/src/components/layout/AppSidebar.vue",
    "frontend/src/components/shared/SelectionPanel.vue",
    "frontend/src/components/scene-editor/KnobDrawer.vue",
    "frontend/src/views/session/SessionDocEditor.vue",
    "frontend/src/views/ensemble/EnsembleSetup.vue",
    "frontend/src/views/ensemble/useEnsembleRun.ts",
)

FIXED_CHOICE_SURFACES = (
    "frontend/src/components/layout/AppSidebar.vue",
    "frontend/src/components/shared/SelectionPanel.vue",
    "frontend/src/components/scene-editor/KnobDrawer.vue",
    "frontend/src/views/ensemble/EnsembleSetup.vue",
)

EFFORT_TOKENS = ("agyEffort", "agy_effort")


def test_store_hydrates_server_published_agy_vocabulary():
    source = _source("frontend/src/stores/config.ts")
    assert "'agy'" in source
    assert "agy_efforts" in source
    assert "agyEfforts" in source
    assert "default_agy_effort" in source


@pytest.mark.parametrize("relative", SELECTOR_OWNERS)
def test_every_selector_owner_exposes_agy_effort(relative):
    source = _source(relative)
    assert any(token in source for token in EFFORT_TOKENS), (
        f"{relative} lacks agy effort handling (Principle XI)"
    )


@pytest.mark.parametrize("relative", FIXED_CHOICE_SURFACES)
def test_agy_selectors_use_fixed_selects_with_default_option(relative):
    source = _source(relative)
    assert "Antigravity default" in source
    assert "<select" in source


def test_selection_panel_preserves_agy_effort_on_save_and_clear_batch():
    source = _source("frontend/src/components/shared/SelectionPanel.vue")
    assert "agy_effort_origin" in source
    assert "resolved.backend === 'agy'" in source
    save_fn = source.split("async function save()")[1].split("async function")[0]
    assert "agy_effort:" in save_fn
    clear_batch_fn = source.split("async function clearBatchSelection()")[1].split("function beginEdit")[0]
    assert "agy_effort:" in clear_batch_fn


def test_backend_model_picker_and_views_include_agy():
    assert "'agy'" in _source("frontend/src/components/shared/BackendModelPicker.vue")
    assert "'agy'" in _source("frontend/src/views/npcs/NpcDossiers.vue")
    assert "agy_effort" in _source("frontend/src/views/grounding/SummaryNative.vue")
    assert "agy_effort" in _source("frontend/src/views/grounding/Threads.vue")
    assert "'agy'" in _source("frontend/src/views/session/ReviewAssemble.vue")
    assert "Antigravity run:" in _source("frontend/src/components/shared/StreamOutput.vue")
    graph = _source("frontend/src/views/prep/ConnectionGraph.vue")
    assert "AgyRunIdentity" in graph
    assert "agy_effort_source" in graph


def test_http_selection_roundtrip_and_409_refusals(monkeypatch, tmp_path):
    """End-to-end FastAPI HTTP checks for selection persistence, runtime PUT, and 409 refusals."""
    platform = _platform(tmp_path)
    monkeypatch.setattr(app.state, "platform", platform, raising=False)
    monkeypatch.chdir(tmp_path)

    # PUT /api/config/runtime accepts default_agy_effort independently.
    r_rt = client.put(
        "/api/config/runtime",
        json={"values": {
            "default_backend": "agy",
            "default_agy_effort": "high",
            "default_codex_reasoning_effort": "max",
        }},
    )
    assert r_rt.status_code == 200, r_rt.text
    r_res = client.get("/api/connections/selection/resolved")
    assert r_res.status_code == 200
    body = r_res.json()
    assert body["backend"] == "agy"
    assert body["agy_effort"] == "high"
    assert body["agy_effort_override"] is True
    assert "batch" not in body

    # Service selection PUT preserves all backend efforts independently; DELETE clears.
    r_put = client.put(
        "/api/grounding/selection",
        json={
            "backend": "agy",
            "model": "gemini-4-neon-high",
            "batch": None,
            "codex_reasoning_effort": "low",
            "claude_code_effort": "medium",
            "claude_code_thinking": None,
            "agy_effort": "xhigh",
        },
    )
    assert r_put.status_code == 200, r_put.text
    r_get = client.get("/api/grounding/selection")
    assert r_get.status_code == 200
    sel = r_get.json()
    assert sel["agy_effort"] == "xhigh"
    assert sel["codex_reasoning_effort"] == "low"
    assert sel["claude_code_effort"] == "medium"

    r_del = client.delete("/api/grounding/selection")
    assert r_del.status_code == 200
    assert client.get("/api/grounding/selection").json()["agy_effort"] is None

    # HTTP 409 refusal on projections /threads/run/group-propose with mismatched agy_effort.
    (tmp_path / "docs" / "summaries").mkdir(parents=True, exist_ok=True)
    r_409 = client.get(
        "/api/projections/threads/run/group-propose",
        params={"since": 1, "until": 2, "backend": "anthropic", "agy_effort": "high"},
    )
    assert r_409.status_code == 409, r_409.text
