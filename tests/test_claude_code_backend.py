"""Tests for the claude-code (Pro/Max subscription) backend façade.

Covers two fixes:
  - issue #108 — `max_tokens` must reach the `claude -p` subprocess as the
    CLAUDE_CODE_MAX_OUTPUT_TOKENS env var instead of being silently dropped,
    so the subscription path honors the same output ceiling as the Anthropic
    API and DGX backends.
  - the truncation/auto-continue fix — `--output-format json`'s single
    `result` field only reflects the LAST assistant turn when the CLI
    auto-continues past its output ceiling, silently dropping the head of
    the response. The backend now uses `--output-format stream-json
    --verbose` and concatenates the text of every assistant turn.
"""
import io
import json
import os
import subprocess
import threading
import types

import pytest

import campaignlib.api.backends as backends


def _stream_delta_event(text: str) -> str:
    return json.dumps({
        "type": "stream_event",
        "event": {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": text},
        },
    })


def _assistant_event(text: str, *, stop_reason: str | None = None) -> str:
    msg: dict = {"content": [{"type": "text", "text": text}]}
    if stop_reason is not None:
        msg["stop_reason"] = stop_reason
    return json.dumps({
        "type": "assistant",
        "message": msg,
    })


def _thinking_event() -> str:
    """A thinking-only assistant event.

    Thinking-capable models (claude-fable-5 always, claude-opus-5 by default)
    emit the `thinking` block as its OWN assistant event, ahead of the event
    carrying the answer text. Verified against `claude -p --output-format
    stream-json` on claude-fable-5: an untruncated call returns exactly two
    assistant events, `['thinking']` then `['text']`, with is_error=False.
    """
    return json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "thinking", "thinking": ""}]},
    })


def _result_event(*, result="ok", is_error=False, num_turns=1,
                  stop_reason: str | None = None) -> str:
    payload: dict = {
        "type": "result", "result": result, "is_error": is_error,
        "num_turns": num_turns,
    }
    if stop_reason is not None:
        payload["stop_reason"] = stop_reason
    return json.dumps(payload)


class _FakeStdin:
    def __init__(self, captured: dict):
        self._buf = io.StringIO()
        self._captured = captured

    def write(self, data: str) -> int:
        return self._buf.write(data)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self._captured["input"] = self._buf.getvalue()


class _FakePopen:
    def __init__(self, *, stdout_text: str, stderr_text: str, returncode: int,
                 captured: dict):
        self.stdin = _FakeStdin(captured)
        self.stdout = io.StringIO(stdout_text)
        self.stderr = io.StringIO(stderr_text)
        self._final_returncode = returncode
        self.returncode = None
        self._captured = captured

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = self._final_returncode
        return self.returncode

    def terminate(self):
        self._captured["terminated"] = True
        self.returncode = -15

    def kill(self):
        self._captured["killed"] = True
        self.returncode = -9


def _fake_popen_factory(captured, *, result="ok", is_error=False, returncode=0,
                        stderr="", assistant_texts=None, num_turns=None,
                        raw_stdout=None):
    """Return a subprocess.Popen stand-in that records cmd/env/stdin.

    Emits `claude -p --output-format stream-json` NDJSON: one line per
    assistant turn (default: a single turn built from `result`, unless
    `assistant_texts` overrides it) followed by the terminal `type=result`
    envelope line — so the backend's envelope-first error handling sees a
    well-formed payload. Pass returncode=1 to simulate the CLI exiting
    non-zero while still emitting the envelope (the overflow case).

    `raw_stdout`, if given, replaces the generated NDJSON entirely — for
    tests that need to simulate a non-JSON / garbled response.
    """
    if assistant_texts is None:
        assistant_texts = [] if is_error else [result]
    if num_turns is None:
        num_turns = len(assistant_texts) or 1

    def _fake_popen(cmd, *, stdin=None, stdout=None, stderr=None, text=True, env=None, **_kw):
        captured["cmd"] = cmd
        captured["env"] = env
        if raw_stdout is not None:
            out_text = raw_stdout
        else:
            lines = [_assistant_event(t) for t in assistant_texts]
            lines.append(_result_event(result=result, is_error=is_error, num_turns=num_turns))
            out_text = "\n".join(lines) + "\n"
        return _FakePopen(
            stdout_text=out_text,
            stderr_text=_stderr_value,
            returncode=returncode,
            captured=captured,
        )

    _stderr_value = stderr
    return _fake_popen


