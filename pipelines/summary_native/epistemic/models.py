"""Typed data models for the epistemic continuity ledger."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ALLOWED_EVENT_KINDS = frozenset({"died", "discovered", "revealed", "deceived", "speakWithDead"})


def find_forbidden_codepoint(value: str) -> str | None:
    """Return a diagnostic label if `value` contains a NUL byte or lone UTF-16 surrogate."""
    for ch in value:
        code = ord(ch)
        if code == 0:
            return "NUL byte (U+0000)"
        if 0xD800 <= code <= 0xDFFF:
            return f"lone UTF-16 surrogate (U+{code:04X})"
    return None


@dataclass(frozen=True)
class SecretSpec:
    """One GM-curated plot secret from `docs/epistemic/secrets.yaml`."""

    id: str
    lean_ctor: str
    summary: str
    allow_direct_discovery: bool
    initial_knowers: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "lean_ctor": self.lean_ctor,
            "summary": self.summary,
            "allow_direct_discovery": self.allow_direct_discovery,
            "initial_knowers": list(self.initial_knowers),
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SecretSpec:
        return cls(
            id=str(data["id"]),
            lean_ctor=str(data["lean_ctor"]),
            summary=str(data["summary"]),
            allow_direct_discovery=bool(data["allow_direct_discovery"]),
            initial_knowers=tuple(str(x) for x in data.get("initial_knowers", ())),
            tags=tuple(str(x) for x in data.get("tags", ())),
        )


@dataclass(frozen=True)
class VocabEntry:
    """Bidirectional canonical name <-> Lean constructor entry for an Actor or Faction."""

    canonical: str
    lean_ctor: str
    kind: str
    source: str
    aliases: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "canonical": self.canonical,
            "lean_ctor": self.lean_ctor,
            "kind": self.kind,
            "source": self.source,
            "aliases": list(self.aliases),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VocabEntry:
        return cls(
            canonical=str(data["canonical"]),
            lean_ctor=str(data["lean_ctor"]),
            kind=str(data["kind"]),
            source=str(data.get("source", "")),
            aliases=tuple(str(x) for x in data.get("aliases", ())),
        )


@dataclass(frozen=True)
class VocabManifest:
    """Persisted closed vocabulary (`docs/epistemic/vocab.json`)."""

    version: int = 1
    actors: tuple[VocabEntry, ...] = ()
    factions: tuple[VocabEntry, ...] = ()
    secrets: tuple[SecretSpec, ...] = ()
    faction_members: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def resolve_actor(self, surface: str) -> VocabEntry | None:
        key = surface.strip().casefold()
        if not key:
            return None
        for entry in self.actors:
            if entry.canonical.strip().casefold() == key:
                return entry
            for alias in entry.aliases:
                if alias.strip().casefold() == key:
                    return entry
        return None

    def resolve_faction(self, surface: str) -> VocabEntry | None:
        key = surface.strip().casefold()
        if not key:
            return None
        for entry in self.factions:
            if entry.canonical.strip().casefold() == key:
                return entry
            for alias in entry.aliases:
                if alias.strip().casefold() == key:
                    return entry
        return None

    def resolve_secret(self, secret_id: str) -> SecretSpec | None:
        key = secret_id.strip()
        for spec in self.secrets:
            if spec.id == key:
                return spec
        return None

    def actor_by_ctor(self, ctor: str) -> str:
        short = ctor.rsplit(".", 1)[-1]
        for entry in self.actors:
            if entry.lean_ctor == short:
                return entry.canonical
        return short

    def secret_by_ctor(self, ctor: str) -> str:
        short = ctor.rsplit(".", 1)[-1]
        for spec in self.secrets:
            if spec.lean_ctor == short:
                return spec.id
        return short

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "actors": [entry.to_dict() for entry in self.actors],
            "factions": [entry.to_dict() for entry in self.factions],
            "secrets": [spec.to_dict() for spec in self.secrets],
            "faction_members": {
                faction: list(members)
                for faction, members in sorted(self.faction_members.items())
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VocabManifest:
        raw_fm = data.get("faction_members") or {}
        return cls(
            version=int(data.get("version", 1)),
            actors=tuple(VocabEntry.from_dict(item) for item in data.get("actors", ())),
            factions=tuple(VocabEntry.from_dict(item) for item in data.get("factions", ())),
            secrets=tuple(SecretSpec.from_dict(item) for item in data.get("secrets", ())),
            faction_members={
                str(k): tuple(str(m) for m in v)
                for k, v in raw_fm.items()
            },
        )


@dataclass(frozen=True)
class EpistemicEvent:
    """One scene-cited pure-epistemic transition event."""

    scene: str
    kind: str
    actor: str | None = None
    speaker: str | None = None
    listener: str | None = None
    caster: str | None = None
    corpse: str | None = None
    secret: str | None = None
    claim: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"scene": self.scene, "kind": self.kind}
        for attr in ("actor", "speaker", "listener", "caster", "corpse", "secret", "claim"):
            value = getattr(self, attr)
            if value is not None:
                out[attr] = value
        return out


@dataclass(frozen=True)
class ChapterRecord:
    """Validated chapter event record (`docs/epistemic/chapters/chNNN.json`)."""

    version: int
    chapter: int
    events: tuple[EpistemicEvent, ...] = ()
    proposed_secrets: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "chapter": self.chapter,
            "events": [ev.to_dict() for ev in self.events],
            "proposed_secrets": [dict(item) for item in self.proposed_secrets],
        }


@dataclass(frozen=True)
class LockManifest:
    """Tamper-evident SHA-256 lock manifest (`docs/epistemic/locks.json`)."""

    version: int = 1
    approved_chapters: tuple[int, ...] = ()
    files: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "approved_chapters": sorted(self.approved_chapters),
            "files": dict(sorted(self.files.items())),
        }


@dataclass(frozen=True)
class ViolationReport:
    """One non-short-circuiting continuity violation surfaced by the Lean kernel."""

    kind: str
    chapter: int
    scene: str
    message: str
    actor: str | None = None
    target: str | None = None
    speaker: str | None = None
    corpse: str | None = None
    secret: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "kind": self.kind,
            "chapter": self.chapter,
            "scene": self.scene,
            "message": self.message,
        }
        for attr in ("actor", "target", "speaker", "corpse", "secret"):
            value = getattr(self, attr)
            if value is not None:
                out[attr] = value
        return out


@dataclass(frozen=True)
class ProposedSecret:
    """Advisory, unratified secret suggestion stored inside `chNNN.json` (`proposed_secrets`)."""

    suggested_id: str
    summary: str
    scene: str
    allow_direct_discovery: bool
    initial_knowers: tuple[str, ...] = ()
    rationale: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "suggested_id": self.suggested_id,
            "summary": self.summary,
            "scene": self.scene,
            "allow_direct_discovery": self.allow_direct_discovery,
            "initial_knowers": list(self.initial_knowers),
        }
        if self.rationale is not None:
            out["rationale"] = self.rationale
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProposedSecret:
        raw_rationale = data.get("rationale")
        return cls(
            suggested_id=str(data["suggested_id"]),
            summary=str(data["summary"]),
            scene=str(data["scene"]),
            allow_direct_discovery=bool(data["allow_direct_discovery"]),
            initial_knowers=tuple(str(x) for x in data.get("initial_knowers", ())),
            rationale=str(raw_rationale) if raw_rationale is not None else None,
        )


@dataclass(frozen=True)
class DeceptionSnapshot:
    """One recorded deception entering Chapter `N` from locked history `< N`."""

    listener: str
    secret: str
    speaker: str
    chapter: int
    scene: str
    claim: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "listener": self.listener,
            "secret": self.secret,
            "speaker": self.speaker,
            "chapter": self.chapter,
            "scene": self.scene,
            "claim": self.claim,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DeceptionSnapshot:
        return cls(
            listener=str(data["listener"]),
            secret=str(data["secret"]),
            speaker=str(data["speaker"]),
            chapter=int(data["chapter"]),
            scene=str(data["scene"]),
            claim=str(data["claim"]),
        )


@dataclass(frozen=True)
class PreChapterState:
    """Lean-evaluated epistemic state snapshot over locked chapters `< N`."""

    through_chapter: int = 0
    approved_prior_chapters: tuple[int, ...] = ()
    dead_actors: tuple[str, ...] = ()
    secret_knowers: dict[str, tuple[str, ...]] = field(default_factory=dict)
    deceptions: tuple[DeceptionSnapshot, ...] = ()
    know_provenance: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "through_chapter": self.through_chapter,
            "approved_prior_chapters": list(self.approved_prior_chapters),
            "dead_actors": list(self.dead_actors),
            "secret_knowers": {
                secret_id: list(actors)
                for secret_id, actors in self.secret_knowers.items()
            },
            "deceptions": [item.to_dict() for item in self.deceptions],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PreChapterState:
        raw_sk = data.get("secret_knowers") or {}
        raw_kp = data.get("know_provenance") or {}
        return cls(
            through_chapter=int(data.get("through_chapter", 0)),
            approved_prior_chapters=tuple(int(ch) for ch in data.get("approved_prior_chapters", ())),
            dead_actors=tuple(str(a) for a in data.get("dead_actors", ())),
            secret_knowers={
                str(sec): tuple(str(a) for a in actors)
                for sec, actors in raw_sk.items()
            },
            deceptions=tuple(DeceptionSnapshot.from_dict(item) for item in data.get("deceptions", ())),
            know_provenance={
                str(sec): tuple(str(p) for p in items)
                for sec, items in raw_kp.items()
            },
        )


@dataclass(frozen=True)
class ExtractRunResult:
    """Structured result of `summary_native epistemic extract --chapter N`."""

    run_id: str
    chapter: int
    summary_path: str
    summary_sha256: str
    backend: str
    model: str | None
    dump_only: bool
    status: str
    run_dir: str
    chapter_json: str | None = None
    checked_chapters: tuple[int, ...] = ()
    pre_chapter_state: PreChapterState = field(default_factory=PreChapterState)
    events: tuple[EpistemicEvent, ...] = ()
    proposed_secrets: tuple[ProposedSecret, ...] = ()
    violations: tuple[ViolationReport, ...] = ()
    dropped_tracked_secret_ids: tuple[str, ...] = ()
    version: int = 1

    def to_run_record_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "run_id": self.run_id,
            "chapter": self.chapter,
            "summary_path": self.summary_path,
            "summary_sha256": self.summary_sha256,
            "backend": self.backend,
            "model": self.model,
            "dump_only": self.dump_only,
            "status": self.status,
            "events_count": len(self.events),
            "violations_count": len(self.violations),
            "proposed_secrets_count": len(self.proposed_secrets),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.to_run_record_dict(),
            "run_dir": self.run_dir,
            "chapter_json": self.chapter_json,
            "checked_chapters": list(self.checked_chapters),
            "pre_chapter_state": self.pre_chapter_state.to_dict(),
            "events": [ev.to_dict() for ev in self.events],
            "proposed_secrets": [ps.to_dict() for ps in self.proposed_secrets],
            "violations": [v.to_dict() for v in self.violations],
            "dropped_tracked_secret_ids": list(self.dropped_tracked_secret_ids),
        }


@dataclass(frozen=True)
class KnowEntry:
    """Structured provenance for one `(actor, secret)` knowledge record evaluated by Lean 4."""

    actor: str
    secret: str
    chapter: int
    scene: str
    via_kind: str
    via_actor: str | None = None
    actor_dead: bool = False

    def format_provenance(self) -> str:
        if self.via_kind == "initial":
            return "initial"
        if self.via_kind == "direct":
            return f"ch{self.chapter:03d} {self.scene}, direct discovery"
        if self.via_kind == "revealedBy":
            return f"ch{self.chapter:03d} {self.scene}, revealed by {self.via_actor}"
        if self.via_kind == "speakWithDead":
            return f"ch{self.chapter:03d} {self.scene}, speakWithDead on {self.via_actor}"
        return f"ch{self.chapter:03d} {self.scene}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "actor": self.actor,
            "actor_dead": self.actor_dead,
            "secret": self.secret,
            "chapter": self.chapter,
            "scene": self.scene,
            "via_kind": self.via_kind,
            "via_actor": self.via_actor,
            "provenance": self.format_provenance(),
        }


@dataclass(frozen=True)
class ClassifiedDeception:
    """One recorded cover-story lie classified as `active` or `superseded`."""

    listener: str
    listener_dead: bool
    secret: str
    speaker: str
    chapter: int
    scene: str
    claim: str
    status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "listener": self.listener,
            "listener_dead": self.listener_dead,
            "secret": self.secret,
            "speaker": self.speaker,
            "chapter": self.chapter,
            "scene": self.scene,
            "claim": self.claim,
            "status": self.status,
        }


@dataclass(frozen=True)
class EvaluatedLedgerState:
    """Complete deterministic Lean 4 evaluation output used across all query modes."""

    verified: bool
    allow_unapproved: bool
    approved_chapters: tuple[int, ...] = ()
    evaluated_chapters: tuple[int, ...] = ()
    unapproved_chapters: tuple[int, ...] = ()
    drift_warnings: tuple[str, ...] = ()
    violations: tuple[ViolationReport, ...] = ()
    dead_actors: tuple[str, ...] = ()
    knows: tuple[KnowEntry, ...] = ()
    deceptions: tuple[ClassifiedDeception, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "verified": self.verified,
            "allow_unapproved": self.allow_unapproved,
            "approved_chapters": list(self.approved_chapters),
            "evaluated_chapters": list(self.evaluated_chapters),
            "unapproved_chapters": list(self.unapproved_chapters),
            "drift_warnings": list(self.drift_warnings),
            "violations": [v.to_dict() for v in self.violations],
            "dead_actors": list(self.dead_actors),
            "knows": [k.to_dict() for k in self.knows],
            "deceptions": [d.to_dict() for d in self.deceptions],
        }


@dataclass(frozen=True)
class FactionSecretRollup:
    """Aggregates one faction's epistemic position on one tracked secret."""

    faction: str
    secret: str
    total_members: int
    knowers: tuple[KnowEntry, ...] = ()
    actively_deceived: tuple[ClassifiedDeception, ...] = ()
    superseded_deceived: tuple[ClassifiedDeception, ...] = ()
    unaware_members: tuple[str, ...] = ()
    asymmetric: bool = False
    cell_status: str = "none"

    def to_dict(self) -> dict[str, Any]:
        return {
            "faction": self.faction,
            "secret": self.secret,
            "total_members": self.total_members,
            "knowers_count": len(self.knowers),
            "knowers": [k.to_dict() for k in self.knowers],
            "actively_deceived": [d.to_dict() for d in self.actively_deceived],
            "superseded_deceived": [d.to_dict() for d in self.superseded_deceived],
            "unaware_members": list(self.unaware_members),
            "asymmetric": self.asymmetric,
            "cell_status": self.cell_status,
        }


@dataclass(frozen=True)
class QueryResult:
    """Top-level return envelope from `query_epistemic_ledger(...)`."""

    mode: str
    target: str | None
    verified: bool
    allow_unapproved: bool
    approved_chapters: tuple[int, ...] = ()
    evaluated_chapters: tuple[int, ...] = ()
    unapproved_chapters: tuple[int, ...] = ()
    drift_warnings: tuple[str, ...] = ()
    violations: tuple[ViolationReport, ...] = ()
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "target": self.target,
            "verified": self.verified,
            "allow_unapproved": self.allow_unapproved,
            "approved_chapters": list(self.approved_chapters),
            "evaluated_chapters": list(self.evaluated_chapters),
            "unapproved_chapters": list(self.unapproved_chapters),
            "drift_warnings": list(self.drift_warnings),
            "violations": [v.to_dict() for v in self.violations],
            **self.payload,
        }
