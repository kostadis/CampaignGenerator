"""The deterministic half of chunked state extraction (spec 033). No model call.

``extract`` makes the model calls; every decision about what a note may cite, quote or claim
is made here, by code, so no extraction output reaches a prose call unchecked (Principle II).

This module holds the shared primitives: loading the summaries for a range, reading a note's
citations, checking a quoted span against the evidence, and splitting a note into claims. The
code check itself, the drops report, the cache keys and the routing (T016) are added to it.

Quote matching and the citation grammar's building blocks are ``npc_check``'s, shared with
``npc_verify`` (Principle V). Guarded by ``tests/test_summary_native_no_llm.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from pipelines.summary_native import freshness, npc_check, npc_chunked, schema
from pipelines.summary_native.npc_chunked import INVALID, OUTSIDE_CHUNK, SPAN_NOT_FOUND, UNCITED

#: Sorts a note whose citations cannot be read after every note that has one.
NO_CHAPTER = 9999

_SCENE_HEADING_RE = re.compile(r"^### (\d{3}\.\d{2})\b", re.M)
_SCENE_ID_RE = re.compile(r"^\d{3}\.\d{2}$")
#: The target part of a citation, when it is words (a section's heading text), not a scene id.
_WORD_TARGET_RE = re.compile(r"(ch \d{3} / )([A-Za-z][A-Za-z -]*[A-Za-z])(?=[;\]])")

#: A section cited by its own heading text is the same target as its key. Exact lookup over the
#: real headings (and two spellings of Memorable Moments), any case. Nothing else is accepted.
HEADING_KEYS: dict[str, str] = {
    **{h.casefold(): key for h, key in schema.SECTION_TARGETS.items()},
    **schema.SECTION_TARGET_ALIASES,
}
_H2_TO_KEY = {h: key for h, key in schema.SECTION_TARGETS.items()}


# ── Loading ─────────────────────────────────────────────────────────────────


@dataclass
class Chapter:
    """One session summary: its number, its path, its verbatim text and what may be cited in it.

    ``number`` and ``text`` are what ``npc_chunked.make_chunks`` needs.
    """

    number: int
    path: Path
    text: str
    #: Scene ids (``NNN.SS``) plus the section keys (``moment``, ``npcs`` ...) this chapter has.
    targets: set[str] = field(default_factory=set)


def load_chapters(summaries_dir: Path, since: int, until: int) -> list[Chapter]:
    """The summaries numbered ``since``..``until`` inclusive, in chapter order.

    A file is a chapter when its name starts with a number and a separator (``schema.PREFIX_RE``).
    The text is the file, verbatim. Sorted by chapter number, then file name, so the order never
    depends on the filesystem.
    """
    found: list[tuple[int, str, Path]] = []
    for p in Path(summaries_dir).glob("*.md"):
        m = schema.PREFIX_RE.match(p.name)
        if m and since <= int(m.group(1)) <= until:
            found.append((int(m.group(1)), p.name, p))
    out = []
    for number, _, p in sorted(found):
        text = p.read_text(encoding="utf-8")
        out.append(Chapter(number, p, text, targets_of(text)))
    return out


def targets_of(text: str) -> set[str]:
    targets = set(_SCENE_HEADING_RE.findall(text))
    for line in text.splitlines():
        m = schema.H2_RE.match(line)
        if m and m.group(1) in _H2_TO_KEY:
            targets.add(_H2_TO_KEY[m.group(1)])
    return targets


def normalize_target(raw_target: str) -> str:
    """Normalise a citation target to its canonical scene id or section key.

    Section heading text (and aliases in ``HEADING_KEYS``) maps case-insensitively to its
    canonical key (e.g. ``"NPCs"`` -> ``"npcs"``, ``"Memorable Moments"`` -> ``"moment"``).
    Any other string is returned stripped, unchanged.
    """
    target = raw_target.strip()
    if _SCENE_ID_RE.fullmatch(target):
        return target
    return HEADING_KEYS.get(target.casefold(), target)


def chapter_targets_of(text: str, chapter: int) -> set[str]:
    """All valid full-mode citation targets present in ``chapter``'s text.

    Scene ids (``NNN.SS``) must match ``### NNN.SS`` with ``int(NNN) == chapter``; section keys
    come from recognized ``##`` headings present in ``text``.
    """
    return {
        t for t in targets_of(text)
        if not _SCENE_ID_RE.fullmatch(t) or int(t[:3]) == chapter
    }


def chapter_target_exists(text: str, chapter: int, raw_target: str) -> bool:
    """Return True iff ``raw_target`` resolves to a real heading target in ``chapter``'s text.

    Scene ids (``NNN.SS``) must belong to ``chapter`` and match an actual ``### NNN.SS`` heading
    (not a raw substring in prose). Section targets must normalise via ``HEADING_KEYS`` to a
    ``schema.SECTION_TARGETS`` key whose ``##`` heading is present in ``text``.
    """
    target = normalize_target(raw_target)
    return bool(target) and target in chapter_targets_of(text, chapter)


# ── Citations ───────────────────────────────────────────────────────────────


def _normalise_cite(bracket: str) -> str:
    return _WORD_TARGET_RE.sub(
        lambda m: m.group(1) + HEADING_KEYS.get(m.group(2).casefold(), m.group(2)), bracket
    )


def cites(text: str) -> list[tuple[str, int, str]]:
    """``[(bracket, chapter, target)]``, one per citation part, in text order.

    A heading's own text is accepted as its key, case-insensitively (``[ch 031 / NPCs]`` is
    ``npcs``); the returned bracket is the normalised one. A bracket that breaks the grammar,
    or names a heading that is not one of the section headings, yields chapter ``-1`` and an
    empty target, so callers count it as invalid.
    """
    out: list[tuple[str, int, str]] = []
    for raw in schema.STATE_CITE_RE.findall(text):
        b = _normalise_cite(raw)
        parts = [schema.STATE_CITE_PART_RE.fullmatch(part) for part in b[1:-1].split("; ")]
        if any(part is None for part in parts):
            out.append((b, -1, ""))
            continue
        for part in parts:
            c, t = part.groups()
            out.append((b, int(c), t))
    return out


#: A bullet that opens with its citation as a bold label: ``- **ch 006 / 006.01** — text``. qwen3.8 writes
#: Events this way on some calls (OOTA ch 006, 013, 035-036, 048, 050), copying the ``**Name** —`` shape of
#: the other sections; every such bullet used to be dropped as uncited.
_LEADING_CITE_RE = re.compile(
    r"^-\s*\*\*\s*\[?\s*(ch \d{3} / [A-Za-z0-9.]+(?:\s*;\s*ch \d{3} / [A-Za-z0-9.]+)*)\s*\]?\s*\*\*\s*[—–:-]+\s*(\S.*)$"
)


def citation_to_end(text: str) -> str:
    """Move a leading bold citation to the end, where the grammar puts it: ``- **ch 006 / 006.01** — The
    party …`` becomes ``- The party … [ch 006 / 006.01]``. Only where the bullet begins with nothing but a
    citation; any other bullet is returned unchanged. The moved citation is then checked like any other
    (it must resolve inside the chunk), so this changes where a citation sits, never whether it holds."""
    m = _LEADING_CITE_RE.match(text)
    if not m:
        return text
    cite = re.sub(r"\s*;\s*", "; ", m.group(1))
    return f"- {m.group(2).rstrip()} [{cite}]"


def cite_problem(text: str, allowed: dict[int, set[str]]) -> str | None:
    """Why ``text``'s citations are not good enough, or ``None`` when it has one and all resolve.

    ``allowed`` maps each chapter in the chunk to the targets that exist in it. Reasons are
    ``uncited``, ``invalid-citation <bracket>`` (malformed, an unknown heading, or a scene id
    belonging to another chapter) and ``outside-chunk <bracket>`` (well-formed, but not in
    this chunk).
    """
    found = cites(text)
    if not found:
        return UNCITED
    for bracket, ch, tgt in found:
        if ch < 0 or ("." in tgt and int(tgt[:3]) != ch):
            return f"{INVALID} {bracket}"
        if ch not in allowed or tgt not in allowed[ch]:
            return f"{OUTSIDE_CHUNK} {bracket}"
    return None


def first_chapter(text: str) -> int:
    """The chapter of ``text``'s first citation; ``NO_CHAPTER`` when it has none that parses."""
    found = cites(text)
    return found[0][1] if found and found[0][1] >= 0 else NO_CHAPTER


