"""Antigravity-backed integration coverage for the brokered polish loop.

Mirrors ``tests/test_polish_codex.py``: uses the process-backed ``FakeAgyCli``
so the real ``_AgyCliClient`` + ``_AgyCliBrokeredMessages`` adapter runs with
isolated temp cwd, deny-all ``--settings``, and ``--json-schema``.  Only the
parent-owned :class:`ToolContext` may mutate :class:`WorkingDoc`.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from campaignlib.api.agy_cli import AgyCliError, _AgyCliClient
from pipelines.ensemble import polish
from pipelines.ensemble.polish import ToolContext, WorkingDoc, run_agent_loop
from tests.helpers.fake_agy_cli import FakeAgyCli


DOC = (
    "# Session 1\n\n---\n\n"
    "## Vukradin\n\n"
    "The wind cut through my cloak as we crossed the ridge. "
    "I tightened my grip and watched the valley below.\n\n"
    "---\n\n"
    "## Soma\n\n"
    "Soma raised the cracked shell and whispered a prayer before the party moved.\n"
)
RECAP = (
    "# Session 1 Recap\n\n"
    "## Memorable Moments\n\n"
    "The party paused at the riverbank where Brewbarry first spotted the dragon scale.\n"
)


def _tool(operation: str, **arguments: object) -> dict[str, str]:
    return {"name": operation, "arguments_json": json.dumps(arguments)}


def _ctx(tmp_path: Path) -> ToolContext:
    context = tmp_path / "world_state.md"
    context.write_text("The glacier lies north of the river.\n", encoding="utf-8")
    return ToolContext(
        doc=WorkingDoc.parse(DOC),
        recap_text=RECAP,
        voices={"vukradin": "Measured and watchful."},
        context_docs={},
        context_paths={"world_state": context},
        roster_names={"vukradin", "soma", "brewbarry"},
        current_turn=0,
    )


def _run(
    tmp_path: Path,
    monkeypatch,
    responses: list[dict],
    *,
    max_iterations: int = 10,
    effort: str | None = None,
):
    fake = FakeAgyCli(tmp_path, responses=responses)
    fake.install(monkeypatch)
    ctx = _ctx(tmp_path)
    trace = polish.TraceWriter(tmp_path / "trace.jsonl")
    result = run_agent_loop(
        _AgyCliClient(
            agy_effort=effort,
            agy_effort_source="explicit" if effort else None,
        ),
        system="You are a careful editor.",
        ctx=ctx,
        model="gemini-4-neon-high",
        max_iterations=max_iterations,
        trace=trace,
    )
    trace.close()
    return result, ctx, fake


def test_agy_polish_supports_every_declared_operation(tmp_path, monkeypatch):
    """Every declared operation is parent-dispatched and finish ends cleanly."""
    changed = (
        "The wind was sharp along the ridge, and I tightened my grip before moving."
    )
    response = FakeAgyCli.structured(
        tool_calls=[
            _tool("list_sections"),
            _tool("read_doc_section", section_index=1),
            _tool("read_recap"),
            _tool("read_voice_file", character="Vukradin"),
            _tool("read_context_doc", name="world_state"),
            _tool(
                "apply_edit",
                section_index=1,
                new_text=changed,
                reason="Tighten the opening prose while preserving the scene details.",
                dimension="prose",
            ),
            _tool(
                "insert_section",
                after_section_index=1,
                narrator="Brewbarry",
                new_text="I watched the riverbank and kept the dragon scale in sight.",
                reason="The recap names a missing moment worth preserving in the draft.",
                recap_quote=(
                    "The party paused at the riverbank where Brewbarry first "
                    "spotted the dragon scale."
                ),
            ),
            _tool(
                "record_critique",
                section_index=2,
                dimension="voice",
                note=(
                    "Soma's prayer is clear, but the surrounding cadence could "
                    "be more distinctive."
                ),
            ),
            _tool(
                "finish",
                summary="Reviewed all sections and recorded the grounded changes.",
            ),
        ]
    )
    (finished, summary), ctx, fake = _run(tmp_path, monkeypatch, [response])

    assert finished is True
    assert "grounded changes" in summary
    assert ctx.doc.sections[0].text == changed
    assert [entry.tool for entry in ctx.doc.changelog] == [
        "apply_edit",
        "insert_section",
        "record_critique",
    ]
    assert fake.call_count == 1
    call = fake.calls[0]
    assert call.structured is True
    assert call.schema is not None
    assert call.schema["required"] == ["text", "tool_calls"]
    assert call.schema_path is not None and not call.schema_path.exists()
    assert call.settings is not None
    assert call.settings["toolPermission"] == "strict"


def test_agy_polish_accepts_json_in_response_when_structured_output_omitted(
    tmp_path, monkeypatch
):
    """Fallback parsing of JSON in `response` works if `structured_output` is absent."""
    response = FakeAgyCli.structured(
        tool_calls=[_tool("finish", summary="Parsed from response field.")],
        emit_structured_output=False,
    )
    (finished, summary), _ctx_value, _fake = _run(tmp_path, monkeypatch, [response])
    assert finished is True
    assert "Parsed from response field." in summary


def test_agy_polish_replays_assistant_and_tool_result_turns(
    tmp_path, monkeypatch
):
    """Turn 1 whitespace-only text + tool_calls must not crash Turn 2 replay."""
    responses = [
        FakeAgyCli.structured(text="   ", tool_calls=[_tool("list_sections")]),
        FakeAgyCli.structured(
            tool_calls=[_tool("finish", summary="The review is complete.")]
        ),
    ]
    (finished, summary), _ctx_value, fake = _run(tmp_path, monkeypatch, responses)

    assert finished is True
    assert "complete" in summary
    assert fake.call_count == 2
    # Extract the JSON transcript embedded inside the nonce-framed user input.
    turn2_stdin = fake.calls[1].stdin
    json_start = turn2_stdin.index('{"version":')
    json_end = turn2_stdin.index("\n=== END USER INPUT")
    transcript = json.loads(turn2_stdin[json_start:json_end])
    assert transcript["version"] == "agy-brokered-v1"
    messages = transcript["messages"]
    assert [m["role"] for m in messages[:3]] == ["user", "assistant", "user"]
    assert any(b["type"] == "tool_use" for b in messages[1]["blocks"])
    assert any(b["type"] == "tool_result" for b in messages[2]["blocks"])


def test_agy_polish_returns_tool_errors_and_rejects_undeclared_tools(
    tmp_path, monkeypatch
):
    """Out-of-scope edits return tool errors; undeclared tools fail closed."""
    responses = [
        FakeAgyCli.structured(
            tool_calls=[
                _tool(
                    "insert_section",
                    after_section_index=1,
                    narrator="Brewbarry",
                    new_text="An ungrounded addition.",
                    reason="Missing recap support.",
                    recap_quote="This sentence does not exist in the recap.",
                )
            ]
        ),
        FakeAgyCli.structured(
            tool_calls=[_tool("finish", summary="Left ungrounded draft unchanged.")]
        ),
    ]
    (finished, summary), ctx, fake = _run(tmp_path, monkeypatch, responses)
    assert finished is True
    assert len(ctx.doc.sections) == 2
    events = [
        json.loads(line)
        for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    failed = [
        e for e in events if e.get("event") == "tool_call" and e.get("is_error")
    ]
    assert failed and failed[0]["tool"] == "insert_section"
    assert fake.call_count == 2

    # Undeclared tool name is rejected by the parent dispatcher as an error tool-result
    # with zero mutation to WorkingDoc.
    undeclared_dir = tmp_path / "undeclared"
    undeclared_dir.mkdir()
    bad_tool_responses = [
        FakeAgyCli.structured(
            tool_calls=[_tool("delete_everything", path="/etc/passwd")]
        ),
        FakeAgyCli.structured(
            tool_calls=[_tool("finish", summary="Recovered after rejected tool.")]
        ),
    ]
    (u_finished, _u_summary), u_ctx, _u_fake = _run(
        undeclared_dir, monkeypatch, bad_tool_responses
    )
    assert u_finished is True
    assert u_ctx.doc.render() == _ctx(undeclared_dir).doc.render()
    u_events = [
        json.loads(line)
        for line in (undeclared_dir / "trace.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    u_failed = [
        e for e in u_events if e.get("event") == "tool_call" and e.get("is_error")
    ]
    assert u_failed and u_failed[0]["tool"] == "delete_everything"

    # Malformed arguments JSON fails closed inside the broker parser.
    malformed_dir = tmp_path / "malformed"
    malformed_dir.mkdir()
    bad_args = FakeAgyCli.structured(
        payload={
            "text": "",
            "tool_calls": [{"name": "list_sections", "arguments_json": "{not json"}],
        }
    )
    with pytest.raises(AgyCliError, match="invalid JSON"):
        _run(malformed_dir, monkeypatch, [bad_args])


def test_agy_polish_honors_loop_limit_and_records_effort_provenance(
    tmp_path, monkeypatch
):
    response = FakeAgyCli.structured(
        tool_calls=[_tool("list_sections")],
        usage={"input_tokens": 500, "output_tokens": 75},
    )
    (finished, summary), ctx, fake = _run(
        tmp_path, monkeypatch, [response], max_iterations=1, effort="xhigh"
    )

    assert finished is False
    assert "force-finished after 1 iterations" in summary
    assert any(entry.tool == "(forced)" for entry in ctx.doc.changelog)
    events = [
        json.loads(line)
        for line in (tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    response_event = next(e for e in events if e.get("event") == "response")
    assert response_event["backend"] == "agy"
    assert response_event["model"] == "gemini-4-neon-high"
    assert response_event["agy_effort"] == "xhigh"
    assert response_event["agy_effort_source"] == "explicit"
    assert response_event["agy_effort_override"] is True
    assert response_event["input_tokens"] == 500
    assert response_event["output_tokens"] == 75
    assert fake.calls[0].flag_value("--effort") == "xhigh"


def test_polish_run_start_uses_effective_backend_for_agy_metadata():
    source = inspect.getsource(polish.main)
    assert 'if agy_effort.backend == "agy":' in source
    assert "resolve_cli_agy_effort(args)" in source
