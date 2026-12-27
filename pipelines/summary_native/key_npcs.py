"""world_state's Key NPCs, rendered from the published NPC dossiers (spec 033 US3, FR-016..FR-018b). No model call.

The published dossier (``docs/npcs/<slug>.md``, spec 032) is the one authority for an NPC: it was
verified by ``npc-verify`` and published by the GM. world_state renders from it instead of
re-deriving it, so an NPC is fixed once, in its dossier.

    code selects   the NPCs (031's recent/recurring rules over the global NPCs, never a model)
    code reads     ONLY ``## Identity`` and ``## Last Observed State`` of each (``published_view``)
    model writes   one line per published NPC (the one call lives in ``synth``)
    code checks    exactly one line per NPC, citations from that NPC's dossier, quotations verbatim,
                   and substitutes the dossier's own first sentence for a line that fails

An NPC with no published, verification-passing dossier refuses the build by default, naming each NPC
and why. ``--fallback-npc-lines`` (per run, never config) writes a line built by code alone instead.

The reader below keeps the two named sections and discards every other line as it scans, so nothing
else the file holds can reach a prompt or an output. Guarded by ``tests/test_summary_native_no_llm.py``.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from campaignlib.registry import load_registry
from pipelines.summary_native import notes, npc_check, npc_compose, npc_publish, npc_slug, schema, select, state_sections
from pipelines.summary_native.delta import npc_baseline

#: The only two sections ever read. Anything else in a dossier is discarded unread.
TAKE: tuple[str, str] = ("## Identity", "## Last Observed State")
#: Ends a code-built line, and tells the reader the NPC has no dossier behind it.
FALLBACK_MARK = schema.KEY_NPC_FALLBACK_MARK
POINTER = "→ docs/npcs/{slug}.md"
#: Fewest words a line may be given, however many NPCs share the section budget.
MIN_LINE_WORDS = 15
#: Key NPCs body when the selection rules pick nobody.
NO_NPCS_SELECTED = "_(no global NPC met the selection rules)_"

_PUBLISHED_RE = re.compile(
    r"\A<!-- published by summary_native npc-publish \| source: summary_native \| npc: (?P<npc>.+?) "
    r"\| range: (?P<range>ch\d{3}-\d{3}) .*?\| verify: (?P<verify>[a-z()]+)"
)
_ENTRY_CITE_RE = re.compile(r"(ch \d{3} / )entry\b")
_FAILURE_RE = re.compile(r"^- ([a-z][a-z-]*) \(", re.M)
_NPC_NOTE_RE = re.compile(r"^- \[NPC\] \*\*.+?\*\* — (.*)$", re.S)
_BLANK = {"", "—", "-"}


_SHA64_RE = re.compile(r"^[0-9a-f]{64}$")
_CHUNK_RANGE_RE = re.compile(r"^(\d+)-(\d+)$")
_UNCHANGED_SCOPE = "unchanged_through_added_sources"
_ADDED_MENTION_REASON = "checked notes name this NPC in the added chapters"


class NotPublished(Exception):
    """A file in ``docs/npcs/`` that is not a usable summary_native publication; the message says why."""


@dataclass(frozen=True)
class PublishedView:
    """What world_state may know of a published dossier: its name, header facts and two sections."""

    name: str
    slug: str
    range: str
    verify: str
    identity: str
    state: str

    @property
    def source(self) -> str:
        return f"{self.identity}\n{self.state}"


@dataclass(frozen=True)
class AttestationCheck:
    """Result of evaluating unchanged-attestation coverage for one NPC over touched added chapters."""

    status: str  # "covered" | "missing" | "stale_dossier" | "stale_summary" | "incomplete"
    attestation_ids: tuple[str, ...] = ()
    uncovered_chapters: tuple[int, ...] = ()
    stale_chapters: tuple[int, ...] = ()


@dataclass(frozen=True)
class KeyNpc:
    """One selected NPC. ``view`` is its usable published dossier, or ``None`` when it has none."""

    name: str
    stem: str
    slug: str
    reason: str
    last_seen: int = 0
    view: PublishedView | None = None
    missing: str | None = None  # why there is no usable dossier
    carried_from: str | None = None
    carried_attestations: tuple[str, ...] = ()
    published_sha: str | None = None


# ── Reading a published dossier ─────────────────────────────────────────────


def _norm(text: str) -> str:
    """A dossier cites an NPC's own entry as ``entry``; world_state calls that section ``npcs``."""
    return _ENTRY_CITE_RE.sub(r"\1npcs", text)


def _read_sections(
    path: Path, take: Sequence[str], reader=None,
) -> tuple["re.Match[str]", dict[str, str], str | None, str | None]:
    """``(header match, {heading: normalised body}, body_sha, header_sha)`` for ``take`` sections.

    One pass over the lines: a line is kept only while a ``take`` heading is current, so no other
    section is ever held, parsed or returned. Raises ``NotPublished`` for any other file.
    """
    text = reader(Path(path)).decode("utf-8") if reader is not None else Path(path).read_text(encoding="utf-8")
    m = _PUBLISHED_RE.match(text.split("\n", 1)[0])
    if m is None:
        raise NotPublished("not a summary_native publication")
    body_sha, header_sha = npc_publish.published_body_sha(text)
    kept: dict[str, list[str]] = {h: [] for h in take}
    current = None
    for line in text.splitlines()[1:]:
        if line.startswith("## "):
            current = line.rstrip() if line.rstrip() in kept else None
        elif current is not None:
            kept[current].append(line)
    return m, {h: _norm("\n".join(kept[h]).strip("\n")) for h in take}, body_sha, header_sha


def _read_published_view(path: Path, *, reader=None) -> tuple[PublishedView, str | None, str | None]:
    """``(PublishedView, body_sha, header_sha)`` in one pass without adding fields to ``PublishedView``."""
    m, got, body_sha, header_sha = _read_sections(path, TAKE, reader)
    ident, state = (got[h] for h in TAKE)
    if not state:
        raise NotPublished("no Last Observed State")
    view = PublishedView(m.group("npc"), Path(path).stem, m.group("range"), m.group("verify"), ident, state)
    return view, body_sha, header_sha