def claims_of(text: str) -> list[str]:
    """``text`` split after every citation bracket: each piece ends with the citation that backs it.

    Whatever follows the last bracket backs nothing and is not a claim.
    """
    out, last = [], 0
    for m in schema.STATE_CITE_RE.finditer(text):
        out.append(text[last : m.end()])
        last = m.end()
    return out


# ── Quoted spans ────────────────────────────────────────────────────────────


def bad_span(text: str, hay: str) -> str | None:
    """The first double-quoted span in ``text`` that is not verbatim in ``hay``, else ``None``.

    Verbatim means ``npc_check``'s comparison: exact, or equal after folding quote marks and
    apostrophes. A span shorter than four characters once its marks are stripped is too short to
    be evidence of anything and is skipped.
    """
    for span in npc_check.SPAN_RE.findall(text):
        inner = npc_check.strip_quote_marks(span)
        if len(inner) < 4:
            continue
        if npc_check._contains(hay, inner) is None:
            return span
    return None


def chapter_block(ch: Chapter) -> str:
    """One chapter as it appears in an extraction prompt (and in a prose call's last-chunk evidence)."""
    return f"\n\n======== CHAPTER {ch.number:03d} ({ch.path.name}) ========\n\n{ch.text.rstrip()}\n"


# ── Notes, drops and the code check (T016) ──────────────────────────────────

#: Note kinds in section order: Events, Concluded, Threads, NPC Status, World, Party.
KINDS: tuple[str, ...] = ("event", "concluded", "thread", "status_row", "world", "party")
_KIND_OF = dict(zip(schema.STATE_MAP_SECTIONS, KINDS))
_NONE_RE = re.compile(r"-\s*\(?none\)?\.?", re.I)
_THREAD_TAG_RE = re.compile(rf"^-\s*\[({'|'.join(schema.THREAD_TAGS)})\]")
_WORLD_TAG_RE = re.compile(rf"^-\s*\[({'|'.join(schema.WORLD_TAGS)})\]")
_SUBJECT_RE = re.compile(r"^-\s*\[[A-Z]+\]\s*\*\*(.+?)\*\*")
#: A party bullet: an optional ``[LEVEL]`` tag, then the bold subject (research R1).
_PARTY_SUBJECT_RE = re.compile(rf"^-\s*(?:\[({schema.LEVEL_TAG})\]\s*)?\*\*(.+?)\*\*")
#: The tag written inside the bold, ``**[LEVEL] Daz**`` (a form qwen3.8 produces): the same level row.
_INNER_LEVEL_RE = re.compile(rf"^\[({schema.LEVEL_TAG})\]\s*(.+)$")
#: The number of a level row: ``- [LEVEL] **Subject** — 9 [cite]``.
_LEVEL_VALUE_RE = re.compile(r"^-\s*(?:\[[A-Z]+\]\s*)?\*\*.+?\*\*\s*[—–:-]*\s*(\d{1,2})\b")
_ROW_RE = re.compile(
    r"^-\s*\*{0,2}([^|*]+?)\*{0,2}\s*\|\s*([A-Za-z]+)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*(\[ch .*\])\s*$"
)

