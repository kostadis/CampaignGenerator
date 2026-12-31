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
