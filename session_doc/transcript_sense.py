"""Source custody, scope, and report evidence for transcript sense checks."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from campaignlib.transcript_corrections import (
    RECORD_NAME,
    CorrectionsError,
    apply_record,
    load_record,
)
from campaignlib.vtt import Cue, parse


class SenseCheckError(ValueError):
    """An input or report cannot be bound to its transcript."""


def fingerprint(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def projection_sha256(cues: Iterable[Cue]) -> str:
    return fingerprint({"cues": [[cue.index, cue.timing, cue.text] for cue in cues]})


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def session_file(directory: Path, value: str | Path) -> Path:
    """Resolve an explicit filename within the selected session only."""
    path = Path(value).expanduser()
    if not path.is_absolute():
        # A shell-relative path can already include the session directory.
        shell_path = path.resolve()
        path = shell_path if shell_path.parent == directory else directory / path
    path = path.resolve()
    if path.parent != directory:
        raise SenseCheckError(f"{value} must name a file inside the selected session directory")
    return path


@dataclass(frozen=True)
class TranscriptSource:
    raw_path: Path
    record_path: Path
    raw_sha256: str
    record_sha256: str | None
    cues: list[Cue]
    cleaned: dict | None

    def snapshot(self) -> dict:
        return {
            "raw": self.raw_path.name,
            "record": self.record_path.name,
            "raw_sha256": self.raw_sha256,
            "record_sha256": self.record_sha256,
            "effective_sha256": projection_sha256(self.cues),
            "cleaned": self.cleaned,
        }


def read_source(directory: Path, raw: str | None = None, record: str | None = None) -> TranscriptSource:
    directory = directory.expanduser().resolve()
    if not directory.is_dir():
        raise SenseCheckError(f"--dir is not a session directory: {directory}")
    record_path = session_file(directory, record or RECORD_NAME)
    record_bytes = record_path.read_bytes() if record_path.exists() else None
    ledger = load_record(record_path) if record_bytes is not None else None
    if ledger is not None and record_path.read_bytes() != record_bytes:
        raise SenseCheckError("correction record changed while it was being read")

    if raw:
        raw_path = session_file(directory, raw)
    elif ledger:
        raw_path = session_file(directory, ledger.transcript)
    else:
        files = sorted(
            path for path in directory.glob("*.vtt")
            if path.is_file() and not path.name.endswith(".cleaned.vtt")
        )
        if len(files) != 1:
            raise SenseCheckError(f"found {len(files)} possible transcripts; select the raw VTT with --raw")
        raw_path = session_file(directory, files[0])
    if raw_path.suffix != ".vtt" or raw_path.name.endswith(".cleaned.vtt"):
        raise SenseCheckError("--raw must name the archived VTT, not a cleaned transcript")
    if ledger and raw_path != session_file(directory, ledger.transcript):
        raise SenseCheckError("--raw differs from the transcript named in the correction record")

    raw_bytes = raw_path.read_bytes()
    archive = parse(raw_bytes.decode("utf-8"))
    cues = archive.cues
    if ledger:
        projection = apply_record(ledger, archive)
        if not projection.ok:
            raise CorrectionsError("correction record does not match raw transcript: " + "; ".join(projection.problems))
        cues = parse(projection.text).cues

    cleaned_path = session_file(
        directory, ledger.output_name() if ledger else raw_path.stem + ".cleaned.vtt"
    )
    if cleaned_path == raw_path or cleaned_path == record_path:
        raise SenseCheckError("the cleaned transcript, raw transcript, and record must be different files")
    cleaned = None
    if cleaned_path.exists():
        clean_bytes = cleaned_path.read_bytes()
        clean = parse(clean_bytes.decode("utf-8"))
        if projection_sha256(clean.cues) != projection_sha256(cues):
            raise SenseCheckError("cleaned transcript differs from its raw tape and correction record; reconcile it first")
        cleaned = {"name": cleaned_path.name, "sha256": _sha(clean_bytes)}

    return TranscriptSource(raw_path, record_path, _sha(raw_bytes),
                            _sha(record_bytes) if record_bytes is not None else None, cues, cleaned)


def _cue_seconds(cue: Cue) -> float:
    hours, minutes, seconds = cue.timing.split()[0].replace(",", ".").split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def resolve_scope(
    source: TranscriptSource,
    skip_before: float | None,
    trims_path: Path | None,
    *,
    declared_trims: Path | None = None,
) -> tuple[dict, list[Cue]]:
    origin = "first-cue"
    boundary = 0.0
    if skip_before is not None:
        origin, boundary = "explicit-seconds", skip_before
    elif trims_path is not None or (declared_trims is not None and declared_trims.is_file()):
        path = trims_path if trims_path is not None else declared_trims
        assert path is not None
        rows = json.loads(path.expanduser().read_text(encoding="utf-8"))
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise SenseCheckError("--session-trims must contain a list of session boundary objects")
        name = source.raw_path.parent.name
        matches = [row for row in rows if row.get("session") == name]
        if not matches and trims_path is not None:
            raise SenseCheckError(f"session {name!r} is not listed in {path}")
        if len(matches) > 1:
            raise SenseCheckError(f"session {name!r} has more than one boundary in {path}")
        if matches:
            value = matches[0].get("trim_before_s")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SenseCheckError(f"session {name!r} has no numeric trim_before_s")
            origin = "session-trims" if trims_path is not None else "campaign-session-trims"
            boundary = float(value)
    if not math.isfinite(boundary) or boundary < 0:
        raise SenseCheckError("play-start boundary must be finite and nonnegative")
    cues = [cue for cue in source.cues if _cue_seconds(cue) >= boundary]
    return {"origin": origin, "seconds": boundary, "first_cue": cues[0].index if cues else None,
            "last_cue": cues[-1].index if cues else None}, cues


def replacement_span(text: str, before: str, after: str) -> dict | None:
    """Bind one unambiguous proposed change to exact cue text."""
    if not before or not after or before == after or "\n" in before or "\n" in after:
        return None
    start = text.find(before)
    if start < 0 or text.find(before, start + 1) >= 0:
        return None
    end = start + len(before)
    line_start = text.rfind("\n", 0, start) + 1
    lead = text[line_start:].split("\n", 1)[0]
    # Conventional VTT labels and markup are evidence, not editable wording.
    colon = lead.find(": ")
    if (0 < colon < 60 and start < line_start + colon + 2) or "<" in before or "<" in after:
        return None
    if lead.startswith("<v ") and start < line_start + lead.find(">") + 1:
        return None
    return {"start": start, "end": end, "before": before, "after": after}