def published_view(path: Path, *, reader=None) -> PublishedView:
    """The view of one published dossier. Raises ``NotPublished`` for any other file.

    Reads only the ``TAKE`` sections (see :func:`_read_sections`).
    """
    view, _, _ = _read_published_view(path, reader=reader)
    return view


#: planning's NPC Dossiers read four sections: the two above plus the NPC's motives and relationships.
PLANNING_TAKE: tuple[str, str, str, str] = (
    "## Identity", "## Personality and Motivations", "## Last Observed State", "## Relationships")


@dataclass(frozen=True)
class PlanningView:
    """What planning may know of a published dossier: its name, header facts and four sections."""

    name: str
    slug: str
    range: str
    verify: str
    identity: str
    personality: str
    state: str
    relationships: str

    @property
    def source(self) -> str:
        """Everything the NPC's block may be written from, and every quotation checked against."""
        return "\n".join(s for s in (self.identity, self.personality, self.state, self.relationships) if s)


def planning_view(path: Path, *, reader=None) -> PlanningView:
    """The planning view of one published dossier. Raises ``NotPublished`` like :func:`published_view`.

    The same one-pass, held-heading-only reader, with ``PLANNING_TAKE`` as its take-set.
    """
    m, got, _, _ = _read_sections(path, PLANNING_TAKE, reader)
    ident, pers, state, rels = (got[h] for h in PLANNING_TAKE)
    if not state:
        raise NotPublished("no Last Observed State")
    return PlanningView(m.group("npc"), Path(path).stem, m.group("range"), m.group("verify"), ident, pers, state, rels)


def _range_numbers(rng: str) -> tuple[int, int]:
    match = re.fullmatch(r"ch(\d{3})-(\d{3})", rng)
    if match is None:
        raise ValueError(f"invalid chapter range: {rng}")
    return int(match[1]), int(match[2])


def _touched_chapters(
    name: str, after: int, until: int, results: Sequence[notes.CheckedChunk], forms: dict[str, str],
) -> set[int]:
    """Added chapter numbers (``after < chapter <= until``) in which any checked note names this NPC.

    Match whole registry names/aliases only, casefolded as in the status table. Similar spellings
    and ambiguous registry forms are never inferred. Inspect every citation, not just the first.
    """
    canon = forms.get(name.casefold(), name).casefold()
    aliases = {f for f, n in forms.items() if n.casefold() == canon} | {canon}
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(f) for f in sorted(aliases, key=len, reverse=True)) + r")(?!\w)")
    touched: set[int] = set()
    for chunk in results:
        for note in chunk.notes:
            added = {chapter for _, chapter, _ in notes.cites(note.text) if after < chapter <= until}
            if not added:
                continue
            subject = note.subject or ""
            if forms.get(subject.casefold(), subject).casefold() == canon or pattern.search(note.text.casefold()):
                touched.update(added)
    return touched


def _touched(name: str, after: int, until: int, results: Sequence[notes.CheckedChunk], forms: dict[str, str]) -> bool:
    """Any checked note citing new chapters that names this NPC, including prose mentions."""
    return bool(_touched_chapters(name, after, until, results, forms))


def _covers_prior_window(
    since: int,
    previous_since: int,
    results: Sequence[notes.CheckedChunk],
    chapter_sources: dict[int, tuple[str, str]] | None,
) -> bool:
    """True iff ``results`` non-vacuously covers every summary chapter in ``[since, previous_since)``."""
    if previous_since <= since:
        return False
    covered: set[int] = set()
    for chunk in results:
        m = _CHUNK_RANGE_RE.fullmatch(chunk.chunk.strip())
        if m is None:
            continue
        lo, hi = int(m[1]), int(m[2])
        if lo <= hi:
            covered.update(range(lo, hi + 1))
    if chapter_sources is not None:
        expected = {ch for ch in chapter_sources if since <= ch < previous_since}
        return bool(expected) and expected <= covered
    expected = set(range(since, previous_since))
    return bool(expected) and expected <= covered


def _load_npc_attestations(
    campaign: Path,
    slug: str,
    name: str,
    forms: dict[str, str],
    *,
    reader=None,
    attestation_paths: Sequence[Path] | None = None,
) -> list[dict]:
    """Load attestation JSON records belonging to ``slug``/``name``, failing closed on bad JSON.

    When ``reader`` is provided (restricted-audience snapshot), raw filesystem access under
    ``ATTESTATIONS_REL`` is never performed; only explicitly passed ``attestation_paths`` are read.
    """
    if reader is not None:
        if not attestation_paths:
            return []
        paths = sorted(Path(p) for p in attestation_paths)
    elif attestation_paths is not None:
        paths = sorted(Path(p) for p in attestation_paths)
    else:
        att_dir = Path(campaign) / npc_baseline.ATTESTATIONS_REL
        if not att_dir.is_dir():
            return []
        paths = sorted(att_dir.glob("*.json"))

    canon = forms.get(name.casefold(), name).casefold()
    matched: list[dict] = []
    for p in paths:
        try:
            raw = reader(p).decode("utf-8") if reader is not None else p.read_text(encoding="utf-8")
            rec = json.loads(raw)
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if not isinstance(rec, dict):
            continue
        rec_slug = rec.get("slug")
        rec_subject = rec.get("subject")
        subject_canon = (
            forms.get(rec_subject.casefold(), rec_subject).casefold()
            if isinstance(rec_subject, str) and rec_subject.strip()
            else ""
        )
        if (isinstance(rec_slug, str) and rec_slug == slug) or (subject_canon and subject_canon == canon):
            matched.append(rec)
    return matched


def _norm_rel_path(path: str) -> str:
    """Normalize a campaign-relative POSIX path for stale-summary diagnostics."""
    norm = Path(path.replace("\\", "/")).as_posix()
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def _valid_attestation_record(rec: dict) -> bool:
    """Minimum structural validity for an unchanged-attestation record."""
    if rec.get("scope") != _UNCHANGED_SCOPE:
        return False
    att_id = rec.get("id")
    reason = rec.get("reason")
    pub_sha = rec.get("publication_sha256")
    sources = rec.get("added_sources")
    return (
        isinstance(att_id, str) and bool(att_id.strip())
        and isinstance(reason, str) and bool(reason.strip())
        and isinstance(pub_sha, str) and bool(_SHA64_RE.fullmatch(pub_sha))
        and isinstance(sources, list)
    )


