"""Mechanical trust report for an NPC draft dossier (spec 032 T028, research R10, FR-024).

Deterministic. No model, never edits a draft. Reports, with the draft line of each:

* ``invalid`` / ``outside-evidence`` citations;
* ``not-found`` quotes (not verbatim in this NPC's evidence) and ``citation-mismatch`` quotes
  (verbatim, but not in the item the citation names);
* ``uncited`` History bullets (a bullet with cited bullets nested under it is a label);
* manual edits ``dropped`` (never cited) or cited ``invalid``;
* ``placeholder-speaker``: a Notable Quote whose attribution names nobody (empty, ``Speaker``,
  ``Unknown``, ``???`` ... see ``schema.PLACEHOLDER_SPEAKERS``). Failing since #634.

``typography-normalised`` quotes and ``status-claim-unsupported`` wording are advisories: they
never change the verdict.

The quote and citation primitives are ``npc_check``'s, shared with the chunked map check.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from campaignlib.util import atomic_write_text
from pipelines.summary_native import npc_check, npc_link, parse, schema
from pipelines.summary_native.delta.evidence import EvidenceIndex as CorpusEvidence
from pipelines.summary_native.delta.evidence import FullEvidence
from pipelines.summary_native.noise import CLASSES, CheckAccounting, NoiseRecord
from pipelines.summary_native.scheduler import FailureEnvelope

PASS, FAIL = "pass", "fail"
INVALID = "invalid"
OUTSIDE_EVIDENCE = "outside-evidence"
NOT_FOUND = npc_check.NOT_FOUND
CITATION_MISMATCH = npc_check.CITATION_MISMATCH
UNCITED = "uncited"
MANUAL_DROPPED = "manual-dropped"
MANUAL_INVALID = "manual-invalid"
TYPOGRAPHY = npc_check.TYPOGRAPHY
STATUS_UNSUPPORTED = "status-claim-unsupported"
PLACEHOLDER = "placeholder-speaker"
# PLACEHOLDER is a failing code since #634 (a Notable Quote must name its speaker).
FAIL_CODES = (INVALID, OUTSIDE_EVIDENCE, NOT_FOUND, CITATION_MISMATCH, UNCITED, MANUAL_DROPPED, MANUAL_INVALID, PLACEHOLDER)

STATUS_WORDS = ("alive", "dead", "died", "killed", "slain", "missing", "departed", "captured", "freed")
USED_NOT_MEANING = (
    "This check confirms each manual edit was used (cited at least once). It does not confirm "
    "that the edit's meaning survived the rewrite: read each cited passage beside its edit."
)
_STATUS_RE = re.compile(r"\b(" + "|".join(STATUS_WORDS) + r")\b", re.IGNORECASE)
LAST_STATE = "## Last Observed State"

CITATION_CHECK = "citation"
QUOTE_CHECK = "quote"
HISTORY_CHECK = "history"
MANUAL_CHECK = "manual"
STATUS_CHECK = "status-word"
CLAIM_CHECK = "claim-comparison"
CLAIM_CODES = ("number-inconsistency", "ordinal-inconsistency", "same-citation-inconsistency")
VERIFIER_REVISION = "quote-attribution-3"
CHECK_IDS = (
    CITATION_CHECK,
    QUOTE_CHECK,
    HISTORY_CHECK,
    MANUAL_CHECK,
    STATUS_CHECK,
    CLAIM_CHECK,
)

# The detailed mechanical codes remain the durable evidence vocabulary.  This
# mapping adds the #523 review axis without flattening distinct diagnostics.
_VERIFIER_TAXONOMY = {
    INVALID: "missing_source",
    OUTSIDE_EVIDENCE: "missing_source",
    CITATION_MISMATCH: "missing_source",
    UNCITED: "missing_source",
    MANUAL_INVALID: "missing_source",
    NOT_FOUND: "unsupported_or_contradicted",
    MANUAL_DROPPED: "unsupported_or_contradicted",
    STATUS_UNSUPPORTED: "citation_non_entailment",
    **dict.fromkeys(CLAIM_CODES, "citation_non_entailment"),
    TYPOGRAPHY: "presentation_only",
    PLACEHOLDER: "missing_source",  # a quote with no real speaker: a missing attribution (#634)
    "superseded-claim": "superseded_claim",
    "knowledge-leak": "knowledge_leak",
    "missing-source": "missing_source",
    "verifier-transport-or-protocol": "verifier_transport_or_protocol",
}


def verifier_category(code: str) -> str:
    """Return the shared #523 category while retaining ``code`` as detail."""
    return _VERIFIER_TAXONOMY.get(code, "verifier_transport_or_protocol")


