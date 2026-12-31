"""Schema/vocabulary validator and deterministic JSON-to-Lean transpiler for chapter records."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from campaignlib.util import atomic_write_text
from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_SCHEMA_INVALID,
    EPISTEMIC_VOCAB_UNKNOWN,
    EXIT_USAGE,
    EpistemicError,
)
from pipelines.summary_native.epistemic.lean_assets import render_history_lean
from pipelines.summary_native.epistemic.locks import chapter_lean_rel_path, safe_campaign_path
from pipelines.summary_native.epistemic.models import (
    ALLOWED_EVENT_KINDS,
    ChapterRecord,
    EpistemicEvent,
    VocabManifest,
    find_forbidden_codepoint,
)

# Per-event-kind field specs: (field_name, field_type) where field_type is "Actor", "Secret", or "Claim".
_EVENT_FIELD_SPECS: dict[str, tuple[tuple[str, str], ...]] = {
    "died": (("actor", "Actor"),),
    "discovered": (("actor", "Actor"), ("secret", "Secret")),
    "revealed": (("speaker", "Actor"), ("listener", "Actor"), ("secret", "Secret")),
    "deceived": (("speaker", "Actor"), ("listener", "Actor"), ("secret", "Secret"), ("claim", "Claim")),
    "speakWithDead": (("caster", "Actor"), ("corpse", "Actor"), ("secret", "Secret")),
}


def _parse_json_no_duplicates(raw_text: str, *, source_label: str) -> Any:
    bad_raw = find_forbidden_codepoint(raw_text)
    if bad_raw is not None:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} contains forbidden {bad_raw}",
            exit_code=EXIT_USAGE,
            details={"path": source_label, "reason": bad_raw},
        )

    def _hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"duplicate JSON key {key!r}")
            obj[key] = value
        return obj

    try:
        return json.loads(raw_text, object_pairs_hook=_hook)
    except ValueError as exc:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Malformed JSON in {source_label}: {exc}",
            exit_code=EXIT_USAGE,
            details={"path": source_label},
        ) from exc


def _check_json_strings_clean(node: Any, *, source_label: str, path_label: str = "$") -> None:
    if isinstance(node, str):
        bad = find_forbidden_codepoint(node)
        if bad is not None:
            raise EpistemicError(
                EPISTEMIC_SCHEMA_INVALID,
                f"{source_label} ({path_label}) contains forbidden {bad}",
                exit_code=EXIT_USAGE,
                details={"path": source_label, "field": path_label, "reason": bad},
            )
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _check_json_strings_clean(item, source_label=source_label, path_label=f"{path_label}[{idx}]")
    elif isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str):
                _check_json_strings_clean(k, source_label=source_label, path_label=f"{path_label}.<key>")
            _check_json_strings_clean(v, source_label=source_label, path_label=f"{path_label}.{k}")


def validate_chapter_record(
    raw_text: str,
    *,
    expected_chapter: int,
    vocab: VocabManifest,
    source_label: str,
) -> ChapterRecord:
    """Validate `chNNN.json` schema and closed vocabulary, reporting ALL errors in one pass."""
    raw = _parse_json_no_duplicates(raw_text, source_label=source_label)
    _check_json_strings_clean(raw, source_label=source_label)

    if not isinstance(raw, dict):
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} must contain a top-level JSON object",
            exit_code=EXIT_USAGE,
            details={"path": source_label},
        )

    extra_top = sorted(set(raw.keys()) - {"version", "chapter", "events", "proposed_secrets"})
    if extra_top:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} contains unsupported top-level key(s): {', '.join(extra_top)}",
            exit_code=EXIT_USAGE,
            details={"path": source_label, "unsupported_keys": extra_top},
        )

    version = raw.get("version")
    if isinstance(version, bool) or version != 1:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} must declare `\"version\": 1` (got {version!r})",
            exit_code=EXIT_USAGE,
            details={"path": source_label, "version": version},
        )

    chapter = raw.get("chapter")
    if isinstance(chapter, bool) or not isinstance(chapter, int) or chapter != expected_chapter:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} `chapter` must equal {expected_chapter} (got {chapter!r})",
            exit_code=EXIT_USAGE,
            details={"path": source_label, "expected_chapter": expected_chapter, "chapter": chapter},
        )

    events_raw = raw.get("events")
    if not isinstance(events_raw, list):
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} must declare `events` as a JSON list",
            exit_code=EXIT_USAGE,
            details={"path": source_label},
        )

    proposed_raw = raw.get("proposed_secrets", [])
    if not isinstance(proposed_raw, list) or any(not isinstance(item, dict) for item in proposed_raw):
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"{source_label} `proposed_secrets` must be a list of JSON objects",
            exit_code=EXIT_USAGE,
            details={"path": source_label},
        )

    schema_errors: list[dict[str, Any]] = []
    vocab_errors: list[dict[str, Any]] = []
    normalized_events: list[EpistemicEvent] = []

    for idx, item in enumerate(events_raw, start=1):
        if not isinstance(item, dict):
            schema_errors.append(
                {"index": idx, "reason": f"event #{idx} must be a JSON object, got {type(item).__name__}"}
            )
            continue

        scene_val = item.get("scene")
        if not isinstance(scene_val, str) or not scene_val.strip():
            schema_errors.append(
                {"index": idx, "field": "scene", "reason": f"event #{idx} missing non-empty string `scene`"}
            )
            scene_label = f"event#{idx}"
        else:
            # Constitution Principle IV: preserve scene citation verbatim.
            scene_label = scene_val

        kind_val = item.get("kind")
        if not isinstance(kind_val, str) or not kind_val.strip():
            schema_errors.append(
                {
                    "index": idx,
                    "scene": scene_label,
                    "field": "kind",
                    "reason": f"event #{idx} ({scene_label}) missing non-empty string `kind`",
                }
            )
            continue

        if kind_val not in ALLOWED_EVENT_KINDS:
            vocab_errors.append(
                {
                    "index": idx,
                    "scene": scene_label,
                    "field": "kind",
                    "value": kind_val,
                    "reason": (
                        f"event #{idx} ({scene_label}): unrecognized event kind {kind_val!r} "
                        f"(allowed: {sorted(ALLOWED_EVENT_KINDS)})"
                    ),
                }
            )
            continue

        specs = _EVENT_FIELD_SPECS[kind_val]
        allowed_keys = {"scene", "kind", *(f for f, _ in specs)}
        extra_keys = sorted(set(item.keys()) - allowed_keys)
        if extra_keys:
            schema_errors.append(
                {
                    "index": idx,
                    "scene": scene_label,
                    "kind": kind_val,
                    "unsupported_keys": extra_keys,
                    "reason": (
                        f"event #{idx} ({scene_label}, {kind_val}) has unsupported field(s): "
                        f"{', '.join(extra_keys)}"
                    ),
                }
            )

        resolved_fields: dict[str, str] = {}
        event_ok = not extra_keys and isinstance(scene_val, str) and bool(scene_val.strip())

        for field_name, field_type in specs:
            raw_val = item.get(field_name)
            if not isinstance(raw_val, str) or not raw_val.strip():
                schema_errors.append(
                    {
                        "index": idx,
                        "scene": scene_label,
                        "kind": kind_val,
                        "field": field_name,
                        "reason": f"event #{idx} ({scene_label}, {kind_val}) missing non-empty string `{field_name}`",
                    }
                )
                event_ok = False
                continue

            if field_type == "Actor":
                actor_entry = vocab.resolve_actor(raw_val)
                if actor_entry is None:
                    vocab_errors.append(
                        {
                            "index": idx,
                            "scene": scene_label,
                            "kind": kind_val,
                            "field": field_name,
                            "value": raw_val,
                            "reason": f"event #{idx} ({scene_label}, {kind_val}): unknown actor {raw_val!r} in `{field_name}`",
                        }
                    )
                    event_ok = False
                else:
                    resolved_fields[field_name] = actor_entry.canonical
            elif field_type == "Secret":
                secret_spec = vocab.resolve_secret(raw_val)
                if secret_spec is None:
                    vocab_errors.append(
                        {
                            "index": idx,
                            "scene": scene_label,
                            "kind": kind_val,
                            "field": field_name,
                            "value": raw_val,
                            "reason": f"event #{idx} ({scene_label}, {kind_val}): unknown secret {raw_val!r} in `{field_name}`",
                        }
                    )
                    event_ok = False
                else:
                    resolved_fields[field_name] = secret_spec.id
            elif field_type == "Claim":
                # Constitution Principle IV: preserve deception cover-story claim verbatim.
                resolved_fields[field_name] = raw_val

        if event_ok:
            normalized_events.append(
                EpistemicEvent(
                    scene=scene_val,
                    kind=kind_val,
                    actor=resolved_fields.get("actor"),
                    speaker=resolved_fields.get("speaker"),
                    listener=resolved_fields.get("listener"),
                    caster=resolved_fields.get("caster"),
                    corpse=resolved_fields.get("corpse"),
                    secret=resolved_fields.get("secret"),
                    claim=resolved_fields.get("claim"),
                )
            )

    if vocab_errors:
        reasons = [err["reason"] for err in [*vocab_errors, *schema_errors]]
        raise EpistemicError(
            EPISTEMIC_VOCAB_UNKNOWN,
            f"Out-of-vocabulary reference(s) in {source_label}: {'; '.join(reasons)}",
            exit_code=EXIT_USAGE,
            details={
                "path": source_label,
                "chapter": expected_chapter,
                "vocab_errors": vocab_errors,
                "schema_errors": schema_errors,
            },
        )

    if schema_errors:
        reasons = [err["reason"] for err in schema_errors]
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Invalid chapter record schema in {source_label}: {'; '.join(reasons)}",
            exit_code=EXIT_USAGE,
            details={
                "path": source_label,
                "chapter": expected_chapter,
                "schema_errors": schema_errors,
            },
        )

    return ChapterRecord(
        version=1,
        chapter=expected_chapter,
        events=tuple(normalized_events),
        proposed_secrets=tuple(dict(p) for p in proposed_raw),
    )


def lean_string_literal(value: str) -> str:
    """Deterministically encode a validated Python UTF-8 string as a valid Lean 4 string literal."""
    bad = find_forbidden_codepoint(value)
    if bad is not None:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Lean string literal contains forbidden {bad}",
            exit_code=EXIT_USAGE,
            details={"reason": bad},
        )
    out: list[str] = ['"']
    for ch in value:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif code < 0x20:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def render_chapter_lean(record: ChapterRecord, vocab: VocabManifest) -> str:
    """Deterministically transpile a validated `ChapterRecord` into `Epistemic/Chapters/ChNNN.lean`."""
    actor_ctor = {entry.canonical: entry.lean_ctor for entry in vocab.actors}
    secret_ctor = {spec.id: spec.lean_ctor for spec in vocab.secrets}

    items: list[str] = []
    for ev in record.events:
        scene_lit = lean_string_literal(ev.scene)
        if ev.kind == "died":
            assert ev.actor is not None
            event_expr = f".died .{actor_ctor[ev.actor]}"
        elif ev.kind == "discovered":
            assert ev.actor is not None and ev.secret is not None
            event_expr = f".discovered .{actor_ctor[ev.actor]} .{secret_ctor[ev.secret]}"
        elif ev.kind == "revealed":
            assert ev.speaker is not None and ev.listener is not None and ev.secret is not None
            event_expr = (
                f".revealed .{actor_ctor[ev.speaker]} .{actor_ctor[ev.listener]} "
                f".{secret_ctor[ev.secret]}"
            )
        elif ev.kind == "deceived":
            assert (
                ev.speaker is not None
                and ev.listener is not None
                and ev.secret is not None
                and ev.claim is not None
            )
            claim_lit = lean_string_literal(ev.claim)
            event_expr = (
                f".deceived .{actor_ctor[ev.speaker]} .{actor_ctor[ev.listener]} "
                f".{secret_ctor[ev.secret]} {claim_lit}"
            )
        elif ev.kind == "speakWithDead":
            assert ev.caster is not None and ev.corpse is not None and ev.secret is not None
            event_expr = (
                f".speakWithDead .{actor_ctor[ev.caster]} .{actor_ctor[ev.corpse]} "
                f".{secret_ctor[ev.secret]}"
            )
        else:  # pragma: no cover - guarded by validate_chapter_record
            raise ValueError(f"Unsupported event kind: {ev.kind!r}")

        items.append(
            f"  {{ chapter := {record.chapter}, scene := {scene_lit}, event := {event_expr} }}"
        )

    body = "[\n" + ",\n".join(items) + "\n]" if items else "[]"
    def_name = f"ch{record.chapter:03d}Events"
    return (
        "import Epistemic.Schema\n\n"
        "namespace Epistemic\n\n"
        f"def {def_name} : List CitedEvent := {body}\n\n"
        "end Epistemic\n"
    )


def write_chapter_and_history_lean(
    campaign_dir: Path,
    record: ChapterRecord,
    vocab: VocabManifest,
    all_chapters: list[int] | tuple[int, ...],
) -> tuple[Path, Path]:
    """Write `ChNNN.lean` and chapter-sorted `History.lean` atomically."""
    ch_lean_path = safe_campaign_path(campaign_dir, chapter_lean_rel_path(record.chapter), allow_missing=True)
    history_path = safe_campaign_path(campaign_dir, "docs/epistemic/lean/Epistemic/History.lean", allow_missing=True)
    atomic_write_text(ch_lean_path, render_chapter_lean(record, vocab))
    atomic_write_text(history_path, render_history_lean(all_chapters))
    return ch_lean_path, history_path