# Drop reasons (stable strings; they appear in drops.md and in tests).
NESTED_BULLET = "nested-bullet"
MISSING_THREAD_TAG = "missing-thread-tag"
MISSING_WORLD_TAG = "missing-world-tag"
MALFORMED_ROW = "malformed-row"
MISSING_PARTY_SUBJECT = "missing-party-subject"
LEVEL_NOT_IN_CITED_TEXT = "level-not-in-cited-text"
MALFORMED_LEVEL_ROW = "malformed-level-row"
UNSUPPORTED_CLAIM = "unsupported-claim"
#: The output grammar the model is asked to produce (indented ``@support`` JSON lines). It stays in
#: ``cache_key``, so a model call is keyed by what the model was asked for (spec 060, research R1).
SUPPORT_REVISION = 3
#: The rules the code applied when it checked a chunk (spec 060, research R1). Written to every
#: ``*.checked.json`` and manifest chunk entry, and never part of ``cache_key``: a change here is a
#: re-check of cached raw output with no model call (``extract --dump-only``), not a re-extraction.
#: Revision 4 is provenance only: the excerpt is located at its cited target; whether it means what
#: the note says is not decided here.
CHECK_REVISION = 4
_MISSING_SUPPORT = "missing support attachment"
_INVALID_SUPPORT = "invalid support attachment"

_BULLET_START_RE = re.compile(r"^\s*[-*] ")
_SUPPORT_LINE_RE = re.compile(r"^([ \t]*)@support(?:\s+(.*)|$)")
_LABEL_RE = re.compile(r"^(?:\[[A-Z]+\]\s*)?\*\*(.+?)\*\*\s*[—–:-]\s*")

# ── Levels (research R1) ────────────────────────────────────────────────────

_CARDINALS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty"
).split()
_ORDINALS = (
    "zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
    "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth"
).split()
#: A phrase naming a spell level or slot is not a character level: "4th-level slot", "level 9 spells".
_SPELL_AFTER_RE = re.compile(r"[\s-]*(?:spells?|slots?)\b", re.I)