def test_max_tokens_forwarded_as_env(monkeypatch):
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    out = backends._claude_code_generate(
        system="sys", user="hello", model="claude-opus-4-8", max_tokens=4096)
    assert out == "ok"
    assert captured["env"]["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "4096"


def test_no_max_tokens_leaves_env_unset(monkeypatch):
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="sys", user="hi", model="m")
    assert "CLAUDE_CODE_MAX_OUTPUT_TOKENS" not in captured["env"]


def test_api_key_still_stripped(monkeypatch):
    captured = {}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m", max_tokens=100)
    assert "ANTHROPIC_API_KEY" not in captured["env"]


def test_blocks_to_text_flattens_user_blocks_and_drops_cache_metadata():
    blocks = [
        {
            "type": "text",
            "text": "stable context",
            "cache_control": {"type": "ephemeral"},
        },
        {"type": "text", "text": "changing targets"},
    ]

    text = backends._blocks_to_text(blocks)

    assert text == "stable context\nchanging targets"
    assert "cache_control" not in text


def test_messages_facade_threads_max_tokens(monkeypatch):
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    client = backends._ClaudeCodeClient()
    # stream() path (used by stream_api)
    with client.messages.stream(
        model="m", max_tokens=8000, system="s",
        messages=[{"role": "user", "content": "hi"}],
    ):
        pass
    assert captured["env"]["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "8000"


def test_overflow_error_mentions_token_ceiling(monkeypatch):
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, is_error=True,
        result="API Error: Claude's response exceeded the 200 output token maximum."))
    with pytest.raises(RuntimeError, match="200-token output ceiling"):
        backends._claude_code_generate(
            system="s", user="u", model="m", max_tokens=200)


def test_overflow_error_surfaces_when_exit_nonzero(monkeypatch):
    # The real bug: `claude -p` exits 1 AND emits the is_error envelope on
    # overflow. The envelope must be inspected before the returncode, so the
    # friendly message wins over the raw "exited 1" dump.
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, is_error=True, returncode=1,
        result="API Error: Claude's response exceeded the 200 output token maximum."))
    with pytest.raises(RuntimeError, match="200-token output ceiling") as excinfo:
        backends._claude_code_generate(
            system="s", user="u", model="m", max_tokens=200)
    assert "exited 1" not in str(excinfo.value)
    assert "max_tokens" in str(excinfo.value)
    assert "--narrate-tokens" not in str(excinfo.value)


def test_nonzero_exit_without_json_raises_raw(monkeypatch):
    # A genuine process failure (CLI not found, auth error, crash) emits no JSON
    # envelope — it must still surface as the raw "exited N" error, not be
    # swallowed by the envelope-first path.
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, returncode=1, raw_stdout="", stderr="claude: command not found"))
    with pytest.raises(RuntimeError, match="exited 1") as excinfo:
        backends._claude_code_generate(system="s", user="u", model="m", max_tokens=100)
    assert "command not found" in str(excinfo.value)


def test_exit_zero_without_result_event_raises_with_stdout_snippet(monkeypatch):
    # Exited 0 but stdout has no parseable `type=result` event at all — a
    # genuine "unusable output" case, distinct from the exited-nonzero path.
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, returncode=0, raw_stdout="not json at all, just noise"))
    with pytest.raises(RuntimeError, match="non-JSON output") as excinfo:
        backends._claude_code_generate(system="s", user="u", model="m", max_tokens=100)
    assert "not json at all" in str(excinfo.value)


# ── Multi-turn auto-continue concatenation (stream-json) ────────────────────

