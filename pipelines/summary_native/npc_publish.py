"""Publish reviewed NPC dossiers to ``docs/npcs/<slug>.md`` (spec 032 T042, FR-031, R16).

Deterministic, no model. This module is the only writer of ``docs/npcs/<slug>.md`` and of
``<npc root>/publish_log.json`` (default ``docs/npcs/summary_native/``); it never deletes, except through a
signed lineage plan (``npc_lineage``, spec 050: rename or retire of a slug this log proves was published),
and it never writes, renames or deletes anything under ``docs/npcs/authored/`` (hand-built dossiers there
are only read, whole, by ``npc_authored.read_handbuilt``).

Two sources, one gate:

* **summary_native** -- the GM dossier ``<range>/gm/<stem>.md``. Every ``[manual N]`` is
  rewritten to ``[GM]`` (the published file does not carry the numbered list), chapter
  citations are kept, the Secrets section is included.
* **hand-built** -- ``authored/<slug>.md``, copied verbatim.

Both go below a provenance header whose ``published sha256`` is the digest of everything
below the header line. That digest is what a later publish compares against
``publish_log.json`` (or, when the log has no entry, against the header itself) to notice
a hand-edit.

The verification verdict is read from the files the contract defines, not from
``npc_verify``: ``draft/<stem>.verify.md`` first (written by every verification), else
the newest ``runs/*/record.json`` ``npcs[stem].verify.verdict``. Neither present means
"not verified", which refuses like a failure.

Layout note for the AST guard in ``tests/test_no_writes_to_authored.py``: functions that
write contain no mention of the hand-built directory; the reading ones never write.

Members are independent, not a batch (spec 039 FR-019): every NPC is written and logged on its
own, there is no group atomicity, and one member's refusal or failure never stops or undoes another.
With ``receipt_dir`` each member leaves a durable receipt (``<slug>.json``: published | held | failed,
with the draft, body, target and log hashes) and, before its target is written, an intent record
(``<slug>.intent.json``). ``reconcile`` finishes a member whose target was written but whose publish-log
update never happened: it repairs the log from the intent and never rewrites the target.

No model call (guarded by ``tests/test_summary_native_no_llm.py``).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Mapping

from campaignlib.util import atomic_write_text
from pipelines.summary_native import npc_authored, npc_compose, npc_slug, schema

SOURCE_SN = "summary_native"
SOURCE_HB = "hand-built"
SOURCES = (SOURCE_SN, SOURCE_HB)

VERIFY_PASS = "pass"
VERIFY_NA = "not applicable"

LOG_NAME = "publish_log.json"

_HEADER_FIELD_RE = re.compile(r"published sha256: (\S+) -->\Z")
_GM_HEADER_RE = re.compile(
    r"\A<!-- summary_native npc gm \| npc: (?P<npc>.*?) \| draft sha256: (?P<draft>\S+) "
    r"\| authored sha256: (?P<authored>\S+) \| composed sha256: \S+ -->\n"
)
_DRAFT_HEADER_RE = re.compile(
    r"\A<!-- summary_native npc draft \| npc: (?P<npc>.*?) \| range: (?P<range>\S+) \| run: (?P<run>\S+?)(?: \||\s*-->)"
)
_VERDICT_RE = re.compile(r"\*\*Verdict: (pass|fail)\*\*")


class PublishRefusal(Exception):
    """The whole request cannot be honoured (no selection, unreadable log). CLI exit 2."""


@dataclass(frozen=True)
class PublishFacts:
    """Everything a provenance header names. Unused fields stay ``None`` for the other source."""

    source: str
    npc: str | None = None
    range: str | None = None
    run: str | None = None
    draft_sha: str | None = None
    authored_sha: str | None = None
    verify: str | None = None
    path: str | None = None  # hand-built: the file it was copied from, relative to the campaign root
    source_sha: str | None = None  # hand-built: sha256 of the copied file


@dataclass
class PublishItem:
    """One NPC's resolved plan: what to write, or why not."""

    name: str
    slug: str
    source: str | None = None
    refusal: str | None = None
    facts: PublishFacts | None = None
    body: str | None = None
    target: Path | None = None
    forced: list[str] = field(default_factory=list)  # which refusals --force overrode
    draft_sha256: str | None = None  # the draft bytes a refusal or a publication concerns
    candidate_body_sha256: str | None = None  # digest of the body that would be published
    draft_path: Path | None = None  # summary_native: the checked draft file
    custody_changed: list[dict] | None = None  # [{"path", "state"}] when custody is why it is held


@dataclass(frozen=True)
class PublishResult:
    name: str
    slug: str
    source: str | None
    published: bool
    reason: str | None = None
    forced: tuple[str, ...] = ()
    outcome: str = ""  # published | held (refused by a gate, nothing written) | failed (an error while writing)
    receipt: dict | None = None  # the member receipt written under ``receipt_dir``, when one was asked for

    def __post_init__(self) -> None:
        if not self.outcome:
            object.__setattr__(self, "outcome", "published" if self.published else "held")

    def line(self) -> str:
        """The contract's stdout line for this NPC."""
        if self.published:
            return f"{self.name}: published ({self.source})" + (
                f" [forced: {'; '.join(self.forced)}]" if self.forced else ""
            )
        return f"{self.name}: refused ({self.reason})"