def _ordinal_digits(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _level_patterns(n: int) -> list["re.Pattern[str]"]:
    """The level phrases that state ``n`` (research R1): digit, word and ordinal spellings."""
    cardinal = [str(n)] + ([_CARDINALS[n]] if n < len(_CARDINALS) else [])
    ordinal = [_ordinal_digits(n)] + ([_ORDINALS[n]] if n < len(_ORDINALS) else [])
    any_form = "|".join(re.escape(f) for f in cardinal + ordinal)
    ord_form = "|".join(re.escape(f) for f in ordinal)
    return [re.compile(p, re.I) for p in (
        rf"\blevel\s+(?:{any_form})\b",                         # level 9 / level nine
        rf"\b(?:{ord_form})[\s-]+level\b",                      # 9th level / ninth-level
        rf"\blevels?\s+(?:up\s+)?to\s+(?:{any_form})\b",        # levels to 9 / levels up to 9
        rf"\breach(?:es|ed)?\s+(?:level\s+)?(?:{any_form})\b",  # reaches 9 / reached level nine
    )]


def level_stated(text: str, n: int) -> bool:
    """Whether ``text`` states character level ``n`` in a level phrase that is not a spell level."""
    for pat in _level_patterns(n):
        for m in pat.finditer(text):
            if not _SPELL_AFTER_RE.match(text, m.end()):
                return True
    return False


def target_text(ch: Chapter, target: str) -> str:
    """The text a citation target points to inside ``ch``: a scene (``NNN.SS``, from its ``###`` heading
    to the next ``###`` or ``##`` heading) or a section (``moment``, ``npcs``, ... from its ``##``
    heading to the next one). ``""`` when the chapter has no such target."""
    lines = ch.text.splitlines()
    out: list[str] = []
    taking = False
    for line in lines:
        if "." in target:
            m = schema.H3_RE.match(line)
            if m:
                taking = m.group(1).split(" ", 1)[0] == target
            elif line.startswith("## "):
                taking = False
        else:
            m = schema.H2_RE.match(line)
            if m:
                taking = _H2_TO_KEY.get(m.group(1)) == target
        if taking:
            out.append(line)
    return "\n".join(out)


def cited_text(text: str, by_number: dict[int, Chapter]) -> str:
    """The text of every section ``text`` cites, from the chapters in ``by_number``."""
    parts: list[str] = []
    seen: set[tuple[int, str]] = set()
    for _, chapter, target in cites(text):
        if chapter < 0 or (chapter, target) in seen or chapter not in by_number:
            continue
        seen.add((chapter, target))
        parts.append(target_text(by_number[chapter], target))
    return "\n".join(parts)


# ── Note ids (research R6) ──────────────────────────────────────────────────


def note_id(note: "Note") -> str:
    """A stable id: the same chapter, kind and text give the same id across re-extraction and chunking."""
    return "n-" + hashlib.sha1(f"{note.first_chapter:03d}|{note.kind}|{note.text}".encode("utf-8")).hexdigest()[:10]

#: A chunk is an outlier (a possible runaway call) above this multiple of the run's median drops
#: per chunk, and at or above this many drops (research R4).
OUTLIER_FACTOR = 3
OUTLIER_FLOOR = 20


@dataclass(frozen=True)
class SupportRef:
    """A resolved, verbatim excerpt at a zero-based character position in its target."""

    assertion: str
    chapter: int
    target: str
    excerpt: str
    offset: int


@dataclass(frozen=True)
class Note:
    """One kept, checked statement (data-model.md). ``text`` is the bullet verbatim, "- " included."""

    kind: str
    text: str
    first_chapter: int
    chunk: str
    tag: str | None = None
    subject: str | None = None
    # a status row only
    status: str | None = None
    location: str | None = None
    disposition: str | None = None
    cite: str | None = None
    # a party level row only: the checked number (spec 034)
    level: int | None = None
    support: tuple[SupportRef, ...] = ()

    _FIELDS = ("kind", "text", "first_chapter", "chunk", "tag", "subject", "status", "location", "disposition",
               "cite", "level")

    @property
    def note_id(self) -> str:
        """The stable id of this note (research R6); see :func:`note_id`."""
        return note_id(self)

    def to_dict(self) -> dict:
        fields = {k: getattr(self, k) for k in self._FIELDS}
        if self.support:
            fields["support"] = [asdict(ref) for ref in self.support]
        return fields

    @classmethod
    def from_dict(cls, d: dict) -> "Note":
        support = tuple(SupportRef(**ref) for ref in d.get("support", []))
        return cls(**{k: d.get(k) for k in cls._FIELDS}, support=support)


@dataclass(frozen=True)
class Drop:
    """A dropped note with the reason (``chunk``, ``kind``, ``reason``, ``text``)."""

    chunk: str
    kind: str
    reason: str
    text: str

    def to_dict(self) -> dict:
        return {"chunk": self.chunk, "kind": self.kind, "reason": self.reason, "text": self.text}


@dataclass
class CheckedChunk:
    """What survived the code check for one chunk, and what did not."""

    chunk: str  # "002-003"
    notes: list[Note] = field(default_factory=list)
    drops: list[Drop] = field(default_factory=list)
    #: Outline headings the raw output never wrote. A chunk with any is a failed chunk and is not
    #: saved, so a ``checked.json`` carries the key only if one was written by hand.
    missing: list[str] = field(default_factory=list)
    support_revision: int | None = None
    #: The check rules this result was produced under (``CHECK_REVISION``); ``None`` on a legacy chunk.
    check_revision: int | None = None

    def kept(self, kind: str) -> list[Note]:
        return [n for n in self.notes if n.kind == kind]

    def citation_failure(self) -> str | None:
        total = len(self.notes) + sum(d.kind != "attachment" for d in self.drops)
        uncited = sum(d.reason == UNCITED for d in self.drops)
        if uncited and 2 * uncited >= total:
            return f"{uncited}/{total} bullets uncited (at least half)"
        return None

    def nothing_kept(self) -> str | None:
        """A problem when the chunk has candidates and none was kept (research R5), else ``None``.

        A candidate is a kept note or a drop other than an orphan attachment. A chunk that wrote
        ``- (none)`` under every heading has no candidates, so it is not a problem."""
        dropped = [drop for drop in self.drops if drop.kind != "attachment"]
        if self.notes or not dropped:
            return None
        counts: dict[str, int] = {}
        for drop in dropped:
            counts[_reason_label(drop.reason)] = counts.get(_reason_label(drop.reason), 0) + 1
        top = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:3]
        return (f"none of the {len(dropped)} candidate notes could be kept; most common reasons: "
                + "; ".join(f"{reason} ({n})" for reason, n in top))

    def gaps(self, chapters: Sequence[Chapter]) -> list[str]:
        kept_kinds = {note.kind for note in self.notes}
        findings = []
        for heading, kind in _KIND_OF.items():
            if heading in self.missing:
                findings.append(f"{heading[3:]} missing")
            elif kind not in kept_kinds and heading != "## Concluded":
                findings.append(f"{heading[3:]} empty")
        cited = {(chapter, target) for note in self.notes for _, chapter, target in cites(note.text)}
        findings.extend(
            f"scene {target} uncited"
            for chapter in chapters for target in sorted(chapter.targets)
            if re.fullmatch(r"\d{3}\.\d{2}", target) and (chapter.number, target) not in cited
        )
        total = len(self.notes) + len(self.drops)
        if self.drops and 4 * len(self.drops) >= total:
            findings.append(f"{len(self.drops) / total:.0%} dropped")
        return findings

    def counts(self) -> dict:
        reasons: dict[str, int] = {}
        for d in self.drops:
            key = d.reason.split(" ")[0]
            reasons[key] = reasons.get(key, 0) + 1
        return {
            "kept": {k: len(self.kept(k)) for k in KINDS},
            "dropped": len(self.drops),
            "reasons": dict(sorted(reasons.items())),
        }

    def to_dict(self) -> dict:
        d = {"chunk": self.chunk, "notes": [n.to_dict() for n in self.notes], "drops": [d.to_dict() for d in self.drops]}
        if self.missing:
            d["missing"] = list(self.missing)
        if self.support_revision is not None:
            d["support_revision"] = self.support_revision
        if self.check_revision is not None:
            d["check_revision"] = self.check_revision
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CheckedChunk":
        return cls(
            d["chunk"],
            [Note.from_dict(n) for n in d.get("notes", [])],
            [Drop(x["chunk"], x["kind"], x["reason"], x["text"]) for x in d.get("drops", [])],
            list(d.get("missing", [])),
            d.get("support_revision"),
            d.get("check_revision"),
        )


def _note_sections(raw: str) -> dict[str, list[tuple[int, list[str]]]]:
    """Keep repeated headings as separate blocks so attachments cannot cross a section boundary."""
    sections: dict[str, list[tuple[int, list[str]]]] = {}
    heading, first, body = "", 0, []
    for number, line in enumerate(raw.splitlines()):
        if line.startswith("## "):
            sections.setdefault(heading, []).append((first, body))
            heading, first, body = line.rstrip(), number + 1, []
        else:
            body.append(line)
    sections.setdefault(heading, []).append((first, body))
    return sections


