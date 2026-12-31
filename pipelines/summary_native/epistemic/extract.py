"""LLM-assisted single-chapter epistemic extraction and human review sheet (`epistemic extract`)."""

from __future__ import annotations

import argparse
import copy
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any
import uuid

from campaignlib import DEFAULT_MODEL, atomic_write_text, call_api, client_from_args, run_single_batch, wiring_get
from campaignlib.api.client import CLIModelIntent, resolve_cli_model
from campaignlib.selection import compatible
from campaignlib.util import atomic_write_bytes
from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_CANDIDATE_EXISTS,
    EPISTEMIC_CHAPTER_ALREADY_LOCKED,
    EPISTEMIC_CONFIG_ERROR,
    EPISTEMIC_MODEL_CALL_FAILED,
    EPISTEMIC_MODEL_OUTPUT_INVALID,
    EPISTEMIC_SCHEMA_INVALID,
    EPISTEMIC_SUMMARY_AMBIGUOUS,
    EPISTEMIC_SUMMARY_NOT_FOUND,
    EPISTEMIC_SYMLINK_FORBIDDEN,
    EXIT_MODEL,
    EXIT_USAGE,
    EpistemicError,
)
from pipelines.summary_native.epistemic.locks import (
    LOCKS_REL_PATH,
    chapter_json_rel_path,
    safe_campaign_path,
    verify_locks,
)
from pipelines.summary_native.epistemic.models import (
    ChapterRecord,
    ExtractRunResult,
    LockManifest,
    PreChapterState,
    ProposedSecret,
    VocabManifest,
    find_forbidden_codepoint,
)
from pipelines.summary_native.epistemic.service import (
    evaluate_unlocked_candidate,
    get_pre_chapter_state,
    verify_ledger_projections,
)
from pipelines.summary_native.epistemic.lean_runner import resolve_lake_binary
from pipelines.summary_native.epistemic.transpile import validate_chapter_record

DEFAULT_EXTRACT_MAX_TOKENS = 4096
_SUMMARY_CHAPTER_RE = re.compile(r"^(\d+)(?:[-_.].*)?\.md$", re.IGNORECASE)
_SECRET_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_FENCED_JSON_RE = re.compile(r"^```(?:json)?\s*\r?\n(.*?)\s*```\s*$", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class PreparedExtractionInputs:
    """Verified deterministic inputs assembled before any model client or API call."""

    campaign_root: Path
    chapter: int
    dest_rel: str
    dest_json: Path
    summary_file: Path
    summary_display_path: str
    summary_text: str
    summary_sha256: str
    lock_manifest: LockManifest
    vocab: VocabManifest
    pre_state: PreChapterState
    system_prompt: str
    user_prompt: str


def _check_no_symlinks_from_anchor(target: Path, anchor: Path, *, label: str) -> None:
    try:
        rel = target.relative_to(anchor)
    except ValueError:
        return
    cursor = anchor
    for part in rel.parts:
        if part in ("", "."):
            continue
        cursor = cursor / part
        if cursor.is_symlink():
            raise EpistemicError(
                EPISTEMIC_SYMLINK_FORBIDDEN,
                f"Symlink refused for {label}: {target}",
                exit_code=EXIT_USAGE,
                details={"path": str(target), "symlink": str(cursor)},
            )


def _validate_external_or_campaign_path(raw_arg: str | Path, *, campaign_root: Path, label: str) -> Path:
    candidate = Path(raw_arg).expanduser()
    if candidate.is_symlink():
        raise EpistemicError(
            EPISTEMIC_SYMLINK_FORBIDDEN,
            f"Symlink refused for {label}: {raw_arg}",
            exit_code=EXIT_USAGE,
            details={"path": str(raw_arg)},
        )
    if not candidate.is_absolute():
        lexical_abs = Path.cwd() / candidate
        _check_no_symlinks_from_anchor(lexical_abs, Path.cwd(), label=label)
    else:
        lexical_abs = candidate
    _check_no_symlinks_from_anchor(lexical_abs, campaign_root, label=label)

    norm = Path(os.path.abspath(candidate))
    if any(p.is_symlink() for p in (norm, *norm.parents)):
        raise EpistemicError(
            EPISTEMIC_SYMLINK_FORBIDDEN,
            f"Symlink refused on path or ancestor for {label}: {raw_arg}",
            exit_code=EXIT_USAGE,
            details={"path": str(raw_arg)},
        )
    return norm.resolve()


def discover_chapter_summary(
    campaign_root: Path,
    chapter: int,
    *,
    summary_path: str | Path | None = None,
    summaries_dir: str | Path | None = None,
) -> tuple[Path, str, str, str]:
    """Resolve and read the single chapter summary markdown file for `chapter`."""
    if summary_path is not None:
        resolved_file = _validate_external_or_campaign_path(
            summary_path,
            campaign_root=campaign_root,
            label="--summary",
        )
        if not resolved_file.is_file():
            raise EpistemicError(
                EPISTEMIC_SUMMARY_NOT_FOUND,
                f"Chapter summary file not found: {summary_path}",
                exit_code=EXIT_USAGE,
                details={"chapter": chapter, "summary": str(summary_path)},
            )
    else:
        if summaries_dir is not None:
            resolved_dir = _validate_external_or_campaign_path(
                summaries_dir,
                campaign_root=campaign_root,
                label="--summaries-dir",
            )
        else:
            resolved_dir = safe_campaign_path(
                campaign_root,
                "docs/summaries",
                allow_missing=True,
                error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
                exit_code=EXIT_USAGE,
            )
        if not resolved_dir.is_dir():
            raise EpistemicError(
                EPISTEMIC_SUMMARY_NOT_FOUND,
                f"Summaries directory not found: {resolved_dir}",
                exit_code=EXIT_USAGE,
                details={"chapter": chapter, "summaries_dir": str(resolved_dir)},
            )

        matches: list[Path] = []
        for entry in sorted(resolved_dir.iterdir(), key=lambda p: p.name):
            match = _SUMMARY_CHAPTER_RE.match(entry.name)
            if not match or int(match.group(1)) != chapter:
                continue
            if entry.is_symlink():
                raise EpistemicError(
                    EPISTEMIC_SYMLINK_FORBIDDEN,
                    f"Symlink refused on chapter summary file: {entry}",
                    exit_code=EXIT_USAGE,
                    details={"chapter": chapter, "path": str(entry)},
                )
            if entry.is_file():
                matches.append(entry.resolve())

        if not matches:
            raise EpistemicError(
                EPISTEMIC_SUMMARY_NOT_FOUND,
                f"No chapter summary found for chapter {chapter} in {resolved_dir} "
                f"(expected `{chapter:03d}-*.md` or `{chapter:03d}.md`).",
                exit_code=EXIT_USAGE,
                details={"chapter": chapter, "summaries_dir": str(resolved_dir)},
            )
        if len(matches) > 1:
            names = [m.name for m in matches]
            raise EpistemicError(
                EPISTEMIC_SUMMARY_AMBIGUOUS,
                f"Multiple summary files match chapter {chapter} in {resolved_dir}: "
                f"{', '.join(names)}; pass `--summary PATH` to disambiguate.",
                exit_code=EXIT_USAGE,
                details={
                    "chapter": chapter,
                    "summaries_dir": str(resolved_dir),
                    "candidates": [str(m) for m in matches],
                },
            )
        resolved_file = matches[0]

    try:
        raw_bytes = resolved_file.read_bytes()
        text = raw_bytes.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            f"Unreadable chapter summary {resolved_file}: {exc}",
            exit_code=EXIT_USAGE,
            details={"path": str(resolved_file)},
        ) from exc

    bad = find_forbidden_codepoint(text)
    if bad is not None:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"Chapter summary {resolved_file} contains forbidden {bad}",
            exit_code=EXIT_USAGE,
            details={"path": str(resolved_file), "reason": bad},
        )

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    try:
        display_path = resolved_file.relative_to(campaign_root).as_posix()
    except ValueError:
        display_path = str(resolved_file)
    return resolved_file, display_path, text, sha256


