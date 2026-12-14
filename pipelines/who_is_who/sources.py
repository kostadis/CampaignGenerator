"""Campaign input loaders and single-source chapter/summary resolvers.

Reuses CampaignGenerator's canonical loaders (Constitution Principle V):
- ``campaignlib.party_config.load_party_config`` for ``config/party.yaml``
- ``campaignlib.registry.load_registry`` for ``docs/entity_registry.yaml``
- ``pipelines.summary_native.schema.PREFIX_RE`` for flat summary chapter files

Enforces strict single-source provenance per run (GM ruling Q1: B, Principle XIII):
never silently falls back between ``summaries/`` and ``docs/chapters/``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from campaignlib.party_config import load_party_config
from campaignlib.registry import load_registry
from pipelines.summary_native import schema as sn_schema

from .schema import (
    CanonCandidate,
    IdentityQuestion,
    PartyMember,
    PolicyRefusal,
    SOURCE_MODES,
    SourceMode,
    ValidationError,
    QUESTION_ID_RE,
)

CHAPTER_FILE_RE = re.compile(r"^chapter_(\d+)(?:[^0-9].*)?\.md$", re.IGNORECASE)
KNOWN_ADDITION_RE = re.compile(r"^\s*-\s*\*\*(.+?)\*\*\s*(?:\u2014|--|-)\s*(.*)$")
_SKIP_FIRST_TOKENS = frozenset({"the", "ms.", "mme.", "mr.", "mrs.", "dr.", "sir", "lady", "lord"})


@dataclass(frozen=True)
class SourceDocument:
    chapter: int
    path: Path
    rel_path: str
    sha256: str
    text: str


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_questions_file(path: Path | str) -> list[IdentityQuestion]:
    """Load and validate an explicit questions JSON or YAML file.

    Raises:
        ValidationError (exit 1): unreadable, malformed syntax, missing required
            fields, wrong types, or duplicate question IDs.
        PolicyRefusal (exit 2): empty question list.
    """
    qpath = Path(path)
    if not qpath.is_file():
        raise ValidationError(f"Questions file not found: {qpath}")

    raw_text = qpath.read_text(encoding="utf-8")
    try:
        if qpath.suffix.lower() in {".yaml", ".yml"}:
            raw: Any = yaml.safe_load(raw_text)
        else:
            raw = json.loads(raw_text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise ValidationError(f"Malformed questions file {qpath}: {exc}") from exc

    if isinstance(raw, dict):
        if "questions" in raw:
            items = raw["questions"]
        elif "items" in raw:
            items = raw["items"]
        else:
            raise ValidationError(
                f"Questions file {qpath} object must contain a 'questions' list"
            )
    elif isinstance(raw, list):
        items = raw
    else:
        raise ValidationError(
            f"Questions file {qpath} must be a list or an object with 'questions'"
        )

    if not isinstance(items, list):
        raise ValidationError(f"Questions file {qpath}: 'questions' must be a list")

    if len(items) == 0:
        raise PolicyRefusal(
            f"Questions file {qpath} is empty; refusing to run with zero questions."
        )

    questions: list[IdentityQuestion] = []
    seen_ids: set[str] = set()
    errors: list[str] = []

    for idx, entry in enumerate(items):
        if not isinstance(entry, dict):
            errors.append(f"row {idx}: expected mapping, got {type(entry).__name__}")
            continue
        qid = entry.get("id")
        ch = entry.get("chapter")
        surface = entry.get("surface")
        question = entry.get("question")
        reviewer_evidence = entry.get("reviewer_evidence")

        row_errs: list[str] = []
        if not isinstance(qid, str) or not qid.strip():
            row_errs.append("missing/non-string 'id'")
        elif not QUESTION_ID_RE.match(qid.strip()):
            row_errs.append(f"invalid 'id' {qid!r}")
        elif qid.strip() in seen_ids:
            row_errs.append(f"duplicate 'id' {qid.strip()!r}")

        if isinstance(ch, bool) or not isinstance(ch, int) or ch < 1:
            row_errs.append(f"'chapter' must be a positive integer (got {ch!r})")

        if not isinstance(surface, str) or not surface.strip():
            row_errs.append("missing/empty 'surface'")

        if not isinstance(question, str) or not question.strip():
            row_errs.append("missing/empty 'question'")

        if reviewer_evidence is not None and not isinstance(reviewer_evidence, str):
            row_errs.append("'reviewer_evidence' must be a string or null")

        if row_errs:
            errors.append(f"row {idx}: " + "; ".join(row_errs))
            continue

        clean_id = qid.strip()
        seen_ids.add(clean_id)
        questions.append(
            IdentityQuestion(
                id=clean_id,
                chapter=ch,
                surface=surface.strip(),
                question=question.strip(),
                reviewer_evidence=reviewer_evidence.strip()
                if isinstance(reviewer_evidence, str) and reviewer_evidence.strip()
                else None,
            )
        )

    if errors:
        raise ValidationError(
            f"Invalid questions file {qpath}:\n  - " + "\n  - ".join(errors)
        )

    return questions


def load_party_roster(campaign_dir: Path) -> list[PartyMember]:
    """Load the campaign party dynamically from ``<campaign-dir>/config/party.yaml``."""
    party_path = campaign_dir / "config" / "party.yaml"
    if not party_path.is_file():
        raise ValidationError(
            f"Missing required party configuration: {party_path}"
        )
    try:
        cfg = load_party_config(party_path)
    except Exception as exc:
        raise ValidationError(
            f"Failed to load party configuration {party_path}: {exc}"
        ) from exc

    members: list[PartyMember] = []
    for ch in cfg.characters:
        parts: list[str] = []
        if ch.pronouns:
            parts.append(f"pronouns: {ch.pronouns}")
        if ch.sheet_name and ch.sheet_name != ch.name:
            parts.append(f"sheet name: {ch.sheet_name}")
        note = "; ".join(parts) if parts else None
        members.append(
            PartyMember(
                name=ch.name,
                aliases=list(ch.aliases),
                pronouns=ch.pronouns,
                note=note,
                role=None,
            )
        )
    return members


def _parse_known_additions(path: Path) -> list[CanonCandidate]:
    candidates: list[CanonCandidate] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = KNOWN_ADDITION_RE.match(line)
        if not m:
            continue
        name = m.group(1).strip()
        note = m.group(2).strip() or None
        first = name.split()[0] if name else ""
        aliases = (
            [first]
            if first and first != name and first.lower() not in _SKIP_FIRST_TOKENS
            else []
        )
        candidates.append(
            CanonCandidate(
                name=name,
                aliases=aliases,
                type="known_addition",
                source="known_addition",
                note=note,
            )
        )
    return candidates


def load_canon_candidates(
    campaign_dir: Path,
    party: list[PartyMember],
    *,
    known_additions_path: Path | None = None,
) -> tuple[list[CanonCandidate], str | None]:
    """Load canon entries from ``docs/entity_registry.yaml``, party, and optional known additions.

    Returns ``(candidates, campaign_name_from_registry)``.
    """
    reg_path = campaign_dir / "docs" / "entity_registry.yaml"
    if not reg_path.is_file():
        raise ValidationError(f"Missing required entity registry: {reg_path}")
    try:
        reg = load_registry(reg_path)
    except Exception as exc:
        raise ValidationError(
            f"Failed to load entity registry {reg_path}: {exc}"
        ) from exc

    canon: list[CanonCandidate] = []
    for ent in reg.entities:
        canon.append(
            CanonCandidate(
                name=ent.name,
                aliases=list(ent.aliases),
                type=ent.type,
                source="registry",
                note=ent.note,
            )
        )

    for member in party:
        canon.append(
            CanonCandidate(
                name=member.name,
                aliases=list(member.aliases),
                type="pc",
                source="party",
                note=member.note,
            )
        )

    if known_additions_path is not None:
        if not known_additions_path.is_file():
            raise ValidationError(
                f"Specified --known-additions file not found: {known_additions_path}"
            )
        canon.extend(_parse_known_additions(known_additions_path))
    else:
        default_ka = campaign_dir / "notes" / "vtt_known_additions.md"
        if default_ka.is_file():
            canon.extend(_parse_known_additions(default_ka))

    return canon, reg.campaign


def match_canon_candidates(
    canon: list[CanonCandidate],
    *,
    surface: str,
    question: str,
    reviewer_evidence: str | None = None,
) -> list[CanonCandidate]:
    """Return canon entries whose name or alias (>2 chars) appears in the question blob."""
    blob = " ".join(p for p in (surface, question, reviewer_evidence) if p)
    matched: list[CanonCandidate] = []
    seen: set[tuple[str, str]] = set()
    for cand in canon:
        forms = [cand.name, *cand.aliases]
        if any(
            len(form) > 2 and re.search(r"\b" + re.escape(form) + r"\b", blob, re.IGNORECASE)
            for form in forms
        ):
            key = (cand.name.casefold(), cand.source)
            if key not in seen:
                seen.add(key)
                matched.append(cand)
    return matched


def _scan_summaries_dir(campaign_dir: Path, summaries_dir: Path) -> dict[int, SourceDocument]:
    if not summaries_dir.is_dir():
        return {}
    docs: dict[int, SourceDocument] = {}
    for md in sorted(summaries_dir.glob("*.md")):
        if not md.is_file():
            continue
        m = sn_schema.PREFIX_RE.match(md.name)
        if not m:
            continue
        ch = int(m.group(1))
        if ch in docs:
            raise ValidationError(
                f"Duplicate chapter {ch} in summaries directory {summaries_dir}: "
                f"{docs[ch].path.name} and {md.name}"
            )
        raw = md.read_bytes()
        try:
            rel = str(md.relative_to(campaign_dir)).replace("\\", "/")
        except ValueError:
            rel = md.name
        docs[ch] = SourceDocument(
            chapter=ch,
            path=md,
            rel_path=rel,
            sha256=sha256_bytes(raw),
            text=raw.decode("utf-8-sig"),
        )
    return docs


def _scan_chapters_dir(campaign_dir: Path) -> dict[int, SourceDocument]:
    chapters_dir = campaign_dir / "docs" / "chapters"
    if not chapters_dir.is_dir():
        return {}
    docs: dict[int, SourceDocument] = {}
    for md in sorted(chapters_dir.glob("*.md")):
        if not md.is_file():
            continue
        m = CHAPTER_FILE_RE.match(md.name)
        if not m:
            continue
        ch = int(m.group(1))
        if ch in docs:
            raise ValidationError(
                f"Duplicate chapter {ch} in {chapters_dir}: "
                f"{docs[ch].path.name} and {md.name}"
            )
        raw = md.read_bytes()
        rel = str(md.relative_to(campaign_dir)).replace("\\", "/")
        docs[ch] = SourceDocument(
            chapter=ch,
            path=md,
            rel_path=rel,
            sha256=sha256_bytes(raw),
            text=raw.decode("utf-8-sig"),
        )
    return docs


def resolve_source_documents(
    campaign_dir: Path,
    *,
    source_mode: SourceMode,
    summaries_dir: Path | None = None,
    required_chapters: set[int] | None = None,
) -> tuple[dict[int, SourceDocument], str]:
    """Resolve all chapter documents from the SINGLE declared source layer.

    Enforces no silent fallback between ``summaries/`` and ``docs/chapters/``.
    Returns ``(chapter_map, source_root_rel)``.
    """
    if source_mode not in SOURCE_MODES:
        raise ValidationError(
            f"Unsupported --source {source_mode!r}; expected one of: {', '.join(SOURCE_MODES)}"
        )

    if source_mode == "summaries":
        root = summaries_dir.resolve() if summaries_dir else (campaign_dir / "summaries")
        docs = _scan_summaries_dir(campaign_dir, root)
        try:
            root_rel = str(root.relative_to(campaign_dir.resolve())).replace("\\", "/")
        except ValueError:
            root_rel = str(root)
        alt_docs = _scan_chapters_dir(campaign_dir)
        alt_hint = (
            " (found prose files in docs/chapters/; pass --source chapters explicitly if you intend to use unrecorded chapter prose)"
            if alt_docs
            else ""
        )
        if not docs:
            raise PolicyRefusal(
                f"No numbered session summary files found in {root} under --source summaries{alt_hint}."
            )
    else:
        if summaries_dir is not None:
            raise ValidationError(
                "--summaries-dir cannot be combined with --source chapters"
            )
        root = campaign_dir / "docs" / "chapters"
        docs = _scan_chapters_dir(campaign_dir)
        root_rel = "docs/chapters"
        alt_docs = _scan_summaries_dir(campaign_dir, campaign_dir / "summaries")
        alt_hint = (
            " (found session summaries in summaries/; omit --source or pass --source summaries)"
            if alt_docs
            else ""
        )
        if not docs:
            raise PolicyRefusal(
                f"No chapter_*.md files found in {root} under --source chapters{alt_hint}."
            )

    if required_chapters:
        missing = sorted(ch for ch in required_chapters if ch not in docs)
        if missing:
            present_str = ", ".join(str(c) for c in sorted(docs))
            raise PolicyRefusal(
                f"Missing chapter(s) {missing} in --source {source_mode} ({root}); "
                f"chapters present: [{present_str}]{alt_hint}. "
                "No silent fallback to another source layer is performed."
            )

    return docs, root_rel