# ── Pure helpers ────────────────────────────────────────────────────────────


def sha256_text(text: str | bytes) -> str:
    return hashlib.sha256(text if isinstance(text, bytes) else text.encode("utf-8")).hexdigest()


def rewrite_manual_citations(text: str) -> str:
    """Every ``[manual N]`` becomes ``[GM]``; chapter citations are untouched (FR-031b)."""
    return schema.MANUAL_CITATION_RE.sub("[GM]", text)


def render_header(facts: PublishFacts, published_sha: str) -> str:
    """The one-line provenance comment, including its trailing newline."""
    p = schema.PUBLISH_HEADER_PREFIX
    if facts.source == SOURCE_HB:
        return (
            f"{p} | source: hand-built | path: {facts.path} | sha256: {facts.source_sha} "
            f"| verification: not applicable | published sha256: {published_sha} -->\n"
        )
    return (
        f"{p} | source: summary_native | npc: {facts.npc} | range: {facts.range} "
        f"| draft run: {facts.run} | draft sha256: {facts.draft_sha} "
        f"| authored sha256: {facts.authored_sha} | verify: {facts.verify} "
        f"| published sha256: {published_sha} -->\n"
    )


def render_published(source: str, body: str, facts: PublishFacts) -> str:
    """Header + body. ``body`` is what goes below the header line, byte for byte; the
    ``published sha256`` is its digest. ``source`` must agree with ``facts.source``."""
    if source != facts.source:
        raise ValueError(f"source {source!r} does not match the facts' source {facts.source!r}")
    return render_header(facts, sha256_text(body)) + body


def published_body_sha(text: str) -> tuple[str | None, str | None]:
    """``(digest of everything below the first line, the digest the header recorded)`` for a
    published file; ``(None, None)`` when the first line is not a publish header."""
    first, nl, rest = text.partition("\n")
    if not nl or not first.startswith(schema.PUBLISH_HEADER_PREFIX):
        return None, None
    m = _HEADER_FIELD_RE.search(first)
    return sha256_text(rest), (m.group(1) if m else None)


# ── Publish log ─────────────────────────────────────────────────────────────


def log_path(npc_root: Path) -> Path:
    """``<npc_root>/publish_log.json``, beside the range folders; ``npc_root`` is the range
    folder's parent, so ``--npc-root`` and ``npc_dossiers.yaml npc_root`` are followed."""
    return Path(npc_root) / LOG_NAME


RETIRED_REL = f"{schema.DEFAULT_NPC_ROOT}/lineage/retired.json"
SLUG_RETIRED = "NPC_PUBLISH_SLUG_RETIRED"


def parse_retired(data: bytes | None) -> dict[str, dict]:
    """``{slug: {lineage_plan, kind, successor}}`` from the durable retired-slugs record (spec 050).

    The record is written in the same change set as the rename or retire that retires the slug, so a
    retired slug cannot be published again by ordinary ``npc-publish``. Absent means none retired.
    """
    if data is None:
        return {}
    try:
        record = json.loads(data)
    except (ValueError, UnicodeDecodeError) as e:
        raise PublishRefusal(f"{RETIRED_REL}: unreadable retired-slugs record ({type(e).__name__})") from None
    if not isinstance(record, dict) or not all(isinstance(v, dict) for v in record.values()):
        raise PublishRefusal(f"{RETIRED_REL}: retired-slugs record must map each slug to an object")
    return record


def read_retired(root: Path) -> dict[str, dict]:
    path = Path(root) / RETIRED_REL
    return parse_retired(path.read_bytes() if path.is_file() else None)


def retired_refusal(slug: str, info: dict) -> str:
    successor = info.get("successor")
    how = f"renamed to {successor!r}" if successor else "retired with no successor"
    return (f"{SLUG_RETIRED}: {slug!r} was {how} by lineage plan {info.get('lineage_plan')}; "
            "ordinary publishing never brings a retired slug back")


def read_publish_log(root: Path, npc_root: Path) -> dict[str, dict]:
    """``{slug: {source, range, run, published_sha256, published_at}}``; ``{}`` when absent."""
    p = log_path(npc_root)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise PublishRefusal(
            f"{schema.display_path(p, root)}: unreadable publish log ({type(e).__name__}); "
            "fix or remove it (it can be rebuilt from the headers in docs/npcs/)"
        ) from None
    if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
        raise PublishRefusal(f"{schema.display_path(p, root)}: publish log must map each slug to an object")
    return data