def test_two_assistant_turns_without_max_tokens_concatenated_without_ceiling_warning(
    monkeypatch, capsys
):
    # Issue #210: multiple text turns with no stop_reason="max_tokens" must be
    # concatenated losslessly WITHOUT screaming about hitting max_tokens or
    # suggesting raising CLAUDE_CODE_MAX_OUTPUT_TOKENS.
    captured = {}
    stdout = "\n".join([
        _assistant_event("First half. ", stop_reason="end_turn"),
        _assistant_event("Second half.", stop_reason="end_turn"),
        _result_event(result="Second half.", num_turns=2),
    ])
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, raw_stdout=stdout))
    out = backends._claude_code_generate(
        system="s", user="u", model="m", max_tokens=32000)
    assert out == "First half. Second half."
    err = capsys.readouterr().err
    assert "AUTO-CONTINUED" not in err
    assert "output ceiling" not in err
    assert "max_tokens" not in err
    assert "[claude-code] response arrived across 2 text turns; all were concatenated." in err


def test_single_assistant_turn_hit_max_tokens_warns_truncation(monkeypatch, capsys):
    captured = {}
    stdout = "\n".join([
        _assistant_event("Cut off mid-sent", stop_reason="max_tokens"),
        _result_event(result="Cut off mid-sent", num_turns=1),
    ])
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, raw_stdout=stdout))
    out = backends._claude_code_generate(
        system="s", user="u", model="m", max_tokens=100)
    assert out == "Cut off mid-sent"
    err = capsys.readouterr().err
    assert "output ceiling" in err
    assert "max_tokens" in err
    assert "AUTO-CONTINUED" not in err


def test_result_event_stop_reason_max_tokens_also_warns(monkeypatch, capsys):
    captured = {}
    stdout = "\n".join([
        _assistant_event("Cut off via result envelope"),
        _result_event(
            result="Cut off via result envelope",
            num_turns=1,
            stop_reason="max_tokens",
        ),
    ])
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, raw_stdout=stdout))
    out = backends._claude_code_generate(
        system="s", user="u", model="m", max_tokens=100)
    assert out == "Cut off via result envelope"
    err = capsys.readouterr().err
    assert "output ceiling" in err
    assert "max_tokens" in err
    assert "AUTO-CONTINUED" not in err


def test_single_assistant_turn_has_no_warning(monkeypatch, capsys):
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, assistant_texts=["Only turn."], result="Only turn.", num_turns=1))
    out = backends._claude_code_generate(
        system="s", user="u", model="m", max_tokens=100)
    assert out == "Only turn."
    err = capsys.readouterr().err
    assert "AUTO-CONTINUED" not in err
    assert "[claude-code]" not in err


def test_thinking_event_alone_does_not_trigger_warning(monkeypatch, capsys):
    # Regression: the warning used to count EVERY assistant event, so a
    # thinking-capable model's separate `thinking` event made a perfectly
    # untruncated call report an auto-continuation. Reproduced live on
    # claude-fable-5 at a 31000-token ceiling with a 6.7KB (untruncated)
    # response. Only text-bearing turns count.
    captured = {}
    stdout = "\n".join([
        _thinking_event(),
        _assistant_event("The whole answer.", stop_reason="end_turn"),
        _result_event(result="The whole answer.", num_turns=1),
    ])
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, raw_stdout=stdout))
    out = backends._claude_code_generate(
        system="s", user="u", model="claude-fable-5", max_tokens=31000)
    assert out == "The whole answer."
    err = capsys.readouterr().err
    assert "AUTO-CONTINUED" not in err
    assert "[claude-code]" not in err