def _attachment_lines(lines: list[str], first: int) -> tuple[list[str], dict[int, list[str | None]], list[str]]:
    """Mask metadata without altering line positions, recording which bullet owns each line."""
    body, attachments, orphans = [], {}, []
    owner = None
    for number, line in enumerate(lines, first):
        match = _SUPPORT_LINE_RE.fullmatch(line)
        if match:
            body.append("")
            if owner is None:
                orphans.append(f"@support on line {number + 1}")
            else:
                indent, payload = match.groups()
                attachments.setdefault(owner, []).append(payload if indent else None)
            continue
        body.append(line)
        if _BULLET_START_RE.match(line):
            owner = None if _NONE_RE.fullmatch(line.strip()) else number
        elif not line.strip() or line.lstrip().startswith(("#", ">")):
            owner = None
        elif owner in attachments:
            # An attachment must follow the complete bullet, including any continuation.
            attachments[owner].append(None)
    return body, attachments, orphans


def _note_assertions(note: Note) -> str:
    """The note's words for a drop message, and for the "no material assertion" check.

    A status row is rendered as the clauses its values state, a level row as ``<name> reached level N``;
    any other note is its text with citations and its ``**label** —`` removed. Nothing here compares the
    words to the note's evidence (spec 060, research R3)."""
    if note.kind == "status_row":
        clauses = []
        if note.status != "Unknown":
            clauses.append(f"{note.subject} is {note.status.lower()}")
        if note.location != "—":
            clauses.append(f"{note.subject} is at {note.location}")
        if note.disposition != "—":
            disposition = note.disposition[0].lower() + note.disposition[1:]
            if re.fullmatch(r"(?:hostile|friendly|neutral|indifferent|helpful|wary)", disposition):
                disposition = f"is {disposition} toward the party"
            elif re.match(r"(?:[a-z]+ing|gone)\b", disposition):
                disposition = f"is {disposition}"
            clauses.append(f"{note.subject} {disposition}")
        return "; ".join(clauses) or str(note.subject)
    if note.level is not None:
        return f"{note.subject} reached level {note.level}"
    prose = schema.STATE_CITE_RE.sub("", note.text[2:]).strip()
    label = _LABEL_RE.match(prose)
    return prose[label.end():].strip() if label else prose


def _support_problem(assertion: str, target: str, detail: str) -> str:
    return f"{UNSUPPORTED_CLAIM} {target} — {assertion}: {detail}"


def _reason_label(reason: str) -> str:
    """A drop reason without its note-specific words: the detail of an unsupported-claim reason (without
    any ``; found at`` suffix), otherwise the reason's first word."""
    if reason.startswith(f"{UNSUPPORTED_CLAIM} [ch "):
        return reason.rsplit(": ", 1)[-1].split("; found at ")[0]
    return reason.split(" ")[0]


EXCERPT_NOT_AT_TARGET = "verbatim excerpt does not occur at the cited target"
_AMBIGUOUS = "ambiguous excerpt ({how}); include its source offset"
_FOUND_AT_LIMIT = 3


@dataclass(frozen=True)
class Located:
    """An excerpt found in a target: ``excerpt`` is the *summary's own* text at ``[start, end)``."""

    start: int
    end: int
    excerpt: str


def locate_excerpt(context: str, excerpt: str, offset: int | None = None) -> "Located | str":
    """Find ``excerpt`` in ``context``, exactly first and then after folding quotation marks and
    apostrophes (``npc_check.fold_typography``, one character for one, so a folded position is an
    original position). Case, whitespace, ``*emphasis*`` and ``...`` elisions are not folded: those are
    edits, not typography.

    With ``offset`` the excerpt must match at that position. Without it, a single occurrence is used
    and more than one is ambiguous; folded occurrences are looked for only when there is no exact one.
    Returns a :class:`Located` (the stored excerpt is the source's slice, never the model's string), or
    the problem as a string."""
    if offset is not None:
        if offset >= 0:
            if context.startswith(excerpt, offset):
                return Located(offset, offset + len(excerpt), context[offset:offset + len(excerpt)])
            folded = npc_check.fold_typography(context)
            if folded.startswith(npc_check.fold_typography(excerpt), offset):
                return Located(offset, offset + len(excerpt), context[offset:offset + len(excerpt)])
        return EXCERPT_NOT_AT_TARGET
    for how, haystack, needle in (
        ("exact", context, excerpt),
        ("after folding quotation marks", npc_check.fold_typography(context), npc_check.fold_typography(excerpt)),
    ):
        start = haystack.find(needle)
        if start < 0:
            continue
        if haystack.find(needle, start + 1) >= 0:
            return _AMBIGUOUS.format(how=how)
        return Located(start, start + len(excerpt), context[start:start + len(excerpt)])
    return EXCERPT_NOT_AT_TARGET


def _found_elsewhere(excerpt: str, here: tuple[int, str], targets: dict[tuple[int, str], list[str]]) -> str:
    """``; found at [ch NNN / target]`` for up to three other targets of the chunk that contain
    ``excerpt`` (research R4), or ``""``. A misplaced excerpt is the right fact in the wrong scene."""
    found = []
    for (chapter, target), contexts in sorted(targets.items()):
        if (chapter, target) == here:
            continue
        if any(locate_excerpt(context, excerpt) != EXCERPT_NOT_AT_TARGET for context in contexts):
            found.append(f"[ch {chapter:03d} / {target}]")
    return f"; found at {', '.join(found[:_FOUND_AT_LIMIT])}" if found else ""


