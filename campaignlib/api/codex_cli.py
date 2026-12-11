"""Anthropic-shaped adapter over ``codex exec`` subscription authentication.

This module is the sole CampaignGenerator boundary to the Codex CLI.  Direct
requests are single-turn and text-only; brokered polish turns use a strict typed
transcript and structured result. Both launch one fail-closed, ephemeral
subprocess with no shell or provider fallback.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import tempfile
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ..selection import CODEX_REASONING_EFFORTS, CodexReasoningEffort, MaxTokensEffect
from ._broker import (
    BROKER_PROTOCOL as _BROKER_PROTOCOL,
    BROKER_RESULT_SCHEMA as _BROKER_RESULT_SCHEMA,
    broker_developer_instructions as _shared_broker_developer_instructions,
    broker_transcript as _shared_broker_transcript,
    parse_brokered_response as _shared_parse_brokered_response,
)


CODEX_CLI = "codex"
# Large bundled narration turns can spend many minutes in reasoning and
# generation before producing their final text.
DEFAULT_CODEX_TIMEOUT = 1800.0
_MAX_DIAGNOSTIC_CHARS = 1000
_DISABLED_FEATURES = (
    "apps",
    "hooks",
    "multi_agent",
    "plugins",
    "remote_plugin",
    "shell_tool",
    "skill_search",
    "skill_mcp_dependency_install",
    "workspace_dependencies",
    "tool_suggest",
    "browser_use",
    "browser_use_external",
    "computer_use",
    "image_generation",
    "view_image",
    "code_mode_host",
)

_AUTH_FAILURE_MARKERS = (
    "authentication",
    "not logged in",
    "login required",
    "log in",
    "sign in",
    "unauthorized",
    "forbidden",
)

class CodexCliError(RuntimeError):
    """Actionable, non-retryable failure at the Codex subscription boundary."""


@dataclass(frozen=True)
class CodexRunIdentity:
    """Actual model and reasoning selection used at the child boundary."""

    backend: str
    model: str
    model_source: str
    codex_reasoning_effort: str
    codex_reasoning_effort_source: str
    codex_reasoning_override: bool
    # `codex exec` exposes no output-token limit flag, so a caller's ceiling is
    # discarded. Recorded rather than merely dropped (#414) — the discard is
    # correct, its invisibility was not.
    max_tokens_requested: int | None = None
    max_tokens_effect: MaxTokensEffect = "unset"
    max_tokens_channel: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "backend": self.backend,
            "model": self.model,
            "model_source": self.model_source,
            "codex_reasoning_effort": self.codex_reasoning_effort,
            "codex_reasoning_effort_source": self.codex_reasoning_effort_source,
            "codex_reasoning_override": self.codex_reasoning_override,
            "max_tokens_requested": self.max_tokens_requested,
            "max_tokens_effect": self.max_tokens_effect,
            "max_tokens_channel": self.max_tokens_channel,
        }

    def status_line(self) -> str:
        line = (
            f"Codex run: model={self.model} ({self.model_source}); "
            f"reasoning_effort={self.codex_reasoning_effort} "
            f"({self.codex_reasoning_effort_source})"
        )
        if self.max_tokens_effect == "ignored":
            # Only when one was actually requested. An operator turning
            # --narrate-tokens on this backend is moving a knob that does
            # nothing, and finding that out by reading three adapters after the
            # run is what #414 reports.
            line += (
                f"; max_tokens={self.max_tokens_requested} IGNORED "
                f"(codex exec exposes no output-token limit)"
            )
        return line


class _CodexTextBlock:
    type = "text"

    def __init__(self, text: str):
        self.text = text


class _CodexToolUseBlock:
    type = "tool_use"

    def __init__(self, *, tool_id: str, name: str, input: dict):
        self.id = tool_id
        self.name = name
        self.input = input


class _CodexUsage:
    """Trace-compatible usage facade; Codex subscription calls have no counts."""

    input_tokens = None
    output_tokens = None
class _CodexCliResponse:
    """Minimal response shape consumed by ``campaignlib.api.call_api``."""

    stop_reason = "end_turn"

    def __init__(self, text: str):
        self.content = [_CodexTextBlock(text)]


def _user_text(messages) -> str:
    if not isinstance(messages, list) or len(messages) != 1:
        raise CodexCliError(
            "codex-cli accepts exactly one text-only user message; "
            "multi-turn conversations are unsupported"
        )
    message = messages[0]
    if not isinstance(message, dict) or message.get("role") != "user":
        raise CodexCliError("codex-cli accepts exactly one user-role message")
    content = message.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if not (
                isinstance(block, dict)
                and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            ):
                raise CodexCliError(
                    "codex-cli accepts text-only content; images, tools, and "
                    "unknown content blocks are unsupported"
                )
            parts.append(block["text"])
        text = "".join(parts)
    else:
        raise CodexCliError(
            "codex-cli accepts text-only content; images and tools are unsupported"
        )
    if not text.strip():
        raise CodexCliError("codex-cli user content must not be empty")
    return text


def _system_text(system) -> str:
    """Normalize a string or ordered text-block system prompt.

    Anthropic's ``cache_control`` metadata is intentionally ignored: it is a
    provider hint, not prompt content.  Other block shapes remain unsupported
    so a caller cannot accidentally turn an image or tool block into text.
    """
    if isinstance(system, str):
        text = system
    elif isinstance(system, list):
        parts: list[str] = []
        for block in system:
            if not (
                isinstance(block, dict)
                and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            ):
                raise CodexCliError(
                    "codex-cli system instructions accept text-only blocks"
                )
            parts.append(block["text"])
        text = "".join(parts)
    else:
        raise CodexCliError(
            "codex-cli system instructions must be a string or ordered text blocks"
        )
    if not text.strip():
        raise CodexCliError("codex-cli system instructions must not be empty")
    return text


def _selected_model_identity(explicit: str | None) -> tuple[str | None, str]:
    candidate = explicit
    source = "explicit"
    if candidate is None or (isinstance(candidate, str) and not candidate.strip()):
        candidate = os.environ.get("CG_CODEX_MODEL")
        source = "environment"
    if candidate is None:
        return None, "omitted"
    if not isinstance(candidate, str):
        raise CodexCliError("codex-cli model must be a string when supplied")
    candidate = candidate.strip()
    if not candidate:
        return None, "omitted"
    if candidate.lower().startswith("claude-"):
        raise CodexCliError(
            f"codex-cli model is incompatible with Claude model {candidate!r}; "
            "choose a model supported by Codex or omit --model"
        )
    return candidate, source


def _selected_model(explicit: str | None) -> str | None:
    return _selected_model_identity(explicit)[0]


def _selected_reasoning_effort(
    explicit: str | None, explicit_source: str | None = None
) -> tuple[CodexReasoningEffort | None, str]:
    candidate = explicit
    source = explicit_source or "explicit"
    if candidate is None:
        raw_environment = os.environ.get("CG_CODEX_REASONING_EFFORT")
        if raw_environment is None or not raw_environment.strip():
            return None, "omitted"
        candidate = raw_environment.strip()
        source = "environment"
    if not isinstance(candidate, str) or not candidate or candidate.strip() != candidate:
        accepted = ", ".join(CODEX_REASONING_EFFORTS)
        raise CodexCliError(
            f"codex-cli reasoning effort must be one of: {accepted}"
        )
    if candidate not in CODEX_REASONING_EFFORTS:
        accepted = ", ".join(CODEX_REASONING_EFFORTS)
        variable = (
            "CG_CODEX_REASONING_EFFORT"
            if source == "environment"
            else "--codex-reasoning-effort"
        )
        raise CodexCliError(
            f"{variable} value {candidate!r} must be one of: {accepted}"
        )
    return candidate, source


def _broker_transcript(messages) -> str:
    return _shared_broker_transcript(
        messages,
        backend_label="codex-cli",
        error_cls=CodexCliError,
        version="codex-brokered-v1",
    )


def _broker_developer_instructions(system: str, tools) -> str:
    return _shared_broker_developer_instructions(
        system,
        tools,
        backend_label="codex-cli",
        error_cls=CodexCliError,
    )


def _brokered_response(raw: str):
    return _shared_parse_brokered_response(
        raw,
        backend_label="codex-cli",
        error_cls=CodexCliError,
        id_prefix="codex_",
        response_type_name="_CodexBrokeredResponse",
        text_block_cls=_CodexTextBlock,
        tool_use_block_cls=_CodexToolUseBlock,
        usage=_CodexUsage(),
    )


def _timeout_seconds() -> float:
    raw = os.environ.get("CG_CODEX_TIMEOUT", str(int(DEFAULT_CODEX_TIMEOUT)))
    try:
        timeout = float(raw)
    except (TypeError, ValueError) as exc:
        raise CodexCliError(
            "CG_CODEX_TIMEOUT must be a positive finite number of seconds"
        ) from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise CodexCliError(
            "CG_CODEX_TIMEOUT must be a positive finite number of seconds"
        )
    return timeout


def _bounded_diagnostic(value) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    text = str(value or "").strip()
    if not text:
        return "no diagnostic output"
    if len(text) > _MAX_DIAGNOSTIC_CHARS:
        return text[:_MAX_DIAGNOSTIC_CHARS] + "…"
    return text


def _command(*, system: str, temp_dir: Path, result_path: Path,
             model: str | None,
             reasoning_effort: CodexReasoningEffort | None = None,
             output_schema_path: Path | None = None) -> list[str]:
    cmd = [
        CODEX_CLI,
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--strict-config",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--cd",
        str(temp_dir),
        "--color",
        "never",
        "-c",
        'approval_policy="never"',
        "-c",
        'forced_login_method="chatgpt"',
        "-c",
        'web_search="disabled"',
        "-c",
        "tools.web_search=false",
        "-c",
        "apps._default.enabled=false",
        "-c",
        "agents.enabled=false",
        "-c",
        "project_doc_max_bytes=0",
    ]
    for feature in _DISABLED_FEATURES:
        cmd.extend(("--disable", feature))
    if reasoning_effort is not None:
        cmd.extend((
            "-c",
            f"model_reasoning_effort={json.dumps(reasoning_effort)}",
        ))
    cmd.extend((
        "-c",
        f"developer_instructions={json.dumps(system, ensure_ascii=False)}",
        "--output-last-message",
        str(result_path),
    ))
    if output_schema_path is not None:
        cmd.extend(("--output-schema", str(output_schema_path)))
    if model is not None:
        cmd.extend(("--model", model))
    cmd.append("-")
    return cmd


def _codex_cli_generate(*, system, user: str, model: str | None,
                        reasoning_effort: str | None = None,
                        reasoning_effort_source: str | None = None,
                        identity_sink=None,
                        max_tokens: int | None = None,
                        output_schema: dict | None = None) -> str:
    system_text = _system_text(system)
    selected_model, model_source = _selected_model_identity(model)
    selected_effort, effort_source = _selected_reasoning_effort(
        reasoning_effort, reasoning_effort_source
    )
    identity = CodexRunIdentity(
        backend="codex-cli",
        model=selected_model or "Codex default",
        model_source=model_source,
        codex_reasoning_effort=selected_effort or "Codex default",
        codex_reasoning_effort_source=effort_source,
        codex_reasoning_override=selected_effort is not None,
        # Recorded, never forwarded: there is no flag to forward it to. The
        # value reaches this function only so the run can say it was dropped.
        max_tokens_requested=max_tokens or None,
        max_tokens_effect="ignored" if max_tokens else "unset",
        max_tokens_channel=None,
    )
    # Validate every local launch setting before announcing a run or touching
    # the child boundary. A malformed timeout must not leave a status line
    # that implies model work began.
    timeout = _timeout_seconds()
    if identity_sink is not None:
        identity_sink(identity)
    print(identity.status_line(), flush=True)
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)
    env.pop("OPENAI_API_KEY", None)
    env.pop("CODEX_API_KEY", None)

    with tempfile.TemporaryDirectory(prefix="cg_codex_cli_") as temp_name:
        temp_dir = Path(temp_name)
        result_path = temp_dir / "final-message.md"
        output_schema_path = None
        if output_schema is not None:
            output_schema_path = temp_dir / "brokered-turn.schema.json"
            output_schema_path.write_text(
                json.dumps(output_schema, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        cmd = _command(
            system=system_text,
            temp_dir=temp_dir,
            result_path=result_path,
            model=selected_model,
            reasoning_effort=selected_effort,
            output_schema_path=output_schema_path,
        )
        failure_context = (
            f"codex-cli failed for model {identity.model!r} with reasoning "
            f"effort {identity.codex_reasoning_effort!r}"
        )
        try:
            proc = subprocess.run(
                cmd,
                input=user,
                capture_output=True,
                text=True,
                env=env,
                cwd=str(temp_dir),
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            raise CodexCliError(
                f"{failure_context}: codex executable not found; install Codex "
                "CLI and run `codex login`"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise CodexCliError(
                f"{failure_context}: timed out after {timeout:g} seconds "
                f"(CG_CODEX_TIMEOUT); {_bounded_diagnostic(exc.stderr)}"
            ) from exc

        if proc.returncode != 0:
            diagnostic = _bounded_diagnostic(proc.stderr or proc.stdout)
            if any(marker in diagnostic.lower() for marker in _AUTH_FAILURE_MARKERS):
                raise CodexCliError(
                    f"{failure_context}: authentication failed; run `codex login` with a "
                    f"ChatGPT subscription. Codex said: {diagnostic}"
                )
            raise CodexCliError(
                f"{failure_context}: codex-cli exited {proc.returncode}: {diagnostic}"
            )

        if not result_path.exists():
            raise CodexCliError(
                f"{failure_context}: final result file is missing"
            )
        result = result_path.read_text(encoding="utf-8")
        if not result.strip():
            raise CodexCliError(
                f"{failure_context}: returned an empty final result"
            )
        return result


class _CodexCliStream:
    """One-chunk context manager matching the Anthropic stream surface."""

    def __init__(self, *, system, user: str, model: str | None,
                 client: "_CodexCliClient", max_tokens: int | None = None):
        self._system = system
        self._user = user
        self._model = model
        self._client = client
        self._max_tokens = max_tokens
        self._text = ""

    def __enter__(self):
        self._text = _codex_cli_generate(
            system=self._system,
            user=self._user,
            model=self._model,
            reasoning_effort=self._client.reasoning_effort,
            reasoning_effort_source=self._client.reasoning_effort_source,
            identity_sink=self._client._record_run_identity,
            max_tokens=self._max_tokens,
        )
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    @property
    def text_stream(self):
        def _iter():
            if self._text:
                yield self._text

        return _iter()


class _CodexCliMessages:
    def __init__(self, client: "_CodexCliClient"):
        self._client = client

    def _request(self, *, model, system, messages, tools=None):
        if tools:
            raise CodexCliError(
                "tool use is not supported on the codex-cli backend"
            )
        return (
            _system_text(system),
            _user_text(messages),
            self._client.model_override
            if self._client.model_override is not None
            else model,
        )

    def create(self, *, model, max_tokens, system, messages, tools=None,
               **_unsupported):
        # NOT forwarded — codex exec exposes no output-token limit flag. Passed
        # on only so the run identity can record that it was ignored (#414).
        system_text, user, selected_model = self._request(
            model=model, system=system, messages=messages, tools=tools
        )
        text = _codex_cli_generate(
            system=system_text,
            user=user,
            model=selected_model,
            reasoning_effort=self._client.reasoning_effort,
            reasoning_effort_source=self._client.reasoning_effort_source,
            identity_sink=self._client._record_run_identity,
            max_tokens=max_tokens,
        )
        return _CodexCliResponse(text)

    def stream(self, *, model, max_tokens, system, messages, tools=None,
               **_unsupported):
        # As in `create`: recorded, not forwarded.
        system_text, user, selected_model = self._request(
            model=model, system=system, messages=messages, tools=tools
        )
        return _CodexCliStream(
            system=system_text,
            user=user,
            model=selected_model,
            client=self._client,
            max_tokens=max_tokens,
        )


class _CodexCliBrokeredMessages:
    """Structured host-brokered resource for the polish interaction shape."""

    def __init__(self, client: "_CodexCliClient"):
        self._client = client

    def create(self, *, model, max_tokens, system, messages, tools, **_unsupported):
        # As in `create`: recorded, not forwarded.
        system_text = _system_text(system)
        transcript = _broker_transcript(messages)
        developer_instructions = _broker_developer_instructions(system_text, tools)
        selected_model = (
            self._client.model_override
            if self._client.model_override is not None
            else model
        )
        raw = _codex_cli_generate(
            system=developer_instructions,
            user=transcript,
            model=selected_model,
            reasoning_effort=self._client.reasoning_effort,
            reasoning_effort_source=self._client.reasoning_effort_source,
            identity_sink=self._client._record_run_identity,
            max_tokens=max_tokens,
            output_schema=_BROKER_RESULT_SCHEMA,
        )
        return _brokered_response(raw)
class _CodexCliClient:
    """Small Anthropic-shaped facade over ``codex exec`` subscription use."""

    def __init__(self, model_override: str | None = None,
                 reasoning_effort: CodexReasoningEffort | None = None,
                 reasoning_effort_source: str | None = None):
        self.model_override = model_override
        self.reasoning_effort = reasoning_effort
        self.reasoning_effort_source = reasoning_effort_source
        self.last_run_identity: CodexRunIdentity | None = None
        self.messages = _CodexCliMessages(self)
        self.brokered_messages = _CodexCliBrokeredMessages(self)

    def _record_run_identity(self, identity: CodexRunIdentity) -> None:
        self.last_run_identity = identity


__all__ = ["CodexCliError", "CodexRunIdentity", "_CodexCliClient"]