def build_extraction_system_prompt(chapter: int, *, has_tracked_secrets: bool) -> str:
    """Build deterministic system instructions for single-chapter closed-schema extraction."""
    secret_guidance = (
        "4. CLOSED SECRET VOCABULARY: Every `secret` value inside `events` MUST exactly match an `id` "
        "in the Tracked Secrets section. NEVER reference a `suggested_id` from `proposed_secrets` inside `events`."
        if has_tracked_secrets
        else "4. EMPTY TRACKED SECRETS: The Tracked Secrets table is currently empty (`secrets: []`). "
        "Therefore `events` may ONLY contain `died` transitions (or be `[]`), and any newly surfaced plot "
        "secrets MUST be placed strictly in `proposed_secrets`."
    )
    return (
        "You are an epistemic continuity extractor for a tabletop RPG campaign ledger.\n"
        f"Your task is to read Chapter {chapter}'s reviewed session summary against the Lean-verified "
        "pre-chapter epistemic state and extract ONLY concrete epistemic and mortality transitions.\n\n"
        "OUTPUT FORMAT:\n"
        "Return ONLY a single valid JSON object (no prose commentary) with this exact structure:\n"
        "{\n"
        '  "version": 1,\n'
        f'  "chapter": {chapter},\n'
        '  "events": [\n'
        '    {"scene": "020.01", "kind": "died", "actor": "<Actor>"},\n'
        '    {"scene": "020.02", "kind": "discovered", "actor": "<Actor>", "secret": "<secret_id>"},\n'
        '    {"scene": "020.03", "kind": "revealed", "speaker": "<Actor>", "listener": "<Actor>", "secret": "<secret_id>"},\n'
        '    {"scene": "020.04", "kind": "deceived", "speaker": "<Actor>", "listener": "<Actor>", "secret": "<secret_id>", "claim": "<verbatim lie or cover story>"},\n'
        '    {"scene": "020.05", "kind": "speakWithDead", "caster": "<Actor>", "corpse": "<Actor>", "secret": "<secret_id>"}\n'
        "  ],\n"
        '  "proposed_secrets": [\n'
        "    {\n"
        '      "suggested_id": "snake_case_id",\n'
        '      "summary": "Concise factual description of the newly introduced plot secret.",\n'
        '      "scene": "020.06",\n'
        '      "allow_direct_discovery": false,\n'
        '      "initial_knowers": ["<Actor>"],\n'
        '      "rationale": "Why tracking who knows this secret matters downstream."\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "HARD CONSTRAINTS:\n"
        "1. PURE EPISTEMIC SCOPE: Extract only `died`, `discovered`, `revealed`, `deceived`, and `speakWithDead` "
        "events explicitly supported by the chapter summary (typically 0 to 12 events). Do not extract spatial movement, "
        "combat damage, or inventory loot.\n"
        "2. VERBATIM CITATIONS: Every `scene` field MUST copy the exact scene identifier or heading from the summary "
        "(e.g., `020.02`). Every `deceived` event's `claim` field MUST preserve the speaker's false claim verbatim.\n"
        "3. CLOSED ACTOR VOCABULARY: Every `actor`, `speaker`, `listener`, `caster`, and `corpse` inside `events` "
        "MUST be a registered Actor from the Registered Actors list (use canonical names; never use a faction name as an Actor — "
        "if a group learns a secret together in a scene, emit one event per present registered Actor).\n"
        f"{secret_guidance}\n"
        "5. FORMAL KERNEL RULES:\n"
        "   - `died`: target actor transitions to dead (cannot die if already dead; dead actors cannot act as `actor`, `speaker`, `listener`, or `caster`).\n"
        "   - `discovered`: living `actor` learns `secret` from direct evidence; ONLY valid when `allow_direct_discovery` is `true`.\n"
        "   - `revealed`: living `speaker` (who already knows `secret` in pre-chapter state or learned it earlier in this chapter) truthfully tells living `listener`.\n"
        "   - `deceived`: living `speaker` tells living `listener` a false/cover claim regarding `secret` (does NOT grant knowledge of `secret`).\n"
        "   - `speakWithDead`: living `caster` questions dead `corpse` (who knew `secret` while alive) to learn `secret`.\n"
        "6. ADVISORY PROPOSED SECRETS: Put newly introduced major intrigue secrets that are NOT in Tracked Secrets into "
        "`proposed_secrets` (`suggested_id` must match `^[a-z][a-z0-9_]*$`). Never duplicate an already-tracked secret ID.\n"
    )