def failure_envelopes(result: "VerificationResult") -> list[FailureEnvelope]:
    """Project deterministic verifier findings onto the shared two-axis report.

    One envelope is retained per existing finding, so callers can group by the
    shared category while still linking a GM to the original line and code.
    """
    envelopes = []
    for finding in [*result.failures, *result.advisories]:
        category = verifier_category(finding.code)
        envelopes.append(FailureEnvelope(
            "verifier_finding", finding.code, finding.detail or finding.text,
            verifier_category=category,
        ))
    return envelopes


@dataclass(frozen=True)
class CorpusIndex:
    """What exists in the in-range corpus: chapters and scene ids."""

    chapters: frozenset[int]
    scenes: frozenset[str]

    @property
    def targets(self) -> frozenset[tuple[int, str]]:
        t = {(c, "entry") for c in self.chapters} | {(c, "moment") for c in self.chapters}
        t |= {(int(s[:3]), s) for s in self.scenes}
        return frozenset(t)

    @classmethod
    def from_parsed(cls, files) -> "CorpusIndex":
        chapters, scenes = set(), set()
        for pf in files:
            ch = pf.title_chapter if pf.title_chapter is not None else pf.prefix_chapter
            if ch is not None:
                chapters.add(int(ch))
            scenes.update(s.source_scene_id for s in pf.scenes if s.source_scene_id)
        return cls(frozenset(chapters), frozenset(scenes))


def load_summaries_text(paths) -> str:
    return "\n".join(Path(p).read_text(encoding="utf-8") for p in sorted(paths))


@dataclass(frozen=True)
class Finding:
    code: str
    line: int  # 1-based line of the draft file; 0 when the finding is about the draft as a whole
    text: str
    detail: str = ""
    section: str = ""
    position: int = 0  # 0-based sentence index on the draft line
    targets: tuple[str, ...] = ()
    excerpt: str = ""
    tokens: tuple[str, ...] = ()
    checked_bullet: str = ""
    comparison_target: str = ""


@dataclass(frozen=True)
class ManualUse:
    n: int
    text: str
    cited: tuple[tuple[int, str], ...]  # (draft line, that line's text)