def test_thinking_events_do_not_mask_a_real_continuation(monkeypatch, capsys):
    # The other half: interleaved thinking events must not suppress the
    # ceiling warning when the CLI genuinely hit stop_reason="max_tokens" and
    # auto-continued across two text turns.
    captured = {}
    stdout = "\n".join([
        _thinking_event(),
        _assistant_event("First half. ", stop_reason="max_tokens"),
        _thinking_event(),
        _assistant_event("Second half.", stop_reason="end_turn"),
        _result_event(result="Second half.", num_turns=2),
    ])
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, raw_stdout=stdout))
    out = backends._claude_code_generate(
        system="s", user="u", model="claude-fable-5", max_tokens=100)
    assert out == "First half. Second half."
    err = capsys.readouterr().err
    assert "AUTO-CONTINUED" in err
    # Reports 2 text turns, not the 4 raw assistant events.
    assert "across 2 assistant turns" in err


def test_no_assistant_events_falls_back_to_result_field(monkeypatch):
    # Defensive fallback: a well-formed, non-error result envelope but no
    # assistant events were parsed (shouldn't happen in practice, but the
    # backend must not crash and must still return something usable).
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(
        captured, assistant_texts=[], result="fallback text", num_turns=0))
    out = backends._claude_code_generate(system="s", user="u", model="m")
    assert out == "fallback text"


def test_command_uses_stream_json_and_verbose(monkeypatch):
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m")
    cmd = captured["cmd"]
    assert "stream-json" in cmd
    assert "--verbose" in cmd
    assert "--include-partial-messages" in cmd
    assert "--output-format" in cmd
    assert cmd[cmd.index("--output-format") + 1] == "stream-json"


# ── Incremental streaming via Popen (issue #228) ────────────────────────────

def test_stream_yields_text_deltas_incrementally_before_eof(monkeypatch):
    """Real incremental streaming: chunk 1 reaches the caller before chunk 2 is written."""
    r_fd, w_fd = os.pipe()
    stdout_reader = os.fdopen(r_fd, "r", encoding="utf-8", buffering=1)
    stdout_writer = os.fdopen(w_fd, "w", encoding="utf-8", buffering=1)
    first_chunk_received = threading.Event()
    captured = {}

    class _LivePipePopen:
        def __init__(self):
            self.stdin = _FakeStdin(captured)
            self.stdout = stdout_reader
            self.stderr = io.StringIO("")
            self.returncode = None

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            self.returncode = 0
            return 0

        def terminate(self):
            self.returncode = -15

        def kill(self):
            self.returncode = -9

    def _fake_popen(cmd, **kw):
        captured["cmd"] = cmd
        return _LivePipePopen()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)

    def _producer():
        stdout_writer.write(_stream_delta_event("Hello ") + "\n")
        stdout_writer.flush()
        # Block until the caller actually observes chunk 1 mid-stream!
        assert first_chunk_received.wait(timeout=5.0)
        stdout_writer.write(_stream_delta_event("world") + "\n")
        stdout_writer.write(_assistant_event("Hello world", stop_reason="end_turn") + "\n")
        stdout_writer.write(_result_event(result="Hello world", num_turns=1) + "\n")
        stdout_writer.close()

    t = threading.Thread(target=_producer, daemon=True)
    t.start()

    chunks: list[str] = []
    client = backends._ClaudeCodeClient()
    with client.messages.stream(
        model="m", max_tokens=1000, system="s",
        messages=[{"role": "user", "content": "hi"}],
    ) as stream:
        for chunk in stream.text_stream:
            chunks.append(chunk)
            if len(chunks) == 1:
                first_chunk_received.set()

    t.join(timeout=5.0)
    assert chunks == ["Hello ", "world"]


def test_stream_event_deltas_not_duplicated_by_assistant_event(monkeypatch):
    captured = {}
    stdout = "\n".join([
        _stream_delta_event("Part A. "),
        _stream_delta_event("Part B."),
        _assistant_event("Part A. Part B.", stop_reason="end_turn"),
        _result_event(result="Part A. Part B.", num_turns=1),
    ]) + "\n"
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured, raw_stdout=stdout))

    client = backends._ClaudeCodeClient()
    with client.messages.stream(
        model="m", max_tokens=1000, system="s",
        messages=[{"role": "user", "content": "hi"}],
    ) as stream:
        chunks = list(stream.text_stream)

    assert chunks == ["Part A. ", "Part B."]
    assert "".join(chunks) == "Part A. Part B."