def _check_support(
    note: Note, lines: Sequence[str | None], targets: dict[tuple[int, str], list[str]],
    aliases: dict[str, str] | None,
) -> tuple[tuple[SupportRef, ...], str | None]:
    """Provenance only (spec 060): every excerpt must be located at a cited target. Whether the
    excerpt means what the note says is not decided here; that is the reviewer's question."""
    citation = cites(note.text)
    cited = {(chapter, target) for _, chapter, target in citation}
    default_target = " ".join(dict.fromkeys(bracket for bracket, _, _ in citation))
    prose = _note_assertions(note)
    if not re.search(r"\w", prose):
        return (), _support_problem(note.text, default_target, "no material assertion")
    if not lines:
        return (), _support_problem(prose, default_target, _MISSING_SUPPORT)
    refs = []
    for line in lines:
        try:
            ref = json.loads(line) if line is not None else None
        except (ValueError, RecursionError):
            ref = None
        if (
            not isinstance(ref, dict)
            or not {"assertion", "chapter", "target", "excerpt"} <= ref.keys()
            or ref.keys() - {"assertion", "chapter", "target", "excerpt", "offset"}
            or type(ref["chapter"]) is not int
            or any(not isinstance(ref[key], str) or not ref[key].strip()
                   for key in ("assertion", "target", "excerpt"))
            or not re.search(r"\w", ref["assertion"])
            or ("offset" in ref and (type(ref["offset"]) is not int or ref["offset"] < 0))
        ):
            return (), _support_problem(prose, default_target, _INVALID_SUPPORT)
        assertion, chapter, target, excerpt = (ref[key] for key in ("assertion", "chapter", "target", "excerpt"))
        if (chapter, target) not in cited:
            return (), _support_problem(prose, default_target, "support attachment does not name a cited target")
        anchor = f"[ch {chapter:03d} / {target}]"
        contexts = targets.get((chapter, target), [])
        if len(contexts) != 1:
            return (), _support_problem(prose, anchor, "cited target is ambiguous")
        located = locate_excerpt(contexts[0], excerpt, ref.get("offset"))
        if isinstance(located, str):
            if located == EXCERPT_NOT_AT_TARGET:
                located += _found_elsewhere(excerpt, (chapter, target), targets)
            return (), _support_problem(prose, anchor, located)
        refs.append(SupportRef(assertion, chapter, target, located.excerpt, located.start))
    # With no known values, a status row asserts only the NPC's mention. Its
    # name (or an admitted alias) must occur in the quoted excerpt itself.
    if note.kind == "status_row" and prose == note.subject:
        canonical = (aliases or {}).get(prose.casefold(), prose)
        names = {prose, canonical, *(name for name, entity in (aliases or {}).items() if entity == canonical)}
        if not all(any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", ref.excerpt, re.I)
                       for name in names) for ref in refs):
            return (), _support_problem(prose, default_target, "the excerpt does not mention this NPC")
    return tuple(refs), None


def check_chunk(
    raw: str, chunk: Sequence[Chapter], label: str | None = None, *, require_support: bool = True,
    aliases: dict[str, str] | None = None,
) -> CheckedChunk:
    """Check one extraction output against its chunk's chapters: keep what passes, drop what does not.

    A heading of ``schema.STATE_MAP_SECTIONS`` absent from ``raw`` is listed in ``missing``; present
    but empty (or ``- (none)``) is a legitimate empty answer.

    Order of checks, first failure wins: nested bullet, citation (uncited / invalid / outside the
    chunk), quoted span, then the tag or row format of the section, then the support lines (spec 060:
    provenance only; every excerpt must be located at its cited target, and what it means is not
    decided here). A drop keeps the note's text and the reason, so nothing disappears without a record. Historical fixture parsing can omit
    the support gate with ``require_support=False``, producing a result with no support revision.
    """
    label = label or npc_chunked.chunk_range(chunk)
    allowed: dict[int, set[str]] = {}
    targets: dict[tuple[int, str], list[str]] = {}
    for chapter in chunk:
        allowed.setdefault(chapter.number, set()).update(chapter.targets)
        for target in chapter.targets:
            context = target_text(chapter, target)
            if context:
                contexts = targets.setdefault((chapter.number, target), [])
                if context not in contexts:
                    contexts.append(context)
    hay = npc_chunked.chunk_text(chunk)
    secs = _note_sections(raw)
    res = CheckedChunk(label, support_revision=SUPPORT_REVISION if require_support else None,
                       check_revision=CHECK_REVISION if require_support else None)
    for heading, blocks in secs.items():
        if heading in _KIND_OF:
            continue
        for first, lines in blocks:
            for number, line in enumerate(lines, first):
                if _SUPPORT_LINE_RE.fullmatch(line):
                    res.drops.append(Drop(label, "attachment", f"{UNSUPPORTED_CLAIM} orphan support attachment",
                                          f"@support on line {number + 1}"))

    for heading in schema.STATE_MAP_SECTIONS:
        kind = _KIND_OF[heading]
        # A missing heading is a backend response failure. An empty body is valid.
        blocks = secs.get(heading)
        if not blocks:
            res.missing.append(heading)
            continue
        candidates = []
        attachments = {}
        for first, lines in blocks:
            body, found, orphans = _attachment_lines(lines, first)
            attachments.update(found)
            candidates.extend(npc_check.bullets(body, first))
            for orphan in orphans:
                res.drops.append(Drop(label, "attachment", f"{UNSUPPORTED_CLAIM} orphan support attachment", orphan))
        for b in candidates:
            text = b.text

            def drop(reason: str) -> None:
                res.drops.append(Drop(label, kind, reason, text))

            if b.indent:
                drop(NESTED_BULLET)
                continue
            if _NONE_RE.fullmatch(text):
                continue
            text = citation_to_end(text)
            why = cite_problem(text, allowed)
            if why:
                drop(why)
                continue
            span = bad_span(text, hay)
            if span:
                drop(f"{SPAN_NOT_FOUND} {span}")
                continue
            fc = first_chapter(text)
            if kind == "thread":
                m = _THREAD_TAG_RE.match(text)
                if not m:
                    drop(MISSING_THREAD_TAG)
                    continue
                s = _SUBJECT_RE.match(text)
                note = Note(kind, text, fc, label, tag=m.group(1), subject=s.group(1).strip() if s else None)
            elif kind == "world":
                m = _WORLD_TAG_RE.match(text)
                if not m:
                    drop(MISSING_WORLD_TAG)
                    continue
                s = _SUBJECT_RE.match(text)
                note = Note(kind, text, fc, label, tag=m.group(1), subject=s.group(1).strip() if s else None)
            elif kind == "status_row":
                m = _ROW_RE.match(text)
                if not m or m.group(2) not in schema.STATUSES:
                    drop(MALFORMED_ROW)
                    continue
                note = Note(
                    kind, text, fc, label, subject=m.group(1).strip(), status=m.group(2),
                    location=m.group(3) or "—", disposition=m.group(4) or "—", cite=_normalise_cite(m.group(5)),
                )
            elif kind == "party":
                m = _PARTY_SUBJECT_RE.match(text)
                if not m:
                    drop(MISSING_PARTY_SUBJECT)
                    continue
                subject, tag, level = m.group(2).strip(), m.group(1), None
                inner = _INNER_LEVEL_RE.match(subject)
                if inner and tag is None:
                    tag, subject = inner.group(1), inner.group(2).strip()
                if tag == schema.LEVEL_TAG:
                    v = _LEVEL_VALUE_RE.match(text)
                    if not v or (require_support and schema.STATE_CITE_RE.sub("", text[v.end():]).strip()):
                        drop(MALFORMED_LEVEL_ROW)
                        continue
                    level = int(v.group(1))
                    if not any(level_stated(context, level) for _, chapter, target in cites(text)
                               for context in targets.get((chapter, target), [])):
                        drop(LEVEL_NOT_IN_CITED_TEXT)
                        continue
                note = Note(kind, text, fc, label, tag=tag, subject=subject, level=level)
            else:
                note = Note(kind, text, fc, label)
            if require_support:
                support, why = _check_support(note, attachments.get(b.line, ()), targets, aliases)
                if why:
                    drop(why)
                    continue
                note = replace(note, support=support)
            res.notes.append(note)
    return res


