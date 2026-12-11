"""Model compatibility, effort precedence, timeout validation, and telemetry for ``agy``.

Covers User Story 3 (``compatible(model, "agy")``, ``resolve_cli_model``,
``resolve_cli_agy_effort``, ``CG_AGY_MODEL``, ``CG_AGY_EFFORT``,
``CG_AGY_TIMEOUT``, ``--print-timeout``, and ``AgyRunIdentity``).
Server selection/config tests (User Story 4) are appended in Phase 6.
"""

from __future__ import annotations

import argparse
from types import SimpleNamespace

import pytest

from campaignlib.api import client as client_mod
from campaignlib.api.agy_cli import (
    DEFAULT_AGY_TIMEOUT,
    AgyCliError,
    AgyRunIdentity,
    _AgyCliClient,
    _timeout_seconds,
)
from campaignlib.selection import AGY_EFFORTS, compatible
from tests.helpers.fake_agy_cli import FakeAgyCli


# ── Model compatibility & CLI model resolution ─────────────────────────────


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("gemini-4-neon-high", True),
        ("gemini-4-neon-medium", True),
        ("gemini-pro-orchestrator", True),
        ("claude-opus-5-5-high", True),
        ("claude-sonnet-5-5-medium", True),
        ("qwen/qwen3-next-80b", False),
        ("Qwen/Qwen3-Next-80B", False),
        ("openai/gpt-5", False),
        (None, True),
    ],
)
def test_agy_model_compatibility_rules(model, expected):
    assert compatible(model, "agy") is expected


def test_resolve_cli_model_for_agy_omits_legacy_default_and_honors_env(monkeypatch):
    monkeypatch.delenv("CG_AGY_MODEL", raising=False)
    args = argparse.Namespace(backend="agy", model=None)
    intent = client_mod.resolve_cli_model(args, legacy_default="claude-sonnet-4-6")
    assert intent.backend == "agy"
    assert intent.effective_model is None
    assert intent.requested_model is None

    # Explicit bare Gemini or Antigravity-hosted Claude model is preserved.
    for explicit in ("gemini-4-neon-high", "claude-opus-5-5-high"):
        intent = client_mod.resolve_cli_model(
            argparse.Namespace(backend="agy", model=explicit),
            legacy_default="claude-sonnet-4-6",
        )
        assert intent.effective_model == explicit
        assert intent.requested_model == explicit

    # Slash-namespaced model id fails closed before client construction.
    with pytest.raises(ValueError, match="incompatible with backend 'agy'"):
        client_mod.resolve_cli_model(
            argparse.Namespace(backend="agy", model="qwen/qwen3-next-80b"),
            legacy_default="claude-sonnet-4-6",
        )


def test_cg_agy_model_env_precedence_and_refusal(monkeypatch, tmp_path):
    """Explicit model > CG_AGY_MODEL > omitted; incompatible CG_AGY_MODEL refuses."""
    fake = FakeAgyCli(tmp_path, response=FakeAgyCli.direct("ok"))
    fake.install(monkeypatch)

    monkeypatch.setenv("CG_AGY_MODEL", "gemini-4-carbon-medium")
    client = _AgyCliClient()
    client.messages.create(
        model=None,
        max_tokens=100,
        system="s",
        messages=[{"role": "user", "content": "u"}],
    )
    assert fake.last_call is not None
    assert fake.last_call.flag_value("--model") == "gemini-4-carbon-medium"
    assert client.last_run_identity is not None
    assert client.last_run_identity.model == "gemini-4-carbon-medium"
    assert client.last_run_identity.model_source == "environment"

    # Explicit model overrides CG_AGY_MODEL.
    client.messages.create(
        model="claude-opus-5-5-high",
        max_tokens=100,
        system="s",
        messages=[{"role": "user", "content": "u"}],
    )
    assert fake.last_call.flag_value("--model") == "claude-opus-5-5-high"
    assert client.last_run_identity.model_source == "explicit"

    # Slash-namespaced CG_AGY_MODEL refuses before spawning child.
    before = fake.call_count
    monkeypatch.setenv("CG_AGY_MODEL", "openrouter/bad-model")
    with pytest.raises(AgyCliError, match="incompatible with vendor-namespaced"):
        client.messages.create(
            model=None,
            max_tokens=100,
            system="s",
            messages=[{"role": "user", "content": "u"}],
        )
    assert fake.call_count == before