def build_extraction_user_prompt(
    *,
    chapter: int,
    summary_display_path: str,
    summary_text: str,
    vocab: VocabManifest,
    pre_state: PreChapterState,
) -> str:
    """Assemble pre-chapter verified state, closed vocabulary, and chapter summary into the user prompt."""
    lines: list[str] = [
        f"# Epistemic Extraction Target: Chapter {chapter:03d}",
        f"Summary source: {summary_display_path}",
        "",
        f"## 1. Verified Pre-Chapter Epistemic State (Lean 4 Kernel over locked chapters < {chapter})",
        f"- Approved prior chapters: {list(pre_state.approved_prior_chapters)} (through chapter {pre_state.through_chapter})",
    ]

    if pre_state.dead_actors:
        lines.append(f"- Deceased actors entering Chapter {chapter}: {', '.join(pre_state.dead_actors)}")
    else:
        lines.append(f"- Deceased actors entering Chapter {chapter}: (none)")

    lines.append("- Current knowers per tracked secret:")
    if vocab.secrets:
        for spec in vocab.secrets:
            prov = pre_state.know_provenance.get(spec.id)
            if prov:
                lines.append(f"  * {spec.id}: {', '.join(prov)}")
            else:
                knowers = pre_state.secret_knowers.get(spec.id, ())
                label = ", ".join(knowers) if knowers else "(nobody yet)"
                lines.append(f"  * {spec.id}: {label}")
    else:
        lines.append("  * (no tracked secrets in secrets.yaml)")

    lines.append("- Recorded deceptions entering this chapter:")
    if pre_state.deceptions:
        for dec in pre_state.deceptions:
            lines.append(
                f'  * [ch{dec.chapter:03d} {dec.scene}] {dec.speaker} -> {dec.listener} on {dec.secret}: '
                f'{json.dumps(dec.claim, ensure_ascii=False)}'
            )
    else:
        lines.append("  * (none)")

    lines.extend(["", "## 2. Closed Tracked Secrets Vocabulary (`docs/epistemic/secrets.yaml`)"])
    if vocab.secrets:
        for spec in vocab.secrets:
            lines.append(
                f"- `{spec.id}` (allow_direct_discovery: {str(spec.allow_direct_discovery).lower()}): {spec.summary}"
            )
    else:
        lines.append("- (none — `secrets: []`; do NOT emit secret-bearing events in `events`; use `proposed_secrets` only)")

    lines.extend(["", "## 3. Closed Registered Actors Vocabulary"])
    for actor in vocab.actors:
        if actor.aliases:
            lines.append(f"- {actor.canonical} (aliases: {', '.join(actor.aliases)})")
        else:
            lines.append(f"- {actor.canonical}")

    if vocab.faction_members:
        populated_factions = [
            (fac, members)
            for fac, members in sorted(vocab.faction_members.items())
            if members
        ]
        if populated_factions:
            lines.extend(
                [
                    "",
                    "## 4. Faction Membership Reference (expand group mentions to present individual Actors)",
                ]
            )
            for fac, members in populated_factions:
                lines.append(f"- {fac}: {', '.join(members)}")

    lines.extend(
        [
            "",
            f"## 5. Reviewed Chapter {chapter:03d} Summary (`{summary_display_path}`)",
            "--- BEGIN CHAPTER SUMMARY ---",
            summary_text.rstrip("\n"),
            "--- END CHAPTER SUMMARY ---",
            "",
            f"Return ONLY the JSON object for Chapter {chapter}.",
        ]
    )
    return "\n".join(lines) + "\n"