def _check_attestation_coverage(
    campaign: Path,
    view: PublishedView,
    body_sha: str | None,
    header_sha: str | None,
    touched_chapters: set[int],
    forms: dict[str, str],
    *,
    chapter_sources: dict[int, tuple[str, str]] | None,
    publish_log: dict[str, dict],
    reader=None,
    attestation_paths: Sequence[Path] | None = None,
) -> AttestationCheck:
    """Evaluate unchanged-attestation coverage for ``view`` across ``touched_chapters``."""
    ordered = tuple(sorted(touched_chapters))
    if reader is not None and not attestation_paths:
        return AttestationCheck("missing", uncovered_chapters=ordered)

    raw = _load_npc_attestations(
        campaign, view.slug, view.name, forms, reader=reader, attestation_paths=attestation_paths,
    )
    valid = [r for r in raw if _valid_attestation_record(r)]
    if not valid:
        return AttestationCheck("missing", uncovered_chapters=ordered)

    dossier_intact = bool(body_sha and header_sha and body_sha == header_sha)
    if dossier_intact and reader is None and publish_log:
        logged = publish_log.get(view.slug)
        logged_sha = logged.get("published_sha256") if isinstance(logged, dict) else None
        if isinstance(logged_sha, str) and logged_sha and logged_sha != body_sha:
            dossier_intact = False

    current = [r for r in valid if dossier_intact and r["publication_sha256"] == body_sha]
    if not current:
        return AttestationCheck("stale_dossier", uncovered_chapters=ordered)

    if chapter_sources is None:
        return AttestationCheck("missing", uncovered_chapters=ordered)

    covering_ids: list[str] = []
    uncovered: list[int] = []
    stale: list[int] = []
    for ch in ordered:
        src = chapter_sources.get(ch)
        if src is None:
            uncovered.append(ch)
            continue
        rel_path, cur_sha = src
        norm_rel = _norm_rel_path(rel_path)
        matched_id: str | None = None
        for rec in reversed(current):
            if any(
                isinstance(entry, dict)
                and isinstance(entry.get("sha256"), str)
                and _SHA64_RE.fullmatch(entry["sha256"])
                and entry["sha256"] == cur_sha
                for entry in rec["added_sources"]
            ):
                matched_id = rec["id"].strip()
                break
        if matched_id is not None:
            if matched_id not in covering_ids:
                covering_ids.append(matched_id)
            continue
        uncovered.append(ch)
        if any(
            isinstance(entry, dict)
            and isinstance(entry.get("path"), str)
            and _norm_rel_path(entry["path"]) == norm_rel
            and entry.get("sha256") != cur_sha
            for rec in current
            for entry in rec["added_sources"]
        ):
            stale.append(ch)

    if not uncovered:
        return AttestationCheck("covered", attestation_ids=tuple(covering_ids))
    if stale:
        return AttestationCheck(
            "stale_summary",
            attestation_ids=tuple(covering_ids),
            uncovered_chapters=tuple(uncovered),
            stale_chapters=tuple(stale),
        )
    if covering_ids:
        return AttestationCheck(
            "incomplete",
            attestation_ids=tuple(covering_ids),
            uncovered_chapters=tuple(uncovered),
        )
    return AttestationCheck("missing", uncovered_chapters=tuple(uncovered))


def _format_attestation_refusal(chk: AttestationCheck) -> str:
    """Format the added-chapter refusal suffix for ``chk`` (contract FR-007)."""
    if chk.status == "stale_dossier":
        return f"; {_ADDED_MENTION_REASON}; unchanged attestation is stale (published dossier changed)"
    if chk.status == "stale_summary":
        chs = ", ".join(f"ch {c:03d}" for c in chk.stale_chapters)
        return f"; {_ADDED_MENTION_REASON}; unchanged attestation is stale (added chapter summary changed: {chs})"
    if chk.status == "incomplete":
        chs = ", ".join(f"ch {c:03d}" for c in chk.uncovered_chapters)
        return f"; {_ADDED_MENTION_REASON}; unchanged attestation is incomplete (uncovered added chapters: {chs})"
    return f"; {_ADDED_MENTION_REASON} (no covering unchanged attestation)"


