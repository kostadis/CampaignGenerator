"""Distinguish completed scans from deferred or failed assessment."""
import json
from types import SimpleNamespace

import pytest

from session_doc import sd_sense_check as cli
from tests.test_sd_sense_scan import read_report, tape


def test_empty_candidate_set_never_calls_model(tmp_path, monkeypatch, capsys):
    tape(tmp_path)
    monkeypatch.setattr(cli, "discover_candidates", lambda cues, vocabulary: [])
    monkeypatch.setattr(cli, "_call_model", lambda *_: pytest.fail("unexpected call"))
    assert cli.main(["scan", "--dir", str(tmp_path)]) == 0
    report = read_report(capsys)
    assert report["boundary"]["origin"] == "first-cue"
    assert report["counts"]["eligible"] == 3
    assert report["counts"]["preselected"] == 0


def test_capped_and_missing_assessments_are_reported(tmp_path, monkeypatch, capsys):
    tape(tmp_path)
    monkeypatch.setattr(cli, "MAX_ASSESSED", 2)
    monkeypatch.setattr(cli, "discover_candidates", lambda cues, vocabulary: [
        SimpleNamespace(cue=cue, signals=("fixture",), suggestions=()) for cue in cues
    ])
    monkeypatch.setattr(cli, "_call_model", lambda *_: json.dumps([
        {"cue": 9, "verdict": "keep", "reason": "Clear speech."}
    ]))
    assert cli.main(["scan", "--dir", str(tmp_path)]) == 3
    report = read_report(capsys)
    assert report["status"] == "incomplete"
    assert report["counts"]["assessed"] == 1
    assert {row["cue"] for row in report["deferred"]} == {10, 11}


def test_unknown_session_in_supplied_boundary_file_fails(tmp_path, capsys):
    tape(tmp_path)
    trims = tmp_path / "trims.json"
    trims.write_text("[]", encoding="utf-8")
    assert cli.main(["scan", "--dir", str(tmp_path), "--session-trims", str(trims)]) == 2
    assert "not listed" in capsys.readouterr().err


def test_model_failure_persists_scope_without_fabricating_findings(tmp_path, monkeypatch, capsys):
    tape(tmp_path)
    monkeypatch.setattr(cli, "discover_candidates", lambda cues, vocabulary: [
        SimpleNamespace(cue=cues[1], signals=("fixture",), suggestions=())
    ])

    def fail(*_):
        raise RuntimeError("unavailable")

    monkeypatch.setattr(cli, "_call_model", fail)
    assert cli.main(["scan", "--dir", str(tmp_path)]) == 3
    result = read_report(capsys)
    assert result["status"] == "failed"
    assert result["findings"] == []
    assert result["deferred"][0]["cue"] == 10


def test_campaign_declared_boundary_and_glossary_are_used(tmp_path, monkeypatch, capsys):
    root = tmp_path
    session = root / "chapters" / "selected"
    session.mkdir(parents=True)
    tape(session)
    (root / "config").mkdir()
    (root / "config/config.yaml").write_text("{}\n", encoding="utf-8")
    (root / "notes").mkdir()
    (root / "notes/session_start_trims.json").write_text(
        '[{"session":"selected","trim_before_s":5}]', encoding="utf-8"
    )
    (root / "notes/vtt_transcription_corrections.md").write_text(
        "| Wrong | Right |\n| --- | --- |\n| bogus | **Avelune** |\n", encoding="utf-8"
    )

    def detect(cues, vocabulary):
        assert [cue.index for cue in cues] == [10, 11]
        assert "Avelune" in vocabulary and "bogus" not in vocabulary
        return []

    monkeypatch.setattr(cli, "discover_candidates", detect)
    assert cli.main(["scan", "--dir", str(session)]) == 0
    report = read_report(capsys)
    assert report["boundary"]["origin"] == "campaign-session-trims"


def test_failed_assessment_batch_preserves_other_cues(tmp_path, monkeypatch, capsys):
    tape(tmp_path)
    monkeypatch.setattr(cli, "ASSESSMENT_BATCH_SIZE", 1, raising=False)
    monkeypatch.setattr(cli, "discover_candidates", lambda cues, vocabulary: [
        SimpleNamespace(cue=cue, signals=("fixture",), suggestions=()) for cue in cues
    ])

    def assess(args, prompt):
        candidate, = json.loads(prompt)
        if candidate["cue"] == 10:
            raise RuntimeError("unavailable")
        return json.dumps([{"cue": candidate["cue"], "verdict": "keep", "reason": "Clear speech."}])

    monkeypatch.setattr(cli, "_call_model", assess)
    assert cli.main(["scan", "--dir", str(tmp_path)]) == 3
    result = read_report(capsys)
    assert result["status"] == "incomplete"
    assert result["counts"]["assessed"] == 2
    assert result["deferred"] == [{"cue": 10, "reason": "assessment failed"}]
