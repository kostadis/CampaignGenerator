from pathlib import Path
from types import SimpleNamespace

import pytest

from server.routers import scene_editor as editor


def _cfg(root):
    return SimpleNamespace(campaign_dir=str(root), config_dir="config")


def _body(**overrides):
    return editor.SenseCheckInputs(session="sessions/ch052", **overrides)


def test_scan_forwards_scoped_inputs_and_resolved_model(tmp_path, monkeypatch):
    session = tmp_path / "sessions/ch052"
    session.mkdir(parents=True)
    for name in ("raw.vtt", "existing.yaml"):
        (session / name).touch()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/config.yaml").touch()
    monkeypatch.setattr(editor, "_editor_service_selection", lambda cfg: (None, None))
    monkeypatch.setattr(editor, "resolve_selection", lambda *a, **kw: _selection())
    monkeypatch.setattr(editor, "selection_cli_args", lambda selection: (
        ["--backend", selection.backend, "--model", selection.model] if not selection.batch else pytest.fail("batch forwarded")
    ))
    result = editor._build_sense_check_cmd(
        None, _cfg(tmp_path), "scan",
        _body(raw="sessions/ch052/raw.vtt", record="sessions/ch052/existing.yaml", skip_before=29.5),
    )
    assert Path(result[0]).name == "sd_sense_check"
    assert result[1:] == [
        "scan", "--dir", str(session), "--raw", str(session / "raw.vtt"),
        "--record", str(session / "existing.yaml"), "--skip-before", "29.5",
        "--config", str(tmp_path / "config/config.yaml"), "--backend", "dgx", "--model", "test-model",
    ]


def _selection():
    from dataclasses import dataclass
    @dataclass
    class Selection:
        backend: str = "dgx"
        model: str = "test-model"
        endpoint: str | None = None
        endpoints: tuple = ()
        batch: bool = True
    return Selection()


def test_record_and_regeneration_forward_saved_paths_only(tmp_path):
    session = tmp_path / "sessions/ch052"
    session.mkdir(parents=True)
    report = session / ("sense-check-" + "f" * 32 + ".json")
    decisions = session / "approved.json"
    record = session / "approved.yaml"
    for path in (report, decisions, record):
        path.touch()
    cmd = editor._build_sense_check_cmd(None, _cfg(tmp_path), "record",
        _body(report=str(report.relative_to(tmp_path)), decisions=str(decisions.relative_to(tmp_path)), dry_run=True))
    assert cmd[1:] == ["record", "--dir", str(session), "--report", str(report), "--decisions", str(decisions), "--dry-run"]
    cmd = editor._build_sense_check_cmd(None, _cfg(tmp_path), "regenerate", _body(record=str(record.relative_to(tmp_path))))
    assert Path(cmd[0]).name == "sd_corrections"
    assert cmd[1:] == ["apply", "--dir", str(session), "--record", str(record)]


def test_scan_refuses_an_escaping_path_and_two_boundaries(tmp_path):
    session = tmp_path / "sessions/ch052"
    session.mkdir(parents=True)
    (session / "escape.vtt").symlink_to(tmp_path.parent / "outside.vtt")
    cmd = editor._build_sense_check_cmd(None, _cfg(tmp_path), "scan", _body(raw="sessions/ch052/escape.vtt"))
    assert cmd[0] is None and "within" in cmd[1]
    cmd = editor._build_sense_check_cmd(None, _cfg(tmp_path), "scan", _body(skip_before=0, session_trims="trims.json"))
    assert cmd[0] is None and "boundary" in cmd[1]


def test_routes_use_post_for_actions():
    versions = {route.path: route.methods for route in editor.router.routes}
    assert versions["/sense-check/{action}"] == {"POST"}
    assert versions["/sense-check/report"] == {"GET"}


def test_saved_report_stays_inside_the_selected_session(tmp_path):
    from fastapi import HTTPException

    session = tmp_path / "sessions/ch052"
    session.mkdir(parents=True)
    report = session / ("sense-check-" + "f" * 32 + ".json")
    report.write_text('{"status":"incomplete","counts":{},"findings":[]}', encoding="utf-8")
    cfg = _cfg(tmp_path)
    result = editor.api_sense_check_report("sessions/ch052", str(report.relative_to(tmp_path)), cfg)
    assert result["status"] == "incomplete"

    sibling = tmp_path / "sessions/ch053"
    sibling.mkdir()
    escaped = sibling / report.name
    escaped.write_bytes(report.read_bytes())
    with pytest.raises(HTTPException, match="within") as error:
        editor.api_sense_check_report("sessions/ch052", str(escaped.relative_to(tmp_path)), cfg)
    assert error.value.status_code == 400