@dataclass
class VerificationResult:
    verdict: str
    failures: list[Finding]
    advisories: list[Finding]
    counts: dict[str, int]  # every FAIL_CODE, plus typography-normalised, status-claim-unsupported
    totals: dict = field(default_factory=dict)
    manual: list[ManualUse] = field(default_factory=list)
    noise: tuple = ()  # noise.NoiseRecord, spec 041
    accounting: dict = field(default_factory=dict)  # check id -> CheckAccounting.to_dict()
    number_findings: tuple = ()  # legacy journals only
    check_ids: tuple[str, ...] = ()
    restricted_evidence: bool = False

    @property
    def passed(self) -> bool:
        return self.verdict == PASS

    def to_dict(self) -> dict:
        extra = ({"number_findings": [f.__dict__ for f in self.number_findings]}
                 if self.number_findings else {})
        return {
            **extra,
            **({"check_ids": list(self.check_ids)} if self.check_ids else {}),
            **({"restricted_evidence": True} if self.restricted_evidence else {}),
            "verdict": self.verdict,
            "counts": dict(sorted(self.counts.items())),
            "totals": self.totals,
            "failures": [f.__dict__ for f in self.failures],
            "advisories": [f.__dict__ for f in self.advisories],
            "manual": [
                {"n": m.n, "text": m.text, "cited": [list(c) for c in m.cited]} for m in self.manual
            ],
            "noise": [r.to_dict() for r in self.noise],
            "accounting": {k: dict(v) for k, v in self.accounting.items()},
        }

    @classmethod
    def from_dict(cls, value: dict) -> "VerificationResult":
        """Rehydrate a journaled deterministic result without rerunning it.

        Verification journals are an observable cache only when the caller has
        separately established that the corresponding draft and report artifact
        are current.  Keeping this conversion here lets the resume path retain
        the normal reporting behaviour while making no local verifier call.
        """
        def finding(raw: dict) -> Finding:
            return Finding(
                str(raw.get("code", "")), int(raw.get("line", 0)),
                str(raw.get("text", "")), str(raw.get("detail", "")),
                section=str(raw.get("section", "")), position=int(raw.get("position", 0)),
                targets=tuple(raw.get("targets", ())), excerpt=str(raw.get("excerpt", "")),
                tokens=tuple(raw.get("tokens", ())), checked_bullet=str(raw.get("checked_bullet", "")),
                comparison_target=str(raw.get("comparison_target", "")),
            )

        def manual(raw: dict) -> ManualUse:
            return ManualUse(
                int(raw.get("n", 0)), str(raw.get("text", "")),
                tuple((int(pair[0]), str(pair[1])) for pair in raw.get("cited", []) if len(pair) == 2),
            )

        return cls(
            str(value.get("verdict", FAIL)),
            [finding(raw) for raw in value.get("failures", []) if isinstance(raw, dict)],
            [finding(raw) for raw in value.get("advisories", []) if isinstance(raw, dict)],
            {str(key): int(count) for key, count in value.get("counts", {}).items()},
            dict(value.get("totals", {})),
            [manual(raw) for raw in value.get("manual", []) if isinstance(raw, dict)],
            tuple(NoiseRecord.from_dict(raw) for raw in value.get("noise", []) if isinstance(raw, dict)),
            {str(k): dict(v) for k, v in value.get("accounting", {}).items() if isinstance(v, dict)},
            tuple(finding(raw) for raw in value.get("number_findings", []) if isinstance(raw, dict)),
            tuple(value.get("check_ids", ())),
            bool(value.get("restricted_evidence", False)),
        )

    def summary_line(self) -> str:
        c = self.counts
        if self.passed:
            bits = []
        else:
            bits = [f"{k} {c[k]}" for k in FAIL_CODES if c.get(k)]
        adv = [f"{k} {c[k]}" for k in (TYPOGRAPHY, STATUS_UNSUPPORTED, *CLAIM_CODES) if c.get(k)]
        head = f"{self.verdict} ({', '.join(bits)})" if bits else self.verdict
        return head + (f"; advisories: {', '.join(adv)}" if adv else "")


def _strip_frontmatter(text: str) -> str:
    return npc_link.split_frontmatter(text)[1] if text.startswith("---\n") else text


@dataclass(frozen=True)
class VerificationContext:
    """Parsed immutable inputs shared by independently runnable checks."""

    draft_text: str
    evidence: npc_check.EvidenceIndex
    corpus_index: CorpusIndex
    summaries_text: str
    manual: tuple[str, ...]
    lines: tuple[str, ...]
    sections: dict[str, tuple[int, list[str]]]
    body_start: int

    @property
    def corpus_evidence(self) -> CorpusEvidence:
        """The evidence index the citation check consults (spec 039 R2).

        A bare ``CorpusIndex`` is a full-mode corpus and is wrapped in ``FullEvidence``
        (identical ``targets``); an index that already declares a ``kind`` is used as is.
        """
        index = self.corpus_index
        return index if hasattr(index, "kind") else FullEvidence(index)


    @cached_property
    def admitted_evidence(self) -> npc_check.EvidenceIndex:
        """Use only the evidence selected for this verifier's scope."""
        corpus = self.corpus_evidence
        if corpus.kind == "sparse":
            # Sparse inputs can admit only part of a scene otherwise present in the dossier.
            by_target = {}
            for span in corpus.spans:
                by_target.setdefault(span.target, []).append(span)
            return npc_check.EvidenceIndex(tuple(
                npc_check.Item(item.chapter, item.target, item.kind, "\n".join(s.span for s in spans))
                for item in self.evidence.items
                if (spans := by_target.get((item.chapter, item.target)))
            ))
        targets = corpus.targets
        return npc_check.EvidenceIndex(tuple(
            item for item in self.evidence.items if (item.chapter, item.target) in targets
        ))


    @property
    def restricted_evidence(self) -> bool:
        return self.corpus_evidence.kind == "sparse" or self.admitted_evidence != self.evidence