def test_stream_multi_turn_with_partial_deltas_and_max_tokens_warning(monkeypatch, capsys):
    captured = {}
    stdout = "\n".join([
        _thinking_event(),
        _stream_delta_event("Turn 1 "),
        _stream_delta_event("tail. "),
        _assistant_event("Turn 1 tail. ", stop_reason="max_tokens"),
        _thinking_event(),
        _stream_delta_event("Turn 2."),
        _assistant_event("Turn 2.", stop_reason="end_turn"),
        _result_event(result="Turn 2.", num_turns=2),
    ]) + "\n"
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured, raw_stdout=stdout))

    client = backends._ClaudeCodeClient()
    with client.messages.stream(
        model="m", max_tokens=1000, system="s",
        messages=[{"role": "user", "content": "hi"}],
    ) as stream:
        chunks = list(stream.text_stream)

    assert chunks == ["Turn 1 ", "tail. ", "Turn 2."]
    err = capsys.readouterr().err
    assert "AUTO-CONTINUED" in err
    assert "across 2 assistant turns" in err


def test_stream_early_exit_terminates_running_child(monkeypatch):
    captured = {}
    stdout = "\n".join([
        _stream_delta_event("First chunk"),
        _stream_delta_event("Never read"),
        _result_event(result="First chunkNever read", num_turns=1),
    ]) + "\n"
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured, raw_stdout=stdout))

    client = backends._ClaudeCodeClient()
    with client.messages.stream(
        model="m", max_tokens=1000, system="s",
        messages=[{"role": "user", "content": "hi"}],
    ) as stream:
        for chunk in stream.text_stream:
            assert chunk == "First chunk"
            break

    assert captured.get("terminated") is True


# ── Thinking suppression (the 4.5x latency tax) ─────────────────────────────
#
# `claude -p` runs extended thinking by default; the real Anthropic SDK path
# never does. On a 130,412-char VTT the trace burned ~14K tokens against
# enhance_summary's 16384 ceiling, triggering the CLI's auto-continue into a
# second equally-thinky turn: 17m43s / 53,387 output tokens, versus 3m23s on
# --backend anthropic. MAX_THINKING_TOKENS=0 brought it to 3m57s / 10,100.

def test_thinking_disabled_by_default(monkeypatch):
    captured = {}
    monkeypatch.delenv("CG_CLAUDE_CODE_THINKING", raising=False)
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m")
    assert captured["env"]["MAX_THINKING_TOKENS"] == "0"


def test_thinking_env_opt_in(monkeypatch):
    captured = {}
    monkeypatch.setenv("CG_CLAUDE_CODE_THINKING", "1")
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m")
    assert "MAX_THINKING_TOKENS" not in captured["env"]


def test_explicit_thinking_true_beats_unset_env(monkeypatch):
    captured = {}
    monkeypatch.delenv("CG_CLAUDE_CODE_THINKING", raising=False)
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m", thinking=True)
    assert "MAX_THINKING_TOKENS" not in captured["env"]


def test_explicit_thinking_false_beats_env_opt_in(monkeypatch):
    captured = {}
    monkeypatch.setenv("CG_CLAUDE_CODE_THINKING", "1")
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m", thinking=False)
    assert captured["env"]["MAX_THINKING_TOKENS"] == "0"


def test_opt_in_clears_inherited_zero(monkeypatch):
    # A MAX_THINKING_TOKENS=0 already in the parent env must not silently
    # defeat an explicit opt-in.
    captured = {}
    monkeypatch.setenv("MAX_THINKING_TOKENS", "0")
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m", thinking=True)
    assert "MAX_THINKING_TOKENS" not in captured["env"]