def cache_key(*, system: str, user: str, backend: str, model: str | None, max_tokens: int, chunk_chars: int,
              audience: str = "gm", filtered_payload_digest: str | None = None,
              authority_policy_version: int | None = None, authority_records_digest: str | None = None,
              source_digest: str | None = None, selection_membership_digest: str | None = None,
              support_revision: int | None = SUPPORT_REVISION, system_digest: str | None = None,
              aliases_digest: str | None = None) -> str:
    """Hash of everything that decides a chunk's extraction (research R5): the prompts (the user
    prompt holds the chapter texts and the outline), backend, model, ``max_tokens`` and ``chunk_chars``."""
    sha = lambda t: hashlib.sha256(t.encode("utf-8")).hexdigest()  # noqa: E731
    payload = {
        "system_sha": system_digest if system_digest is not None else sha(system), "user_sha": sha(user), "backend": backend, "model": model,
        "max_tokens": max_tokens, "chunk_chars": chunk_chars,
        "audience": audience, "filtered_payload_digest": filtered_payload_digest,
        "authority_policy_version": authority_policy_version,
        "authority_records_digest": authority_records_digest, "source_digest": source_digest,
        "selection_membership_digest": selection_membership_digest,
    }
    if support_revision is not None:
        payload["support_revision"] = support_revision
        payload["aliases_digest"] = aliases_digest
    if audience == "gm":
        # The GM prompt carries all chapter input. Range-wide authority and corpus
        # revisions are still checked for the run as a whole.
        for name in ("filtered_payload_digest", "authority_policy_version",
                     "authority_records_digest", "source_digest", "selection_membership_digest"):
            payload[name] = None
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


# ── Routing (research R8) ───────────────────────────────────────────────────


def stitched(results: Sequence[CheckedChunk], kind: str, tag: str | None = None) -> list[str]:
    """The kept notes of ``kind`` (optionally one ``tag``) from every chunk: exact duplicates removed,
    stably sorted by the chapter of the first citation. Nothing is merged, reworded or reordered beyond that."""
    seen: set[str] = set()
    keyed: list[tuple[int, str]] = []
    for r in results:
        for n in r.notes:
            if n.kind != kind or (tag and not n.text.startswith(f"- [{tag}]")) or n.text in seen:
                continue
            seen.add(n.text)
            keyed.append((n.first_chapter, n.text))
    return [t for _, t in sorted(keyed, key=lambda kt: kt[0])]


def thread_ledger(results: Sequence[CheckedChunk]) -> list[str]:
    """Every thread note (opened, advanced, resolved, abandoned), in chapter order."""
    return stitched(results, "thread")


# ── Drops report ────────────────────────────────────────────────────────────


def outliers_of(drop_counts: Sequence[tuple[str, int]]) -> list[str]:
    """The labels of ``(label, drops)`` pairs above 3x the median and at least 20: a possible runaway call."""
    if not drop_counts:
        return []
    median = statistics.median(n for _, n in drop_counts)
    return [label for label, n in drop_counts if n > OUTLIER_FACTOR * median and n >= OUTLIER_FLOOR]


def outlier_chunks(results: Sequence[CheckedChunk]) -> list[str]:
    """Chunks whose drop count is above 3x the run's median and at least 20: a possible runaway call."""
    return outliers_of([(r.chunk, len(r.drops)) for r in results])


