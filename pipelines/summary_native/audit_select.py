"""The deterministic half of the tracking audit (spec 033 US6, FR-026). No model call.

``audit`` makes the one model call per item; every decision about what the model may be shown and
what its answer is worth is made here, by code (Principle II):

* :func:`load_items` numbers the ``- `` lines of the track files ``A1``, ``A2`` ...;
* :class:`ChapterIndex` ranks summary chapters by registry identities, phrases, and lexical
  evidence, and supplies up to ``n`` chapters for the item judge;
* :func:`check_verdict` accepts SUPPORTED only for a citation inside those candidates and a verbatim
  span from the cited chapter, and otherwise downgrades the answer to NOT FOUND (``unverified``) and
  says why;
* :func:`render_audit_md` renders the verdicts, which is campaign_state's Audit section.

Guarded by ``tests/test_summary_native_no_llm.py``.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from campaignlib.textproc import locate_quote
from pipelines.summary_native import notes, npc_check, npc_forms, schema

SUPPORTED = "SUPPORTED"
NOT_FOUND = "NOT FOUND"
#: A call failed after its retry: the item has no verdict yet (the next run judges only these).
NOT_JUDGED = "NOT JUDGED"

# NOT FOUND reasons (stable strings; they appear in audit.json, audit.md and tests).
NO_CANDIDATES = "no-candidates"
NOT_SHOWN = "not-shown"
UNVERIFIED = "unverified"

#: A word shorter than this is never a distinctive token.
MIN_TOKEN_LETTERS = 4
#: A SUPPORTED span shorter than this (marks stripped) is too short to be evidence.
MIN_SPAN_CHARS = 8

_WORD_RE = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
_SHOWN_RE = re.compile(r"^\W*(NOT\s+SHOWN|SHOWN)\b", re.I)
_CITE_LINE_RE = re.compile(r"^\W*CITE\s*:", re.I)


# ── Items ───────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Item:
    id: str  # A1, A2 ... numbered across the files in the order given
    file: str  # the track file's name
    text: str


def load_items(track_files: Iterable[Path | str]) -> list[Item]:
    """Every ``- `` line of every track file, numbered ``A1``.. across the files in order.

    Raises ``OSError`` for a file that cannot be read; the caller names it.
    """
    items: list[Item] = []
    for p in track_files:
        p = Path(p)
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith("- ") and line[2:].strip():
                items.append(Item(f"A{len(items) + 1}", p.name, line[2:].strip()))
    return items


# ── Candidate chapters ──────────────────────────────────────────────────────


def _whole(token: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(token)}(?!\w)", re.I)


def item_tokens(text: str, forms: Iterable[str], wordlist) -> list[str]:
    """The item's distinctive tokens, casefolded, in order of appearance.

    A registry form (``forms`` holds casefolded names and aliases) counts when it occurs in the item
    as whole words, unless it is a single generic word; every other word of four or more letters
    counts unless it is in ``wordlist`` (``npc_forms.load_wordlist``). Duplicates are kept once.
    """
    folded = text.casefold()
    found: list[tuple[int, str]] = []
    for form in forms:
        f = form.strip().casefold()
        if not f or f not in folded or npc_forms.is_generic_token(f, wordlist):
            continue
        m = _whole(f).search(folded)
        if m:
            found.append((m.start(), f))
    for m in _WORD_RE.finditer(text):
        w = m.group(0).casefold()
        if len(w) >= MIN_TOKEN_LETTERS and w not in wordlist:
            found.append((m.start(), w))
    out: list[str] = []
    for _, tok in sorted(found):
        if tok not in out:
            out.append(tok)
    return out


# Function words and tracking instructions carry little relevance by themselves.
_QUERY_STOP = frozenset("""
    about after again against also and are before being between both came come could did does
    down during each every find for from gave give had has have here how into its just keep
    know last like lost made make may meet might more most much must need next none now
    only onto other our out over party quest reach rest said same see shall she should some
    such take than that the their them then there these they this those through too under
    until upon use very want was were what when where which while who will with would you your