# ── Effort resolution & cross-backend guard ────────────────────────────────


@pytest.mark.parametrize("level", AGY_EFFORTS)
def test_resolve_cli_agy_effort_accepts_all_five_levels(monkeypatch, level):
    monkeypatch.delenv("CG_AGY_EFFORT", raising=False)
    args = SimpleNamespace(backend="agy", agy_effort=level)
    intent = client_mod.resolve_cli_agy_effort(args)
    assert intent.backend == "agy"
    assert intent.effective_effort == level
    assert intent.source == "explicit"
    assert intent.emit_override is True


def test_resolve_cli_agy_effort_env_fallback_and_precedence(monkeypatch):
    monkeypatch.setenv("CG_AGY_EFFORT", "high")
    intent = client_mod.resolve_cli_agy_effort(
        SimpleNamespace(backend="agy", agy_effort=None)
    )
    assert intent.effective_effort == "high"
    assert intent.source == "environment"
    assert intent.emit_override is True

    # Explicit CLI flag overrides CG_AGY_EFFORT.
    intent2 = client_mod.resolve_cli_agy_effort(
        SimpleNamespace(backend="agy", agy_effort="low")
    )
    assert intent2.effective_effort == "low"
    assert intent2.source == "explicit"

    # Whitespace-only env var is treated as unset.
    monkeypatch.setenv("CG_AGY_EFFORT", "   ")
    intent3 = client_mod.resolve_cli_agy_effort(
        SimpleNamespace(backend="agy", agy_effort=None)
    )
    assert intent3.effective_effort is None
    assert intent3.source == "omitted"
    assert intent3.emit_override is False


def test_resolve_cli_agy_effort_refusals(monkeypatch):
    monkeypatch.delenv("CG_AGY_EFFORT", raising=False)

    # Cross-backend refusal when --agy-effort is passed to a non-agy backend.
    with pytest.raises(ValueError, match="applies only to --backend agy"):
        client_mod.resolve_cli_agy_effort(
            SimpleNamespace(backend="anthropic", agy_effort="high")
        )

    # Invalid explicit effort value.
    with pytest.raises(ValueError, match="must be one of"):
        client_mod.resolve_cli_agy_effort(
            SimpleNamespace(backend="agy", agy_effort="ultra")
        )

    # Explicitly empty CLI effort value.
    with pytest.raises(ValueError, match="must be one of"):
        client_mod.resolve_cli_agy_effort(
            SimpleNamespace(backend="agy", agy_effort="")
        )

    # Invalid CG_AGY_EFFORT when backend is agy.
    monkeypatch.setenv("CG_AGY_EFFORT", "turbo")
    with pytest.raises(ValueError, match="CG_AGY_EFFORT"):
        client_mod.resolve_cli_agy_effort(
            SimpleNamespace(backend="agy", agy_effort=None)
        )

    # Ambient CG_AGY_EFFORT does NOT interfere with non-agy backends.
    intent_non_agy = client_mod.resolve_cli_agy_effort(
        SimpleNamespace(backend="codex-cli", agy_effort=None)
    )
    assert intent_non_agy.backend == "codex-cli"
    assert intent_non_agy.effective_effort is None


# ── Timeout resolution & --print-timeout forwarding ────────────────────────


def test_timeout_validation_and_print_timeout_forwarding(monkeypatch, tmp_path):
    monkeypatch.delenv("CG_AGY_TIMEOUT", raising=False)
    assert _timeout_seconds() == DEFAULT_AGY_TIMEOUT

    monkeypatch.setenv("CG_AGY_TIMEOUT", "42.3")
    assert _timeout_seconds() == 42.3

    fake = FakeAgyCli(tmp_path, response=FakeAgyCli.direct("timed"))
    fake.install(monkeypatch)
    _AgyCliClient().messages.create(
        model=None,
        max_tokens=100,
        system="s",
        messages=[{"role": "user", "content": "u"}],
    )
    assert fake.last_call is not None
    # math.ceil(42.3) -> 43s
    assert fake.last_call.flag_value("--print-timeout") == "43s"