def prepare_extraction_inputs(
    campaign_dir: Path,
    chapter: int,
    *,
    summary_path: str | Path | None = None,
    summaries_dir: str | Path | None = None,
    force: bool = False,
    dump_only: bool = False,
    max_tokens: int = DEFAULT_EXTRACT_MAX_TOKENS,
) -> PreparedExtractionInputs:
    """Run all deterministic pre-flight checks and assemble prompts before any model client exists."""
    if isinstance(chapter, bool) or not isinstance(chapter, int) or chapter < 1:
        raise EpistemicError(
            EPISTEMIC_SCHEMA_INVALID,
            f"--chapter must be a positive integer (got {chapter!r})",
            exit_code=EXIT_USAGE,
            details={"chapter": chapter},
        )
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 1:
        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            f"--max-tokens must be a positive integer (got {max_tokens!r})",
            exit_code=EXIT_USAGE,
            details={"max_tokens": max_tokens},
        )

    raw_root = Path(campaign_dir).expanduser()
    if raw_root.is_symlink():
        raise EpistemicError(
            EPISTEMIC_SYMLINK_FORBIDDEN,
            f"Symlink refused on campaign root: {campaign_dir}",
            exit_code=EXIT_USAGE,
            details={"campaign_dir": str(campaign_dir)},
        )
    root = raw_root.resolve()

    # FR-002: Verify initialization, all SHA-256 locks, and projections BEFORE any model call.
    lock_manifest = verify_locks(root)
    vocab, _ = verify_ledger_projections(root, lock_manifest)

    if chapter in lock_manifest.approved_chapters:
        raise EpistemicError(
            EPISTEMIC_CHAPTER_ALREADY_LOCKED,
            f"Chapter {chapter} is already approved and locked in {LOCKS_REL_PATH}; locked history is immutable.",
            exit_code=EXIT_USAGE,
            details={"chapter": chapter, "approved_chapters": list(lock_manifest.approved_chapters)},
        )

    dest_rel = chapter_json_rel_path(chapter)
    dest_json = safe_campaign_path(
        root,
        dest_rel,
        allow_missing=True,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )
    if not dump_only:
        if dest_json.is_dir():
            raise EpistemicError(
                EPISTEMIC_CONFIG_ERROR,
                f"Candidate destination {dest_rel} is a directory",
                exit_code=EXIT_USAGE,
                details={"chapter_json": dest_rel},
            )
        if dest_json.exists() and not force:
            raise EpistemicError(
                EPISTEMIC_CANDIDATE_EXISTS,
                f"Unlocked candidate {dest_rel} already exists; pass `--force` to overwrite it "
                f"or `cg summary_native epistemic approve --chapter {chapter}` to lock it.",
                exit_code=EXIT_USAGE,
                details={"chapter": chapter, "chapter_json": dest_rel},
            )

    resolve_lake_binary()

    summary_file, summary_display, summary_text, summary_sha256 = discover_chapter_summary(
        root,
        chapter,
        summary_path=summary_path,
        summaries_dir=summaries_dir,
    )

    pre_state = get_pre_chapter_state(
        root,
        chapter,
        lock_manifest=lock_manifest,
        vocab=vocab,
    )

    system_prompt = build_extraction_system_prompt(
        chapter,
        has_tracked_secrets=bool(vocab.secrets),
    )
    user_prompt = build_extraction_user_prompt(
        chapter=chapter,
        summary_display_path=summary_display,
        summary_text=summary_text,
        vocab=vocab,
        pre_state=pre_state,
    )

    return PreparedExtractionInputs(
        campaign_root=root,
        chapter=chapter,
        dest_rel=dest_rel,
        dest_json=dest_json,
        summary_file=summary_file,
        summary_display_path=summary_display,
        summary_text=summary_text,
        summary_sha256=summary_sha256,
        lock_manifest=lock_manifest,
        vocab=vocab,
        pre_state=pre_state,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
    )


def invoke_extraction_model(
    client_args: Any,
    *,
    system_prompt: str,
    user_prompt: str,
    effective_model: str | None,
    max_tokens: int,
) -> str:
    """Single LLM call boundary routed strictly through `campaignlib.api.client`."""
    client = client_from_args(client_args)
    if getattr(client_args, "batch", False):
        return run_single_batch(
            client,
            system=system_prompt,
            user=user_prompt,
            model=effective_model or DEFAULT_MODEL,
            max_tokens=max_tokens,
        )
    return call_api(
        client,
        system_prompt,
        user_prompt,
        effective_model,
        max_tokens=max_tokens,
    )


def strip_optional_json_fence(raw_text: str) -> str:
    """Strip an optional outer ```json ... ``` markdown code fence around a JSON response."""
    trimmed = raw_text.strip()
    match = _FENCED_JSON_RE.match(trimmed)
    if match:
        return match.group(1).strip()
    return trimmed


