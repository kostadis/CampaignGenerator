"""Tests for enhance_summary.py's --batch alignment (spec 004).

Plain `--batch` (no --submit-only/--collect) must now BLOCK: submit + poll +
collect + write in one invocation via campaignlib.run_batch, exit non-zero
on item failure, and never leave a sidecar file behind. --submit-only /
--collect keep their pre-existing detached, sidecar-based behavior
unchanged (grandfathered, FR-012) — mirrors scene_extract.py's Phase 3
conversion (tests/test_scene_extract.py).
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import campaignlib  # noqa: E402
from session_doc import enhance_summary  # noqa: E402


VTT_SAMPLE = """WEBVTT

1
00:00:00.000 --> 00:00:02.000
Kostadis: Roll for initiative.
"""

GMASSIST_SAMPLE = "## Summary\n\nThe party rolled for initiative.\n"


def _write_inputs(tmp_path: Path) -> tuple[Path, Path]:
    vtt_path = tmp_path / "session.vtt"
    vtt_path.write_text(VTT_SAMPLE, encoding="utf-8")
    gm_path = tmp_path / "gm-assist.md"
    gm_path.write_text(GMASSIST_SAMPLE, encoding="utf-8")
    return vtt_path, gm_path


class FakeRunBatch:
    def __init__(self, record: dict):
        self.calls = []
        self._record = record

    def __call__(self, client, requests, **kwargs):
        self.calls.append({"requests": requests, "kwargs": kwargs})
        return {r["custom_id"]: self._record for r in requests}


def test_batch_routes_through_run_batch_and_writes_output_no_sidecar(monkeypatch, tmp_path):
    vtt_path, gm_path = _write_inputs(tmp_path)
    out_path = tmp_path / "session-summary.md"

    fake_run_batch = FakeRunBatch({
        "status": "succeeded", "text": "[enriched summary]",
        "stop_reason": "end_turn", "error": None, "usage": {"output_tokens": 42},
    })
    monkeypatch.setattr(enhance_summary, "run_batch", fake_run_batch)
    monkeypatch.setattr(enhance_summary, "client_from_args", lambda *a, **kw: object())

    monkeypatch.setattr(sys, "argv", [
        "enhance_summary", str(vtt_path),
        "--gmassist", str(gm_path),
        "--output", str(out_path),
        "--batch", "--no-log",
    ])
    enhance_summary.main()

    assert len(fake_run_batch.calls) == 1
    assert fake_run_batch.calls[0]["requests"][0]["custom_id"] == enhance_summary.CUSTOM_ID
    assert out_path.exists()
    assert "[enriched summary]" in out_path.read_text(encoding="utf-8")

    sidecar = enhance_summary._sidecar_path(out_path)
    assert not sidecar.exists()  # blocking path never writes a sidecar


def test_batch_item_failure_exits_nonzero_no_output_no_sidecar(monkeypatch, tmp_path, capsys):
    vtt_path, gm_path = _write_inputs(tmp_path)
    out_path = tmp_path / "session-summary.md"

    fake_run_batch = FakeRunBatch({
        "status": "errored", "text": None,
        "stop_reason": None, "error": "boom", "usage": None,
    })
    monkeypatch.setattr(enhance_summary, "run_batch", fake_run_batch)
    monkeypatch.setattr(enhance_summary, "client_from_args", lambda *a, **kw: object())

    monkeypatch.setattr(sys, "argv", [
        "enhance_summary", str(vtt_path),
        "--gmassist", str(gm_path),
        "--output", str(out_path),
        "--batch", "--no-log",
    ])
    with pytest.raises(SystemExit) as exc_info:
        enhance_summary.main()
    assert exc_info.value.code != 0
    assert not out_path.exists()
    assert not enhance_summary._sidecar_path(out_path).exists()
    stderr = capsys.readouterr().err
    assert f"FAILED {enhance_summary.CUSTOM_ID}" in stderr


def test_submit_only_and_collect_preserve_pronoun_review(monkeypatch, tmp_path, capsys):
    """Collection uses the same pronoun declarations as submission."""
    vtt_path, gm_path = _write_inputs(tmp_path)
    out_path = tmp_path / "session-summary.md"
    roster = tmp_path / "custom-party.yaml"
    roster.write_text("characters:\n- {name: Zinnia, sheet: zinnia.md, pronouns: he/him}\n")

    def fake_submit_batch(client, requests):
        return "batch-123"

    monkeypatch.setattr(enhance_summary, "submit_batch", fake_submit_batch)
    monkeypatch.setattr(enhance_summary, "client_from_args", lambda *a, **kw: object())

    monkeypatch.setattr(sys, "argv", [
        "enhance_summary", str(vtt_path),
        "--gmassist", str(gm_path),
        "--output", str(out_path),
        "--batch", "--submit-only", "--no-log", "--party-config", str(roster),
    ])
    enhance_summary.main()

    sidecar = enhance_summary._sidecar_path(out_path)
    assert sidecar.exists()
    payload = campaignlib.read_batch_sidecar(sidecar)
    assert payload["batch_id"] == "batch-123"
    assert payload["kind"] == enhance_summary.SIDECAR_KIND
    assert payload["pronoun_declarations"] == {"Zinnia": "he/him"}
    assert not out_path.exists()  # submit-only never writes output

    # ── --collect: reads the sidecar, polls, writes output, removes sidecar ──
    def fake_poll_batch(client, batch_id, interval=10, on_tick=None):
        assert batch_id == "batch-123"

    def fake_collect_batch(client, batch_id):
        assert batch_id == "batch-123"
        return {
            enhance_summary.CUSTOM_ID: {
                "status": "succeeded", "text": "Zinnia spotted her secret door.",
                "stop_reason": "end_turn", "error": None, "usage": None,
            }
        }

    monkeypatch.setattr(enhance_summary, "poll_batch", fake_poll_batch)
    monkeypatch.setattr(enhance_summary, "collect_batch", fake_collect_batch)

    monkeypatch.setattr(sys, "argv", [
        "enhance_summary",
        "--output", str(out_path),
        "--batch", "--collect", "--no-log",
    ])
    enhance_summary.main()

    assert out_path.exists()
    assert "Zinnia spotted her secret door." in out_path.read_text(encoding="utf-8")
    assert "possible pronoun mismatch for Zinnia" in capsys.readouterr().err
    assert not sidecar.exists()  # removed after a successful collect


def test_named_summary_flags_roster_pronoun_mismatch(monkeypatch, tmp_path, capsys):
    vtt_path, gm_path = _write_inputs(tmp_path)
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "party.yaml").write_text(
        "characters:\n- {name: Zinnia, sheet: zinnia.md, pronouns: he/him}\n"
    )
    out_path = tmp_path / "session_2026_07_05_chapter_32.md"
    fake = FakeRunBatch({
        "status": "succeeded",
        "text": "Zinnia spots a secret door using her keen perception.",
    })
    monkeypatch.setattr(enhance_summary, "run_batch", fake)
    monkeypatch.setattr(enhance_summary, "client_from_args", lambda *a, **kw: object())
    monkeypatch.setattr(sys, "argv", [
        "enhance_summary", str(vtt_path), "--gmassist", str(gm_path),
        "--output", str(out_path), "--batch", "--no-log",
    ])

    enhance_summary.main()

    assert "Zinnia: he/him" in str(fake.calls[0]["requests"][0])
    assert "possible pronoun mismatch for Zinnia" in capsys.readouterr().err
    assert out_path.exists()


def test_legacy_undeclared_roster_needs_no_sheets_or_speaker_migration(tmp_path):
    from session_doc.summary_pronouns import load_declarations

    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "party.yaml").write_text(
        "characters:\n- {name: Name Only}\n- {name: Zinnia, player: GM, sheet: zinnia.md}\n"
    )

    assert load_declarations(None, tmp_path / "gm-assist.md") == {}


# ── Deterministic section & scene completeness check (#775) ──────────────


RICH_GMASSIST = """\
# Chapter 14: Tharok's Fury