@pytest.mark.parametrize("bad_value", ["0", "-5", "nan", "inf", "-inf", "abc", ""])
def test_invalid_cg_agy_timeout_fails_closed(monkeypatch, bad_value):
    monkeypatch.setenv("CG_AGY_TIMEOUT", bad_value)
    with pytest.raises(AgyCliError, match="CG_AGY_TIMEOUT"):
        _timeout_seconds()


# ── AgyRunIdentity serialization & status_line ─────────────────────────────


def test_agy_run_identity_as_dict_and_status_line():
    identity = AgyRunIdentity(
        backend="agy",
        model="gemini-4-neon-high",
        model_source="explicit",
        agy_effort="xhigh",
        agy_effort_source="explicit",
        agy_effort_override=True,
        max_tokens_requested=16000,
        max_tokens_effect="ignored",
        max_tokens_channel=None,
    )
    d = identity.as_dict()
    assert d == {
        "backend": "agy",
        "model": "gemini-4-neon-high",
        "model_source": "explicit",
        "agy_effort": "xhigh",
        "agy_effort_source": "explicit",
        "agy_effort_override": True,
        "max_tokens_requested": 16000,
        "max_tokens_effect": "ignored",
        "max_tokens_channel": None,
    }
    line = identity.status_line()
    assert "Antigravity run:" in line
    assert "model=gemini-4-neon-high" in line
    assert "agy_effort=xhigh (explicit)" in line
    assert "max_tokens=16000 IGNORED" in line

    default_identity = AgyRunIdentity(
        backend="agy",
        model="Antigravity default",
        model_source="omitted",
        agy_effort="Antigravity default",
        agy_effort_source="omitted",
        agy_effort_override=False,
    )
    assert default_identity.as_dict()["agy_effort"] == "Antigravity default"
    assert "Antigravity default" in default_identity.status_line()
    assert "IGNORED" not in default_identity.status_line()


# ── US4: Server Selection Resolution, Refusals, CLI Args, Persistence ──────


def _make_platform(tmp_path):
    from server.platform_config_service import PlatformConfigService, TRACKED_CONFIG_NAME

    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / TRACKED_CONFIG_NAME).write_text(
        "documents:\n  - label: world_state\n    path: docs/world_state.md\n",
        encoding="utf-8",
    )
    return PlatformConfigService(tmp_path)


def _req(platform):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(platform=platform)))


def test_server_resolve_selection_agy_precedence_and_cli_args(monkeypatch, tmp_path):
    from campaignlib.selection import ModelSelection
    from server.platform_config_service import resolve_selection, selection_cli_args

    monkeypatch.delenv("CG_AGY_EFFORT", raising=False)
    platform = _make_platform(tmp_path)
    platform.update_runtime({
        "default_backend": "agy",
        "default_agy_effort": "medium",
    })
    req = _req(platform)

    # Platform tier -> origin="platform", override=True, literal default_model omitted.
    r_plat = resolve_selection(req)
    assert r_plat.backend == "agy"
    assert r_plat.model is None
    assert r_plat.agy_effort == "medium"
    assert r_plat.agy_effort_origin == "platform"
    assert r_plat.agy_effort_override is True
    assert selection_cli_args(r_plat) == ["--backend", "agy", "--agy-effort", "medium"]

    # Service tier beats platform; explicit bare model is forwarded.
    r_svc = resolve_selection(
        req,
        service=ModelSelection(
            backend="agy",
            model="gemini-4-neon-high",
            agy_effort="high",
            codex_reasoning_effort="max",
            claude_code_effort="low",
        ),
    )
    assert r_svc.model == "gemini-4-neon-high"
    assert r_svc.agy_effort == "high"
    assert r_svc.agy_effort_origin == "service"
    assert r_svc.agy_effort_override is True
    assert r_svc.codex_reasoning_effort is None
    assert r_svc.claude_code_effort is None
    assert selection_cli_args(r_svc) == [
        "--backend", "agy", "--model", "gemini-4-neon-high", "--agy-effort", "high",
    ]

    # Request tier beats service.
    r_req = resolve_selection(
        req,
        service=ModelSelection(backend="agy", agy_effort="high"),
        request_agy_effort="max",
    )
    assert r_req.agy_effort == "max"
    assert r_req.agy_effort_origin == "request"
    assert r_req.agy_effort_override is True
    assert selection_cli_args(r_req) == ["--backend", "agy", "--agy-effort", "max"]

    # Environment preview: origin="environment", override=False -> NOT emitted on CLI.
    platform.update_runtime({"default_agy_effort": None})
    monkeypatch.setenv("CG_AGY_EFFORT", "xhigh")
    r_env = resolve_selection(req)
    assert r_env.agy_effort == "xhigh"
    assert r_env.agy_effort_origin == "environment"
    assert r_env.agy_effort_override is False
    assert selection_cli_args(r_env) == ["--backend", "agy"]