def _scan_published_dossiers(
    campaign: Path,
    rng: str,
    *,
    results: Sequence[notes.CheckedChunk] | None = None,
    forms: dict[str, str] | None = None,
    paths: Sequence[Path] | None = None,
    reader=None,
    chapter_sources: dict[int, tuple[str, str]] | None = None,
    npc_root: Path | None = None,
    attestation_paths: Sequence[Path] | None = None,
) -> tuple[dict[str, PublishedView], dict[str, str], dict[str, tuple[str, ...]], dict[str, str]]:
    """Scan published dossiers, returning ``(usable, unusable, attestations_by_key, refused_shas)``."""
    forms = forms or {}
    since, until = _range_numbers(rng)
    usable: dict[str, PublishedView] = {}
    unusable: dict[str, str] = {}
    attestations_by_key: dict[str, tuple[str, ...]] = {}
    refused_shas: dict[str, str] = {}

    publish_log: dict[str, dict] = {}
    if reader is None:
        nroot = Path(npc_root) if npc_root is not None else Path(campaign) / schema.DEFAULT_NPC_ROOT
        try:
            publish_log = npc_publish.read_publish_log(Path(campaign), nroot)
        except npc_publish.PublishRefusal:
            publish_log = {}

    candidates = sorted(paths) if paths is not None else sorted((Path(campaign) / schema.NPCS_DIR).glob("*.md"))
    for p in candidates:
        try:
            v, body_sha, header_sha = _read_published_view(p, reader=reader)
        except (NotPublished, OSError, UnicodeDecodeError):
            continue
        key = forms.get(v.name.casefold(), v.name).casefold()
        previous_since, previous_until = _range_numbers(v.range)
        why = None
        if v.verify != "pass":
            why = f"failed verification (published with verify: {v.verify}; published for {v.range}, build {rng})"
        elif v.range != rng:
            why = f"published for {v.range}, not {rng}"
            if previous_since >= since and previous_until <= until and results is not None:
                prior_ok = True
                if previous_since > since:
                    if (
                        not _covers_prior_window(since, previous_since, results, chapter_sources)
                        or any(0 <= ch < previous_since for _, ch, _ in notes.cites(v.source))
                    ):
                        prior_ok = False
                    else:
                        prior_touched = _touched_chapters(v.name, since - 1, previous_since - 1, results, forms)
                        if prior_touched:
                            chs = ", ".join(f"ch {c:03d}" for c in sorted(prior_touched))
                            why += f"; checked notes name this NPC in earlier chapters ({chs})"
                            prior_ok = False
                if prior_ok:
                    touched = (
                        _touched_chapters(v.name, previous_until, until, results, forms)
                        if previous_until < until
                        else set()
                    )
                    if not touched:
                        why = None
                    else:
                        chk = _check_attestation_coverage(
                            Path(campaign),
                            v,
                            body_sha,
                            header_sha,
                            touched,
                            forms,
                            chapter_sources=chapter_sources,
                            publish_log=publish_log,
                            reader=reader,
                            attestation_paths=attestation_paths,
                        )
                        if chk.status == "covered":
                            why = None
                            attestations_by_key[key] = chk.attestation_ids
                        else:
                            why += _format_attestation_refusal(chk)
                            logged = publish_log.get(v.slug) if reader is None else None
                            logged_sha = logged.get("published_sha256") if isinstance(logged, dict) else None
                            log_ok = not (isinstance(logged_sha, str) and logged_sha and logged_sha != body_sha)
                            if body_sha and header_sha and body_sha == header_sha and log_ok:
                                refused_shas[key] = body_sha
        if why:
            unusable[key] = why
        else:
            usable[key] = v
    return usable, unusable, attestations_by_key, refused_shas


def published_dossiers(
    campaign: Path, rng: str, *, results: Sequence[notes.CheckedChunk] | None = None,
    forms: dict[str, str] | None = None, paths: Sequence[Path] | None = None, reader=None,
    chapter_sources: dict[int, tuple[str, str]] | None = None,
    npc_root: Path | None = None,
    attestation_paths: Sequence[Path] | None = None,
) -> tuple[dict[str, PublishedView], dict[str, str]]:
    """Usable/unusable publications keyed by canonical casefolded name.

    Same-range publications pass as before. An earlier end with the same start is safe when
    checked notes were supplied and every added chapter naming this NPC is either untouched or
    covered by valid unchanged attestation(s). A later start (such as a delta-debut NPC published
    for ``ch019-019`` during a ``ch001-019`` build) is safe only when checked notes cover the
    prior window ``[since, previous_since)``, no prior-window note names the NPC, the dossier
    cites no chapter before ``previous_since``, and any trailing chapters pass the same
    untouched-or-attested check. Earlier starts and future end chapters always refuse.
    """
    usable, unusable, _, _ = _scan_published_dossiers(
        campaign, rng, results=results, forms=forms, paths=paths, reader=reader,
        chapter_sources=chapter_sources, npc_root=npc_root, attestation_paths=attestation_paths,
    )
    return usable, unusable


# ── Selection ───────────────────────────────────────────────────────────────


def registry_npc_scopes(registry_path: Path | None, *, reader=None) -> dict[str, str]:
    """``{canonical name: scope}`` for the registry's NPCs; empty when there is no registry."""
    if registry_path is None or (reader is None and not Path(registry_path).is_file()):
        return {}
    if reader is None:
        registry = load_registry(registry_path)
    else:
        with tempfile.NamedTemporaryFile(suffix=".yaml") as handle:
            handle.write(reader(Path(registry_path)))
            handle.flush()
            registry = load_registry(handle.name)
    return {e.name: e.scope for e in registry.entities if e.type == "npc"}


def select_key_npcs(
    dossiers: Sequence[select.Dossier],
    scopes: dict[str, str],
    pcs: set[str],
    *,
    range_until: int,
    recent_chapters: int,
    recurring_min: int,
    named: Sequence[str] = (),
) -> list[tuple[select.Dossier, str]]:
    """``[(corpus dossier, reason)]`` in 031's order: named, then recent, then recurring.

    The pool is the global NPCs: a corpus ``npc`` dossier whose subject is a persistent registry NPC
    and not a player character. Raises ``select.SelectionError`` for a ``named`` subject outside it.
    """
    pc_keys = {p.casefold() for p in pcs}
    pool = [
        d for d in dossiers
        if d.category == "npc" and scopes.get(d.subject) == "persistent" and d.subject.casefold() not in pc_keys
    ]
    sel = select.select_dossiers(pool, range_until, recent_chapters, recurring_min, tuple(named))
    return [(i.dossier, i.reason) for i in sel.items]


# ── Why a dossier is missing ────────────────────────────────────────────────


def _failure_checks(verify_md: Path) -> str:
    """``"not-found 2, citation-mismatch 1"`` from a ``*.verify.md``'s Failures section."""
    try:
        text = verify_md.read_text(encoding="utf-8")
    except OSError:
        return ""
    body = text.split("## Failures", 1)[-1].split("\n## ", 1)[0]
    counts: dict[str, int] = {}
    for code in _FAILURE_RE.findall(body):
        counts[code] = counts.get(code, 0) + 1
    return ", ".join(f"{c} {n}" for c, n in counts.items())