## Summary

The party navigated the monastery and confronted Tharok.

## Scenes

### World Map Exposition & Political Tensions
#### DM explains Verbobonc politics.
- Bullet 1

### The Library Riddle
- Solved the water-cycle riddle.

### The Ritual Chamber Battle
- Fought High Cultist Tharok.

## NPCs

### High Cultist Tharok
- Earth cultist leader.

## Locations

### Abandoned Monastery

## Memorable Moments

- "Not the chest!"
"""


def test_extract_expected_headings_scopes_scenes_and_ignores_code_fences():
    md = RICH_GMASSIST + "\n```markdown\n## Fake Section\n### Fake Scene\n```\n"
    expected = enhance_summary.extract_expected_headings(md)
    assert expected["sections"] == [
        "Summary", "Scenes", "NPCs", "Locations", "Memorable Moments"
    ]
    assert expected["scenes"] == [
        "World Map Exposition & Political Tensions",
        "The Library Riddle",
        "The Ritual Chamber Battle",
    ]


def test_check_completeness_clean_with_minor_formatting_tolerances(capsys):
    enriched = """\
# Chapter 14: Tharok’s Fury

## Summary
Expanded summary.

## Scenes

### Scene 1: World Map Exposition & Political Tensions
- Details.

### **2. The Library Riddle**
- Details.