@dataclass
class ScopedCheckResult:
    failures: list[Finding] = field(default_factory=list)
    advisories: list[Finding] = field(default_factory=list)
    totals: dict = field(default_factory=dict)
    manual: list[ManualUse] = field(default_factory=list)
    noise: tuple = ()  # noise.NoiseRecord, spec 041
    accounting: dict = field(default_factory=dict)  # check id -> CheckAccounting.to_dict()


def build_context(
    draft_text: str,
    evidence_dossier: str,
    corpus_index: CorpusIndex,
    summaries_text: str,
    manual: list[str],
) -> VerificationContext:
    """Parse shared inputs without running any verification check."""

    evidence = npc_check.EvidenceIndex.of(npc_check.split_chapters(_strip_frontmatter(evidence_dossier)))
    lines = tuple(draft_text.splitlines())
    sections = npc_check.parse_sections(draft_text)
    body_start = next((n for n, ln in enumerate(lines) if ln.startswith("## ")), len(lines))
    return VerificationContext(
        draft_text=draft_text,
        evidence=evidence,
        corpus_index=corpus_index,
        summaries_text=summaries_text,
        manual=tuple(manual),
        lines=lines,
        sections=sections,
        body_start=body_start,
    )


def check_citations(context: VerificationContext) -> ScopedCheckResult:
    """Check only corpus/evidence membership of source citations."""

    n_cites = n_valid = 0
    failures: list[Finding] = []
    corpus_targets = context.corpus_evidence.targets
    for n in range(context.body_start, len(context.lines)):
        for bracket, (ch, tgt) in npc_check.citation_parts(context.lines[n]):
            n_cites += 1
            if (
                ch < 0
                or not npc_check.scene_chapter_ok(ch, tgt)
                or (ch, tgt) not in corpus_targets
            ):
                detail = "not in the in-range corpus"
                if ch < 0 and re.search(r"; manual \d+(?:;|\])", bracket):
                    detail = "mixed manual citation; write [ch …] [manual N]"
                failures.append(Finding(INVALID, n + 1, bracket, detail))
            elif (ch, tgt) not in context.evidence.targets:
                failures.append(Finding(OUTSIDE_EVIDENCE, n + 1, bracket, "real, but not in this NPC's evidence"))
            else:
                n_valid += 1
    return ScopedCheckResult(
        failures=failures,
        totals={"citations": n_cites, "citations_valid": n_valid},
    )