def _parse_strict_model_json(raw_text: str) -> Any:
    cleaned = strip_optional_json_fence(raw_text)
    bad = find_forbidden_codepoint(cleaned)
    if bad is not None:
        raise EpistemicError(
            EPISTEMIC_MODEL_OUTPUT_INVALID,
            f"Model output contains forbidden {bad}",
            exit_code=EXIT_MODEL,
            details={"reason": bad},
        )

    def _no_dups_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, val in pairs:
            if key in out:
                raise ValueError(f"duplicate JSON key {key!r}")
            out[key] = val
        return out

    try:
        parsed = json.loads(cleaned, object_pairs_hook=_no_dups_hook)
    except ValueError as exc:
        raise EpistemicError(
            EPISTEMIC_MODEL_OUTPUT_INVALID,
            f"Model output is not valid JSON: {exc}",
            exit_code=EXIT_MODEL,
            details={"parse_error": str(exc)},
        ) from exc

    def _walk_clean(node: Any, path_label: str = "$") -> None:
        if isinstance(node, str):
            bad_cp = find_forbidden_codepoint(node)
            if bad_cp is not None:
                raise EpistemicError(
                    EPISTEMIC_MODEL_OUTPUT_INVALID,
                    f"Model output string at {path_label} contains forbidden {bad_cp}",
                    exit_code=EXIT_MODEL,
                    details={"field": path_label, "reason": bad_cp},
                )
        elif isinstance(node, list):
            for i, item in enumerate(node):
                _walk_clean(item, f"{path_label}[{i}]")
        elif isinstance(node, dict):
            for k, v in node.items():
                if isinstance(k, str):
                    _walk_clean(k, f"{path_label}.<key>")
                _walk_clean(v, f"{path_label}.{k}")

    _walk_clean(parsed)
    return parsed


def _validate_proposed_secrets(
    proposed_raw: Any,
    *,
    vocab: VocabManifest,
) -> tuple[tuple[ProposedSecret, ...], tuple[str, ...]]:
    """Validate advisory `proposed_secrets` and strip any already-tracked secret IDs."""
    if not isinstance(proposed_raw, list):
        raise EpistemicError(
            EPISTEMIC_MODEL_OUTPUT_INVALID,
            "Model output `proposed_secrets` must be a JSON list",
            exit_code=EXIT_MODEL,
        )

    tracked_ids = {spec.id for spec in vocab.secrets}
    seen_suggested: set[str] = set()
    validated: list[ProposedSecret] = []
    dropped_tracked: list[str] = []
    errors: list[str] = []

    allowed_keys = {
        "suggested_id",
        "summary",
        "scene",
        "allow_direct_discovery",
        "initial_knowers",
        "rationale",
    }

    for idx, item in enumerate(proposed_raw, start=1):
        if not isinstance(item, dict):
            errors.append(f"proposed_secrets[{idx}] must be a JSON object")
            continue
        extra = sorted(set(item.keys()) - allowed_keys)
        if extra:
            errors.append(f"proposed_secrets[{idx}] has unsupported key(s): {', '.join(extra)}")
            continue

        sid = item.get("suggested_id")
        if not isinstance(sid, str) or not _SECRET_ID_RE.match(sid.strip()):
            errors.append(
                f"proposed_secrets[{idx}] `suggested_id` must match `^[a-z][a-z0-9_]*$` (got {sid!r})"
            )
            continue
        sid = sid.strip()

        summary = item.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            errors.append(f"proposed_secrets[{idx}] ({sid}) missing non-empty `summary`")
            continue

        scene = item.get("scene")
        if not isinstance(scene, str) or not scene.strip():
            errors.append(f"proposed_secrets[{idx}] ({sid}) missing non-empty `scene`")
            continue

        allow_direct = item.get("allow_direct_discovery")
        if not isinstance(allow_direct, bool):
            errors.append(f"proposed_secrets[{idx}] ({sid}) `allow_direct_discovery` must be a boolean")
            continue

        knowers_raw = item.get("initial_knowers")
        if not isinstance(knowers_raw, list) or any(not isinstance(k, str) or not k.strip() for k in knowers_raw):
            errors.append(f"proposed_secrets[{idx}] ({sid}) `initial_knowers` must be a list of non-empty strings")
            continue

        rationale_raw = item.get("rationale")
        if rationale_raw is not None and not isinstance(rationale_raw, str):
            errors.append(f"proposed_secrets[{idx}] ({sid}) `rationale` must be a string when provided")
            continue
        rationale = rationale_raw.strip() if isinstance(rationale_raw, str) and rationale_raw.strip() else None

        if sid in tracked_ids:
            dropped_tracked.append(sid)
            continue
        if sid in seen_suggested:
            continue
        seen_suggested.add(sid)

        normalized_knowers: list[str] = []
        seen_knower_keys: set[str] = set()
        knower_ok = True
        for raw_knower in knowers_raw:
            trimmed = raw_knower.strip()
            clean_lookup = re.sub(r"\s*\(unregistered\)\s*$", "", trimmed, flags=re.IGNORECASE).strip()
            if not clean_lookup:
                errors.append(
                    f"proposed_secrets[{idx}] ({sid}) `initial_knowers` contains an empty actor name"
                )
                knower_ok = False
                break
            resolved = vocab.resolve_actor(clean_lookup)
            stored_name = resolved.canonical if resolved is not None else clean_lookup
            kkey = stored_name.casefold()
            if kkey not in seen_knower_keys:
                seen_knower_keys.add(kkey)
                normalized_knowers.append(stored_name)
        if not knower_ok:
            continue

        validated.append(
            ProposedSecret(
                suggested_id=sid,
                summary=summary.strip(),
                scene=scene,
                allow_direct_discovery=allow_direct,
                initial_knowers=tuple(normalized_knowers),
                rationale=rationale,
            )
        )

    if errors:
        raise EpistemicError(
            EPISTEMIC_MODEL_OUTPUT_INVALID,
            f"Invalid `proposed_secrets` in model output: {'; '.join(errors)}",
            exit_code=EXIT_MODEL,
            details={"proposed_secrets_errors": errors},
        )

    return tuple(validated), tuple(dropped_tracked)