def render_drops_md(results: Sequence[CheckedChunk], incomplete: Sequence[tuple[str, Sequence[str]]] = (),
                    *, gaps: dict[str, list[str]] | None = None,
                    citation_failures: dict[str, str] | None = None,
                    nothing_kept: Sequence[CheckedChunk] = ()) -> str:
    """``drops.md``: counts per chunk and per reason, outliers flagged, then every drop with its text.

    ``incomplete`` is ``(chunk, missing headings)`` for each chunk that failed for want of a section;
    those chunks have no notes, so they would otherwise not appear here at all (#515)."""
    out_set = set(outlier_chunks(results))
    median = statistics.median(len(r.drops) for r in results) if results else 0
    total = sum(len(r.drops) for r in results)
    kept = sum(len(r.notes) for r in results)
    lines = [
        "# Extraction drops", "",
        f"{total} notes dropped across {len(results)} chunks ({kept} kept). Every drop is listed with its reason.",
        "", "## Chunks", "", "| Chunk | Kept | Dropped | Support revision | |", "|---|---|---|---|---|",
    ]
    for r in results:
        flag = f"⚠ OUTLIER (more than {OUTLIER_FACTOR}x the median of {median:g}; possible runaway)" if r.chunk in out_set else ""
        revision = r.support_revision if r.support_revision is not None else "legacy"
        lines.append(f"| {r.chunk} | {len(r.notes)} | {len(r.drops)} | {revision} | {flag} |")
    by_reason: dict[str, int] = {}
    for r in results:
        for k, n in r.counts()["reasons"].items():
            by_reason[k] = by_reason.get(k, 0) + n
    lines += ["", "## Dropped by reason", ""]
    lines += [f"- {k}: {n}" for k, n in sorted(by_reason.items())] or ["- (none)"]
    if incomplete:
        lines += ["", "## Incomplete chunks (failed: output missing outline sections; no notes kept)", ""]
        lines += [f"- {chunk}: missing {', '.join(missing)}" for chunk, missing in incomplete]
    if citation_failures:
        lines += ["", "## Incomplete chunks (citation coverage)", ""]
        lines += [f"- {chunk}: {error}" for chunk, error in citation_failures.items()]
    if nothing_kept:
        lines += ["", "## Failed chunks (nothing could be kept)", ""]
        for chunk in nothing_kept:
            lines.append(f"- {chunk.chunk}: {chunk.nothing_kept()}")
            lines.extend(f"  - [{drop.kind}] {drop.reason}: {drop.text.replace(chr(10), ' // ')}"
                         for drop in chunk.drops if drop.kind != "attachment")
    if gaps is not None:
        lines += ["", "## Coverage gaps", ""]
        lines += [f"- {chunk}: {', '.join(found)}" for chunk, found in gaps.items()] or ["- (none)"]
        empty_concluded = [r.chunk for r in results if not r.kept("concluded")]
        if empty_concluded:
            lines += ["", "Concluded empty (allowed): " + ", ".join(empty_concluded)]
    for r in results:
        if not r.drops:
            continue
        lines += ["", f"## Chunk {r.chunk} — {len(r.drops)} dropped" + ("  ⚠ OUTLIER" if r.chunk in out_set else "")]
        lines += [f"- [{d.kind}] {d.reason}: {d.text.replace(chr(10), ' // ')}" for d in r.drops]
    return "\n".join(lines) + "\n"


# ── Reading the notes back ──────────────────────────────────────────────────


class NotesIncomplete(ValueError):
    """The extraction did not finish: a chunk is failed, pending or no longer matches its cache key."""


def chunk_stem(index: int, chapters: str) -> str:
    return f"chunk{index:02d}.{chapters}"


def load_checked(range_dir: Path, *, audience: str = "gm") -> tuple[dict, list[CheckedChunk]]:
    """``(manifest, [CheckedChunk])`` for a finished extraction, in chunk order.

    Raises ``NotesIncomplete`` naming every chunk that has no checked result matching the manifest.
    """
    nd = freshness.notes_dir(range_dir, audience)
    manifest = json.loads((nd / freshness.NOTES_MANIFEST).read_text(encoding="utf-8"))
    results: list[CheckedChunk] = []
    missing: list[str] = []
    retired: list[str] = []
    for c in manifest.get("chunks", []):
        p = nd / f"{chunk_stem(c['index'], c['chapters'])}.checked.json"
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            missing.append(c["chapters"])
            continue
        if data.get("cache_key") != c.get("cache_key") or data.get("support_revision") != c.get("support_revision"):
            missing.append(c["chapters"])
            continue
        try:
            checked = CheckedChunk.from_dict(data)
        except (KeyError, TypeError, ValueError):
            missing.append(c["chapters"])
            continue
        if checked.support_revision is not None and any(not note.support for note in checked.notes):
            missing.append(c["chapters"])
            continue
        if checked.support_revision is not None and checked.check_revision != CHECK_REVISION:
            retired.append(c["chapters"])  # a legacy chunk (no support_revision) has no check revision
            continue
        results.append(checked)
    if retired:
        rng = manifest.get("range") or {}
        since, until = rng.get("since", "N"), rng.get("until", "M")
        raise NotesIncomplete(
            f"chunk(s) {', '.join(retired)} were checked under rules that have been retired "
            f"(check_revision is not {CHECK_REVISION}); re-check them with no model call: "
            f"summary_native extract --since {since} --until {until} --dump-only"
        )
    if missing or not manifest.get("complete"):
        raise NotesIncomplete(
            "the extraction is incomplete" + (f" (no checked notes for chunk(s) {', '.join(missing)})" if missing else "")
        )
    return manifest, results
