"""Tests for consistency finding parsing, loaded-context formatting, provenance manifests, and --json (spec 065)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

from campaignlib.consistency import (
    LoadedContextSource,
    ParsedFindingSummary,
    format_loaded_context_lines,
    parse_consistency_findings,
)


def test_parse_colon_outside_bold_counts_and_extracts_issue_lines():
    report = (
        "- **Location**: Scene 1\n"
        "- **Issue**: Wrong NPC name\n"
        "- **Evidence**: Registry says Kalan\n"
        "- **Suggested fix**: Rename to Kalan\n\n"
        "- **Location**: Scene 2\n"
        "- **Issue**: Missing item\n"
        "- **Evidence**: World state\n"
        "- **Suggested fix**: Mention ring\n"
    )
    summary = parse_consistency_findings(report)
    assert isinstance(summary, ParsedFindingSummary)
    assert summary.issue_count == 2
    assert summary.count_method == "field_marker"
    assert summary.unparsed is False
    assert len(summary.issue_lines) == 2
    assert "Wrong NPC name" in summary.issue_lines[0]
    assert "Missing item" in summary.issue_lines[1]


def test_parse_colon_inside_bold_no_false_zero():
    report = (
        "1. **Location:** Summary\n"
        "   - **Issue:** Cure Wounds attributed to wrong PC\n"
        "   - **Evidence:** Party roster\n"
        "   - **Suggested fix:** Attribute to Cleric\n\n"
        "2. **Location:** Scene 3\n"
        "   - **Issue:** Wrong town name\n"
        "   - **Evidence:** World state\n"
        "   - **Suggested fix:** Use Phandalin\n"
    )
    summary = parse_consistency_findings(report)
    assert summary.issue_count == 2
    assert summary.count_method == "field_marker"
    assert summary.unparsed is False
    assert len(summary.issue_lines) == 2
    assert "Cure Wounds" in summary.issue_lines[0]
    assert "Wrong town name" in summary.issue_lines[1]


def test_parse_mixed_colon_placement_counts_all_findings():
    report = (
        "- **Location**: Scene 1\n"
        "- **Issue**: First issue\n\n"
        "- **Location:** Scene 2\n"
        "- **Issue:** Second issue\n"
    )
    summary = parse_consistency_findings(report)
    assert summary.issue_count == 2
    assert summary.count_method == "field_marker"
    assert len(summary.issue_lines) == 2


def test_parse_heading_with_four_sub_bullets_does_not_overcount():
    report = (
        "### 1. Wrong name\n"
        "- **Location:** Scene 1\n"
        "- **Issue:** Misspelled NPC\n"
        "- **Evidence:** Registry\n"
        "- **Suggested fix:** Fix spelling\n\n"
        "### 2. Wrong timeline\n"
        "- **Location:** Scene 2\n"
        "- **Issue:** Out of order\n"
        "- **Evidence:** Campaign state\n"
        "- **Suggested fix:** Reorder\n"
    )
    summary = parse_consistency_findings(report)
    assert summary.issue_count == 2
    assert summary.count_method == "field_marker"
    assert summary.unparsed is False


def test_parse_heading_fallback_without_location_field():
    report = (
        "## Consistency Findings\n\n"
        "### 1. Moesko is a half-orc, not an orc\n"
        "The recap calls him an orc.\n\n"
        "### 2. Wrong date on the letter\n"
        "The prep note says Tarsakh 14.\n"
    )
    summary = parse_consistency_findings(report)
    assert summary.issue_count == 2
    assert summary.count_method == "heading_fallback"
    assert summary.unparsed is False
    assert len(summary.issue_lines) == 2


def test_parse_numbered_bold_fallback_without_location_field():
    report = (
        "## Findings\n\n"
        "**1. Moesko is a half-orc, not an orc**\n"
        "Details here.\n\n"
        "**2. Missing kill credit**\n"
        "More details.\n"
    )
    summary = parse_consistency_findings(report)
    assert summary.issue_count == 2
    assert summary.count_method == "numbered_fallback"
    assert summary.unparsed is False
    assert len(summary.issue_lines) == 2


def test_parse_bullet_fallback_without_location_or_headings():
    report = (
        "- **Wrong spell level**: Fireball cast as 2nd level.\n"
        "- **Wrong tavern name**: Called Sleeping Giant instead of Stonehill Inn.\n"
    )
    summary = parse_consistency_findings(report)
    assert summary.issue_count == 2
    assert summary.count_method == "bullet_fallback"
    assert summary.unparsed is False


@pytest.mark.parametrize(
    "clean_text",
    [
        "No issues found.",
        "No consistency issues found in this session summary.",
        "CLEAN",
        "Nothing is wrong — all names and dates match canon.",
        "",
    ],
)
def test_parse_clean_reports_return_clean_zero(clean_text):
    summary = parse_consistency_findings(clean_text)
    assert summary.issue_count == 0
    assert summary.count_method == "clean"
    assert summary.unparsed is False


def test_parse_non_empty_unstructured_critique_flags_unparsed():
    report = (
        "The recap appears to confuse the goblin ambush with the later cave fight. "
        "Please double check whether Sildar was still unconscious at that point."
    )
    summary = parse_consistency_findings(report)
    assert summary.issue_count == 0
    assert summary.count_method == "unparsed"
    assert summary.unparsed is True


def test_format_loaded_context_lines():
    sources = [
        LoadedContextSource(
            label="entity_registry",
            role="auto_loaded",
            path="docs/entity_registry.yaml",
            resolved_path="/camp/docs/entity_registry.yaml",
            chars=1234,
            sha256="a" * 64,
        ),
        LoadedContextSource(
            label="party.md",
            role="context",
            path="docs/party.md",
            resolved_path="/camp/docs/party.md",
            chars=5678,
            sha256="b" * 64,
        ),
    ]
    lines = format_loaded_context_lines(sources)
    assert lines == [
        "  - [auto] entity_registry: docs/entity_registry.yaml (1,234 chars)",
        "  - [context] party.md: docs/party.md (5,678 chars)",
    ]


def _make_campaign_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    campaign_dir = tmp_path / "phandalin"
    (campaign_dir / "docs").mkdir(parents=True)
    (campaign_dir / "config").mkdir()
    (campaign_dir / "docs" / "entity_registry.yaml").write_text(
        "version: 1\ncampaign: phandalin\nentities:\n  - name: Sildar\n    type: npc\n",
        encoding="utf-8",
    )
    (campaign_dir / "docs" / "campaign_state.md").write_text(
        "Campaign state body.\n", encoding="utf-8"
    )
    (campaign_dir / "docs" / "world_state.md").write_text(
        "World state body.\n", encoding="utf-8"
    )
    (campaign_dir / "docs" / "party.md").write_text(
        "Party roster body.\n", encoding="utf-8"
    )
    cfg = campaign_dir / "config" / "config.yaml"
    cfg.write_text(
        "documents:\n"
        "  - {label: campaign_state, path: ../docs/campaign_state.md}\n"
        "  - {label: world_state, path: ../docs/world_state.md}\n",
        encoding="utf-8",
    )
    doc = campaign_dir / "summaries" / "007" / "session-summary.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Session 7\nSildar spoke.\n", encoding="utf-8")
    return campaign_dir, cfg, doc


def test_default_manifest_path_pairs_with_report_or_document(tmp_path):
    from campaignlib.consistency import default_manifest_path

    report = tmp_path / "summaries" / "007" / "consistency_report.md"
    doc = tmp_path / "summaries" / "007" / "session-summary.md"
    assert default_manifest_path(report, [doc]) == (
        tmp_path / "summaries" / "007" / "consistency_report.sources.yaml"
    )
    assert default_manifest_path(None, [doc]) == (
        tmp_path / "summaries" / "007" / "session-summary.consistency_sources.yaml"
    )


def test_write_manifest_default_and_explicit_paths_and_schema(
    tmp_path, monkeypatch, capsys
):
    from session_doc import check_consistency

    campaign_dir, cfg, doc = _make_campaign_fixture(tmp_path)
    party = campaign_dir / "docs" / "party.md"
    out_report = doc.parent / "consistency_report.md"
    report_body = (
        "- **Location:** Summary\n"
        "- **Issue:** Sildar title wrong\n"
        "- **Evidence:** Canon\n"
        "- **Suggested fix:** Use Lords' Alliance agent\n"
    )
    monkeypatch.setattr(check_consistency, "client_from_args", lambda *a, **kw: object())
    monkeypatch.setattr(check_consistency, "stream_api", lambda *a, **kw: report_body)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_consistency",
            str(doc),
            "--config",
            str(cfg),
            "--context",
            str(party),
            "--output",
            str(out_report),
            "--write-manifest",
        ],
    )

    check_consistency.main()

    manifest_path = doc.parent / "consistency_report.sources.yaml"
    assert manifest_path.is_file()
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    cc = data["consistency_check"]
    assert cc["schema_version"] == 1
    assert cc["campaign"] == "phandalin"
    assert cc["document_checked"] == "summaries/007/session-summary.md"
    assert len(cc["documents_checked"]) == 1
    assert cc["documents_checked"][0]["chars"] == len(doc.read_text(encoding="utf-8").strip())
    assert len(cc["documents_checked"][0]["sha256"]) == 64
    assert cc["report"] == "summaries/007/consistency_report.md"
    assert cc["report_resolved_path"] == str(out_report.resolve())
    assert cc["config"] == "config/config.yaml"
    assert cc["config_resolved_path"] == str(cfg.resolve())
    assert cc["issues_found"] == 1
    assert cc["count_method"] == "field_marker"
    assert cc["unparsed"] is False
    assert cc["entity_registry_used"] is True
    assert [s["label"] for s in cc["sources"]["auto_loaded"]] == [
        "entity_registry",
        "campaign_state",
        "world_state",
    ]
    assert [s["label"] for s in cc["sources"]["context"]] == ["party.md"]
    assert cc["sources"]["context"][0]["resolved_path"] == str(party.resolve())
    assert cc["adjudication"] == {"status": "pending", "rulings": []}
    # Audited document must never be modified.
    assert doc.read_text(encoding="utf-8") == "# Session 7\nSildar spoke.\n"


def test_write_manifest_archives_existing_human_rulings_before_replacing(
    tmp_path, monkeypatch, capsys
):
    from session_doc import check_consistency

    campaign_dir, cfg, doc = _make_campaign_fixture(tmp_path)
    out_report = doc.parent / "consistency_report.md"
    manifest_path = doc.parent / "consistency_report.sources.yaml"
    prior_content = yaml.safe_dump(
        {
            "consistency_check": {
                "schema_version": 1,
                "adjudication": {
                    "status": "reviewed",
                    "rulings": [{"finding": 1, "verdict": "accepted", "note": "GM confirmed"}],
                },
            }
        },
        sort_keys=False,
    )
    manifest_path.write_text(prior_content, encoding="utf-8")

    monkeypatch.setattr(check_consistency, "client_from_args", lambda *a, **kw: object())
    monkeypatch.setattr(check_consistency, "stream_api", lambda *a, **kw: "No issues found.")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_consistency",
            str(doc),
            "--config",
            str(cfg),
            "--output",
            str(out_report),
            "--write-manifest",
            "--json",
        ],
    )

    check_consistency.main()

    captured = capsys.readouterr()
    archives = sorted(doc.parent.glob("consistency_report.prior-*.sources.yaml"))
    assert len(archives) == 1
    assert archives[0].read_text(encoding="utf-8") == prior_content
    payload = json.loads(captured.out)
    assert any("preserved" in w.lower() or "archived" in w.lower() for w in payload["warnings"])
    new_data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    assert new_data["consistency_check"]["adjudication"] == {"status": "pending", "rulings": []}


def test_write_manifest_not_created_on_backend_error(tmp_path, monkeypatch):
    from campaignlib import CodexCliError
    from session_doc import check_consistency

    campaign_dir, cfg, doc = _make_campaign_fixture(tmp_path)
    out_report = doc.parent / "consistency_report.md"
    manifest_path = doc.parent / "consistency_report.sources.yaml"

    monkeypatch.setattr(check_consistency, "client_from_args", lambda *a, **kw: object())

    def _boom(*a, **kw):
        raise CodexCliError("backend crashed")

    monkeypatch.setattr(check_consistency, "stream_api", _boom)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_consistency",
            str(doc),
            "--config",
            str(cfg),
            "--output",
            str(out_report),
            "--write-manifest",
        ],
    )

    with pytest.raises(SystemExit) as exc:
        check_consistency.main()

    assert exc.value.code == 1
    assert not manifest_path.exists()
    assert not out_report.exists()


def test_json_flag_emits_pure_json_stdout_and_human_output_on_stderr(
    tmp_path, monkeypatch, capsys
):
    from session_doc import check_consistency

    campaign_dir, cfg, doc = _make_campaign_fixture(tmp_path)
    party = campaign_dir / "docs" / "party.md"
    out_report = doc.parent / "consistency_report.md"
    custom_manifest = doc.parent / "custom.sources.yaml"
    report_body = (
        "- **Location:** Scene 1\n"
        "- **Issue:** Wrong tavern name\n"
        "- **Evidence:** World state\n"
        "- **Suggested fix:** Use Stonehill Inn\n"
    )
    monkeypatch.setattr(check_consistency, "client_from_args", lambda *a, **kw: object())
    monkeypatch.setattr(check_consistency, "stream_api", lambda *a, **kw: report_body)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_consistency",
            str(doc),
            "--config",
            str(cfg),
            "--context",
            str(party),
            str(party),
            "--output",
            str(out_report),
            "--write-manifest",
            str(custom_manifest),
            "--json",
        ],
    )

    check_consistency.main()

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["schema_version"] == 1
    assert payload["campaign"] == "phandalin"
    assert payload["grouped"] is False
    assert payload["report"] == "summaries/007/consistency_report.md"
    assert payload["report_resolved_path"] == str(out_report.resolve())
    assert payload["manifest_path"] == str(custom_manifest.resolve())
    assert payload["config"] == "config/config.yaml"
    assert payload["config_resolved_path"] == str(cfg.resolve())
    assert payload["issues_found"] == 1
    assert payload["count_method"] == "field_marker"
    assert payload["unparsed"] is False
    assert payload["issue_lines"] == ["- **Issue:** Wrong tavern name"]
    assert len(payload["sources"]["auto_loaded"]) == 3
    assert len(payload["sources"]["context"]) == 1
    assert any("duplicate" in w.lower() for w in payload["warnings"])
    assert "Sources  :" in captured.err
    assert custom_manifest.is_file()