def missing_dossier_state(
    name: str, stem: str, slug: str, *, npc_root: Path, rng: str, unusable: dict[str, str], log: dict[str, dict],
) -> str:
    """Why ``name`` has no usable published dossier, from its publication, its draft's
    verification and the publish log (``npc_root`` is where the ``npc-*`` commands wrote them).

    ``not drafted`` | ``drafted, not verified`` | ``failed verification (<checks>)`` |
    ``drafted, not published`` | ``published for <range>, not <range>``.
    """
    if name.casefold() in unusable:
        return unusable[name.casefold()]
    npc_range_dir = Path(npc_root) / rng
    verdict = npc_publish.read_verdict(npc_range_dir, stem)
    if verdict == "fail":
        checks = _failure_checks(npc_range_dir / npc_compose.DRAFT_DIR / f"{stem}.verify.md")
        return f"failed verification ({checks})" if checks else "failed verification"
    if verdict == "pass":
        logged = (log.get(slug) or {}).get("range")
        if logged and logged != rng:
            return f"published for {logged}, not {rng}"
        return "drafted, not published"
    if (npc_range_dir / npc_compose.DRAFT_DIR / f"{stem}.md").is_file():
        return "drafted, not verified"
    return "not drafted"


def plan_key_npcs(
    chosen: Sequence[tuple[select.Dossier, str]], campaign: Path, *, npc_root: Path, rng: str,
    results: Sequence[notes.CheckedChunk] | None = None, forms: dict[str, str] | None = None,
    dossier_paths: Sequence[Path] | None = None, reader=None,
    chapter_sources: dict[int, tuple[str, str]] | None = None,
    attestation_paths: Sequence[Path] | None = None,
) -> list[KeyNpc]:
    """Attach to each selected NPC its usable dossier, or the reason it has none."""
    usable, unusable, attestations_by_key, refused_shas = _scan_published_dossiers(
        campaign, rng, results=results, forms=forms, paths=dossier_paths, reader=reader,
        chapter_sources=chapter_sources, npc_root=npc_root, attestation_paths=attestation_paths,
    )
    log: dict[str, dict] = {}
    if reader is None:
        try:
            log = npc_publish.read_publish_log(Path(campaign), Path(npc_root))
        except npc_publish.PublishRefusal:
            log = {}  # an unreadable log only loses a hint; the headers above are the authority
    out = []
    for d, reason in chosen:
        slug = npc_slug.slug_for(d.subject)
        key = d.subject.casefold()
        view = usable.get(key)
        missing = None if view else missing_dossier_state(
            d.subject, d.stem, slug, npc_root=npc_root, rng=rng, unusable=unusable, log=log)
        out.append(KeyNpc(
            d.subject, d.stem, view.slug if view else slug, reason, d.last_chapter, view, missing,
            view.range if view is not None and view.range != rng else None,
            attestations_by_key.get(key, ()) if view is not None else (),
            refused_shas.get(key) if view is None else None,
        ))
    return out


#: Who is refusing, by document: the refusal names the section that needs the dossiers.
_REFUSER = {"world_state": "world_state's Key NPCs", "planning": "planning's NPC Dossiers"}


def refusal_message(
    plan: Sequence[KeyNpc], since: int, until: int, npc_root_flag: str | None = None, doc: str = "world_state",
) -> str | None:
    """The refusal text for the NPCs in ``plan`` with no usable dossier, or ``None`` when there are none."""
    missing = [k for k in plan if k.view is None]
    if not missing:
        return None
    rng = f"--since {since} --until {until}" + (f" --npc-root {npc_root_flag}" if npc_root_flag else "")
    names = " ".join(f'"{k.name}"' for k in missing)
    lines = [
        f"{_REFUSER[doc]} need a published, verified dossier for each selected NPC; "
        f"{len(missing)} of {len(plan)} have none:",
        *(f"  {k.name}: {k.missing}" for k in missing),
        "Draft, verify and publish them, then build again:",
        f"  summary_native npc-draft {rng} --name {names}",
        f"  summary_native npc-verify {rng} --name {names}",
        f"  summary_native npc-compose {rng} --name {names}",
        f"  summary_native npc-publish {rng} --name {names}",
    ]
    attestable = [k for k in missing if _ADDED_MENTION_REASON in (k.missing or "")]
    if attestable:
        lines.append("or, if an NPC is unchanged through the added chapter(s), attest them via the delta workflow:")
        for k in attestable:
            sha = k.published_sha or "<published-sha256>"
            lines.append(
                f'  summary_native delta npc attest --plan <plan-id> "{k.name}" '
                f'--publication {sha} --reason "<why unchanged>"'
            )
    lines.append(f"or pass --fallback-npc-lines to write a code-built line {FALLBACK_MARK} for each of them.")
    return "\n".join(lines)


# ── The model's lines, and the checks on them ───────────────────────────────


def _words(line: str) -> int:
    return len(schema.STATE_CITE_RE.sub("", line).split())