def test_messages_facade_threads_thinking(monkeypatch):
    captured = {}
    monkeypatch.delenv("CG_CLAUDE_CODE_THINKING", raising=False)
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    client = backends._ClaudeCodeClient()
    with client.messages.stream(
        model="m", max_tokens=8000, system="s",
        messages=[{"role": "user", "content": "hi"}], thinking=True,
    ):
        pass
    assert "MAX_THINKING_TOKENS" not in captured["env"]

    client.messages.create(
        model="m", max_tokens=8000, system="s",
        messages=[{"role": "user", "content": "hi"}], thinking=False,
    )
    assert captured["env"]["MAX_THINKING_TOKENS"] == "0"


def test_stream_api_forwards_thinking_to_claude_code(monkeypatch):
    # The seam: stream_api only forwards `thinking` to _THINKING_EXTRA_CLIENTS,
    # so _ClaudeCodeClient must be a member or the knob never arrives.
    from campaignlib.api.client import _THINKING_EXTRA_CLIENTS, stream_api

    assert isinstance(backends._ClaudeCodeClient(), _THINKING_EXTRA_CLIENTS)

    captured = {}
    monkeypatch.setenv("CG_CLAUDE_CODE_THINKING", "1")
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    stream_api(backends._ClaudeCodeClient(), "sys", "user", "m",
               max_tokens=1000, thinking=False, silent=True)
    assert captured["env"]["MAX_THINKING_TOKENS"] == "0"


# ── Effort clamp (the other half of suppressing thinking) ───────────────────
#
# The API rejects the top effort levels when thinking is disabled:
#   400 output_config.effort 'xhigh' is not supported when thinking is disabled
#   on this model. Use effort 'high' or below, or enable thinking.
# The CLI reads effortLevel from the GM's settings.json — not an env var we can
# unset in the child — so it must be overridden on the command line.

def test_effort_clamped_when_thinking_suppressed(monkeypatch):
    captured = {}
    monkeypatch.delenv("CG_CLAUDE_CODE_THINKING", raising=False)
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m")
    cmd = captured["cmd"]
    assert "--effort" in cmd
    assert cmd[cmd.index("--effort") + 1] == backends.CLAUDE_CODE_NO_THINKING_EFFORT
    assert backends.CLAUDE_CODE_NO_THINKING_EFFORT in ("low", "medium", "high")


def test_effort_left_alone_when_thinking_opted_in(monkeypatch):
    # With thinking on, xhigh/max are legal again — don't downgrade the GM's
    # configured effort behind their back.
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m", thinking=True)
    assert "--effort" not in captured["cmd"]


@pytest.mark.parametrize("model", [
    "claude-fable-5",
    "claude-mythos-5",
    "claude-mythos-preview",
    "anthropic.claude-fable-5",   # provider-prefixed id
    "FABLE",                      # bare alias, any casing
])
def test_effort_left_alone_on_always_thinking_models(monkeypatch, model):
    # Fable/Mythos run thinking unconditionally, so MAX_THINKING_TOKENS=0 is a
    # no-op and xhigh/max stay legal. Clamping there would silently downgrade
    # the GM's configured effort to dodge an error that cannot occur.
    captured = {}
    monkeypatch.delenv("CG_CLAUDE_CODE_THINKING", raising=False)
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model=model)
    assert "--effort" not in captured["cmd"]
    # The suppression itself is unchanged — it just doesn't take on this model.
    assert captured["env"]["MAX_THINKING_TOKENS"] == "0"


def test_always_thinking_predicate_does_not_overmatch(monkeypatch):
    for model in ("claude-opus-5", "claude-sonnet-5", "claude-haiku-4-5", "m", ""):
        assert not backends._claude_code_always_thinking(model), model


def test_command_passes_strict_mcp_config(monkeypatch):
    # --disallowed-tools '*' blocks tool USE but still spawns every configured
    # MCP server (7 of them in a campaign workspace, ~300MB each, per call).
    captured = {}
    monkeypatch.setattr(subprocess, "Popen", _fake_popen_factory(captured))
    backends._claude_code_generate(system="s", user="u", model="m")
    cmd = captured["cmd"]
    assert "--strict-mcp-config" in cmd
    # Guard the precondition that makes it mean "no servers at all".
    assert "--mcp-config" not in cmd
