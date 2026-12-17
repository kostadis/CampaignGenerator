"""The #481 scan command preserves exact cue evidence and custody."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from session_doc import sd_sense_check as cli


def tape(tmp_path):
    raw = tmp_path / "recording.vtt"
    raw.write_text(
        "WEBVTT\n\n"
        "9\n00:00:01.000 --> 00:00:02.000\nWe are discussing dinner.\n\n"
        "10\n00:00:05.000 --> 00:00:06.000\nGabe: There is an associated feed for that.\n\n"
        "11\n00:00:07.000 --> 00:00:08.000\nWhat does the feat do?\n",
        encoding="utf-8",
    )
    return raw


def read_report(capsys):
    line = next(line for line in capsys.readouterr().out.splitlines()
                if line.startswith("Sense check report: "))
    report = Path(line.removeprefix("Sense check report: "))
    return json.loads(report.read_text(encoding="utf-8"))


def test_scan_writes_exact_finding_without_editing_tape(tmp_path, monkeypatch, capsys):
    raw = tape(tmp_path)
    original = raw.read_bytes()

    def detect(cues, vocabulary):
        assert [cue.index for cue in cues] == [10, 11]
        return [SimpleNamespace(cue=cues[0], signals=("rules context",), suggestions=("feat",))]

    def assess(args, prompt):
        assert "discussing dinner" not in prompt
        assert "associated feed" in prompt
        return json.dumps([{"cue": 10, "verdict": "flag", "reason": "Rules vocabulary.",
                            "replacement": {"before": "feed", "after": "feat"}}])

    monkeypatch.setattr(cli, "discover_candidates", detect)
    monkeypatch.setattr(cli, "_call_model", assess)
    assert cli.main(["scan", "--dir", str(tmp_path), "--skip-before", "5"]) == 0
    report = read_report(capsys)
    assert report["status"] == "complete"
    assert report["counts"] == {"eligible": 2, "preselected": 1, "assessed": 1, "deferred": 0, "presented": 1}
    finding, = report["findings"]
    assert finding["cue"] == 10
    assert finding["timing"] == "00:00:05.000 --> 00:00:06.000"
    assert finding["text"] == "Gabe: There is an associated feed for that."
    edit, = finding["suggestions"]
    assert finding["text"][edit["start"]:edit["end"]] == edit["before"] == "feed"
    assert edit["after"] == "feat"
    assert raw.read_bytes() == original
    assert not (tmp_path / "transcript_corrections.yaml").exists()


def test_scan_refuses_unexplained_cleaned_tape(tmp_path, monkeypatch, capsys):
    raw = tape(tmp_path)
    clean = tmp_path / "recording.cleaned.vtt"
    clean.write_text(raw.read_text().replace("feed", "feat"))
    monkeypatch.setattr(cli, "_call_model", lambda *_: pytest.fail("unexpected call"))
    assert cli.main(["scan", "--dir", str(tmp_path)]) == 2
    assert "cleaned transcript" in capsys.readouterr().err
    assert not list(tmp_path.glob("sense-check-*.json"))