def words_per_line(budget: int, n: int) -> int:
    """Each published NPC's share of the section's word budget."""
    return max(MIN_LINE_WORDS, budget // max(n, 1))


def lines_prompt(plan: Sequence[KeyNpc], per: int) -> str:
    """The user prompt of the one Key NPCs call: each published NPC's two passages, in selection order."""
    views = [(k, k.view) for k in plan if k.view is not None]
    blocks = "\n\n".join(
        f"### {v.name} (last seen ch {k.last_seen:03d})\nIDENTITY: {v.identity}\nLAST OBSERVED STATE: {v.state}"
        for k, v in views
    )
    return (
        "DOCUMENT: world_state\nSECTION: ## Key NPCs\n\n"
        f"{len(views)} NPCs, in this order. At most {per} words per line (citations not counted).\n\n{blocks}\n\n"
        "Write exactly one line per NPC, in the same order, each starting `- **<name exactly as given>** — `.\n"
    )


def verify_line(line: str, view: PublishedView, hay: str, max_words: int) -> str | None:
    """Why ``line`` is not an acceptable line for ``view``, or ``None``.

    It must start with the NPC's exact name, cite, cite only what that NPC's dossier cites, quote
    only words found in the dossier or the summaries, and stay within twice the word limit.
    """
    if not line.startswith(f"- **{view.name}**"):
        return "does not start with the NPC's exact name"
    allowed = {(c, t) for _, c, t in notes.cites(view.source)}
    found = notes.cites(line)
    if not found:
        return "uncited"
    for bracket, c, t in found:
        if c < 0 or (c, t) not in allowed:
            return f"citation not in this NPC's dossier: {bracket}"
    for span in npc_check.SPAN_RE.findall(line):
        inner = npc_check.strip_quote_marks(span)
        if len(inner) >= 4 and npc_check._contains(view.source, inner) is None and npc_check._contains(hay, inner) is None:
            return f"quotation not verbatim: {span}"
    if _words(line) > 2 * max_words:
        return f"too long ({_words(line)} words)"
    return None


def first_sentence(text: str) -> str:
    """The first sentence of ``text`` with the citation(s) that close it; the first citation found
    in ``text`` is appended when the sentence carries none."""
    m = re.match(r"(.+?[.!?](?:\s*\[ch [^\]]+\])*)(?:\s|$)", text.strip(), re.S)
    s = (m.group(1) if m else text.strip()).replace("\n", " ")
    if not notes.cites(s):
        c = schema.STATE_CITE_RE.search(text)
        s = s.rstrip(".") + (f" {c.group(0)}." if c else ".")
    return s


def dossier_sentence(view: PublishedView | "PlanningView") -> str:
    """The dossier's own first Last Observed State sentence, led by its Identity sentence when the
    state sentence carries no citation (``Status not established in the summaries.``)."""
    fb = first_sentence(view.state)
    if not notes.cites(fb):
        fb = f"{first_sentence(view.identity)} {fb}"
    return fb


def fallback_from_dossier(view: PublishedView) -> str:
    """:func:`dossier_sentence` as a Key NPCs line."""
    return f"- **{view.name}** — {dossier_sentence(view)}"


def with_pointer(line: str, slug: str) -> str:
    return f"{line.rstrip()} {POINTER.format(slug=slug)}"


def _clean(s: str | None) -> str:
    return "" if (s or "").strip() in _BLANK else s.strip()


def fallback_from_notes(
    name: str, results: Sequence[notes.CheckedChunk], forms: dict[str, str],
) -> str:
    """A line for an NPC with no published dossier, built from checked notes alone (FR-018b).

    The NPC's latest status row with a known status (else its latest row), then its latest ``[NPC]``
    world note, each verbatim with its own citation. Nothing is reworded or invented, and the line
    ends with ``FALLBACK_MARK``.
    """
    key = name.casefold()

    def is_it(subject: str | None) -> bool:
        s = subject or ""
        return forms.get(s.casefold(), s).casefold() == key

    rows = sorted((r for c in results for r in c.kept("status_row") if is_it(r.subject)), key=lambda n: n.first_chapter)
    known = [r for r in rows if r.status != "Unknown"]
    row = known[-1] if known else (rows[-1] if rows else None)
    world = sorted((n for c in results for n in c.kept("world") if n.tag == "NPC" and is_it(n.subject)),
                   key=lambda n: n.first_chapter)
    parts = []
    if row is not None:
        facts = [row.status, _clean(row.location), _clean(row.disposition)]
        parts.append("; ".join(f for f in facts if f) + f" {row.cite}")
    if world:
        m = _NPC_NOTE_RE.match(world[-1].text)
        parts.append(m.group(1).strip() if m else world[-1].text.lstrip("- ").strip())
    body = " ".join(parts) if parts else "no checked note names this NPC."
    return f"- **{name}** — {body} {FALLBACK_MARK}"


# ── Assembling the section ──────────────────────────────────────────────────


@dataclass(frozen=True)
class Assembled:
    lines: list[str]
    report: list[str]  # one line per substitution, fallback and discard, for the build report
    from_model: int
    substituted: int  # a failing or missing model line replaced by the dossier's own sentence
    fallbacks: int  # an NPC with no dossier, line built from checked notes


def assemble(
    plan: Sequence[KeyNpc], model_out: str | None, hay: str, per: int,
    results: Sequence[notes.CheckedChunk], forms: dict[str, str],
) -> Assembled:
    """One line per selected NPC, in selection order. ``model_out`` is the call's raw output, or
    ``None`` when no call was made. Extra, duplicated or reordered lines from the model are discarded."""
    got = [ln.strip() for ln in (model_out or "").splitlines() if ln.strip().startswith("- **")]
    lines: list[str] = []
    report: list[str] = []
    from_model = substituted = fallbacks = 0
    for k in plan:
        if k.view is None:
            lines.append(fallback_from_notes(k.name, results, forms))
            report.append(f"- {k.name}: fallback line from checked notes ({k.missing})")
            fallbacks += 1
            continue
        cand = next((ln for ln in got if ln.startswith(f"- **{k.view.name}**")), None)
        why = "missing from the model's output" if cand is None else verify_line(cand, k.view, hay, per)
        if why:
            lines.append(with_pointer(fallback_from_dossier(k.view), k.slug))
            report.append(f"- {k.name}: the dossier's own sentence replaces the model's line ({why})")
            substituted += 1
        else:
            lines.append(with_pointer(cand, k.slug))
            from_model += 1
    names = [k.view.name for k in plan if k.view is not None]
    report += [
        f"- discarded (not a selected NPC, repeated, or out of place): {ln[:100]}"
        for ln in got if sum(ln.startswith(f"- **{n}**") for n in names) == 0
    ]
    return Assembled(lines, report, from_model, substituted, fallbacks)


def section_body(a: Assembled, n_published: int, n_total: int) -> str:
    """Key NPCs' body: the lines, then a note saying where they come from."""
    note = (
        f"_Source: the published NPC dossiers in `docs/npcs/` ({n_published} of {n_total} NPCs; verified). "
        "Fix an NPC in its dossier, not here."
        + (f" {a.fallbacks} NPC(s) have no published dossier and are marked." if a.fallbacks else "")
        + "_"
    )
    return "\n".join(a.lines) + "\n\n" + note


def _carryover_report_line(k: KeyNpc) -> str:
    """Format one carried-over report line, recording covering unchanged attestation ID(s) when present."""
    if k.carried_attestations:
        return (
            f"- {k.name}: carried over from {k.carried_from} "
            f"(unchanged attestation: {', '.join(k.carried_attestations)})"
        )
    return f"- {k.name}: carried over from {k.carried_from}"


def report_md(plan: Sequence[KeyNpc], a: Assembled, per: int, words: int, budget: int) -> str:
    """``key_npcs_report.md``: who was selected and why, what the model wrote, what code replaced."""
    out = [
        "# Key NPCs", "",
        f"{len(plan)} selected; {a.from_model} lines from the model, {a.substituted} replaced by the "
        f"dossier's own sentence, {a.fallbacks} built from checked notes. {words}/{budget} words, "
        f"{per} words per model line.", "", "## Selected (order)", "",
    ]
    out += [f"- {k.name} ({k.reason}) — " + (f"docs/npcs/{k.slug}.md" if k.view else f"no dossier: {k.missing}") for k in plan]
    out += [_carryover_report_line(k) for k in plan if k.carried_from]
    out += ["", "## Substitutions, fallbacks and discards", ""] + (a.report or ["(none)"])
    return "\n".join(out) + "\n"


# ── planning's NPC Dossiers (spec 034 US2, research R8) ─────────────────────

#: The three labelled lines of a planning NPC block, in order.
PLANNING_LABELS = ("Status and location:", "Goals:", "Relationships:")
#: What a labelled line says when the dossier gives nothing for it (it then cites nothing).
NOT_ESTABLISHED = "not established in the dossier"
#: Fewest words a block may be given, however many NPCs share the section budget.
PLANNING_MIN_WORDS = 45


@dataclass(frozen=True)
class PlanningPlan:
    """planning's selected NPCs in order, and the four-section view of each published dossier."""

    npcs: list[KeyNpc]
    #: ``{dossier slug: view}`` for each NPC with a usable dossier.
    views: dict[str, PlanningView]

    def view_of(self, k: KeyNpc) -> PlanningView | None:
        return self.views.get(k.view.slug) if k.view is not None else None


def plan_planning_npcs(
    dossiers: Sequence[select.Dossier],
    scopes: dict[str, str],
    pcs: set[str],
    forms: dict[str, str],
    tracked: Sequence[str],
    *,
    range_until: int,
    recent_chapters: int,
    recurring_min: int,
    named: Sequence[str] = (),
    campaign: Path,
    npc_root: Path,
    rng: str,
    results: Sequence[notes.CheckedChunk] | None = None, dossier_paths: Sequence[Path] | None = None, reader=None,
    chapter_sources: dict[int, tuple[str, str]] | None = None,
    attestation_paths: Sequence[Path] | None = None,
) -> PlanningPlan:
    """planning's NPCs, chosen by code (FR-011): the NPCs the planning config tracks, in config order and
    canonicalised by ``forms``, then the ones ``--name`` forces, then the recent and recurring ones.

    World_state's selection and dossier lookup are reused as they are (``select_key_npcs``,
    ``plan_key_npcs``); a tracked NPC is added as named. A tracked NPC the checked notes never mention
    has no corpus dossier: it is still selected (the GM asked for it), and its published dossier, or the
    lack of one, decides what its block is. Raises ``select.SelectionError`` for a ``--name`` outside the
    global NPCs.
    """
    pc_keys = {p.casefold() for p in pcs}
    chosen = select_key_npcs(
        dossiers, scopes, pcs, range_until=range_until, recent_chapters=recent_chapters,
        recurring_min=recurring_min, named=named,
    )
    picked = {d.subject.casefold(): d for d, _ in chosen}
    corpus = {d.subject.casefold(): d for d in dossiers if d.category == "npc"}
    ordered: list[tuple[select.Dossier, str]] = []
    taken: set[str] = set()
    for name in tracked:
        canon = forms.get(name.strip().casefold(), name.strip())
        key = canon.casefold()
        if key in taken or key in pc_keys:
            continue
        taken.add(key)
        d = picked.get(key) or corpus.get(key) or select.Dossier(
            stem=npc_slug.stem_for("npc", canon), subject=canon, category="npc", n_observations=0,
            first_chapter=0, last_chapter=0, path=Path(""))
        ordered.append((d, "tracked"))
    for d, reason in chosen:
        if d.subject.casefold() not in taken:
            taken.add(d.subject.casefold())
            ordered.append((d, reason))
    plan = plan_key_npcs(ordered, campaign, npc_root=npc_root, rng=rng, results=results, forms=forms,
                         dossier_paths=dossier_paths, reader=reader,
                         chapter_sources=chapter_sources, attestation_paths=attestation_paths)
    views = {k.view.slug: planning_view(Path(campaign) / schema.NPCS_DIR / f"{k.view.slug}.md", reader=reader)
             for k in plan if k.view is not None}
    return PlanningPlan(plan, views)


def planning_words_per_block(budget: int, n: int) -> int:
    """Each published NPC's share of the NPC Dossiers word budget."""
    return max(PLANNING_MIN_WORDS, budget // max(n, 1))


def planning_prompt(plan: PlanningPlan, per_npc_words: int) -> str:
    """The user prompt of the one NPC Dossiers call: each published NPC's four passages, in selection order.

    Nothing else of a dossier reaches it: ``planning_view`` keeps those four sections and discards every
    other line as it reads.
    """
    shown = [(k, plan.view_of(k)) for k in plan.npcs if plan.view_of(k) is not None]
    blocks = "\n\n".join(
        f"=== NPC: {k.name} (last seen ch {k.last_seen:03d}) ===\n"
        f"IDENTITY: {v.identity or '(none)'}\nPERSONALITY AND MOTIVATIONS: {v.personality or '(none)'}\n"
        f"LAST OBSERVED STATE: {v.state}\nRELATIONSHIPS: {v.relationships or '(none)'}"
        for k, v in shown
    )
    return (
        "DOCUMENT: planning\nSECTION: ## NPC Dossiers\n\n"
        f"{len(shown)} NPCs, in this order. About {per_npc_words} words per NPC block at most (citations not counted).\n\n"
        f"{blocks}\n\n"
        "Write exactly one block per NPC, in the same order, each starting `### <name exactly as given>`.\n"
    )


def verify_planning_block(
    block: str, view: PlanningView, hay: str = "", max_words: int | None = None, *, name: str | None = None,
) -> str | None:
    """Why ``block`` is not an acceptable NPC block for ``view``, or ``None``.

    It is ``### <name>`` and exactly the three labelled lines, in order. Every line cites what that NPC's
    own dossier cites, or says ``not established in the dossier`` and cites nothing. A quotation must be
    verbatim in the dossier's four sections (or in ``hay``, when given). With ``max_words`` it may not
    run past twice that.
    """
    heading = name or view.name
    lines = [ln for ln in block.strip().splitlines() if ln.strip()]
    if not lines or lines[0].strip() != f"### {heading}":
        return "does not start with the NPC's exact heading"
    body = [ln.strip() for ln in lines[1:]]
    if len(body) != len(PLANNING_LABELS) or any(not ln.startswith(lab) for ln, lab in zip(body, PLANNING_LABELS)):
        return "is not exactly the three labelled lines (Status and location, Goals, Relationships), in order"
    allowed = {(c, t) for _, c, t in notes.cites(view.source)}
    for ln, lab in zip(body, PLANNING_LABELS):
        found = notes.cites(ln)
        said = schema.STATE_CITE_RE.sub("", ln[len(lab):]).strip().rstrip(".").strip()
        if not found:
            if said.casefold() != NOT_ESTABLISHED:
                return f"uncited line: {lab}"
            continue
        for bracket, c, t in found:
            if c < 0 or (c, t) not in allowed:
                return f"citation not in this NPC's dossier: {bracket}"
    for span in npc_check.SPAN_RE.findall(block):
        inner = npc_check.strip_quote_marks(span)
        if len(inner) >= 4 and npc_check._contains(view.source, inner) is None and npc_check._contains(hay, inner) is None:
            return f"quotation not verbatim: {span}"
    if max_words is not None and _words(block) > 2 * max_words:
        return f"too long ({_words(block)} words)"
    return None


@dataclass(frozen=True)
class PlanningAssembled:
    #: One block per selected NPC, in selection order, each ending with its pointer (or the fallback mark).
    blocks: list[str]
    report: list[str]  # one line per substitution, fallback and discard, for the report
    from_model: int
    substituted: int  # a failing or missing model block replaced by the dossier's own sentence
    fallbacks: int  # an NPC with no dossier, block built from checked notes
    #: The model-written blocks that were kept, for the word budget.
    model_text: str


def assemble_planning(
    plan: PlanningPlan, model_out: str | None, per: int, results: Sequence[notes.CheckedChunk],
    forms: dict[str, str], hay: str = "",
) -> PlanningAssembled:
    """One block per selected NPC, in selection order (FR-011). ``model_out`` is the call's raw output, or
    ``None`` when no call was made.

    A model block that is missing, misplaced, mis-shaped, cites outside that NPC's dossier or quotes it
    inexactly is replaced by the dossier's own first Last Observed State sentence; an NPC with no usable
    dossier gets a block built from the checked notes and marked. An NPC the model added is dropped.
    """
    published = [k for k in plan.npcs if plan.view_of(k) is not None]
    check = state_sections.check_entries(model_out, [k.name for k in published])
    blocks: list[str] = []
    report: list[str] = []
    kept: list[str] = []
    from_model = substituted = fallbacks = 0
    for k in plan.npcs:
        view = plan.view_of(k)
        if view is None:
            line = fallback_from_notes(k.name, results, forms)
            blocks.append(f"### {k.name}\n{line.removeprefix(f'- **{k.name}** — ')}")
            report.append(f"- {k.name}: fallback block from checked notes ({k.missing})")
            fallbacks += 1
            continue
        pointer = POINTER.format(slug=k.slug)
        body = check.bodies.get(k.name)
        why = check.bad.get(k.name) if body is None else verify_planning_block(
            f"### {k.name}\n{body}", view, hay, per, name=k.name)
        if why:
            blocks.append(f"### {k.name}\n{dossier_sentence(view)}\n{pointer}")
            report.append(f"- {k.name}: the dossier's own sentence replaces the model's block ({why})")
            substituted += 1
        else:
            blocks.append(f"### {k.name}\n{body}\n{pointer}")
            kept.append(body)
            from_model += 1
    report += [f"- discarded (not a selected NPC, or repeated): ### {x}" for x in check.extras]
    return PlanningAssembled(blocks, report, from_model, substituted, fallbacks, "\n".join(kept))


def planning_section_body(a: PlanningAssembled, n_published: int, n_total: int) -> str:
    """NPC Dossiers' body: the blocks, then a note saying where they come from."""
    note = (
        f"_Source: the published NPC dossiers in `docs/npcs/` ({n_published} of {n_total} NPCs; verified). "
        "Fix an NPC in its dossier, not here."
        + (f" {a.fallbacks} NPC(s) have no published dossier and are marked." if a.fallbacks else "")
        + "_"
    )
    return "\n\n".join(a.blocks) + "\n\n" + note


def planning_report_md(plan: PlanningPlan, a: PlanningAssembled, per: int, words: int, budget: int,
                       faction_report: Sequence[str] | None = None) -> str:
    """``planning_npcs_report.md``: who was selected and why, what the model wrote, what code replaced.

    ``faction_report`` is Faction States' side of the same story (the entries code replaced or discarded,
    one line each): it ends the file as a ``## Faction States`` section, written whenever it is given.
    """
    out = [
        "# Planning: NPC Dossiers", "",
        f"{len(plan.npcs)} selected; {a.from_model} blocks from the model, {a.substituted} replaced by the "
        f"dossier's own sentence, {a.fallbacks} built from checked notes. {words}/{budget} words, "
        f"about {per} words per model block.", "", "## Selected (order)", "",
    ]
    out += [
        f"- {k.name} ({k.reason}) — " + (f"docs/npcs/{k.slug}.md" if k.view else f"no dossier: {k.missing}") for k in plan.npcs]
    out += [_carryover_report_line(k) for k in plan.npcs if k.carried_from]
    out += ["", "## Substitutions, fallbacks and discards", ""] + (a.report or ["(none)"])
    if faction_report is not None:
        out += ["", "## Faction States", ""] + (list(faction_report) or ["(none)"])
    return "\n".join(out) + "\n"