def parse_and_validate_model_output(
    raw_response: str,
    *,
    chapter: int,
    vocab: VocabManifest,
) -> tuple[ChapterRecord, tuple[ProposedSecret, ...], tuple[str, ...]]:
    """Parse raw model output and validate closed-vocabulary events and advisory proposed_secrets."""
    parsed = _parse_strict_model_json(raw_response)
    if not isinstance(parsed, dict):
        raise EpistemicError(
            EPISTEMIC_MODEL_OUTPUT_INVALID,
            f"Model output must be a top-level JSON object (got {type(parsed).__name__})",
            exit_code=EXIT_MODEL,
        )

    extra_top = sorted(set(parsed.keys()) - {"version", "chapter", "events", "proposed_secrets"})
    if extra_top:
        raise EpistemicError(
            EPISTEMIC_MODEL_OUTPUT_INVALID,
            f"Model output contains unsupported top-level key(s): {', '.join(extra_top)}",
            exit_code=EXIT_MODEL,
            details={"unsupported_keys": extra_top},
        )

    if "version" in parsed:
        version_val = parsed["version"]
        if isinstance(version_val, bool) or not isinstance(version_val, int) or version_val != 1:
            raise EpistemicError(
                EPISTEMIC_MODEL_OUTPUT_INVALID,
                f"Model output `version` must equal integer 1 (got {version_val!r})",
                exit_code=EXIT_MODEL,
                details={"version": version_val},
            )

    if "chapter" in parsed:
        ch_val = parsed["chapter"]
        if isinstance(ch_val, bool) or not isinstance(ch_val, int) or ch_val != chapter:
            raise EpistemicError(
                EPISTEMIC_MODEL_OUTPUT_INVALID,
                f"Model output `chapter` must equal {chapter} (got {ch_val!r})",
                exit_code=EXIT_MODEL,
                details={"expected_chapter": chapter, "chapter": ch_val},
            )

    if "events" not in parsed or not isinstance(parsed["events"], list):
        raise EpistemicError(
            EPISTEMIC_MODEL_OUTPUT_INVALID,
            "Model output must declare `events` as a JSON list",
            exit_code=EXIT_MODEL,
        )

    proposed, dropped_tracked = _validate_proposed_secrets(
        parsed.get("proposed_secrets", []),
        vocab=vocab,
    )

    candidate_envelope = {
        "version": 1,
        "chapter": chapter,
        "events": parsed["events"],
        "proposed_secrets": [item.to_dict() for item in proposed],
    }
    serialized = json.dumps(candidate_envelope, ensure_ascii=False)
    try:
        record = validate_chapter_record(
            serialized,
            expected_chapter=chapter,
            vocab=vocab,
            source_label="model_output",
        )
    except EpistemicError as exc:
        raise EpistemicError(
            EPISTEMIC_MODEL_OUTPUT_INVALID,
            exc.message,
            exit_code=EXIT_MODEL,
            details={**exc.details, "cause": exc.code},
        ) from exc

    return record, proposed, dropped_tracked


def format_review_sheet(
    result: ExtractRunResult,
    *,
    vocab: VocabManifest | None = None,
) -> str:
    """Render the compact human GM review sheet ahead of `epistemic approve --chapter N`."""
    model_display = result.model or "(backend default)"
    if result.dump_only:
        return "\n".join(
            [
                f"Epistemic Prompt Dump — Chapter {result.chapter:03d}",
                f"Summary:  {result.summary_path}",
                f"Backend:  {result.backend} / {model_display} (--dump-only; 0 model calls made)",
                f"Run Dir:  {result.run_dir}",
                f"Prompts:  {result.run_dir}/system_prompt.txt",
                f"          {result.run_dir}/user_prompt.txt",
                f"Artifact: (not written — --dump-only leaves docs/epistemic/chapters/ untouched)",
            ]
        )

    lines: list[str] = [
        f"Epistemic Review Sheet — Chapter {result.chapter:03d}",
        f"Summary:  {result.summary_path}",
        f"Backend:  {result.backend} / {model_display}",
        f"Artifact: {result.chapter_json} (UNLOCKED — awaiting GM approval)",
        "",
        f"Candidate Events ({len(result.events)}):",
    ]

    if result.events:
        for idx, ev in enumerate(result.events, start=1):
            if ev.kind == "died":
                body = f"died          {ev.actor}"
            elif ev.kind == "discovered":
                body = f"discovered    {ev.actor} : {ev.secret}"
            elif ev.kind == "revealed":
                body = f"revealed      {ev.speaker} -> {ev.listener} : {ev.secret}"
            elif ev.kind == "deceived":
                claim_str = json.dumps(ev.claim or "", ensure_ascii=False)
                body = f"deceived      {ev.speaker} -> {ev.listener} : {ev.secret} ({claim_str})"
            elif ev.kind == "speakWithDead":
                body = f"speakWithDead {ev.caster} -> {ev.corpse} (corpse) : {ev.secret}"
            else:
                body = f"{ev.kind} {ev.to_dict()}"
            lines.append(f"  {idx}. [{ev.scene}] {body}")
    else:
        lines.append("  (none)")

    lines.append("")
    if not result.violations:
        lines.append(
            f"Lean 4 Kernel Check: PASS (0 violations across chapters {list(result.checked_chapters)})"
        )
    else:
        lines.append(
            f"Lean 4 Kernel Check: FAIL ({len(result.violations)} violation(s) across chapters {list(result.checked_chapters)})"
        )
        for v in result.violations:
            lines.append(f"  - {v.message}")

    lines.append("")
    if result.proposed_secrets:
        lines.append(
            f"Proposed New Secrets ({len(result.proposed_secrets)} — advisory only; not in secrets.yaml):"
        )
        for ps in result.proposed_secrets:
            rendered_knowers = [
                k if (vocab is None or vocab.resolve_actor(k) is not None) else f"{k} (unregistered)"
                for k in ps.initial_knowers
            ]
            knowers_label = ", ".join(rendered_knowers)
            lines.append(
                f"  - {ps.suggested_id} [{ps.scene}] "
                f"(allow_direct_discovery: {str(ps.allow_direct_discovery).lower()}, "
                f"initial_knowers: [{knowers_label}])"
            )
            lines.append(f"    Summary: {ps.summary}")
            if ps.rationale:
                lines.append(f"    Rationale: {ps.rationale}")
        lines.append(
            "  To track an approved secret, add it to docs/epistemic/secrets.yaml and run:"
        )
        lines.append("    cg summary_native epistemic init --sync")
    else:
        lines.append("Proposed New Secrets (0 — advisory only; not in secrets.yaml): (none)")

    lines.append("")
    lines.append("Next step:")
    if not result.violations:
        lines.append(f"  Review {result.chapter_json} for omissions, then lock with:")
    else:
        lines.append(
            f"  Inspect/edit {result.chapter_json} (or resolve the summary continuity issue), then lock with:"
        )
    lines.append(f"    cg summary_native epistemic approve --chapter {result.chapter}")
    if result.proposed_secrets:
        lines.append(
            "  Note: If events in this chapter involve a newly proposed secret above, add it to "
            "docs/epistemic/secrets.yaml, run `cg summary_native epistemic init --sync`, and "
            f"re-run `cg summary_native epistemic extract --chapter {result.chapter} --force` before `approve`."
        )
    return "\n".join(lines)


