"""Shared constants, closed vocabularies, errors, and data models for who_is_who."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

SCHEMA_VERSION = 1

# Exit codes (contracts/cli.md)
EXIT_OK = 0
EXIT_VALIDATION = 1
EXIT_REFUSAL = 2
EXIT_PARTIAL_FAILURE = 3

# Closed vocabularies
SOURCE_MODES = ("summaries", "chapters")
SourceMode = Literal["summaries", "chapters"]

ARMS = ("context", "question_only", "cross_chapter")
ArmName = Literal["context", "question_only", "cross_chapter"]

RELATIONS = (
    "same_referent",
    "distinct_referents",
    "overlap_or_membership",
    "ambiguous",
)
RelationType = Literal[
    "same_referent",
    "distinct_referents",
    "overlap_or_membership",
    "ambiguous",
]

POSITIVE_RELATIONS = frozenset({"same_referent", "overlap_or_membership"})

CONFIDENCES = ("high", "medium", "low")
ConfidenceLevel = Literal["high", "medium", "low"]

TEMPORAL_RELATIONS = ("earlier", "same", "later")
TemporalRelation = Literal["earlier", "same", "later"]

RULING_STATUSES = ("ruled", "keep_unnamed", "rejected")
RulingStatus = Literal["ruled", "keep_unnamed", "rejected"]

CUSTOM_RELATIONS = ("same_referent", "overlap_or_membership")

QUESTION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

DEFAULT_MAX_CROSS_HITS = 5
DEFAULT_WORKERS = 4
DEFAULT_MAX_TOKENS = 16384


class WhoIsWhoError(Exception):
    """Base error carrying a CLI exit code."""

    exit_code: int = EXIT_VALIDATION


class ValidationError(WhoIsWhoError):
    """Schema or content validation failure (CLI exit 1)."""

    exit_code: int = EXIT_VALIDATION


class PolicyRefusal(WhoIsWhoError):
    """Policy or safety guard refusal (CLI exit 2)."""

    exit_code: int = EXIT_REFUSAL


def chapter_key(chapter: int) -> str:
    """Zero-padded chapter key used in payload.json and response filenames."""
    return f"{int(chapter):02d}"


@dataclass(frozen=True)
class IdentityQuestion:
    id: str
    chapter: int
    surface: str
    question: str
    reviewer_evidence: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PartyMember:
    name: str
    aliases: list[str] = field(default_factory=list)
    pronouns: str | None = None
    note: str | None = None
    role: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CanonCandidate:
    name: str
    aliases: list[str]
    type: str
    source: Literal["party", "registry", "known_addition"]
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CrossChapterHit:
    chapter: int
    file: str
    excerpt: str
    retrieval_method: Literal["mempalace", "lexical"]
    matched_cues: list[str]
    score: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PreparedQuestion:
    id: str
    surface: str
    question: str
    reviewer_evidence: str | None
    canon_candidates: list[CanonCandidate]
    cross_chapter_hits: list[CrossChapterHit] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "surface": self.surface,
            "question": self.question,
            "reviewer_evidence": self.reviewer_evidence,
            "canon_candidates": [c.to_dict() for c in self.canon_candidates],
            "cross_chapter_hits": [h.to_dict() for h in self.cross_chapter_hits],
        }


@dataclass(frozen=True)
class ChapterPayload:
    chapter: int
    file: str
    sha256: str
    text: str
    questions: list[PreparedQuestion]

    def to_dict(self) -> dict[str, Any]:
        return {
            "chapter": self.chapter,
            "file": self.file,
            "sha256": self.sha256,
            "text": self.text,
            "questions": [q.to_dict() for q in self.questions],
        }


@dataclass(frozen=True)
class SourceSnapshot:
    chapter: int
    file: str
    sha256: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FrozenRunPackage:
    schema_version: int
    campaign_name: str
    source_mode: SourceMode
    source_root_rel: str
    cross_chapter_enabled: bool
    party: list[PartyMember]
    chapters: dict[str, ChapterPayload]
    cross_chapter_sources: dict[str, SourceSnapshot] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "campaign_name": self.campaign_name,
            "source_mode": self.source_mode,
            "source_root_rel": self.source_root_rel,
            "cross_chapter_enabled": self.cross_chapter_enabled,
            "party": [p.to_dict() for p in self.party],
            "chapters": {k: v.to_dict() for k, v in self.chapters.items()},
            "cross_chapter_sources": {
                k: v.to_dict() for k, v in self.cross_chapter_sources.items()
            },
        }


@dataclass(frozen=True)
class EvidenceQuote:
    chapter: int
    quote: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class IdentityProposal:
    surface: str
    candidate: str | None
    relation: RelationType
    confidence: ConfidenceLevel
    evidence: list[EvidenceQuote]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "candidate": self.candidate,
            "relation": self.relation,
            "confidence": self.confidence,
            "evidence": [e.to_dict() for e in self.evidence],
            "reason": self.reason,
        }


@dataclass(frozen=True)
class VerifiedQuote:
    chapter: int
    quote: str
    verbatim_quote: str | None
    matched: bool
    normalized_quotes: bool
    temporal_relation: TemporalRelation
    found_in_other_chapter: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VerificationRow:
    chapter: int
    id: str
    question: str
    arm: str
    surface: str
    verbatim_surface: str | None
    candidate: str | None
    relation: str
    confidence: str
    reason: str
    evidence: list[VerifiedQuote]
    has_forward_leak: bool
    forward_leak_chapters: list[int]
    canon_note_dependent: bool
    errors: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "chapter": self.chapter,
            "id": self.id,
            "question": self.question,
            "arm": self.arm,
            "surface": self.surface,
            "verbatim_surface": self.verbatim_surface,
            "candidate": self.candidate,
            "relation": self.relation,
            "confidence": self.confidence,
            "reason": self.reason,
            "evidence": [e.to_dict() for e in self.evidence],
            "has_forward_leak": self.has_forward_leak,
            "forward_leak_chapters": list(self.forward_leak_chapters),
            "canon_note_dependent": self.canon_note_dependent,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class IdentityRuling:
    id: str
    chapter: int
    surface: str
    status: RulingStatus
    candidate: str | None
    relation: str
    source_mode: SourceMode
    evidence_chapters: list[int]
    has_forward_leak: bool
    forward_leak_chapters: list[int]
    summary_rewrite_allowed: bool
    canon_note_dependent: bool
    decision_source: str
    review_id: str | None
    decided_at: str
    note: str | None = None
    supersedes: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