def check_quotes(context: VerificationContext) -> ScopedCheckResult:
    """Check only notable quotes, inline quoted spans, and attribution placeholders."""

    evidence = context.admitted_evidence
    summaries = evidence.text if context.restricted_evidence else context.summaries_text
    failures: list[Finding] = []
    advisories: list[Finding] = []
    by_source: dict[str, int] = {}
    quote_lines: set[int] = set()
    n_quotes = 0
    first, qlines = context.sections.get(schema.MAP_SECTIONS[1], (0, []))
    orphans: list[tuple[int, str]] = []
    for q in npc_check.quotes_in(qlines, first, orphans=orphans):
        n_quotes += 1
        chk = npc_check.check_quote(q.text, q.attribution, evidence)
        loc = q.line + 1
        if chk.status == NOT_FOUND:
            where = (
                " (verbatim in the summaries, not in this NPC's evidence)"
                if _in_summaries(q.text, summaries)
                else ""
            )
            failures.append(Finding(NOT_FOUND, loc, q.text, chk.detail + where))
        elif chk.status == CITATION_MISMATCH:
            failures.append(Finding(CITATION_MISMATCH, loc, q.text, chk.detail))
        else:
            by_source[chk.source or "unknown"] = by_source.get(chk.source or "unknown", 0) + 1
            if chk.status == TYPOGRAPHY:
                advisories.append(Finding(TYPOGRAPHY, loc, q.text, "differs only in quote marks or apostrophes"))
        if npc_check.placeholder_speaker(q):
            failures.append(Finding(PLACEHOLDER, loc, q.text, "attribution is missing or a placeholder"))
    failures.extend(Finding(PLACEHOLDER, line + 1, text, "attribution has no preceding quote")
                    for line, text in orphans)
    for off, ln in enumerate(qlines):
        if ln.lstrip().startswith(">"):
            quote_lines.add(first + off)
    n_spans = 0
    for n in range(context.body_start, len(context.lines)):
        if n in quote_lines:
            continue
        for span in npc_check.SPAN_RE.findall(context.lines[n]):
            n_spans += 1
            verdict, _ = npc_check.in_evidence(span, evidence)
            if verdict is None:
                failures.append(Finding(NOT_FOUND, n + 1, span, "quoted span not verbatim in this NPC's evidence"))
            elif verdict == TYPOGRAPHY:
                advisories.append(Finding(TYPOGRAPHY, n + 1, span, "differs only in quote marks or apostrophes"))
    return ScopedCheckResult(
        failures=failures,
        advisories=advisories,
        totals={
            "quotes": n_quotes,
            "quotes_by_source": dict(sorted(by_source.items())),
            "quoted_spans": n_spans,
        },
    )


def check_history(context: VerificationContext) -> ScopedCheckResult:
    """Check only leaf History bullets for a source or manual pointer."""

    failures: list[Finding] = []
    first, hlines = context.sections.get(schema.MAP_SECTIONS[0], (0, []))
    bl = npc_check.bullets(hlines, first)
    n_leaf = 0
    for i, b in enumerate(bl):
        has_nested = i + 1 < len(bl) and bl[i + 1].indent > b.indent
        if has_nested:
            continue
        n_leaf += 1
        if not (schema.CITATION_RE.search(b.text) or schema.MANUAL_CITATION_RE.search(b.text)):
            failures.append(Finding(UNCITED, b.line + 1, b.text, "no citation"))
    return ScopedCheckResult(
        failures=failures,
        totals={"history_bullets": n_leaf},
    )


def check_manual(context: VerificationContext) -> ScopedCheckResult:
    """Check only manual pointer bounds and whether each authored edit was retained."""

    failures: list[Finding] = []
    uses = {n: [] for n in range(1, len(context.manual) + 1)}
    for n in range(context.body_start, len(context.lines)):
        for m in schema.MANUAL_CITATION_RE.finditer(context.lines[n]):
            k = int(m.group(1))
            if k in uses:
                uses[k].append((n + 1, context.lines[n].strip()))
            else:
                failures.append(Finding(
                    MANUAL_INVALID,
                    n + 1,
                    m.group(0),
                    f"the authored file has {len(context.manual)} manual edits",
                ))
    manual_uses = []
    for k, text in enumerate(context.manual, 1):
        manual_uses.append(ManualUse(k, text, tuple(dict.fromkeys(uses[k]))))
        if not uses[k]:
            failures.append(Finding(MANUAL_DROPPED, 0, f"manual edit {k}: {text}", "never cited as [manual %d]" % k))
    return ScopedCheckResult(
        failures=failures,
        totals={"manual_edits": len(context.manual)},
        manual=manual_uses,
    )


def check_status_words(context: VerificationContext) -> ScopedCheckResult:
    """Check only deterministic status words against the complete evidence text (spec 041)."""

    from pipelines.summary_native import noise

    findings, records, accounting = noise.classify_status(
        context.draft_text, context.sections, context.admitted_evidence,
        admitted_only=context.restricted_evidence,
    )
    return ScopedCheckResult(
        advisories=findings,
        noise=tuple(records),
        accounting={STATUS_CHECK: accounting.to_dict()},
    )