def write_publish_log(npc_root: Path, log: dict[str, dict]) -> None:
    """Sorted keys, atomic write. The only write of the log."""
    _put(log_path(npc_root), json.dumps(log, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _put(path: Path, text: str) -> None:
    """Create parents and write atomically. Every write in this module goes through here."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, text)


# ── Reading the GM dossier and its verdict ──────────────────────────────────


def read_verdict(npc_range_dir: Path, stem: str) -> str | None:
    """``"pass"``, ``"fail"``, or ``None`` when the NPC has never been verified."""
    vmd = Path(npc_range_dir) / npc_compose.DRAFT_DIR / f"{stem}.verify.md"
    if vmd.is_file():
        m = _VERDICT_RE.search(vmd.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    for rec in sorted((Path(npc_range_dir) / "runs").glob("*/record.json"), reverse=True):
        try:
            data = json.loads(rec.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        verdict = ((data.get("npcs") or {}).get(stem) or {}).get("verify", {})
        verdict = verdict.get("verdict") if isinstance(verdict, dict) else None
        if verdict in ("pass", "fail"):
            return verdict
    return None


@dataclass(frozen=True)
class SignoffFreshness:
    """Whether a draft has a current sign-off and, when not, which custody files changed (spec 042).

    ``changed`` are ``(campaign-relative path, state)`` pairs from the most recent stale matching
    record; ``review_id`` names that record's review for the remedy command.
    """

    current: bool
    changed: tuple[tuple[str, str], ...] = ()
    review_id: str | None = None
    generation: int | None = None

    def __bool__(self) -> bool:
        return self.current


def signoff_freshness(root: Path, draft_path: Path, draft_sha256: str, *,
                      dependency_graph=None, graph_item: str | None = None,
                      current_digests=None, probe=None, accept_review=None) -> SignoffFreshness:
    """Whether authority holds a current sign-off for these exact draft bytes (spec 042 FR-011).

    Each ledger sign-off record is matched to its review item FIRST (approve, disposition, verdict,
    exact draft sha, binding). Only then is freshness decided from the item's own dependency set
    (``custody.dependency_sets``: bound sources, its evidence, the summaries that evidence names).
    A ``dependency_graph`` may ADD dependencies (custody paths) and its ``item_stale`` is kept; it
    never narrows the set. Current iff any record is current; otherwise the changed files of the
    most recent stale record are reported.
    """

    from pipelines.summary_native.authority import AuthorityError, ReviewDecisionRecord, load_ledger
    from pipelines.summary_native.review import custody as review_custody
    from pipelines.summary_native.review.store import read_review_state

    root = Path(root).resolve()
    try:
        relative = Path(draft_path).resolve().relative_to(root).as_posix()
        ledger = load_ledger(root, required=False)
    except AuthorityError:
        # A ledger that needs migrating (or is invalid) is not "no sign-off":
        # the caller reports the ledger's own refusal, which names the command.
        raise
    except (OSError, ValueError):
        return SignoffFreshness(False)
    if ledger is None:
        return SignoffFreshness(False)
    probe = probe if probe is not None else review_custody.disk_probe(root)
    graph_paths: set[str] = set()
    if dependency_graph is not None and graph_item is not None:
        graph_paths = {n.key for n in dependency_graph.dependencies(graph_item)}
    states: dict[str, tuple] = {}
    stale_best: tuple | None = None  # (recorded_at, changed, review_id)
    for record in ledger.records:
        if (
            not isinstance(record, ReviewDecisionRecord)
            or record.status != "accepted"
            or record.domain != "npc_finding"
            or record.disposition != "document_signoff"
        ):
            continue
        try:
            if record.review_id not in states:
                states[record.review_id] = read_review_state(root, record.review_id, with_custody=True)
            manifest, items, events, stale, custody = states[record.review_id]
        except (OSError, ValueError):
            continue
        item = next(
            (
                candidate
                for candidate in items
                if candidate.item_id == record.item_id
                and candidate.revision == record.item_revision
                and candidate.review_digest == record.review_digest
            ),
            None,
        )
        if item is None:
            continue
        current = next(
            (
                event
                for event in reversed(events)
                if event.get("item_id") == item.item_id
                and event.get("kind") != "rebind"
            ),
            None,
        )
        details = item.proposed_action.details
        binding = next((value for value in item.input_bindings if value.path == relative), None)
        if not (
            current is not None
            and current.get("event_id") == record.event_id
            and current.get("verdict") == "approve"
            and current.get("disposition") == "document_signoff"
            and item.proposed_action.action == "signoff_npc_draft"
            and details.get("draft_path") == relative
            and details.get("draft_sha256") == draft_sha256
            and details.get("verification_complete") is True
            and details.get("mechanical_verdict") == "pass"
            and binding is not None
            and binding.custody_sha256 == draft_sha256
        ):
            continue
        # The record is this draft's exact approval; now only custody can make it stale. The verdict
        # is the one ``custody.stale_report`` gives (so an item with no dependency is stale, and
        # store, refresh and publish cannot disagree); a graph only ever ADDS paths.
        try:
            report = review_custody.stale_report(
                manifest.kind, custody, items, [item.item_id], probe)
            changed_map = {c.path: c.state.value for c in report.stale.get(item.item_id, ())}
            by_path = {s.path: s for s in custody.sources}
            for k in graph_paths:  # graph only adds
                src = by_path.get(k)
                if src is not None:
                    state = probe(src)
                    if state is not review_custody.FileState.current:
                        changed_map[src.path] = state.value
            changed = sorted(changed_map.items())
            custody_stale = item.item_id in report.stale
        except (OSError, ValueError):
            continue
        graph_stale = (dependency_graph is not None and graph_item is not None
                       and dependency_graph.item_stale(graph_item, current_digests or {}))
        if not custody_stale and not changed and record.item_id not in stale and not graph_stale:
            if accept_review is None or accept_review(manifest, custody, items, item, current):
                return SignoffFreshness(True)
        if stale_best is None or record.recorded_at >= stale_best[0]:
            stale_best = (record.recorded_at, tuple(changed), record.review_id, manifest.generation)
    if stale_best is None:
        return SignoffFreshness(False)
    return SignoffFreshness(False, stale_best[1], stale_best[2], stale_best[3])


def _current_draft_signoff(root: Path, draft_path: Path, draft_sha256: str, *,
                           dependency_graph=None, graph_item: str | None = None,
                           current_digests=None) -> bool:
    """Boolean form of :func:`signoff_freshness` (kept for existing callers and the checker seam)."""
    return signoff_freshness(root, draft_path, draft_sha256, dependency_graph=dependency_graph,
                             graph_item=graph_item, current_digests=current_digests).current


def _range_name(npc_range_dir: Path) -> str:
    return Path(npc_range_dir).name


def _decode_text(data: bytes) -> str:
    return data.decode().replace("\r\n", "\n").replace("\r", "\n")


def reviewed_gm_body(composition: bytes) -> str | None:
    """Render the body from exact GM composition bytes using existing publication rules."""
    text = _decode_text(composition)
    m = _GM_HEADER_RE.match(text)
    return rewrite_manual_citations(text[m.end():]) if m is not None else None


def _plan_summary_native(root: Path, npc_range_dir: Path, stem: str, subject: str, item: PublishItem,
                         signoff_checker: Callable[[Path, str], "bool | SignoffFreshness"],
                         verification: Mapping[str, str | None] | None = None) -> None:
    gm_path = Path(npc_range_dir) / npc_compose.GM_DIR / f"{stem}.md"
    text = gm_path.read_text(encoding="utf-8")
    m = _GM_HEADER_RE.match(text)
    if m is None:
        item.refusal = (
            f"{schema.display_path(gm_path, root)} has no GM-dossier header; run `summary_native npc-compose`"
        )
        return
    if m.group("draft") == "none":
        item.refusal = f"{schema.display_path(gm_path, root)} has no draft dossier behind it (not yet drafted)"
        return
    draft_path = Path(npc_range_dir) / npc_compose.DRAFT_DIR / f"{stem}.md"
    draft_bytes = draft_path.read_bytes() if draft_path.is_file() else None
    dm = _DRAFT_HEADER_RE.match(draft_bytes.decode("utf-8")) if draft_bytes is not None else None
    if dm is None:
        item.refusal = f"{schema.display_path(draft_path, root)}: draft header missing or unreadable; re-run npc-draft"
        return
    draft_sha256 = sha256_text(draft_bytes)
    item.draft_sha256 = draft_sha256
    item.draft_path = draft_path
    item.candidate_body_sha256 = sha256_text(rewrite_manual_citations(text[m.end():]))
    if m.group("draft") != draft_sha256:
        shown = schema.display_path(draft_path, root)
        item.refusal = (f"draft changed after composition: {shown} (changed); "
                        "run `summary_native npc-compose` and recheck it")
        item.custody_changed = [{"path": shown, "state": "changed"}]
        return
    verdict = read_verdict(npc_range_dir, stem) if verification is None else verification.get(subject)
    if verdict != "pass":
        why = "verification failed" if verdict == "fail" else "not verified"
        report = schema.display_path(Path(npc_range_dir) / npc_compose.DRAFT_DIR / f"{stem}.verify.md", root)
        item.refusal = (
            f"{why}; see {report}" if verdict == "fail" else f"{why}; run `summary_native npc-verify`"
        )
        return
    from pipelines.summary_native.authority import AuthorityError

    try:
        signed = signoff_checker(draft_path, draft_sha256)
    except AuthorityError as exc:
        item.refusal = str(exc)
        return
    if isinstance(signed, SignoffFreshness) and not signed.current and signed.changed:
        item.custody_changed = [{"path": p, "state": st} for p, st in signed.changed]
        rid = signed.review_id or "<review-id>"
        gen = signed.generation if signed.generation is not None else "<n>"
        listed = ", ".join(f"{p} ({st})" for p, st in signed.changed)
        item.refusal = (
            f"NPC_DRAFT_SIGNOFF_STALE: sources changed since review {rid} was built: {listed}; "
            f"run `summary_native review refresh {rid} --expected-generation {gen}`, then re-verify and re-sign"
        )
        return
    if not signed:
        item.refusal = (
            "NPC_DRAFT_SIGNOFF_REQUIRED: exact draft approval is missing or stale; "
            "create a real NPC verification review and run `summary_native review npc sign`"
        )
        return
    verify = VERIFY_PASS
    item.source = SOURCE_SN
    item.body = rewrite_manual_citations(text[m.end():])
    item.facts = PublishFacts(
        source=SOURCE_SN, npc=subject, range=dm.group("range"), run=dm.group("run"),
        draft_sha=m.group("draft"), authored_sha=m.group("authored"), verify=verify,
    )


def _plan_hand_built(root: Path, path: Path, item: PublishItem) -> None:
    try:
        text = npc_authored.read_handbuilt(path)
    except npc_authored.AuthoredError as e:
        item.refusal = str(e)
        return
    item.source = SOURCE_HB
    item.body = text
    item.facts = PublishFacts(
        source=SOURCE_HB, path=schema.display_path(path, root), source_sha=sha256_text(text.encode("utf-8")),
        verify=VERIFY_NA,
    )


# ── Planning ────────────────────────────────────────────────────────────────


def _handbuilt_files(root: Path) -> dict[str, Path]:
    """``{slug: path}`` for each hand-built ``<slug>.md`` (the ``.authored.yaml`` files are not dossiers)."""
    d = Path(root) / schema.AUTHORED_DIR
    return {p.stem: p for p in sorted(d.glob("*.md"))} if d.is_dir() else {}


def _target_check(root: Path, target: Path, slug: str, log: dict[str, dict], item: PublishItem,
                  force: bool, read_target: Callable[[Path], bytes | None] | None = None) -> None:
    """Refuse (or note a forced override of) a foreign or hand-edited target."""
    shown = schema.display_path(target, root)
    try:
        if read_target is None:
            if not target.is_file():
                return
            existing = target.read_text(encoding="utf-8")
        else:
            data = read_target(target)
            if data is None:
                return
            existing = _decode_text(data)
    except (OSError, UnicodeDecodeError):
        existing = ""
    actual, in_header = published_body_sha(existing)
    if actual is None:
        reason, tag = (
            f"{shown} exists and was not published by summary_native (no provenance header)",
            "foreign target",
        )
    else:
        recorded = (log.get(slug) or {}).get("published_sha256") or in_header
        if actual == recorded:
            return
        reason, tag = (
            f"{shown} was edited by hand since it was published; move the correction into "
            f"{schema.AUTHORED_DIR}/{slug}.authored.yaml",
            "hand-edited target",
        )
    if force:
        item.forced.append(tag)
    else:
        item.refusal = reason


def plan_publish(
    root: Path,
    npc_range_dir: Path,
    *,
    names: Iterable[str] = (),
    all_: bool = False,
    authored_all: bool = False,
    source: str | None = None,
    force: bool = False,
    aliases: dict[str, str] | None = None,
    registry_npcs: Iterable[str] = (),
    dependency_graph=None,
    current_digests=None,
    verification: Mapping[str, str | None] | None = None,
    published_log: dict[str, dict] | None = None,
    read_target: Callable[[Path], bytes | None] | None = None,
    retired: dict[str, dict] | None = None,
    _signoff_checker: Callable[[Path, str], bool] | None = None,
) -> list[PublishItem]:
    """Resolve the selection into one ``PublishItem`` per NPC (refusal or ready to write).

    Raises ``PublishRefusal`` for no selection, a bad ``source`` or an unreadable log.
    Writes nothing.
    """
    root, npc_range_dir = Path(root).resolve(), Path(npc_range_dir).resolve()
    probe = None

    def _default_checker(path: Path, digest: str) -> "bool | SignoffFreshness":
        # Freshness is computed ONCE per NPC, on one probe shared by the whole call. A supplied
        # ``_signoff_checker`` (the seam) never reaches here: its answer is final.
        nonlocal probe
        graph_kw: dict = {}
        if dependency_graph is not None:
            graph_kw = dict(dependency_graph=dependency_graph, graph_item=Path(path).stem,
                            current_digests=current_digests)
        if probe is None:
            from pipelines.summary_native.review import custody as review_custody
            probe = review_custody.disk_probe(root)
        return signoff_freshness(root, path, digest, probe=probe, **graph_kw)

    signoff_checker = _signoff_checker or _default_checker
    names = [n for n in names if n and n.strip()]
    if not (names or all_ or authored_all):
        raise PublishRefusal("no selection: give --name NAME, --all or --authored-all (publishing is always explicit)")
    if source is not None and source not in SOURCES:
        raise PublishRefusal(f"--source must be one of {', '.join(SOURCES)}")
    log = read_publish_log(root, npc_range_dir.parent) if published_log is None else published_log
    retired = read_retired(root) if retired is None else retired
    known = npc_compose.known_npcs(npc_range_dir)  # {stem: subject}
    by_name = {subject.casefold(): stem for stem, subject in known.items()}
    gm_exists = lambda stem: (npc_range_dir / npc_compose.GM_DIR / f"{stem}.md").is_file()  # noqa: E731
    handbuilt = _handbuilt_files(root)
    collisions = npc_slug.slug_collisions([*known.values(), *registry_npcs])

    # Selection -> ordered, de-duplicated (slug, display name, stem-or-None)
    chosen: dict[str, tuple[str, str | None]] = {}

    def add(slug: str, display: str, stem: str | None) -> None:
        if slug not in chosen:
            chosen[slug] = (display, stem)

    items: list[PublishItem] = []
    for name in names:
        key = name.strip().casefold()
        stem = by_name.get(key) or by_name.get((aliases or {}).get(key, "").casefold())
        if stem is not None:
            add(npc_slug.slug_for(known[stem]), known[stem], stem)
        elif npc_slug.slug_for(name) in handbuilt:
            add(npc_slug.slug_for(name), name.strip(), None)
        else:
            items.append(PublishItem(
                name=name.strip(), slug=npc_slug.slug_for(name),
                refusal=f"no GM dossier in {_range_name(npc_range_dir)} and no hand-built dossier for this name",
            ))
    if all_:
        for stem in sorted(known, key=lambda s: (known[s].casefold(), s)):
            if gm_exists(stem):
                add(npc_slug.slug_for(known[stem]), known[stem], stem)
    if authored_all:
        stem_by_slug = {npc_slug.slug_for(subject): stem for stem, subject in known.items()}
        for slug in handbuilt:
            stem = stem_by_slug.get(slug)
            add(slug, known[stem] if stem else slug, stem)

    for slug, (display, stem) in chosen.items():
        item = PublishItem(name=display, slug=slug, target=root / schema.NPCS_DIR / f"{slug}.md")
        items.append(item)
        if slug in retired:
            item.refusal = retired_refusal(slug, retired[slug])
            continue
        if slug in collisions:
            item.refusal = f"slug collision: {', '.join(collisions[slug])} all map to '{slug}'"
            continue
        gm_path = npc_range_dir / npc_compose.GM_DIR / f"{stem}.md" if stem else None
        sn_real = bool(stem and gm_exists(stem) and "draft sha256: none" not in
                       gm_path.read_text(encoding="utf-8").split("\n", 1)[0])
        hb_path = handbuilt.get(slug)
        if sn_real and hb_path is not None and source is None:
            item.refusal = (
                f"both sources exist: {schema.display_path(gm_path, root)} and "
                f"{schema.display_path(hb_path, root)}; choose with --source summary_native|hand-built"
            )
            continue
        pick = source or (SOURCE_SN if sn_real else SOURCE_HB if hb_path is not None else SOURCE_SN)
        if pick == SOURCE_HB:
            if hb_path is None:
                item.refusal = f"no hand-built dossier {schema.AUTHORED_DIR}/{slug}.md"
                continue
            _plan_hand_built(root, hb_path, item)
        else:
            if stem is None or not gm_exists(stem):
                item.refusal = f"no GM dossier in {_range_name(npc_range_dir)}; run `summary_native npc-draft`"
                continue
            _plan_summary_native(root, npc_range_dir, stem, display, item, signoff_checker, verification)
        if item.refusal is None:
            _target_check(root, item.target, slug, log, item, force, read_target)
    return items




# ── Publishing ──────────────────────────────────────────────────────────────


def _receipt_path(receipt_dir: Path, slug: str) -> Path:
    return Path(receipt_dir) / f"{slug}.json"


def _intent_path(receipt_dir: Path, slug: str) -> Path:
    return Path(receipt_dir) / f"{slug}.intent.json"


def _put_revisioned(receipt_dir: Path, path: Path, text: str) -> None:
    """Write a receipt/intent, first keeping the one it replaces as ``history/<name>.r<N>.json``.

    ``<slug>.json`` stays the latest (what readers consult); nothing a member ever recorded is lost
    to a later attempt (spec 039 FR-019: honest receipts).
    """
    path = Path(path)
    if path.is_file():
        if path.read_text(encoding="utf-8") == text:
            return
        hist = Path(receipt_dir) / "history"
        hist.mkdir(parents=True, exist_ok=True)
        n = len(list(hist.glob(f"{path.stem}.r*.json"))) + 1
        _put(hist / f"{path.stem}.r{n}.json", path.read_text(encoding="utf-8"))
    _put(path, text)


def _dumps(obj: dict) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def correction_artifact_paths(entry: dict, slug: str, read: Callable[[str], bytes | None]) -> dict[str, str]:
    """Validate retained corrected artifacts, independently of chapter coverage."""
    artifacts = entry.get("correction_artifacts")
    if artifacts is None:
        return {}
    receipt = entry.get("correction_head")
    base = f"docs/npcs/summary_native/corrections/receipts"
    if (not isinstance(receipt, str) or not re.fullmatch(
        rf"{base}/[0-9a-f]{{64}}/{re.escape(slug)}/receipt.json", receipt,
    ) or not isinstance(artifacts, dict)
            or set(artifacts) != {"draft", "composition", "evidence", "verification"}):
        raise ValueError(f"invalid correction artifact locator for {slug}")
    evidence = read(receipt)
    try:
        record = json.loads(evidence) if evidence is not None else None
    except (ValueError, UnicodeError) as exc:
        raise ValueError(f"invalid correction receipt for {slug}") from exc
    if (not isinstance(record, dict) or record.get("kind") != "correction"
            or record.get("slug") != slug or record.get("publication") != entry
            or record.get("artifacts") != artifacts):
        raise ValueError(f"missing or changed correction receipt for {slug}")
    result = {}
    for kind, record in artifacts.items():
        path = f"{receipt.rsplit('/', 1)[0]}/{kind}.md"
        data = read(path)
        if (not isinstance(record, dict) or record.get("path") != path
                or data is None or sha256_text(data) != record.get("sha256")):
            raise ValueError(f"missing or changed corrected {kind} for {slug}")
        result[kind] = path
    return result


def publication_entry(item: PublishItem, stamp: str, *, supersedes: dict | None = None,
                      correction_head: str | None = None) -> dict:
    """The ordinary publish log entry for a fully validated NPC plan item.

    ``supersedes`` (spec 050) names the predecessor a rename retired; it is absent for an ordinary publication.
    """
    entry = {
        "source": item.source, "range": item.facts.range, "run": item.facts.run,
        "published_sha256": sha256_text(item.body), "published_at": stamp,
    }
    if supersedes is not None:
        entry["supersedes"] = supersedes
    if correction_head is not None:
        entry["correction_head"] = correction_head
    return entry


def publication_receipt(item: PublishItem, stamp: str, outcome: str, reason: str | None, **extra) -> dict:
    """The existing ordinary NPC member receipt, independent of storage."""
    facts = item.facts
    receipt = {
        "slug": item.slug, "name": item.name, "outcome": outcome, "reason": reason,
        "source": item.source, "range": facts.range if facts else None, "run": facts.run if facts else None,
        "draft_sha256": facts.draft_sha if facts else item.draft_sha256,
        "body_sha256": sha256_text(item.body) if item.body is not None else item.candidate_body_sha256,
        "intent_id": None, "reconciled": False, "at": stamp,
    }
    if item.custody_changed:
        receipt["custody_changed"] = item.custody_changed
    return {**receipt, **extra}


def prepare_member_publication(item: PublishItem, stamp: str,
                               previous: dict | None = None) -> tuple[bytes, dict, bytes]:
    """Render the already approved target, log entry and ordinary receipt.

    ``previous`` is the slug's existing log entry: a republish carries its ``supersedes`` lineage forward.
    """
    prior = previous or {}
    entry = publication_entry(item, stamp, supersedes=prior.get("supersedes"),
                              correction_head=prior.get("correction_head"))
    digest = entry["published_sha256"]
    rendered = render_published(item.source, item.body, item.facts).encode()
    receipt = publication_receipt(
        item, stamp, "published", None, intent_id=f"{item.slug}-{digest[:12]}-{stamp}",
        target_sha256=digest, log_sha256=sha256_text(_dumps(entry)),
    )
    return rendered, entry, _dumps(receipt).encode()


def reconcile(root: Path, npc_range_dir: Path, receipt_dir: Path, *,
              now: Callable[[], datetime] | None = None) -> list[dict]:
    """Finish members whose publication was interrupted (spec 039 FR-019, C1).

    A member with an intent record and no receipt for that intent was interrupted. If its target
    now holds exactly the intended body the log is brought up to date from the intent and a
    ``published`` receipt (``reconciled: true``) is written; the target is NOT rewritten. If the
    target does not hold the intended body, nothing was published: a ``failed`` receipt says so.
    Returns the receipts written.
    """
    root, npc_range_dir, receipt_dir = Path(root), Path(npc_range_dir), Path(receipt_dir)
    out: list[dict] = []
    if not receipt_dir.is_dir():
        return out
    stamp = lambda: (now or (lambda: datetime.now(timezone.utc)))().isoformat(timespec="seconds")  # noqa: E731
    for ipath in sorted(receipt_dir.glob("*.intent.json")):
        intent = _read_json(ipath)
        if not intent or "slug" not in intent:
            continue
        slug = intent["slug"]
        done = _read_json(_receipt_path(receipt_dir, slug))
        if done and done.get("intent_id") == intent.get("intent_id"):
            continue
        target = root / schema.NPCS_DIR / f"{slug}.md"
        body_sha = None
        if target.is_file():
            try:
                body_sha, _ = published_body_sha(target.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                body_sha = None
        receipt = {k: intent.get(k) for k in ("slug", "name", "source", "range", "run", "draft_sha256")}
        receipt.update({"intent_id": intent.get("intent_id"), "at": stamp(), "reconciled": True,
                        "body_sha256": intent.get("published_sha256")})
        if body_sha is not None and body_sha == intent.get("published_sha256"):
            log = read_publish_log(root, npc_range_dir.parent)
            entry = dict(intent["log_entry"])
            if log.get(slug) != entry:
                log[slug] = entry
                write_publish_log(npc_range_dir.parent, log)
            receipt.update({"outcome": "published", "reason": None, "target_sha256": body_sha,
                            "log_sha256": sha256_text(_dumps(entry))})
        else:
            receipt.update({"outcome": "failed", "target_sha256": body_sha,
                            "reason": "interrupted before the target held the intended body; nothing was published"})
        _put_revisioned(receipt_dir, _receipt_path(receipt_dir, slug), _dumps(receipt))
        out.append(receipt)
    return out


def publish(
    root: Path,
    npc_range_dir: Path,
    *,
    names: Iterable[str] = (),
    all_: bool = False,
    authored_all: bool = False,
    source: str | None = None,
    force: bool = False,
    aliases: dict[str, str] | None = None,
    registry_npcs: Iterable[str] = (),
    now: Callable[[], datetime] | None = None,
    dependency_graph=None,
    current_digests=None,
    receipt_dir: Path | None = None,
    hold: dict[str, str] | None = None,
    _signoff_checker: Callable[[Path, str], bool] | None = None,
) -> list[PublishResult]:
    """Publish every selected NPC that passes its checks; return one result per NPC.

    Members are independent, not a batch: a refusal or an error for one NPC never stops or undoes
    the others, and there is no group atomicity. The caller exits 2 when any result is not
    ``published``. Raises ``PublishRefusal`` (nothing written) when the request as a whole is
    refused. Nothing is ever deleted.

    ``receipt_dir`` (spec 039) adds one durable receipt per member (``published`` | ``held`` |
    ``failed``, with hashes) and makes the write recoverable: an intent record is written before
    the target, and a later call first runs ``reconcile`` so a crash between the target write and
    the publish-log update is repaired from the intent instead of re-writing the target.
    ``hold`` (slug -> reason) holds those members without writing anything, each with its own
    ``held`` receipt: a caller's per-member gate (a review decision that is not an approval) stops that
    member only, never the others.
    ``dependency_graph``/``current_digests`` scope sign-off freshness to each item's own
    dependencies (see ``_current_draft_signoff``; items are keyed by draft stem).
    """
    root, npc_range_dir = Path(root).resolve(), Path(npc_range_dir).resolve()

    def write() -> list[PublishResult]:
        clock = now or (lambda: datetime.now(timezone.utc))
        if receipt_dir is not None:
            reconcile(root, npc_range_dir, receipt_dir, now=now)
        items = plan_publish(
            root, npc_range_dir, names=names, all_=all_, authored_all=authored_all, source=source,
            force=force, aliases=aliases, registry_npcs=registry_npcs,
            dependency_graph=dependency_graph, current_digests=current_digests,
            _signoff_checker=_signoff_checker,
        )
        for it in items:
            if hold and it.slug in hold and it.refusal is None:
                it.refusal = hold[it.slug]
        log = read_publish_log(root, npc_range_dir.parent)
        results = []

        def receipt_for(it: PublishItem, outcome: str, reason: str | None, **extra) -> dict | None:
            if receipt_dir is None:
                return None
            rec = publication_receipt(it, clock().isoformat(timespec="seconds"), outcome, reason, **extra)
            _put_revisioned(receipt_dir, _receipt_path(receipt_dir, it.slug), _dumps(rec))
            return rec

        for it in items:
            if it.refusal is not None:
                results.append(PublishResult(it.name, it.slug, it.source, False, it.refusal,
                                             receipt=receipt_for(it, "held", it.refusal)))
                continue
            try:
                text = render_published(it.source, it.body, it.facts)
                stamp = clock().isoformat(timespec="seconds")
                prior = log.get(it.slug) or {}
                entry = publication_entry(it, stamp, supersedes=prior.get("supersedes"),
                                          correction_head=prior.get("correction_head"))
                intent_id = f"{it.slug}-{entry['published_sha256'][:12]}-{stamp}"
                if (receipt_dir is not None and it.target.is_file()
                        and it.target.read_text(encoding="utf-8") == text
                        and (log.get(it.slug) or {}).get("published_sha256") == entry["published_sha256"]):
                    # idempotent: exactly this publication is already in place; write nothing
                    # keep the intent this receipt answers: dropping it would make an already
                    # reconciled interrupted publication look unreconciled again
                    prior = _read_json(_receipt_path(receipt_dir, it.slug)) if receipt_dir is not None else None
                    rec = receipt_for(it, "published", None, intent_id=(prior or {}).get("intent_id"),
                                      reconciled=bool((prior or {}).get("reconciled")), idempotent=True,
                                      target_sha256=entry["published_sha256"],
                                      log_sha256=sha256_text(_dumps(log[it.slug])))
                    results.append(PublishResult(it.name, it.slug, it.source, True, None, tuple(it.forced),
                                                 outcome="published", receipt=rec))
                    continue
                if it.source == SOURCE_SN and it.draft_path is not None:
                    shown = schema.display_path(it.draft_path, root)
                    try:
                        now_sha = sha256_text(Path(it.draft_path).read_bytes())
                        state = None if now_sha == it.draft_sha256 else "changed"
                    except OSError:
                        state = "missing"
                    if state is not None:
                        it.custody_changed = [{"path": shown, "state": state}]
                        reason = (f"NPC_DRAFT_CHANGED_AT_WRITE: {shown} changed after its sign-off was "
                                  "checked; nothing was written for this NPC")
                        results.append(PublishResult(it.name, it.slug, it.source, False, reason,
                                                     receipt=receipt_for(it, "held", reason)))
                        continue
                if receipt_dir is not None:
                    _put_revisioned(receipt_dir, _intent_path(receipt_dir, it.slug), _dumps({
                        "intent_id": intent_id, "slug": it.slug, "name": it.name, "source": it.source,
                        "range": it.facts.range, "run": it.facts.run, "draft_sha256": it.facts.draft_sha,
                        "published_sha256": entry["published_sha256"], "log_entry": entry}))
                _put(it.target, text)
                log[it.slug] = entry
                write_publish_log(npc_range_dir.parent, log)
            except Exception as exc:  # noqa: BLE001 - a member failure never stops the others
                if receipt_dir is None:
                    raise  # full mode (no intent/receipt to reconcile from) behaves exactly as before
                reason = f"failed while writing ({type(exc).__name__}); re-run to reconcile"
                try:
                    rec = receipt_for(it, "failed", reason)
                except Exception:  # noqa: BLE001
                    rec = None
                log = read_publish_log(root, npc_range_dir.parent)
                results.append(PublishResult(it.name, it.slug, it.source, False, reason,
                                             outcome="failed", receipt=rec))
                continue
            rec = receipt_for(it, "published", None, intent_id=intent_id,
                              target_sha256=sha256_text(it.body),
                              log_sha256=sha256_text(_dumps(entry)))
            results.append(PublishResult(it.name, it.slug, it.source, True, None, tuple(it.forced),
                                         outcome="published", receipt=rec))
        return results

    if _signoff_checker is not None:
        return write()
    from pipelines.summary_native.authority_apply import authority_lock, require_no_pending_transaction

    with authority_lock(root, exclusive=True):
        require_no_pending_transaction(root)
        return write()