def _new_run_id(chapter: int) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = uuid.uuid4().hex[:8]
    return f"ch{chapter:03d}-{stamp}-{suffix}"


def _resolve_display_model(model_intent: CLIModelIntent) -> str | None:
    if model_intent.explicit:
        return model_intent.requested_model
    if model_intent.backend == "dgx":
        return os.environ.get("DGX_MODEL") or wiring_get("dgx_model") or model_intent.effective_model
    if model_intent.backend == "openrouter":
        return os.environ.get("OPENROUTER_MODEL") or wiring_get("openrouter_model")
    return model_intent.effective_model


def extract_chapter_epistemic(
    campaign_dir: Path,
    chapter: int,
    *,
    args: Any | None = None,
    model_intent: CLIModelIntent | None = None,
    summary_path: str | Path | None = None,
    summaries_dir: str | Path | None = None,
    force: bool = False,
    dump_only: bool = False,
    max_tokens: int = DEFAULT_EXTRACT_MAX_TOKENS,
) -> tuple[ExtractRunResult, str]:
    """Orchestrate single-chapter epistemic extraction, non-dirtying kernel check, and review sheet."""
    base_args = (
        args
        if args is not None
        else argparse.Namespace(backend=None, endpoint=None, model=None, batch=False)
    )
    if model_intent is None:
        try:
            resolved_intent = resolve_cli_model(base_args, legacy_default=DEFAULT_MODEL)
        except ValueError as exc:
            raise EpistemicError(EPISTEMIC_CONFIG_ERROR, str(exc), exit_code=EXIT_USAGE) from exc
    else:
        resolved_intent = model_intent

    if resolved_intent.explicit and not compatible(resolved_intent.requested_model, resolved_intent.backend):
        raise EpistemicError(
            EPISTEMIC_CONFIG_ERROR,
            f"Model {resolved_intent.requested_model!r} is incompatible with backend {resolved_intent.backend!r}.",
            exit_code=EXIT_USAGE,
            details={
                "backend": resolved_intent.backend,
                "model": resolved_intent.requested_model,
            },
        )

    prepared = prepare_extraction_inputs(
        campaign_dir,
        chapter,
        summary_path=summary_path,
        summaries_dir=summaries_dir,
        force=force,
        dump_only=dump_only,
        max_tokens=max_tokens,
    )

    run_id = _new_run_id(chapter)
    run_dir_rel = f"docs/epistemic/runs/{run_id}"
    safe_campaign_path(
        prepared.campaign_root,
        "docs/epistemic/runs",
        allow_missing=True,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )
    run_dir = safe_campaign_path(
        prepared.campaign_root,
        run_dir_rel,
        allow_missing=True,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )
    run_dir.mkdir(parents=True, exist_ok=True)

    sys_prompt_file = safe_campaign_path(
        prepared.campaign_root,
        f"{run_dir_rel}/system_prompt.txt",
        allow_missing=True,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )
    user_prompt_file = safe_campaign_path(
        prepared.campaign_root,
        f"{run_dir_rel}/user_prompt.txt",
        allow_missing=True,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )
    raw_resp_file = safe_campaign_path(
        prepared.campaign_root,
        f"{run_dir_rel}/raw_response.txt",
        allow_missing=True,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )
    run_json_file = safe_campaign_path(
        prepared.campaign_root,
        f"{run_dir_rel}/run.json",
        allow_missing=True,
        error_code=EPISTEMIC_SYMLINK_FORBIDDEN,
        exit_code=EXIT_USAGE,
    )

    atomic_write_text(sys_prompt_file, prepared.system_prompt)
    atomic_write_text(user_prompt_file, prepared.user_prompt)

    display_model = _resolve_display_model(resolved_intent)

    if dump_only:
        dump_result = ExtractRunResult(
            run_id=run_id,
            chapter=chapter,
            summary_path=prepared.summary_display_path,
            summary_sha256=prepared.summary_sha256,
            backend=resolved_intent.backend,
            model=display_model,
            dump_only=True,
            status="dumped",
            run_dir=run_dir_rel,
            chapter_json=None,
            checked_chapters=(),
            pre_chapter_state=prepared.pre_state,
        )
        atomic_write_text(
            run_json_file,
            json.dumps(dump_result.to_run_record_dict(), indent=2, sort_keys=True) + "\n",
        )
        return dump_result, format_review_sheet(dump_result, vocab=prepared.vocab)

    client_args = copy.copy(base_args)
    client_args.backend = getattr(base_args, "backend", None) or resolved_intent.backend or "anthropic"
    client_args.model = (
        resolved_intent.requested_model
        if (not resolved_intent.explicit and resolved_intent.backend in ("dgx", "openrouter"))
        else resolved_intent.effective_model
    )
    call_model = (
        display_model
        if (not resolved_intent.explicit and resolved_intent.backend in ("dgx", "openrouter"))
        else resolved_intent.effective_model
    )

    try:
        raw_response = invoke_extraction_model(
            client_args,
            system_prompt=prepared.system_prompt,
            user_prompt=prepared.user_prompt,
            effective_model=call_model,
            max_tokens=max_tokens,
        )
    except (Exception, SystemExit) as exc:
        err_text = f"MODEL_CALL_ERROR: {type(exc).__name__}: {exc}\n"
        atomic_write_text(raw_resp_file, err_text)
        err_record = {
            "version": 1,
            "run_id": run_id,
            "chapter": chapter,
            "summary_path": prepared.summary_display_path,
            "summary_sha256": prepared.summary_sha256,
            "backend": resolved_intent.backend,
            "model": display_model,
            "dump_only": False,
            "status": "error",
            "error_code": EPISTEMIC_MODEL_CALL_FAILED,
            "error_message": str(exc),
            "events_count": 0,
            "violations_count": 0,
            "proposed_secrets_count": 0,
        }
        atomic_write_text(run_json_file, json.dumps(err_record, indent=2, sort_keys=True) + "\n")
        raise EpistemicError(
            EPISTEMIC_MODEL_CALL_FAILED,
            f"Model extraction call failed ({resolved_intent.backend} / {display_model or 'default'}): {exc}",
            exit_code=EXIT_MODEL,
            details={
                "chapter": chapter,
                "backend": resolved_intent.backend,
                "model": display_model,
                "run_id": run_id,
                "run_dir": run_dir_rel,
                "raw_response_path": f"{run_dir_rel}/raw_response.txt",
            },
        ) from exc

    # Preserve raw response atomically and verbatim even if it contains control/NUL bytes.
    atomic_write_bytes(raw_resp_file, raw_response.encode("utf-8", errors="surrogatepass"))

    try:
        record, proposed_secrets, dropped_tracked = parse_and_validate_model_output(
            raw_response,
            chapter=chapter,
            vocab=prepared.vocab,
        )
    except EpistemicError as exc:
        err_record = {
            "version": 1,
            "run_id": run_id,
            "chapter": chapter,
            "summary_path": prepared.summary_display_path,
            "summary_sha256": prepared.summary_sha256,
            "backend": resolved_intent.backend,
            "model": display_model,
            "dump_only": False,
            "status": "error",
            "error_code": exc.code,
            "error_message": exc.message,
            "events_count": 0,
            "violations_count": 0,
            "proposed_secrets_count": 0,
        }
        atomic_write_text(run_json_file, json.dumps(err_record, indent=2, sort_keys=True) + "\n")
        raise EpistemicError(
            exc.code,
            exc.message,
            exit_code=EXIT_MODEL,
            details={
                **exc.details,
                "chapter": chapter,
                "run_id": run_id,
                "run_dir": run_dir_rel,
                "raw_response_path": f"{run_dir_rel}/raw_response.txt",
            },
        ) from exc

    checked_chapters = tuple(sorted({*prepared.lock_manifest.approved_chapters, chapter}))
    violations = tuple(
        evaluate_unlocked_candidate(
            prepared.campaign_root,
            record,
            lock_manifest=prepared.lock_manifest,
            vocab=prepared.vocab,
        )
    )

    prepared.dest_json.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(
        prepared.dest_json,
        json.dumps(record.to_dict(), indent=2, ensure_ascii=False) + "\n",
    )

    status = "clean" if not violations else "violations"
    run_result = ExtractRunResult(
        run_id=run_id,
        chapter=chapter,
        summary_path=prepared.summary_display_path,
        summary_sha256=prepared.summary_sha256,
        backend=resolved_intent.backend,
        model=display_model,
        dump_only=False,
        status=status,
        run_dir=run_dir_rel,
        chapter_json=prepared.dest_rel,
        checked_chapters=checked_chapters,
        pre_chapter_state=prepared.pre_state,
        events=record.events,
        proposed_secrets=proposed_secrets,
        violations=violations,
        dropped_tracked_secret_ids=dropped_tracked,
    )
    atomic_write_text(
        run_json_file,
        json.dumps(run_result.to_run_record_dict(), indent=2, sort_keys=True) + "\n",
    )
    return run_result, format_review_sheet(run_result, vocab=prepared.vocab)
