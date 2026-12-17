"""Record saved GM approvals for a source-bound transcript sense report."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, model_validator

from campaignlib.transcript_corrections import (
    ApprovedCueEdit,
    CueTextEdit,
    TranscriptCorrectionRecord,
    apply_record,
    correction_record_lock,
    correction_transcript_paths,
    dump_record,
    load_record,
    merge_approved_cue_edits,
)
from campaignlib.util import atomic_write_text
from campaignlib.vtt import Transcript, parse
from session_doc.transcript_sense import (
    SenseCheckError,
    fingerprint,
    projection_sha256,
    session_file,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Span(_Strict):
    start: int
    end: int
    before: str
    after: str

    def to_edit(self) -> CueTextEdit:
        return CueTextEdit(self.start, self.end, self.before, self.after)


class _Decision(_Strict):
    finding_id: str
    action: Literal["accept", "replace", "keep", "defer"]
    edits: list[_Span] | None = None
    reviewer: str | None = None
    reviewed_at: date | None = None

    @model_validator(mode="after")
    def approval_details(self) -> _Decision:
        if self.action in {"accept", "replace"}:
            if not self.reviewer or not self.reviewer.strip() or self.reviewed_at is None:
                raise ValueError("approved decisions require a reviewer and review date")
            if self.reviewer != self.reviewer.strip() or any(
                char in self.reviewer for char in "\r\n"
            ):
                raise ValueError("reviewer must be a single trimmed line")
        if self.action == "replace":
            if not self.edits:
                raise ValueError("replace requires explicit edits")
        elif self.edits is not None:
            raise ValueError(f"{self.action} does not take explicit edits")
        return self


class _Decisions(_Strict):
    schema_version: Literal[1]
    report_id: str
    decisions: list[_Decision]


class _EvidenceFile(_Strict):
    name: str
    sha256: str


class _Source(_Strict):
    raw: str
    record: str
    raw_sha256: str
    record_sha256: str | None
    effective_sha256: str
    cleaned: _EvidenceFile | None = None


class _Finding(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    id: str
    cue: int
    timing: str
    text: str
    reason: str
    suggestions: list[_Span]


class _Report(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    schema_version: Literal[1]
    report_id: str
    source: _Source
    findings: list[_Finding]


_JsonModel = TypeVar("_JsonModel", bound=BaseModel)


def _load(path: Path, model: type[_JsonModel]) -> tuple[_JsonModel, dict]:
    try:
        data = path.read_bytes()
        parsed = model.model_validate_json(data)
        return parsed, json.loads(data)
    except (OSError, ValueError) as exc:
        raise SenseCheckError(f"invalid {path.name}: {exc}") from exc


def _sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def _patches(report: _Report, decisions: _Decisions) -> list[ApprovedCueEdit]:
    findings = {finding.id: finding for finding in report.findings}
    if len(findings) != len(report.findings) or len({f.cue for f in findings.values()}) != len(findings):
        raise SenseCheckError("scan report contains duplicate finding IDs or cues")
    used = set()
    patches = []
    for decision in decisions.decisions:
        finding = findings.get(decision.finding_id)
        if finding is None or finding.id in used:
            raise SenseCheckError(f"unknown or duplicate finding in decisions: {decision.finding_id}")
        used.add(finding.id)
        if decision.action in {"keep", "defer"}:
            continue
        edits = finding.suggestions if decision.action == "accept" else decision.edits
        if not edits:
            raise SenseCheckError(f"finding {finding.id} has no suggestion to accept")
        assert decision.reviewer is not None and decision.reviewed_at is not None
        patches.append(ApprovedCueEdit(
            finding.cue, finding.text, tuple(edit.to_edit() for edit in edits),
            decision.reviewer, decision.reviewed_at,
        ))
    return sorted(patches, key=lambda patch: patch.cue)


def _projection(record: TranscriptCorrectionRecord, archive: Transcript) -> Transcript:
    result = apply_record(record, archive)
    if not result.ok:
        raise SenseCheckError("correction record does not match raw transcript: " + "; ".join(result.problems))
    return parse(result.text)


def _clean_matches(
    path: Path, evidence: _EvidenceFile | None, effective_sha: str, *, allow_regenerated: bool = False,
) -> bool:
    if evidence and evidence.name != path.name:
        return False
    expected = evidence.sha256 if evidence else None
    if _sha(path) == expected:
        return True
    if allow_regenerated and path.is_file():
        return projection_sha256(parse(path.read_text(encoding="utf-8")).cues) == effective_sha
    return False


def _sealed_record(record: TranscriptCorrectionRecord, cue: int, batch_id: str) -> TranscriptCorrectionRecord:
    seal = f"Sense review seal {batch_id}: {fingerprint(record.model_dump(mode='json'))}"
    entries = [
        entry.model_copy(update={"note": f"{entry.note}\n{seal}"}) if entry.cue == cue else entry
        for entry in record.corrections
    ]
    return record.model_copy(update={"corrections": entries})


def _matches_seal(record: TranscriptCorrectionRecord, cue: int, batch_id: str) -> bool:
    prefix = f"Sense review seal {batch_id}: "
    for index, entry in enumerate(record.corrections):
        if entry.cue == cue:
            note, _, seal = (entry.note or "").rpartition("\n")
            if not seal.startswith(prefix):
                return False
            entries = list(record.corrections)
            entries[index] = entry.model_copy(update={"note": note})
            unsealed = record.model_copy(update={"corrections": entries})
            return seal == prefix + fingerprint(unsealed.model_dump(mode="json"))
    return False


def record_decisions(
    session_dir: Path, report_path: Path, decisions_path: Path, *, dry_run: bool = False,
) -> dict:
    report, report_json = _load(report_path, _Report)
    decisions, _ = _load(decisions_path, _Decisions)
    claimed = report_json.pop("report_id")
    if fingerprint(report_json) != claimed or decisions.report_id != claimed:
        raise SenseCheckError("saved decisions and report fingerprint do not match")

    directory = session_dir.resolve()
    source = report.source
    record_path = session_file(directory, source.record)
    raw_path = session_file(directory, source.raw)
    if record_path == raw_path or raw_path.suffix != ".vtt" or raw_path.name.endswith(".cleaned.vtt"):
        raise SenseCheckError("report must identify a distinct archived VTT and correction record")
    if record_path in {report_path.resolve(), decisions_path.resolve()}:
        raise SenseCheckError("the correction record must be separate from report and decision files")
    patches = _patches(report, decisions)
    payload = decisions.model_dump(mode="json")
    payload["decisions"].sort(key=lambda item: item["finding_id"])
    batch_id = fingerprint(payload)
    status = {
        "report_id": claimed,
        "record": str(record_path),
        "approved_cues": [patch.cue for patch in patches],
        "dry_run": dry_run,
    }

    with correction_record_lock(record_path):
        raw_bytes = raw_path.read_bytes()
        if hashlib.sha256(raw_bytes).hexdigest() != source.raw_sha256:
            raise SenseCheckError("raw transcript changed since the scan")
        raw = parse(raw_bytes.decode("utf-8"))
        ledger_sha = _sha(record_path)
        record = (
            load_record(record_path) if ledger_sha is not None
            else TranscriptCorrectionRecord(transcript=raw_path.name)
        )
        archive_path, cleaned_path = correction_transcript_paths(directory, record_path, record)
        if archive_path != raw_path:
            raise SenseCheckError("the correction record names a different raw transcript")
        effective = _projection(record, raw)
        effective_sha = projection_sha256(effective.cues)

        if ledger_sha != source.record_sha256:
            if (patches and _matches_seal(record, patches[0].cue, batch_id)
                    and record_path.read_bytes() == dump_record(record).encode("utf-8")
                    and _clean_matches(cleaned_path, source.cleaned, effective_sha, allow_regenerated=True)):
                return {**status, "result": "already-recorded", "written": False}
            raise SenseCheckError("correction record changed since the scan")

        if effective_sha != source.effective_sha256:
            raise SenseCheckError("effective transcript changed since the scan")
        if not _clean_matches(cleaned_path, source.cleaned, effective_sha):
            raise SenseCheckError("cleaned transcript changed since the scan")
        if not patches:
            return {**status, "result": "no-approvals", "written": False}

        cues = effective.by_index()
        findings = {finding.cue: finding for finding in report.findings}
        for patch in patches:
            cue = cues.get(patch.cue)
            if cue is None or cue.timing != findings[patch.cue].timing or cue.text != patch.effective_text:
                raise SenseCheckError(f"cue {patch.cue} no longer matches the reviewed finding")
        updated = merge_approved_cue_edits(record, raw, patches, review_id=claimed)
        if dry_run:
            return {**status, "result": "ready", "written": False}
        if _sha(record_path) != ledger_sha or _sha(raw_path) != source.raw_sha256:
            raise SenseCheckError("raw transcript or correction record changed during validation")
        updated = _sealed_record(updated, patches[0].cue, batch_id)
        atomic_write_text(record_path, dump_record(updated))
        return {**status, "result": "recorded", "written": True}
