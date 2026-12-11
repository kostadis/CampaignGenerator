"""Parser, inventory, and dispatcher-forwarding guardrails for ``--backend agy``.

Mirrors ``tests/test_codex_cli_family.py``: verifies all 32 production
model-bearing CLI surfaces accept ``--backend agy`` and ``--agy-effort``, all
4 runtime dispatchers forward ``--agy-effort``, ``delta`` preserves ``agy``
options and managed-plan effort, and representative CLI families execute cleanly
through the isolated ``agy`` adapter without fallback.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace

import pytest

from campaignlib.api import client as client_mod
from campaignlib.api.agy_cli import AgyCliError
from campaignlib.selection import AGY_EFFORTS, BACKENDS
from pipelines.ensemble import ensemble_batch, ensemble_extract
from pipelines.summary_native.delta import cli_grounding as delta_grounding
from pipelines.summary_native.delta.client import OPTION_ATTRS, client_options
from session_doc import sd_agent
from test_backend_seam_guardrails import (
    _all_calls,
    _backend_choices,
    _call_func_name,
    _parse,
    discover_backend_surfaces,
    discover_runtime_dispatchers,
)
from tests.helpers.fake_agy_cli import FakeAgyCli


ROOT = Path(__file__).resolve().parent.parent
REGISTRARS, HAND_WRITTEN = discover_backend_surfaces()
DISPATCHERS = discover_runtime_dispatchers(REGISTRARS, HAND_WRITTEN)
DIRECT_COMMANDS = tuple(sorted((REGISTRARS | HAND_WRITTEN) - DISPATCHERS))


def test_shared_backend_help_mentions_canonical_agy_once():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None)
    client_mod.add_backend_args(parser)
    help_text = parser.format_help()
    backend_action = next(
        action for action in parser._actions if action.dest == "backend"
    )
    assert tuple(backend_action.choices).count("agy") == 1
    assert "agy" in help_text


def test_shared_agy_effort_argument_uses_canonical_vocabulary():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None)
    client_mod.add_backend_args(parser)

    action = next(
        action for action in parser._actions if action.dest == "agy_effort"
    )
    assert tuple(action.choices) == tuple(AGY_EFFORTS)
    assert "CG_AGY_EFFORT" in (action.help or "")


def test_hand_written_parsers_accept_agy_and_agy_effort():
    for relative_path in sorted(HAND_WRITTEN):
        tree = _parse(ROOT / relative_path)
        assert _backend_choices(tree) == set(BACKENDS), relative_path
        calls = {_call_func_name(node) for node in _all_calls(tree)}
        assert "add_agy_effort_arg" in calls, relative_path


def test_sd_agent_forwards_agy_effort_and_infers_batch_scenes():
    args = SimpleNamespace(
        backend="agy",
        endpoint=None,
        model="gemini-4-neon-high",
        fast=False,
        batch=False,
        batch_scenes=None,
        codex_reasoning_effort=None,
        claude_code_effort=None,
        claude_code_thinking=None,
        agy_effort="xhigh",
    )
    forwarded = sd_agent._selection_args(args)
    assert forwarded == [
        "--backend",
        "agy",
        "--model",
        "gemini-4-neon-high",
        "--agy-effort",
        "xhigh",
    ]
    assert sd_agent._batch_scenes_args(args) == ["--batch-scenes"]


def test_ensemble_extract_forwards_agy_effort(tmp_path):
    cmd = ensemble_extract.build_extract_cmd(
        tmp_path / "ch.md",
        {"name": "small", "chunk_size": 6000, "agent": "extract_facts"},
        tmp_path / "out.json",
        tmp_path / "cache",
        None,
        "gemini-4-neon-medium",
        "agy",
        chunk_parallel=2,
        agy_effort="high",
    )
    assert "--backend" in cmd and cmd[cmd.index("--backend") + 1] == "agy"
    assert "--agy-effort" in cmd and cmd[cmd.index("--agy-effort") + 1] == "high"
    assert "--model" in cmd and cmd[cmd.index("--model") + 1] == "gemini-4-neon-medium"


def test_ensemble_batch_forwards_agy_effort(tmp_path):
    parser = ensemble_batch._build_parser()
    args = parser.parse_args(
        [
            "--chapters",
            str(tmp_path / "chapter_01.md"),
            "--backend",
            "agy",
            "--model",
            "gemini-4-neon-high",
            "--agy-effort",
            "max",
        ]
    )
    chapter = tmp_path / "chapter_01.md"
    chapter.write_text("# Chapter 1\n", encoding="utf-8")
    cmd = ensemble_batch._build_ensemble_cmd(
        chapter, tmp_path / "work", args
    )
    assert "--backend" in cmd and cmd[cmd.index("--backend") + 1] == "agy"
    assert "--agy-effort" in cmd and cmd[cmd.index("--agy-effort") + 1] == "max"


def test_delta_preserves_agy_effort_option():
    assert "agy_effort" in OPTION_ATTRS
    opts = client_options(
        SimpleNamespace(
            endpoint=None,
            batch=False,
            codex_reasoning_effort=None,
            claude_code_effort=None,
            claude_code_thinking=None,
            agy_effort="high",
        )
    )
    assert opts["agy_effort"] == "high"
    assert delta_grounding._effort_option("agy") == "agy_effort"
    assert delta_grounding._effort_option("codex-cli") == "codex_reasoning_effort"
    assert delta_grounding._effort_option("claude-code") == "claude_code_effort"


FAMILY_REPRESENTATIVES = (
    ("session-document", "session_doc/check_consistency.py"),
    ("prep-ingest-search", "pipelines/session_prep/prep.py"),
    ("grounding", "pipelines/grounding/planning.py"),
    ("ensemble", "pipelines/ensemble/extract_facts.py"),
)


@pytest.mark.parametrize("family,relative_path", FAMILY_REPRESENTATIVES)
@pytest.mark.parametrize("explicit_model", [True, False], ids=["explicit", "omitted"])
def test_four_family_agy_selection_reaches_fake_child(
    monkeypatch, tmp_path, family, relative_path, explicit_model
):
    tree = _parse(ROOT / relative_path)
    assert any(
        _call_func_name(node) == "resolve_cli_model" for node in _all_calls(tree)
    ), f"{relative_path} must resolve model through shared seam"

    fake = FakeAgyCli(
        tmp_path,
        response=FakeAgyCli.direct(f"fake {family} agy response"),
    )
    fake.install(monkeypatch)
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(key, f"metered-{key.lower()}")

    requested = "gemini-4-neon-high" if explicit_model else None
    args = argparse.Namespace(
        backend="agy",
        endpoint=None,
        batch=False,
        model=requested,
        agy_effort="high" if explicit_model else None,
    )
    intent = client_mod.resolve_cli_model(args, legacy_default="claude-sonnet-4-6")
    args.model = intent.effective_model
    client = client_mod.client_from_args(args)
    response = client.messages.create(
        model=intent.effective_model,
        max_tokens=64,
        system=f"System for {family}",
        messages=[{"role": "user", "content": "Return a short acceptance response."}],
    )

    assert response.content[0].text == f"fake {family} agy response"
    call = fake.last_call
    assert call is not None
    if explicit_model:
        assert call.flag_value("--model") == "gemini-4-neon-high"
        assert call.flag_value("--effort") == "high"
    else:
        assert "--model" not in call.argv
        assert "--effort" not in call.argv


def test_four_family_agy_failure_does_not_fallback_to_provider(
    monkeypatch, tmp_path
):
    fake = FakeAgyCli(
        tmp_path,
        response=FakeAgyCli.direct(
            "partial output", returncode=23, stderr="agy child failed"
        ),
    )
    fake.install(monkeypatch)
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    args = argparse.Namespace(
        backend="agy", endpoint=None, batch=False, model=None, agy_effort=None
    )
    client = client_mod.client_from_args(args)
    with pytest.raises(AgyCliError, match="exited 23"):
        client.messages.create(
            model=None,
            max_tokens=64,
            system="No fallback",
            messages=[{"role": "user", "content": "fail once"}],
        )
    assert fake.call_count == 1


def test_grounding_sections_forwards_agy_effort_to_synthesis(monkeypatch, tmp_path):
    from pipelines.grounding import grounding_sections as gs

    captured: dict = {}

    def fake_run(cmd, **_kwargs):
        captured["cmd"] = cmd
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(gs.subprocess, "run", fake_run)
    args = SimpleNamespace(
        registry=None,
        backend="agy",
        endpoint=None,
        model="gemini-4-neon-high",
        max_tokens=4000,
        batch=False,
        codex_reasoning_effort=None,
        claude_code_effort=None,
        claude_code_thinking=None,
        agy_effort="xhigh",
    )
    sec = SimpleNamespace(name="world", mode="synthesis")
    gs.render_synthesis(sec, args, [tmp_path / "a.md"], tmp_path / "out.md")
    cmd = captured["cmd"]
    assert "--backend" in cmd and cmd[cmd.index("--backend") + 1] == "agy"
    assert "--agy-effort" in cmd and cmd[cmd.index("--agy-effort") + 1] == "xhigh"


def test_check_consistency_main_handles_agy_and_agy_cli_error(
    monkeypatch, tmp_path, capsys
):
    """check_consistency prints Antigravity default and exits 1 cleanly on AgyCliError."""
    from session_doc import check_consistency as cc

    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    doc = tmp_path / "doc.md"
    doc.write_text("# Session 1\nVukradin entered the cave.\n", encoding="utf-8")
    ctx_doc = tmp_path / "world_state.md"
    ctx_doc.write_text("Phandalin is quiet.\n", encoding="utf-8")
    cs_doc = tmp_path / "campaign_state.md"
    cs_doc.write_text("Chapter 1 active.\n", encoding="utf-8")
    cfg = cfg_dir / "config.yaml"
    cfg.write_text(
        f"documents:\n"
        f"  - label: world_state\n    path: {ctx_doc}\n"
        f"  - label: campaign_state\n    path: {cs_doc}\n",
        encoding="utf-8",
    )
    reg_dir = tmp_path / "docs"
    reg_dir.mkdir()
    (reg_dir / "entity_registry.yaml").write_text(
        "entities:\n  - name: Vukradin\n    type: npc\n",
        encoding="utf-8",
    )

    fake = FakeAgyCli(
        tmp_path / "ok",
        response=FakeAgyCli.direct("No contradictions found."),
    )
    fake.install(monkeypatch)
    monkeypatch.delenv("CG_AGY_MODEL", raising=False)
    monkeypatch.setattr(
        "sys.argv",
        ["check_consistency", str(doc), "--config", str(cfg), "--backend", "agy"],
    )
    cc.main()
    out = capsys.readouterr().out
    assert "Antigravity subscription default" in out
    assert "No contradictions found." in out

    # Failure exits 1 with stderr message instead of an uncaught traceback.
    fake_err = FakeAgyCli(
        tmp_path / "err",
        response=FakeAgyCli.direct("", returncode=2, stderr="auth expired"),
    )
    fake_err.install(monkeypatch)
    monkeypatch.setattr(
        "sys.argv",
        ["check_consistency", str(doc), "--config", str(cfg), "--backend", "agy"],
    )
    with pytest.raises(SystemExit) as excinfo:
        cc.main()
    assert excinfo.value.code == 1
    assert "Error:" in capsys.readouterr().err