""".split())
_SCENE_TITLE = re.compile(r"^### \d{3}\.\d{2}\b")
_EVENT_FORMS = {
    "arrive": ("arrival", "arrivals", "arrives", "arrived", "arriving", "reach", "reaches", "reached", "reaching"),
    "attack": ("attacks", "attacked", "attacking"),
    "defeat": ("defeats", "defeated", "defeating"),
    "enter": ("entered", "entering", "enters", "entry"),
    "escape": ("escaped", "escapes", "escaping"),
    "rescue": ("rescued", "rescues", "rescuing"),
}
_EVENTS = {form: event for event, forms in _EVENT_FORMS.items() for form in (event, *forms)}
# Ignore apostrophes at the end of plural possessives and split hyphenated words into phrases.
_SEARCH_WORD_RE = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")


def _search_words(text: str) -> tuple[str, ...]:
    return tuple(
        term.replace("’", "'").removesuffix("'s")
        for term in _SEARCH_WORD_RE.findall(text.casefold())
    )


def _singular(term: str, wordlist) -> str:
    """Fold a regular plural when the singular is a known English word."""
    if term.endswith("s") and term[:-1] in wordlist:
        return term[:-1]
    return term


@dataclass
class _ChapterTerms:
    number: int
    passages: list[set[str]]
    counts: Counter[tuple[str, ...]]
    text: str
    headings: str
    scenes: list[tuple[str, ...]]


class ChapterIndex:
    """Index only the in-range summary text that can be supplied to the judge."""

    def __init__(self, chapters: Iterable[notes.Chapter], forms: Iterable[str], wordlist):
        self.forms = frozenset(forms)
        self.wordlist = wordlist
        self.aliases: dict[str, list[str]] = defaultdict(list)
        if isinstance(forms, Mapping):
            for form, canonical in forms.items():
                if not npc_forms.is_generic_token(form, wordlist):
                    self.aliases[canonical].append(form)
            self.owners = forms
        else:
            self.owners = {}
        self.chapters = []
        self.frequency: Counter[tuple[str, ...]] = Counter()
        for chapter in chapters:
            counts: Counter[tuple[str, ...]] = Counter()
            passages = []
            normalized_lines = []
            headings = []
            scenes = []
            for line in chapter.text.splitlines():
                raw_words = _search_words(line)
                if not raw_words:
                    continue
                normalized = " ".join(raw_words)
                normalized_lines.append(normalized)
                if line.startswith(("# ", "### ")):
                    headings.append(normalized)
                words = tuple(_singular(word, wordlist) for word in raw_words)
                if _SCENE_TITLE.match(line):
                    scenes.append(words)
                counts.update((word,) for word in words)
                counts.update(zip(words, words[1:]))
                passages.append(set(words))
            self.frequency.update(counts.keys())
            self.chapters.append(
                _ChapterTerms(chapter.number, passages, counts, "\n".join(normalized_lines),
                              "\n".join(headings), scenes)
            )

    def rank(self, item: str, *, preferred: Iterable[int] = ()) -> list[tuple[int, float]]:
        """Rank scene evidence first, then admit one relevant chapter from the preferred set."""
        # Module milestone numbers are claim text. They do not select campaign chapters.
        raw_words = _search_words(item)
        words = tuple(_singular(word, self.wordlist) for word in raw_words)
        terms = {word for word in words if len(word) >= MIN_TOKEN_LETTERS and word not in _QUERY_STOP}
        # Keep adjacent content phrases even if their words are all in the dictionary.
        phrases = {(a, b) for a, b in zip(words, words[1:]) if a in terms and b in terms}
        anchors = {word for word in terms if word not in self.wordlist}
        query = {(word,) for word in terms} | phrases
        weights = {
            key: (2 if len(key) > 1 else 1) * self._rarity(self.frequency[key])
            for key in query if self.frequency[key]
        }
        # An explicit name and its aliases contribute one entity signal. Use the best alias
        # count so a chapter does not get extra credit merely for alternating spellings.
        name_groups = {
            self.owners.get(form, form): self.aliases.get(self.owners.get(form), [form])
            for form in item_tokens(item, self.forms, self.wordlist)
            if form in self.forms
        }
        name_hits = []
        for aliases in name_groups.values():
            phrases_for_name = {" ".join(_search_words(alias)) for alias in aliases} - {""}
            patterns = [(phrase, _whole(phrase)) for phrase in sorted(phrases_for_name)]
            hits = [
                max((len(pattern.findall(ch.text)) for phrase, pattern in patterns if phrase in ch.text),
                    default=0)
                for ch in self.chapters
            ]
            if any(hits):
                title_hits = [
                    max((len(pattern.findall(ch.headings)) for phrase, pattern in patterns
                         if phrase in ch.headings), default=0)
                    for ch in self.chapters
                ]
                name_hits.append((hits, title_hits, self._rarity(sum(bool(hit) for hit in hits))))

        query_events = {_EVENTS[word] for word in words if word in _EVENTS}
        scores = {}
        scene_strength = {}
        preferred = set(preferred)
        for index, ch in enumerate(self.chapters):
            # Named scene/location headings indicate focus; stray references in the body
            # are weaker even when they recur in a chapter's recap and evidence bullets.
            names = sum(
                weight * (self._strength(hits[index])
                          + (7 * self._strength(title_hits[index]) if title_hits[index] else 0))
                for hits, title_hits, weight in name_hits if hits[index]
            )
            together = max((len(terms & passage) for passage in ch.passages), default=0)
            scene_rank = 0
            for scene in ch.scenes:
                scene_events = {_EVENTS[word] for word in scene if word in _EVENTS}
                if query_events & scene_events and any(word in terms and word not in _EVENTS for word in scene):
                    scene_rank = 2
                    break
                if not query_events and phrases.intersection(zip(scene, scene[1:])):
                    scene_rank = 1
            if not (scene_rank or names or any(ch.counts[word,] for word in anchors)
                    or any(ch.counts[phrase] for phrase in phrases) or together >= 2):
                continue
            score = names + sum(weight * self._strength(ch.counts[key])
                                for key, weight in sorted(weights.items()) if ch.counts[key])
            score += max(0, together - 1)
            scores[ch.number] = score
            scene_strength[ch.number] = scene_rank
        ranked = sorted(scores, key=lambda number: (-scene_strength[number], -scores[number], number))
        updated = next((number for number in ranked if number in preferred), None)
        if updated is not None:
            ranked.remove(updated)
            first_in_tier = next(
                (i for i, number in enumerate(ranked) if scene_strength[number] <= scene_strength[updated]),
                len(ranked),
            )
            ranked.insert(first_in_tier, updated)
        return [(number, scores[number]) for number in ranked]

    def _rarity(self, frequency: int) -> float:
        return 1 + math.log((1 + len(self.chapters)) / (1 + frequency))

    @staticmethod
    def _strength(count: int) -> float:
        return 1 + math.log(min(count, 12))

    def candidates(self, item: str, n: int = schema.DEFAULT_AUDIT_CANDIDATES, *,
                   preferred: Iterable[int] = ()) -> list[int]:
        """The requested number of best matches, in chapter order for the judge."""
        return sorted(number for number, _ in self.rank(item, preferred=preferred)[:max(n, 0)])


def candidate_chapters(
    item: str, chapters: Iterable[notes.Chapter], forms: Iterable[str], wordlist, n: int = schema.DEFAULT_AUDIT_CANDIDATES
) -> list[int]:
    """Convenience wrapper for selecting candidates for a single item."""
    return ChapterIndex(chapters, forms, wordlist).candidates(item, n)


# ── Verdicts ────────────────────────────────────────────────────────────────


@dataclass
class Verdict:
    verdict: str  # SUPPORTED | NOT FOUND | NOT JUDGED
    reason: str | None = None  # NOT FOUND only: no-candidates | not-shown | unverified
    citation: str | None = None  # SUPPORTED: "[ch NNN / target]"
    span: str | None = None  # SUPPORTED: verbatim, marks stripped
    #: unverified: why code did not accept the model's SHOWN (or its unreadable answer)
    detail: str | None = None
    #: not-shown / unverified: what the model said the evidence does show, kept only where its
    #: citations resolve inside the candidates and its quotations are verbatim
    partial: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d: dict = {"verdict": self.verdict}
        for k in ("reason", "citation", "span", "detail"):
            if getattr(self, k) is not None:
                d[k] = getattr(self, k)
        if self.partial:
            d["partial"] = list(self.partial)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Verdict":
        return cls(
            d.get("verdict", NOT_JUDGED), d.get("reason"), d.get("citation"), d.get("span"),
            d.get("detail"), list(d.get("partial") or []),
        )


def no_candidates() -> Verdict:
    return Verdict(NOT_FOUND, NO_CANDIDATES)


def _allowed(candidates: Mapping[int, object]) -> dict[int, set[str]]:
    return {n: set(ch.targets) for n, ch in candidates.items()}


def _partial(rest: str, candidates: Mapping[int, object]) -> list[str]:
    """The claims in the model's NOT SHOWN remark that code can stand behind: each ends in a
    citation inside the candidates, and any quotation in it is verbatim in the cited chapter."""
    allowed = _allowed(candidates)
    out = []
    for claim in notes.claims_of(rest):
        claim = " ".join(claim.split()).lstrip("-*• ").strip()
        if not claim or notes.cite_problem(claim, allowed):
            continue
        chapters = {ch for _, ch, _ in notes.cites(claim)}
        if any(notes.bad_span(claim, candidates[c].text) for c in chapters):
            continue
        out.append(claim)
    return out[:3]


def check_verdict(answer: str, candidates: Mapping[int, object]) -> Verdict:
    """The verdict for a judge's answer; ``candidates`` maps each candidate chapter number to its
    ``notes.Chapter``.

    The first line is SHOWN or NOT SHOWN. SHOWN is accepted (SUPPORTED) only when a ``CITE:`` line
    gives a citation that resolves to a scene or section of a candidate chapter and a quoted span
    of at least ``MIN_SPAN_CHARS`` characters that is verbatim in that chapter. When the span is
    verbatim in a cited candidate chapter but the cited scene or section does not exist there, code
    cites the scene or section that holds the span (:func:`section_of`) and ``detail`` records the
    correction. When the whole span is not verbatim but it contains line breaks (``\n``), its
    longest piece is tried instead, and ``detail`` says the span was narrowed. Anything else is
    NOT FOUND (``unverified``) and ``detail`` says which check failed. NOT SHOWN is NOT FOUND
    (``not-shown``). An answer that starts with neither word claims nothing checkable and is
    ``unverified``.
    """
    lines = [ln for ln in (answer or "").splitlines() if ln.strip()]
    m = _SHOWN_RE.match(lines[0]) if lines else None
    if not m:
        return Verdict(NOT_FOUND, UNVERIFIED, detail="the answer did not begin with SHOWN or NOT SHOWN")
    rest = "\n".join(lines[1:])
    if re.sub(r"\s+", " ", m.group(1)).upper() == "NOT SHOWN":
        return Verdict(NOT_FOUND, NOT_SHOWN, partial=_partial(rest, candidates))

    def reject(why: str) -> Verdict:
        return Verdict(NOT_FOUND, UNVERIFIED, detail=why, partial=_partial(rest, candidates))

    cite_line = next((ln for ln in lines[1:] if _CITE_LINE_RE.match(ln)), None)
    if cite_line is None:
        return reject("SHOWN without a CITE line")
    found = notes.cites(cite_line)
    if not found:
        return reject("SHOWN without a citation")
    allowed = _allowed(candidates)
    for bracket, ch, tgt in found:
        if ch < 0:
            return reject(f"the citation {bracket} is not well formed")
        if ch not in candidates:
            return reject(f"the citation {bracket} is outside the candidate chapters "
                          f"({', '.join(f'{n:03d}' for n in sorted(candidates))})")
    spans = npc_check.SPAN_RE.findall(cite_line)
    if not spans:
        return reject("SHOWN without a quoted span")
    span = npc_check.strip_quote_marks(spans[0])
    if len(span) < MIN_SPAN_CHARS:
        return reject(f"the span {spans[0]} is too short to be evidence")
    # GM ruling 2026-10-08: a judge often quotes an entry as "Heading\nParagraph", gluing the
    # heading onto its body with a newline. When the whole span is not verbatim, its longest
    # newline-separated piece is tried, and only that piece is ever recorded as the span.
    tries = [(span, None)]
    pieces = [p.strip() for p in _SPAN_BREAK_RE.split(span)]
    longest = max(pieces, key=len)
    if len(pieces) > 1 and len(longest) >= MIN_SPAN_CHARS:
        tries.append((longest, "span narrowed to its longest verbatim piece (the judge joined lines with a newline)"))
    unresolved = None
    for candidate, narrowed in tries:
        for bracket, ch, tgt in found:
            if npc_check._contains(candidates[ch].text, candidate) is None:
                continue
            if tgt in allowed[ch] and not ("." in tgt and int(tgt[:3]) != ch):
                return Verdict(SUPPORTED, citation=bracket, span=candidate, detail=narrowed)
            # GM ruling 2026-10-07: the span is verbatim in a candidate chapter, but the cited
            # scene or section does not exist there. Code cites the section that holds the span.
            section = section_of(candidates[ch].text, candidate)
            if section is not None:
                why = "; ".join(w for w in (f"citation corrected from {bracket}", narrowed) if w)
                return Verdict(SUPPORTED, citation=f"[ch {ch:03d} / {section}]", span=candidate, detail=why)
            unresolved = bracket
    if unresolved:
        return reject(f"the citation {unresolved} does not resolve to a scene or section of its chapter")
    return reject(f"the span {spans[0]} is not verbatim in the cited chapter")


def section_of(text: str, span: str) -> str | None:
    """The citation target (scene id or section key) whose heading most closely precedes the first
    occurrence of ``span`` in ``text``, or None when the span is not found or precedes every heading.
    Quote marks are folded one-for-one, so offsets in the folded text are offsets in ``text``."""
    at = locate_quote(span, text)
    if at is None:
        at = locate_quote(npc_check.fold_typography(span), npc_check.fold_typography(text))
    if at is None:
        return None
    best = None
    for m in _TARGET_HEADING_RE.finditer(text[:at]):
        # A scene heading names its scene; a ## heading names its section, or nothing (## Scenes),
        # so a span under an uncitable ## heading never inherits the scene or section before it.
        best = m.group(1) or schema.SECTION_TARGETS.get(m.group(2))
    return best


#: A line break inside a quoted span: the two-character escape ``\n`` or a real newline.
_SPAN_BREAK_RE = re.compile(r"\\n|\n")

_TARGET_HEADING_RE = re.compile(r"^(?:### (\d{3}\.\d{2})\b|##(?!#)\s+(.+?)\s*$)", re.M)


# ── Rendering ───────────────────────────────────────────────────────────────

_REASON_TEXT = {
    NO_CANDIDATES: "no candidate chapters",
    NOT_SHOWN: "the candidate chapters do not show it",
    UNVERIFIED: "unverified",
}


def counts_of(verdicts: Sequence[Mapping]) -> dict[str, int]:
    """``items``, ``supported``, ``not_found`` (with its three reasons) and ``not_judged``."""
    by = lambda pred: sum(1 for v in verdicts if pred(v))  # noqa: E731
    return {
        "items": len(verdicts),
        "supported": by(lambda v: v["verdict"] == SUPPORTED),
        "not_found": by(lambda v: v["verdict"] == NOT_FOUND),
        "no_candidates": by(lambda v: v.get("reason") == NO_CANDIDATES),
        "not_shown": by(lambda v: v.get("reason") == NOT_SHOWN),
        "unverified": by(lambda v: v.get("reason") == UNVERIFIED),
        "not_judged": by(lambda v: v["verdict"] == NOT_JUDGED),
    }


def summary_line(c: Mapping[str, int]) -> str:
    """``audit: 443 items — 171 SUPPORTED, 249 NOT FOUND (31 no candidates, 18 unverified)``."""
    tail = f", {c['not_judged']} NOT JUDGED" if c.get("not_judged") else ""
    return (
        f"audit: {c['items']} items — {c['supported']} SUPPORTED, {c['not_found']} NOT FOUND "
        f"({c['no_candidates']} no candidates, {c['unverified']} unverified){tail}"
    )


def render_audit_md(data: Mapping) -> str:
    """campaign_state's ``## Audit: Tracking Claims`` body, from ``audit.json``'s content.

    One ``###`` group per track file in the order the items were numbered; a SUPPORTED item lists its
    citation and span; a NOT FOUND item lists the reason (``unverified`` says which check failed) and
    any partial evidence the code could verify; a NOT JUDGED item says its call failed.
    """
    verdicts = list(data.get("verdicts") or [])
    out = [summary_line(data.get("counts") or counts_of(verdicts)), ""]
    cur = None
    for v in verdicts:
        if v.get("file") != cur:
            cur = v.get("file")
            out += [f"### {cur}", ""]
        head = f'- [{v["id"]}] "{v["text"]}" — '
        if v["verdict"] == SUPPORTED:
            out += [head + f"`{SUPPORTED}`", f'  - {v["citation"]} "{v["span"]}"']
            if v.get("detail"):
                out.append(f"  - {v['detail']}")
        elif v["verdict"] == NOT_JUDGED:
            out.append(head + f"`{NOT_JUDGED}` (the model call failed; run `summary_native audit` again)")
        else:
            reason = v.get("reason")
            out.append(head + f"`{NOT_FOUND}` ({_REASON_TEXT.get(reason, reason)})")
            checked = v.get("candidates")
            if checked:
                chapters = ", ".join(f"{n:03d}" for n in checked)
                window = data.get("range")
                if window and checked == list(range(window["since"], window["until"] + 1)):
                    coverage = "full audit range"
                else:
                    coverage = "limited candidate set"
                out.append(f"  - Checked chapters ({coverage}): {chapters}")
            elif checked == [] or reason == NO_CANDIDATES:
                out.append("  - Checked chapters: none")
            if v.get("detail"):
                out.append(f"  - not accepted: {v['detail']}")
            out += [f"  - partial: {p}" for p in v.get("partial") or []]
    return "\n".join(out).rstrip() + "\n"