def check_claim_comparisons(context: VerificationContext) -> ScopedCheckResult:
    """Check cited number/ordinal assertions and concrete same-event disagreements."""
    from pipelines.summary_native import noise

    analysis = noise.analyse_claims(context.draft_text, context.admitted_evidence)
    return ScopedCheckResult(
        advisories=list(analysis.findings),
        noise=analysis.noise,
        accounting={"number": analysis.accounting.to_dict()},
    )


def scoped_checkers() -> dict[str, object]:
    """Return the stable public check-id mapping used by selected reruns."""

    return {
        CITATION_CHECK: check_citations,
        QUOTE_CHECK: check_quotes,
        HISTORY_CHECK: check_history,
        MANUAL_CHECK: check_manual,
        STATUS_CHECK: check_status_words,
        CLAIM_CHECK: check_claim_comparisons,
    }


def verify_scoped(
    draft_text: str,
    evidence_dossier: str,
    corpus_index: CorpusIndex,
    summaries_text: str,
    manual: list[str],
    check_ids,
) -> VerificationResult:
    """Run exactly the named deterministic checks over shared parsed inputs."""

    selected = tuple(check_ids)
    if not selected or len(selected) != len(set(selected)):
        raise ValueError("verification requires unique explicit check ids")
    checkers = scoped_checkers()
    unknown = [check_id for check_id in selected if check_id not in checkers]
    if unknown:
        raise ValueError(f"unknown verification check id: {unknown[0]}")
    context = build_context(
        draft_text,
        evidence_dossier,
        corpus_index,
        summaries_text,
        manual,
    )
    failures: list[Finding] = []
    advisories: list[Finding] = []
    totals: dict = {}
    manual_uses: list[ManualUse] = []
    noise_records: list[NoiseRecord] = []
    accounting: dict = {}
    for check_id in selected:
        result = checkers[check_id](context)
        failures.extend(result.failures)
        advisories.extend(result.advisories)
        totals.update(result.totals)
        noise_records.extend(result.noise)
        accounting.update(result.accounting)
        if check_id == MANUAL_CHECK:
            manual_uses = result.manual

    counts = {k: 0 for k in FAIL_CODES}
    for f in failures:
        counts[f.code] += 1
    for k in (TYPOGRAPHY, STATUS_UNSUPPORTED, *CLAIM_CODES):
        counts[k] = sum(1 for a in advisories if a.code == k)
    return VerificationResult(
        verdict=FAIL if failures else PASS,
        failures=sorted(failures, key=lambda f: (f.line, f.code, f.text)),
        advisories=sorted(advisories, key=lambda f: (f.line, f.position, f.code, f.text)),
        counts=counts,
        totals=totals,
        manual=manual_uses,
        noise=tuple(noise_records),
        accounting=accounting,
        check_ids=selected,
        restricted_evidence=context.restricted_evidence,
    )


def verify(
    draft_text: str,
    evidence_dossier: str,
    corpus_index: CorpusIndex,
    summaries_text: str,
    manual: list[str],
) -> VerificationResult:
    """Run the complete legacy verifier through the scoped check functions."""

    return verify_scoped(
        draft_text,
        evidence_dossier,
        corpus_index,
        summaries_text,
        manual,
        CHECK_IDS,
    )


def _in_summaries(quote: str, summaries_text: str) -> bool:
    inner = npc_check.strip_quote_marks(quote)
    return bool(inner) and npc_check._contains(summaries_text, inner) is not None


