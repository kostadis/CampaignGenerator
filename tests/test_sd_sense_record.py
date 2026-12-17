"""Record only explicit approvals from saved, source-bound sense reports."""

import json
from datetime import date
from pathlib import Path

import pytest

from campaignlib.transcript_corrections import load_record
from session_doc import sd_corrections
from session_doc.transcript_sense import fingerprint, read_source

RAW = """WEBVTT

880
00:00:01.000 --> 00:00:04.000
GM: There's an associated feed for that.

892
00:00:05.000 --> 00:00:08.000
Player: Just the normal plus 2 to decks.

946
00:00:09.000 --> 00:00:12.000
GM: Is there an infinite diamond jack?
"""


def _span(text, before, after):
    start = text.index(before)
    return {"start": start, "end": start + len(before), "before": before, "after": after}


def _write(path: Path, obj: dict) -> Path:
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


@pytest.fixture
def session(tmp_path):
    raw = tmp_path / "session.vtt"
    raw.write_text(RAW, encoding="utf-8")
    source = read_source(tmp_path)
    pairs = [("feed", "feat"), ("decks", "Dex"), ("diamond jack", "damage hack")]
    findings = [
        {"id": f"cue-{cue.index}", "cue": cue.index, "timing": cue.timing,
         "text": cue.text, "reason": "Likely mishearing",
         "suggestions": [_span(cue.text, before, after)]}
        for cue, (before, after) in zip(source.cues, pairs, strict=True)
    ]
    report = {"schema_version": 1, "source": source.snapshot(), "findings": findings}
    report["report_id"] = fingerprint(report)
    return raw, report


def _decisions(report, *rows):
    return {"schema_version": 1, "report_id": report["report_id"], "decisions": list(rows)}


def _approved(cue, action="accept", **more):
    return {"finding_id": f"cue-{cue}", "action": action, "reviewer": "GM",
            "reviewed_at": "2026-12-17", **more}


def test_saved_decisions_write_only_approved_cues_and_regenerate(session, monkeypatch, capsys):
    from session_doc.sd_sense_check import main
    from session_doc.sense_record import record_decisions

    raw, report = session
    directory = raw.parent
    docs = _write(directory / "report.json", report)
    rulings = _write(directory / "decisions.json", _decisions(
        report, _approved(880), _approved(
            892, "replace", edits=[_span(report["findings"][1]["text"], "decks", "Dexterity")],
        ), {"finding_id": "cue-946", "action": "keep"},
    ))
    record_path = directory / "transcript_corrections.yaml"
    argv = ["record", "--dir", str(directory), "--report", str(docs), "--decisions", str(rulings)]
    assert main([*argv, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == "ready"
    assert not record_path.exists()
    assert main(argv) == 0
    assert json.loads(capsys.readouterr().out)["result"] == "recorded"
    ledger = load_record(record_path)
    assert [entry.cue for entry in ledger.corrections] == [880, 892]
    assert "feat" in ledger.corrections[0].now
    assert "Dexterity" in ledger.corrections[1].now
    snapshot = record_path.read_bytes()
    record_decisions(directory, docs, rulings)
    assert record_path.read_bytes() == snapshot
    saved = json.loads(rulings.read_text())
    saved["decisions"].reverse()
    _write(rulings, saved)
    record_decisions(directory, docs, rulings)
    assert record_path.read_bytes() == snapshot
    assert not (directory / "session.cleaned.vtt").exists()
    monkeypatch.setattr("sys.argv", ["sd_corrections", "apply", "--dir", str(directory)])
    assert sd_corrections.main() == 0
    cleaned = (directory / "session.cleaned.vtt").read_text()
    assert "infinite diamond jack" in cleaned
    assert "associated feat" in cleaned
    assert "plus 2 to Dexterity" in cleaned
    assert raw.read_text() == RAW
    record_decisions(directory, docs, rulings)
    assert record_path.read_bytes() == snapshot


def test_changed_source_and_deferred_findings_cannot_write_record(session):
    from session_doc.sense_record import record_decisions
    from session_doc.transcript_sense import SenseCheckError

    raw, report = session
    directory = raw.parent
    docs = _write(directory / "report.json", report)
    rulings = _write(directory / "decisions.json", _decisions(
        report, {"finding_id": "cue-946", "action": "defer"},
    ))
    record_decisions(directory, docs, rulings)
    record = directory / "transcript_corrections.yaml"
    assert not record.exists()
    raw.write_text(RAW.replace("feed", "feat"), encoding="utf-8")
    _write(rulings, _decisions(report, _approved(880)))
    with pytest.raises(SenseCheckError, match="raw transcript"):
        record_decisions(directory, docs, rulings)
    assert not record.exists()


def test_replay_refuses_unrelated_changes_to_the_record(session):
    from campaignlib.transcript_corrections import TranscriptCorrection, dump_record
    from session_doc.sense_record import record_decisions
    from session_doc.transcript_sense import SenseCheckError

    raw, report = session
    directory = raw.parent
    docs = _write(directory / "report.json", report)
    rulings = _write(directory / "decisions.json", _decisions(report, _approved(880)))
    record_decisions(directory, docs, rulings)
    record = directory / "transcript_corrections.yaml"
    edited = load_record(record)
    edited.corrections.append(TranscriptCorrection(
        id="other-ruling", cue=946, was="GM: Is there an infinite diamond jack?",
        now="GM: Is there an infinite damage hack?", recorded=date(2026, 12, 17),
    ))
    text = dump_record(edited)
    record.write_text(text, encoding="utf-8")
    with pytest.raises(SenseCheckError, match="record changed"):
        record_decisions(directory, docs, rulings)
    assert record.read_text() == text
