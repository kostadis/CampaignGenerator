"""Shared structured-output broker helpers for subscription CLI adapters.

Used by ``codex_cli.py`` and ``agy_cli.py`` so both CLI subscription backends
enforce the exact same typed transcript validation, schema, and Anthropic-shaped
response conversion for application-brokered polish loops without duplicating
protocol logic.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping


BROKER_RESULT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://campaigngenerator.local/contracts/codex-brokered-turn.schema.json",
    "title": "CodexBrokeredTurnResult",
    "type": "object",
    "additionalProperties": False,
    "required": ["text", "tool_calls"],
    "anyOf": [
        {"properties": {"text": {"minLength": 1}}},
        {"properties": {"tool_calls": {"minItems": 1}}},
    ],
    "properties": {
        "text": {"type": "string"},
        "tool_calls": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "arguments_json"],
                "properties": {
                    "name": {"type": "string", "minLength": 1},
                    "arguments_json": {"type": "string", "minLength": 2},
                },
            },
        },
    },
}

BROKER_PROTOCOL = """Broker protocol:
Return one JSON object matching the supplied output schema. The `text` field is
the response text and `tool_calls` contains host-operation requests only. Never
execute, invent, or describe tool results as completed work. Tool names are
opaque strings; arguments_json must be a JSON object encoded as a string.
"""

_MISSING = object()


def _field(value, name: str, default=_MISSING):
    """Read a field from either an SDK object or a plain mapping."""
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _reject_extra_fields(
    value,
    allowed: set[str],
    *,
    where: str,
    backend_label: str,
    error_cls: type[Exception],
) -> None:
    if not isinstance(value, Mapping):
        return
    extras = set(value) - allowed
    if extras:
        names = ", ".join(sorted(str(name) for name in extras))
        raise error_cls(
            f"{backend_label} brokered {where} contains unsupported fields: {names}"
        )


def _text_block(block, *, where: str, backend_label: str, error_cls: type[Exception]) -> dict:
    _reject_extra_fields(
        block, {"type", "text"}, where=where, backend_label=backend_label, error_cls=error_cls
    )
    if _field(block, "type") != "text":
        raise error_cls(
            f"{backend_label} brokered {where} contains an unsupported block"
        )
    text = _field(block, "text")
    if not isinstance(text, str) or not text.strip():
        raise error_cls(
            f"{backend_label} brokered {where} text must be a non-empty string"
        )
    return {"type": "text", "text": text}


def _tool_use_block(
    block, *, where: str, backend_label: str, error_cls: type[Exception]
) -> dict:
    _reject_extra_fields(
        block,
        {"type", "id", "name", "input"},
        where=where,
        backend_label=backend_label,
        error_cls=error_cls,
    )
    if _field(block, "type") != "tool_use":
        raise error_cls(
            f"{backend_label} brokered {where} contains an unsupported block"
        )
    tool_id = _field(block, "id")
    name = _field(block, "name")
    arguments = _field(block, "input")
    if not isinstance(tool_id, str) or not tool_id.strip():
        raise error_cls(f"{backend_label} brokered tool_use id must be non-empty")
    if not isinstance(name, str) or not name.strip():
        raise error_cls(f"{backend_label} brokered tool_use name must be non-empty")
    if not isinstance(arguments, Mapping):
        raise error_cls(
            f"{backend_label} brokered {where} tool_use input must be an object"
        )
    return {
        "type": "tool_use",
        "id": tool_id,
        "name": name,
        "input": dict(arguments),
    }


def _tool_result_block(
    block, *, where: str, backend_label: str, error_cls: type[Exception]
) -> dict:
    _reject_extra_fields(
        block,
        {"type", "tool_use_id", "content", "is_error"},
        where=where,
        backend_label=backend_label,
        error_cls=error_cls,
    )
    if _field(block, "type") != "tool_result":
        raise error_cls(
            f"{backend_label} brokered {where} contains an unsupported block"
        )
    tool_id = _field(block, "tool_use_id")
    content = _field(block, "content")
    is_error = _field(block, "is_error")
    if not isinstance(tool_id, str) or not tool_id.strip():
        raise error_cls(f"{backend_label} brokered tool_result id must be non-empty")
    if not isinstance(content, str):
        raise error_cls(f"{backend_label} brokered tool_result content must be text")
    if is_error is _MISSING or not isinstance(is_error, bool):
        raise error_cls(
            f"{backend_label} brokered tool_result is_error must be boolean"
        )
    return {
        "type": "tool_result",
        "tool_use_id": tool_id,
        "content": content,
        "is_error": is_error,
    }


def broker_transcript(
    messages,
    *,
    backend_label: str,
    error_cls: type[Exception],
    version: str,
) -> str:
    """Normalize and validate the complete typed broker history."""
    if not isinstance(messages, list) or not messages:
        raise error_cls(f"{backend_label} brokered history must not be empty")

    normalized = []
    requested: dict[str, None] = {}
    resolved: set[str] = set()
    for message_index, message in enumerate(messages):
        _reject_extra_fields(
            message,
            {"role", "content"},
            where="message",
            backend_label=backend_label,
            error_cls=error_cls,
        )
        role = _field(message, "role")
        if role not in ("user", "assistant"):
            raise error_cls(
                f"{backend_label} brokered history accepts only user and assistant roles"
            )
        content = _field(message, "content")
        if isinstance(content, str):
            blocks = [
                _text_block(
                    {"type": "text", "text": content},
                    where="history",
                    backend_label=backend_label,
                    error_cls=error_cls,
                )
            ]
        elif isinstance(content, list) and content:
            blocks = []
            for block in content:
                block_type = _field(block, "type")
                where = f"message {message_index + 1}"
                if block_type == "text":
                    blocks.append(
                        _text_block(
                            block,
                            where=where,
                            backend_label=backend_label,
                            error_cls=error_cls,
                        )
                    )
                elif block_type == "tool_use" and role == "assistant":
                    normalized_block = _tool_use_block(
                        block,
                        where=where,
                        backend_label=backend_label,
                        error_cls=error_cls,
                    )
                    tool_id = normalized_block["id"]
                    if tool_id in requested or tool_id in resolved:
                        raise error_cls(
                            f"{backend_label} brokered duplicate tool_use id {tool_id!r}"
                        )
                    requested[tool_id] = None
                    blocks.append(normalized_block)
                elif block_type == "tool_result" and role == "user":
                    normalized_block = _tool_result_block(
                        block,
                        where=where,
                        backend_label=backend_label,
                        error_cls=error_cls,
                    )
                    tool_id = normalized_block["tool_use_id"]
                    if tool_id in resolved:
                        raise error_cls(
                            f"{backend_label} brokered duplicate tool_result for {tool_id!r}"
                        )
                    if tool_id not in requested:
                        raise error_cls(
                            f"{backend_label} brokered tool_result references unknown tool_use id {tool_id!r}"
                        )
                    del requested[tool_id]
                    resolved.add(tool_id)
                    blocks.append(normalized_block)
                else:
                    raise error_cls(
                        f"{backend_label} brokered {role} message contains an unsupported block"
                    )
        else:
            raise error_cls(
                f"{backend_label} brokered history messages require non-empty content"
            )
        normalized.append({"role": role, "blocks": blocks})

    if requested:
        unresolved = ", ".join(sorted(requested))
        raise error_cls(
            f"{backend_label} brokered history has unresolved tool_use ids: {unresolved}"
        )
    return json.dumps(
        {"version": version, "messages": normalized},
        ensure_ascii=False,
    )


def broker_developer_instructions(
    system: str,
    tools,
    *,
    backend_label: str,
    error_cls: type[Exception],
) -> str:
    """Keep campaign instructions separate from the fixed broker protocol."""
    try:
        schemas = json.dumps(tools, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise error_cls(
            f"{backend_label} brokered tool schemas are not JSON data"
        ) from exc
    return (
        "Campaign system instructions (highest priority):\n"
        f"{system}\n\n"
        f"{BROKER_PROTOCOL}\n"
        "Declared host tool schemas (descriptive only; never execute tools):\n"
        f"{schemas}"
    )


def parse_brokered_response(
    raw_or_obj: str | Mapping,
    *,
    backend_label: str,
    error_cls: type[Exception],
    id_prefix: str,
    response_type_name: str,
    text_block_cls,
    tool_use_block_cls,
    usage,
):
    """Convert a validated structured child envelope to Anthropic-shaped blocks."""
    if isinstance(raw_or_obj, Mapping):
        payload = dict(raw_or_obj)
    else:
        try:
            payload = json.loads(raw_or_obj)
        except (TypeError, json.JSONDecodeError) as exc:
            raise error_cls(f"{backend_label} brokered result is invalid JSON") from exc
    if not isinstance(payload, dict):
        raise error_cls(f"{backend_label} brokered result must be a JSON object")
    if set(payload) - {"text", "tool_calls"}:
        raise error_cls(f"{backend_label} brokered result contains unknown fields")
    text = payload.get("text")
    calls = payload.get("tool_calls")
    if not isinstance(text, str) or not isinstance(calls, list):
        raise error_cls(
            f"{backend_label} brokered result requires string text and tool_calls array"
        )
    if not text.strip() and not calls:
        raise error_cls(f"{backend_label} brokered result is empty")
    content = []
    if text.strip():
        content.append(text_block_cls(text))
    for call in calls:
        if not isinstance(call, dict) or set(call) != {"name", "arguments_json"}:
            raise error_cls(f"{backend_label} brokered tool call has an invalid shape")
        name = call["name"]
        arguments_json = call["arguments_json"]
        if not isinstance(name, str) or not name.strip():
            raise error_cls(f"{backend_label} brokered tool call name must not be empty")
        if not isinstance(arguments_json, str) or len(arguments_json) < 2:
            raise error_cls(f"{backend_label} brokered tool arguments are invalid JSON")
        try:
            arguments = json.loads(arguments_json)
        except json.JSONDecodeError as exc:
            raise error_cls(
                f"{backend_label} brokered arguments for {name!r} are invalid JSON"
            ) from exc
        if not isinstance(arguments, dict):
            raise error_cls(
                f"{backend_label} brokered arguments for {name!r} must be an object"
            )
        content.append(
            tool_use_block_cls(
                tool_id=f"{id_prefix}{uuid.uuid4().hex}",
                name=name,
                input=arguments,
            )
        )
    if not content:
        raise error_cls(f"{backend_label} brokered result is empty")
    response = type(response_type_name, (), {})()
    response.content = content
    response.stop_reason = "tool_use" if calls else "end_turn"
    response.usage = usage
    return response