def test_server_resolve_selection_agy_refusals_and_dormant_isolation(monkeypatch, tmp_path):
    from campaignlib.selection import ModelSelection
    from server.platform_config_service import IncompatibleSelection, resolve_selection

    monkeypatch.delenv("CG_AGY_EFFORT", raising=False)
    platform = _make_platform(tmp_path)
    platform.update_runtime({
        "default_backend": "anthropic",
        "default_agy_effort": "high",
        "default_codex_reasoning_effort": "medium",
    })
    req = _req(platform)

    # Stored default_agy_effort stays dormant when backend is anthropic.
    r_anth = resolve_selection(req)
    assert r_anth.backend == "anthropic"
    assert r_anth.agy_effort is None
    assert r_anth.agy_effort_origin == "omitted"
    assert r_anth.compatible is True

    # Explicit request_agy_effort on non-agy refuses (HTTP 409).
    with pytest.raises(IncompatibleSelection) as exc:
        resolve_selection(req, request_agy_effort="high")
    assert exc.value.status_code == 409
    assert "agy backend" in exc.value.resolved.refusal

    # Slash-namespaced model on agy refuses (HTTP 409).
    with pytest.raises(IncompatibleSelection) as exc2:
        resolve_selection(req, request_backend="agy", request_model="qwen/qwen3-next-80b")
    assert exc2.value.status_code == 409

    # Batch on agy refuses (HTTP 409).
    with pytest.raises(IncompatibleSelection) as exc3:
        resolve_selection(req, request_backend="agy", request_batch=True)
    assert exc3.value.status_code == 409
    assert "batch" in exc3.value.resolved.refusal.lower()

    # Invalid effort value refuses (HTTP 409).
    with pytest.raises(IncompatibleSelection) as exc4:
        resolve_selection(req, request_backend="agy", request_agy_effort="turbo")
    assert exc4.value.status_code == 409

    # Switching from anthropic platform to agy at service tier omits platform model.
    r_switch = resolve_selection(req, service=ModelSelection(backend="agy"))
    assert r_switch.backend == "agy"
    assert r_switch.model is None
    assert r_switch.compatible is True


def test_platform_yaml_additive_persistence_preserves_independent_efforts(tmp_path):
    from server.platform_config_service import PlatformConfigService

    platform = _make_platform(tmp_path)
    platform.update_runtime({
        "default_backend": "agy",
        "default_codex_reasoning_effort": "max",
        "default_claude_code_effort": "low",
        "default_agy_effort": "xhigh",
    })
    reloaded = PlatformConfigService(tmp_path)
    assert reloaded.runtime.default_backend == "agy"
    assert reloaded.runtime.default_codex_reasoning_effort == "max"
    assert reloaded.runtime.default_claude_code_effort == "low"
    assert reloaded.runtime.default_agy_effort == "xhigh"