def render_verify_md(result: VerificationResult, npc: str = "") -> str:
    out = [f"# Verification: {npc}".rstrip(), "", f"**Verdict: {result.verdict}**", "", "## Totals", ""]
    t = result.totals
    for digest in t.get("applied_edits_sha256", ()):
        out.append(f"- applied edits sha256: {digest}")
    out += [
        f"- citations: {t.get('citations', 0)} ({t.get('citations_valid', 0)} valid)",
        f"- notable quotes: {t.get('quotes', 0)}; by source: {t.get('quotes_by_source') or {}}",
        f"- other quoted spans: {t.get('quoted_spans', 0)}",
        f"- history bullets needing a citation: {t.get('history_bullets', 0)}",
        f"- manual edits: {t.get('manual_edits', 0)}",
        "",
        "## Failures",
        "",
    ]
    if result.failures:
        for f in result.failures:
            at = f"line {f.line}" if f.line else "draft"
            out.append(f"- {f.code} ({at}): {f.text}" + (f" -- {f.detail}" if f.detail else ""))
    else:
        out.append("None.")
    out += ["", "## Manual edits", "", USED_NOT_MEANING, ""]
    if result.manual:
        for m in result.manual:
            out.append(f"- [manual {m.n}] {m.text}")
            if m.cited:
                out += [f"  - line {ln}: {txt}" for ln, txt in m.cited]
            else:
                out.append("  - DROPPED: not cited anywhere in the draft")
    else:
        out.append("None.")
    out += ["", "## Advisories (do not change the verdict)", ""]
    if result.advisories:
        for a in result.advisories:
            location = f"{a.section}, line {a.line}" if a.section else f"line {a.line}"
            out.append(f"- {a.code} ({location}): {a.text}" + (f" -- {a.detail}" if a.detail else ""))
            if a.excerpt:
                out.append(f"  - Cited excerpt ({a.comparison_target}): " + " ".join(a.excerpt.splitlines()))
            if a.checked_bullet:
                out.append(f"  - Checked History bullet: {a.checked_bullet}")
    else:
        out.append("None.")
    out += _noise_section(result)
    return "\n".join(out) + "\n"


def _noise_section(result: VerificationResult) -> list[str]:
    """The ``## Classified noise`` block; empty when nothing was examined (spec 041, T022)."""
    accts = {k: CheckAccounting.from_dict(v) for k, v in result.accounting.items()}
    examined = sum(a.examined for a in accts.values())
    if examined == 0:
        return []
    supported = sum(a.supported for a in accts.values())
    findings = sum(a.findings for a in accts.values())
    counts = {c: sum(a.noise.get(c, 0) for a in accts.values()) for c in CLASSES}
    out = ["", "## Classified noise", ""]
    out += [f"- {c}: {counts[c]}" for c in CLASSES]
    out.append("")
    for r in result.noise:
        by = f" (resolved by: {r.resolved_by})" if r.resolved_by else ""
        out.append(f'- [{r.noise_class}] line {r.line}: "{r.token}" — {r.sentence}{by}')
    if result.noise:
        out.append("")
    if result.number_findings:
        out += ["### Number/ordinal findings (raised in review; do not change the verdict)", ""]
        for f in result.number_findings:
            out.append(f"- {f.code} (line {f.line}): {f.text}" + (f" -- {f.detail}" if f.detail else ""))
        out.append("")
    for key, label in (("number", "number"), (STATUS_CHECK, "status")):
        a = accts.get(key)
        if a is not None and a.examined:
            out.append(f"{label}: examined {a.examined} = supported {a.supported} + noise "
                       f"{sum(a.noise.values())} + findings {a.findings}")
    out.append(f"examined {examined} = supported {supported} + noise {sum(counts.values())} + findings {findings}")
    return out


def load_context(root: Path, report) -> tuple[CorpusIndex, str]:
    """The in-range corpus index and summaries text, from a validation report's input files."""
    files = [parse.parse_file(p, root) for p in sorted(report.input_files)]
    return CorpusIndex.from_parsed(files), load_summaries_text(report.input_files)


def verify_draft(draft_dir: Path, stem: str, subject: str, ev, manual: list[str], ctx) -> VerificationResult:
    """Verify ``<draft_dir>/<stem>.md`` and write ``<stem>.verify.md``. The draft is never touched."""
    index, summaries = ctx
    text = (Path(draft_dir) / f"{stem}.md").read_text(encoding="utf-8")
    result = verify(text, ev.body, index, summaries, manual)
    provenance = text.partition("\n")[0]
    if provenance.startswith("<!-- summary_native npc draft |"):
        hashes = re.findall(r"\| applied edits sha256: ([0-9a-f]{64})(?= \| | -->)", provenance)
        if hashes:
            result.totals["applied_edits_sha256"] = hashes
    atomic_write_text(Path(draft_dir) / f"{stem}.verify.md", render_verify_md(result, subject))
    return result