### 014.03 The Ritual Chamber Battle:
- Details.

## NPCs
### High Cultist Tharok

## Locations
### Abandoned Monastery

## Memorable Moments
- Quotes.
"""
    findings = enhance_summary.check_completeness(RICH_GMASSIST, enriched, Path("session-summary.md"))
    assert findings == []
    assert capsys.readouterr().err == ""


def test_check_completeness_detects_missing_section_missing_scene_and_reorder(capsys):
    dropped = """\
## Summary
Short.

## Scenes

### The Ritual Chamber Battle
- Moved before first scene.

### World Map Exposition & Political Tensions
- Still here, but reordered.

## NPCs
## Locations
"""
    findings = enhance_summary.check_completeness(RICH_GMASSIST, dropped, Path("out.md"))
    err = capsys.readouterr().err
    assert any("Memorable Moments" in f for f in findings)
    assert any("The Library Riddle" in f for f in findings)
    assert any("reordered" in f.lower() for f in findings)
    assert "Warning:" in err
    assert "Memorable Moments" in err
    assert "The Library Riddle" in err


def test_streaming_and_batch_collect_run_completeness_check(monkeypatch, tmp_path, capsys):
    vtt_path = tmp_path / "session.vtt"
    vtt_path.write_text(VTT_SAMPLE, encoding="utf-8")
    gm_path = tmp_path / "gm-assist.md"
    gm_path.write_text(RICH_GMASSIST, encoding="utf-8")
    truncated = "## Summary\n\nOnly the summary survived.\n"

    # 1. Live streaming path
    stream_out = tmp_path / "stream-summary.md"
    monkeypatch.setattr(enhance_summary, "client_from_args", lambda *a, **kw: object())
    monkeypatch.setattr(enhance_summary, "stream_api", lambda *a, **kw: truncated)
    monkeypatch.setattr(sys, "argv", [
        "enhance_summary", str(vtt_path),
        "--gmassist", str(gm_path),
        "--output", str(stream_out),
        "--no-log",
    ])
    enhance_summary.main()
    err = capsys.readouterr().err
    assert stream_out.exists()
    assert "missing section" in err.lower() and "Scenes" in err
    assert "The Library Riddle" in err

    # 2. Detached --batch --submit-only -> --batch --collect (no --gmassist on collect)
    batch_out = tmp_path / "batch-summary.md"
    monkeypatch.setattr(enhance_summary, "submit_batch", lambda client, reqs: "batch-775")
    monkeypatch.setattr(sys, "argv", [
        "enhance_summary", str(vtt_path),
        "--gmassist", str(gm_path),
        "--output", str(batch_out),
        "--batch", "--submit-only", "--no-log",
    ])
    enhance_summary.main()
    sidecar = enhance_summary._sidecar_path(batch_out)
    payload = campaignlib.read_batch_sidecar(sidecar)
    assert payload["expected_headings"]["scenes"] == [
        "World Map Exposition & Political Tensions",
        "The Library Riddle",
        "The Ritual Chamber Battle",
    ]

    monkeypatch.setattr(enhance_summary, "poll_batch", lambda *a, **kw: None)
    monkeypatch.setattr(
        enhance_summary,
        "collect_batch",
        lambda client, bid: {
            enhance_summary.CUSTOM_ID: {
                "status": "succeeded", "text": truncated,
                "stop_reason": "end_turn", "error": None, "usage": None,
            }
        },
    )
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", [
        "enhance_summary", "--output", str(batch_out),
        "--batch", "--collect", "--no-log",
    ])
    enhance_summary.main()
    collect_err = capsys.readouterr().err
    assert batch_out.exists()
    assert "Memorable Moments" in collect_err
    assert "The Library Riddle" in collect_err
