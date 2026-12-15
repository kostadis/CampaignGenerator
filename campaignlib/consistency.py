"""Pure prompt and wire-protocol helpers for grouped consistency audits."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import yaml

from campaignlib.util import atomic_write_text


class GroupedConsistencyProtocolError(ValueError):
    """The model response cannot be attributed completely and safely."""


@dataclass(frozen=True)
class ConsistencyDocument:
    """One explicitly selected peer document in a grouped audit."""

    identifier: str
    path: Path
    text: str


@dataclass(frozen=True)
class ParsedFindingSummary:
    """Deterministic parse of a consistency report's findings."""

    issue_count: int
    count_method: str
    issue_lines: tuple[str, ...] = ()
    unparsed: bool = False


@dataclass(frozen=True)
class LoadedContextSource:
    """One context document actually loaded into a consistency audit prompt."""

    label: str
    role: str
    path: str
    resolved_path: str
    chars: int
    sha256: str


@dataclass(frozen=True)
class GroupedConsistencyResult:
    """A validated, human-readable grouped consistency report."""

    report: str
    issue_count: int
    issue_lines: tuple[str, ...] = ()


_MARKER_RE = re.compile(
    r"^<<<CG-(?:(?:CHECK (?P<identifier>D\d+))|(?P<cross>CROSS)) "
    r"(?P<action>BEGIN|END)>>>$",
    re.MULTILINE,
)
_REQUIRED_FINDING_FIELDS = (
    "Location",
    "Issue",
    "Evidence",
    "Suggested fix",
)
_TARGET_TEXT_FIELD = "**Target text**"
_TARGET_TEXT_RE = re.compile(
    r"^\s*(?:[-*]\s+)?\*\*Target text:?\*\*:?\s*(?P<excerpt>\S.*)\s*$",
    re.MULTILINE,
)
_ISSUE_LINE_RE = re.compile(
    r"^\s*(?:[-*]|\d+\.)?\s*\*\*Issue:?\*\*:?.*$",
    re.MULTILINE,
)
_CLEAN_REPORT_RE = re.compile(
    r"\b(?:no\s+(?:consistency\s+|factual\s+|continuity\s+|discrepancy\s+|potential\s+)?"
    r"(?:issues?|errors?|contradictions?|discrepancies|problems?)\s+"
    r"(?:were\s+)?(?:found|detected|identified)|nothing\s+is\s+wrong|all\s+clear)\b"
    r"|^\s*(?:#+\s*)?clean\.?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_HEADING_FINDING_RE = re.compile(r"^###\s+(?P<title>\S.*)$", re.MULTILINE)
_NUMBERED_BOLD_FINDING_RE = re.compile(
    r"^\s*(?:\d+\.\s+\*\*|\*\*\d+\.\s+)(?P<body>\S.*)$",
    re.MULTILINE,
)
_BULLET_BOLD_FINDING_RE = re.compile(
    r"^\s*[-*]\s+\*\*(?!\s*(?:Location|Issue|Evidence|Suggested fix|Target text|Affected documents)\b)(?P<body>\S.*)$",
    re.MULTILINE,
)
_MARKDOWN_TABLE_ROW_RE = re.compile(
    r"^\|\s*(?P<wrong>[^|]+?)\s*\|\s*(?P<right>[^|]+?)\s*\|\s*$"
)


def _field_pattern(field_name: str) -> re.Pattern[str]:
    """Match a bold finding field label with colon outside or inside bold."""
    return re.compile(rf"\*\*{re.escape(field_name)}:?\*\*")


def _count_field(text: str, field_name: str) -> int:
    return len(_field_pattern(field_name).findall(text))


def sha256_text(text: str) -> str:
    """Return lowercase hex SHA-256 of UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _correction_anchors(
    document: ConsistencyDocument, context_parts: Sequence[str]
) -> list[tuple[str, str]]:
    """Return exact wrong-form table entries that occur in one target.

    Correction glossaries can be tens of thousands of characters long. These
    compact anchors are attention aids, not verdicts: the full glossary remains
    the authority and appears once in shared context.
    """
    anchors_by_form: dict[str, tuple[int, str, str]] = {}
    for context in context_parts:
        context_label = context[:250].casefold()
        if "correction" not in context_label and "glossar" not in context_label:
            continue
        for line in context.splitlines():
            match = _MARKDOWN_TABLE_ROW_RE.fullmatch(line)
            if match is None:
                continue
            wrong_cell = match.group("wrong").strip()
            right = match.group("right").strip()
            if wrong_cell.casefold() == "wrong" or set(wrong_cell) <= {"-", ":", " "}:
                continue
            for raw_form in wrong_cell.split(","):
                form = raw_form.strip().strip("`*_ ")
                if not form:
                    continue
                target_match = re.search(
                    rf"(?<!\w){re.escape(form)}(?!\w)",
                    document.text,
                    re.IGNORECASE,
                )
                if target_match is None:
                    continue
                position = target_match.start()
                folded_form = form.casefold()
                previous = anchors_by_form.get(folded_form)
                if previous is None or position < previous[0]:
                    anchors_by_form[folded_form] = (position, form, right)
    return [
        (form, right)
        for _position, form, right in sorted(anchors_by_form.values())
    ]


def _render_grouped_sections(
    documents: Sequence[ConsistencyDocument], context_parts: Sequence[str]
) -> tuple[str, str]:
    """Render the stable context and changing target sections separately."""
    target_blocks = []
    for document in documents:
        anchors = _correction_anchors(document, context_parts)
        if anchors:
            anchor_lines = "\n".join(
                f'- `{wrong}` → {right}' for wrong, right in anchors
            )
            anchor_block = (
                "\n\nMechanical glossary matches (review every item; these are "
                "attention anchors, not automatic verdicts):\n\n" + anchor_lines
            )
        else:
            anchor_block = ""
        target_blocks.append(
            f"### {document.identifier} — {document.path.as_posix()}\n\n"
            "Audit this target completely: prose/summary first, then every "
            "speaker header and every blockquote line. Do not declare it CLEAN "
            "after checking only its summary."
            f"{anchor_block}\n\n"
            f"<<<CG-TARGET {document.identifier} BEGIN>>>\n"
            f"{document.text}\n"
            f"<<<CG-TARGET {document.identifier} END>>>"
        )

    context_section = "## Campaign Context\n\n" + "\n\n---\n\n".join(context_parts)
    target_section = (
        "## Documents to Check\n\n"
        "The following files are peer targets under review. They are not "
        "campaign evidence for one another.\n\n"
        + "\n\n".join(target_blocks)
    )
    return context_section, target_section


def render_grouped_prompt(
    documents: Sequence[ConsistencyDocument], context_parts: Sequence[str]
) -> str:
    """Render shared context first, followed by the peer targets."""
    context_section, target_section = _render_grouped_sections(documents, context_parts)
    return "\n\n---\n\n".join([context_section, target_section])


def render_grouped_prompt_blocks(
    documents: Sequence[ConsistencyDocument], context_parts: Sequence[str]
) -> list[dict]:
    """Render a cacheable context prefix followed by changing peer targets."""
    context_section, target_section = _render_grouped_sections(documents, context_parts)
    return [
        {
            "type": "text",
            "text": context_section + "\n\n---\n\n",
            "cache_control": {"type": "ephemeral"},
        },
        {"type": "text", "text": target_section},
    ]


def _section_key(match: re.Match) -> str:
    return "CROSS" if match.group("cross") else match.group("identifier")


def display_rel_path(path: Path, campaign_root: Path) -> str:
    """Return a POSIX path relative to campaign_root when inside it, else path.as_posix()."""
    try:
        return path.resolve().relative_to(campaign_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def make_loaded_context_source(
    *,
    label: str,
    role: str,
    path: Path,
    text: str,
    campaign_root: Path,
) -> LoadedContextSource:
    """Construct a LoadedContextSource with exact character count and SHA-256 digest."""
    resolved = path.resolve()
    return LoadedContextSource(
        label=label,
        role=role,
        path=display_rel_path(path, campaign_root),
        resolved_path=str(resolved),
        chars=len(text),
        sha256=sha256_text(text),
    )


def format_loaded_context_lines(sources: Sequence[LoadedContextSource]) -> list[str]:
    """Render concise human-readable loaded-source lines for audit headers."""
    lines: list[str] = []
    for src in sources:
        tag = "auto" if src.role == "auto_loaded" else "context"
        lines.append(f"  - [{tag}] {src.label}: {src.path} ({src.chars:,} chars)")
    return lines


def extract_issue_lines(report: str) -> tuple[str, ...]:
    """Extract normalized **Issue** / **Issue:** lines from a consistency report."""
    return tuple(match.group(0).strip() for match in _ISSUE_LINE_RE.finditer(report))


def parse_consistency_findings(report: str) -> ParsedFindingSummary:
    """Parse finding count and preview lines from a single-document consistency report.

    Tolerates both colon-outside-bold (``**Location**:``) and colon-inside-bold
    (``**Location:**``), falls back cleanly to headings/numbered/bulleted findings
    without sub-bullet overcounting, and flags unstructured non-clean reports as
    ``unparsed=True`` instead of emitting a false zero.
    """
    stripped = report.strip()
    if not stripped:
        return ParsedFindingSummary(issue_count=0, count_method="clean")

    location_count = _count_field(report, "Location")
    if location_count > 0:
        return ParsedFindingSummary(
            issue_count=location_count,
            count_method="field_marker",
            issue_lines=extract_issue_lines(report),
            unparsed=False,
        )

    heading_matches = list(_HEADING_FINDING_RE.finditer(report))
    numbered_matches = list(_NUMBERED_BOLD_FINDING_RE.finditer(report))
    bullet_matches = list(_BULLET_BOLD_FINDING_RE.finditer(report))

    numbered_heading_present = any(
        re.match(r"^\d+[.)\s]", m.group("title")) for m in heading_matches
    )
    if (
        _CLEAN_REPORT_RE.search(report)
        and not numbered_heading_present
        and not numbered_matches
        and not bullet_matches
    ):
        return ParsedFindingSummary(issue_count=0, count_method="clean")

    if heading_matches:
        return ParsedFindingSummary(
            issue_count=len(heading_matches),
            count_method="heading_fallback",
            issue_lines=tuple(m.group(0).strip() for m in heading_matches),
            unparsed=False,
        )

    if numbered_matches:
        return ParsedFindingSummary(
            issue_count=len(numbered_matches),
            count_method="numbered_fallback",
            issue_lines=tuple(m.group(0).strip() for m in numbered_matches),
            unparsed=False,
        )

    if bullet_matches:
        return ParsedFindingSummary(
            issue_count=len(bullet_matches),
            count_method="bullet_fallback",
            issue_lines=tuple(m.group(0).strip() for m in bullet_matches),
            unparsed=False,
        )

    return ParsedFindingSummary(
        issue_count=0,
        count_method="unparsed",
        issue_lines=(),
        unparsed=True,
    )


def _validate_body(
    key: str, body: str, document: ConsistencyDocument | None = None
) -> None:
    if not body:
        raise GroupedConsistencyProtocolError(f"empty section {key}")
    if body == "CLEAN":
        return

    finding_count = _count_field(body, "Location")
    bad_counts = [
        f"**{field}**"
        for field in _REQUIRED_FINDING_FIELDS
        if _count_field(body, field) != finding_count or finding_count == 0
    ]
    if bad_counts:
        raise GroupedConsistencyProtocolError(
            f"section {key} has findings without one complete set of required "
            "fields per finding: " + ", ".join(bad_counts)
        )
    if key == "CROSS" and _count_field(body, "Affected documents") != finding_count:
        raise GroupedConsistencyProtocolError(
            "section CROSS does not have one **Affected documents** field per finding"
        )
    if key != "CROSS":
        if document is None:
            raise GroupedConsistencyProtocolError(
                f"section {key} cannot be attributed to a target document"
            )
        if _count_field(body, "Target text") != finding_count:
            raise GroupedConsistencyProtocolError(
                f"section {key} does not have one {_TARGET_TEXT_FIELD} field "
                "per finding"
            )
        excerpts = [
            match.group("excerpt").strip()
            for match in _TARGET_TEXT_RE.finditer(body)
        ]
        if len(excerpts) != finding_count:
            raise GroupedConsistencyProtocolError(
                f"section {key} has an empty or multiline {_TARGET_TEXT_FIELD} field"
            )
        missing_excerpts = [
            excerpt for excerpt in excerpts if excerpt not in document.text
        ]
        if missing_excerpts:
            raise GroupedConsistencyProtocolError(
                f"section {key} contains {_TARGET_TEXT_FIELD} not found verbatim "
                "in that target: " + "; ".join(repr(item) for item in missing_excerpts)
            )


def normalize_grouped_response(
    text: str, documents: Sequence[ConsistencyDocument]
) -> GroupedConsistencyResult:
    """Validate exact grouped coverage and render a marker-free report.

    The protocol is deliberately all-or-nothing. A missing, duplicated,
    unknown, nested, empty, or malformed section makes the entire response
    unusable; callers must not publish a partial review queue.
    """
    for line in text.splitlines():
        if "<<<CG-" in line and _MARKER_RE.fullmatch(line) is None:
            raise GroupedConsistencyProtocolError(
                f"malformed marker: {line.strip()}"
            )

    requested = [document.identifier for document in documents]
    requested_set = set(requested)
    documents_by_identifier = {
        document.identifier: document for document in documents
    }
    sections: dict[str, str] = {}
    completed_order: list[str] = []
    opened: set[str] = set()
    open_key: str | None = None
    body_start = 0
    cursor = 0

    matches = list(_MARKER_RE.finditer(text))
    if not matches:
        raise GroupedConsistencyProtocolError("missing section markers")

    for match in matches:
        key = _section_key(match)
        action = match.group("action")

        if open_key is None and text[cursor:match.start()].strip():
            position = "text between sections" if completed_order else "leading text before first section"
            raise GroupedConsistencyProtocolError(position)

        if key != "CROSS" and key not in requested_set:
            raise GroupedConsistencyProtocolError(f"unknown section {key}")

        if action == "BEGIN":
            if open_key is not None:
                raise GroupedConsistencyProtocolError(
                    f"nested section {key} inside {open_key}"
                )
            if key in opened:
                raise GroupedConsistencyProtocolError(f"duplicate section {key}")
            opened.add(key)
            open_key = key
            body_start = match.end()
        else:
            if open_key is None:
                raise GroupedConsistencyProtocolError(
                    f"section {key} ended without a BEGIN marker"
                )
            if key != open_key:
                raise GroupedConsistencyProtocolError(
                    f"section {key} ended while {open_key} was open"
                )
            body = text[body_start:match.start()].strip()
            _validate_body(
                key,
                body,
                None if key == "CROSS" else documents_by_identifier[key],
            )
            sections[key] = body
            completed_order.append(key)
            open_key = None

        cursor = match.end()

    if open_key is not None:
        raise GroupedConsistencyProtocolError(f"section {open_key} is incomplete")
    if text[cursor:].strip():
        raise GroupedConsistencyProtocolError("trailing text after last section")

    expected_order = requested + ["CROSS"]
    missing = [key for key in expected_order if key not in sections]
    if missing:
        raise GroupedConsistencyProtocolError(
            "missing section(s): " + ", ".join(missing)
        )
    if completed_order != expected_order:
        raise GroupedConsistencyProtocolError(
            "sections are out of order: expected "
            + ", ".join(expected_order)
            + "; received "
            + ", ".join(completed_order)
        )

    report_parts = [
        "# Grouped Consistency Report",
        f"**Documents checked:** {len(documents)}",
    ]
    for document in documents:
        display_path = document.path.as_posix().replace("`", "\\`")
        report_parts.append(
            f"## {document.identifier} — `{display_path}`\n\n"
            f"{sections[document.identifier]}"
        )
    report_parts.append(
        "## Cross-document findings\n\n" + sections["CROSS"]
    )
    report = "\n\n".join(report_parts).rstrip() + "\n"
    return GroupedConsistencyResult(
        report=report,
        issue_count=_count_field(report, "Location"),
        issue_lines=extract_issue_lines(report),
    )


def default_manifest_path(
    report_path: Path | None,
    document_paths: Sequence[Path],
) -> Path:
    """Return the default paired provenance manifest path.

    Pairs ``<report-stem>.sources.yaml`` alongside ``report_path`` when given;
    otherwise pairs ``<first-doc-stem>.consistency_sources.yaml`` alongside the
    first audited document.
    """
    if report_path is not None:
        return report_path.with_name(f"{report_path.stem}.sources.yaml")
    first = document_paths[0]
    return first.with_name(f"{first.stem}.consistency_sources.yaml")


def _source_to_dict(src: LoadedContextSource) -> dict[str, Any]:
    return {
        "label": src.label,
        "path": src.path,
        "resolved_path": src.resolved_path,
        "chars": src.chars,
        "sha256": src.sha256,
    }


def _document_to_dict(doc: ConsistencyDocument, campaign_root: Path) -> dict[str, Any]:
    return {
        "path": display_rel_path(doc.path, campaign_root),
        "resolved_path": str(doc.path.resolve()),
        "chars": len(doc.text),
        "sha256": sha256_text(doc.text),
    }


def build_provenance_manifest(
    *,
    timestamp: str,
    campaign_root: Path,
    documents: Sequence[ConsistencyDocument],
    grouped: bool,
    report_path: Path | None,
    config_path: Path,
    backend: str,
    model: str,
    issues_found: int,
    count_method: str,
    unparsed: bool,
    sources: Sequence[LoadedContextSource],
) -> dict[str, Any]:
    """Build the objective provenance manifest payload (adjudication stays pending)."""
    docs_list = [_document_to_dict(doc, campaign_root) for doc in documents]
    auto_loaded = [_source_to_dict(s) for s in sources if s.role == "auto_loaded"]
    explicit_ctx = [_source_to_dict(s) for s in sources if s.role != "auto_loaded"]
    return {
        "consistency_check": {
            "schema_version": 1,
            "timestamp": timestamp,
            "campaign": campaign_root.resolve().name,
            "campaign_root": str(campaign_root.resolve()),
            "document_checked": docs_list[0]["path"] if docs_list else None,
            "documents_checked": docs_list,
            "grouped": grouped,
            "report": display_rel_path(report_path, campaign_root) if report_path else None,
            "report_resolved_path": str(report_path.resolve()) if report_path else None,
            "config": display_rel_path(config_path, campaign_root),
            "config_resolved_path": str(config_path.resolve()),
            "backend": backend,
            "model": model,
            "issues_found": issues_found,
            "count_method": count_method,
            "unparsed": unparsed,
            "entity_registry_used": any(s.label == "entity_registry" for s in sources),
            "sources": {
                "auto_loaded": auto_loaded,
                "context": explicit_ctx,
            },
            "adjudication": {
                "status": "pending",
                "rulings": [],
            },
        }
    }


def _has_human_adjudication(existing_text: str) -> bool:
    try:
        parsed = yaml.safe_load(existing_text)
    except yaml.YAMLError:
        return False
    if not isinstance(parsed, dict):
        return False
    cc = parsed.get("consistency_check")
    if not isinstance(cc, dict):
        return False
    adj = cc.get("adjudication")
    if not isinstance(adj, dict):
        return False
    rulings = adj.get("rulings")
    if isinstance(rulings, list) and len(rulings) > 0:
        return True
    status = adj.get("status")
    if isinstance(status, str) and status.strip() and status.strip().lower() != "pending":
        return True
    return False


def _archive_path_for(path: Path, now: datetime) -> Path:
    stamp = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = path.name
    if name.endswith(".sources.yaml"):
        base = name[: -len(".sources.yaml")]
        suffix = ".sources.yaml"
    elif name.endswith(".yaml"):
        base = name[: -len(".yaml")]
        suffix = ".yaml"
    else:
        base = path.stem
        suffix = path.suffix or ".yaml"
    candidate = path.parent / f"{base}.prior-{stamp}{suffix}"
    counter = 1
    while candidate.exists():
        candidate = path.parent / f"{base}.prior-{stamp}-{counter}{suffix}"
        counter += 1
    return candidate


def write_provenance_manifest(
    path: Path,
    payload: dict[str, Any],
    *,
    now: datetime | None = None,
) -> Path | None:
    """Atomically write the YAML provenance manifest.

    If ``path`` already exists with human-authored adjudication rulings (non-empty
    ``rulings`` or non-``pending`` status), preserves its exact bytes to a
    timestamped sibling archive before replacing it and returns the archive path.
    """
    archived_path: Path | None = None
    if path.is_file():
        existing_text = path.read_text(encoding="utf-8")
        if _has_human_adjudication(existing_text):
            archived_path = _archive_path_for(path, now or datetime.now(timezone.utc))
            atomic_write_text(archived_path, existing_text)

    serialized = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    atomic_write_text(path, serialized)
    return archived_path


def build_run_summary_json(
    *,
    timestamp: str,
    campaign_root: Path,
    documents: Sequence[ConsistencyDocument],
    grouped: bool,
    report_path: Path | None,
    manifest_path: Path | None,
    config_path: Path,
    backend: str,
    model: str,
    issues_found: int,
    count_method: str,
    unparsed: bool,
    issue_lines: Sequence[str],
    sources: Sequence[LoadedContextSource],
    warnings: Sequence[str],
) -> dict[str, Any]:
    """Build the machine-readable JSON summary emitted by ``check_consistency --json``."""
    auto_loaded = [_source_to_dict(s) for s in sources if s.role == "auto_loaded"]
    explicit_ctx = [_source_to_dict(s) for s in sources if s.role != "auto_loaded"]
    return {
        "schema_version": 1,
        "timestamp": timestamp,
        "campaign": campaign_root.resolve().name,
        "campaign_root": str(campaign_root.resolve()),
        "documents_checked": [_document_to_dict(doc, campaign_root) for doc in documents],
        "grouped": grouped,
        "report": display_rel_path(report_path, campaign_root) if report_path else None,
        "report_resolved_path": str(report_path.resolve()) if report_path else None,
        "manifest_path": str(manifest_path.resolve()) if manifest_path else None,
        "config": display_rel_path(config_path, campaign_root),
        "config_resolved_path": str(config_path.resolve()),
        "backend": backend,
        "model": model,
        "issues_found": issues_found,
        "count_method": count_method,
        "unparsed": unparsed,
        "issue_lines": list(issue_lines),
        "sources": {
            "auto_loaded": auto_loaded,
            "context": explicit_ctx,
        },
        "warnings": list(warnings),
    }
