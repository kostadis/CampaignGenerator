"""The per-scene render record (`*.knobs.json`) — single-writer ownership (#370).

`session_doc_scene_NN_<slug>.knobs.json` says what produced a scene.
`session_doc/sd_narrate.py` (via `session_doc/render_record.py`) is the SOLE
writer of `.knobs.json` for both CLI and UI renders (Principle VI). Readers
verify `narration_sha256` against the `.md` bytes on disk and classify records
explicitly as `fresh`, `stale`, `legacy`, or `absent`.
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from session_doc.narrate import GM_ATTRIBUTION_GAP  # noqa: E402
from session_doc.render_record import (  # noqa: E402
    digest_bytes,
    read_render_record,
    write_render_record,
)
from session_doc.sd_narrate import _digest, _write_render_record  # noqa: E402


def _args(**over):
    base = dict(prose_mode=False, gap_marking=False, reflections=False,
                narrate_tokens=16000, narration_genre_file="voice/_genre.md")
    base.update(over)
    return SimpleNamespace(**base)


def _record(path: Path) -> dict:
    sidecar = path.with_name(path.stem + ".knobs.json")
    return json.loads(sidecar.read_text(encoding="utf-8"))


# ── The CLI half ────────────────────────────────────────────────────────────

def test_a_cli_render_records_the_mode_and_the_contract_digest(tmp_path):
    """SC-007 for a terminal render — the case that recorded nothing before."""
    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("prose", encoding="utf-8")
    _write_render_record(narration, args=_args(gap_marking=True),
                         genre_text="Noir.", model="claude-fable-5-1",
                         backend="anthropic")
    rec = _record(narration)
    assert rec["gap_marking"] is True
    assert rec["gap_contract"].endswith("gm_attribution_gap.md")
    assert rec["gap_contract_sha256"] == _digest(GM_ATTRIBUTION_GAP)
    assert rec["model"] == "claude-fable-5-1"


def test_the_contract_is_named_by_digest_not_copied(tmp_path):
    """#276's ruling generalised: a run records a document's *identity*.

    The genre paste that motivated it was 16,303 characters; duplicating a
    document into every sidecar is what made two copies drift with nothing
    noticing.
    """
    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("prose", encoding="utf-8")
    _write_render_record(narration, args=_args(gap_marking=True),
                         genre_text="Noir.", model="m", backend="anthropic")
    raw = (narration.with_name(narration.stem + ".knobs.json")
           .read_text(encoding="utf-8"))
    assert "Where the source attributes a passage to the GM" not in raw
    assert _digest(GM_ATTRIBUTION_GAP) in raw


def test_a_mid_session_edit_to_a_document_is_visible(tmp_path):
    """#418 promises two scenes can be compared and an edit noticed. Shown on
    the genre file, whose text this test controls."""
    a = tmp_path / "session_doc_scene_01_a.md"
    b = tmp_path / "session_doc_scene_02_b.md"
    for p in (a, b):
        p.write_text("prose", encoding="utf-8")
    _write_render_record(a, args=_args(), genre_text="Noir.", model="m", backend="x")
    _write_render_record(b, args=_args(), genre_text="Noir, revised.",
                         model="m", backend="x")
    assert _record(a)["narration_genre_sha256"] != _record(b)["narration_genre_sha256"]


def test_no_document_means_no_digest_rather_than_a_digest_of_nothing(tmp_path):
    """`sha256("")` is a real hash and would read as "a document was used"."""
    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("prose", encoding="utf-8")
    _write_render_record(narration, args=_args(), genre_text=None,
                         model="m", backend="x")
    rec = _record(narration)
    assert rec["narration_genre_sha256"] is None
    assert "gap_contract_sha256" not in rec  # mode off: no contract was used


def test_gap_off_records_the_mode_as_off_rather_than_omitting_it(tmp_path):
    """An absent key reads as "an old sidecar"; `false` reads as "asked for and
    not used". The Review screen shows a chip for one and nothing for the
    other, so they must not be the same thing on disk."""
    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("prose", encoding="utf-8")
    _write_render_record(narration, args=_args(), genre_text=None,
                         model="m", backend="x")
    assert _record(narration)["gap_marking"] is False


# ── Single writer & content-addressed freshness (#370) ──────────────────────

def test_render_record_binds_narration_sha256_timestamp_and_genre_lines(tmp_path):
    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("prose body\n", encoding="utf-8")
    _write_render_record(narration, args=_args(gap_marking=True),
                         genre_text="Line 1\nLine 2\n", model="claude-fable-5-1",
                         backend="anthropic", mode="bundle",
                         bundle_meta={"status": "success", "exchange_count": 1, "written_count": 2})
    rec = _record(narration)
    assert rec["mode"] == "bundle"
    assert rec["status"] == "success"
    assert rec["exchange_count"] == 1
    assert rec["written_count"] == 2
    assert rec["narration_genre_lines"] == 2
    assert rec["narration_genre_sha256"] == _digest("Line 1\nLine 2\n")
    assert "narration_genre_sha" not in rec
    assert rec["narration_sha256"] == digest_bytes(b"prose body\n")
    assert isinstance(rec["rendered_at"], str) and "T" in rec["rendered_at"]
    status = read_render_record(narration)
    assert status.status == "fresh" and status.record == rec


def test_modified_narration_marks_sidecar_stale_and_untrusted(tmp_path):
    from server.routers.scene_editor import _read_knobs_sidecar

    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("first render\n", encoding="utf-8")
    _write_render_record(narration, args=_args(gap_marking=True),
                         genre_text="Noir.", model="m", backend="anthropic")
    assert read_render_record(narration).status == "fresh"

    narration.write_text("rewritten render\n", encoding="utf-8")
    status = read_render_record(narration)
    assert status.status == "stale"
    assert status.record is None
    assert _read_knobs_sidecar(narration) is None


def test_a_pre_feature_sidecar_reads_as_legacy(tmp_path):
    """T030 / #370 — a pre-#370 record lacking `narration_sha256` still reads,
    explicitly classified as `legacy` rather than certified `fresh`."""
    from server.routers.scene_editor import _read_knobs_sidecar

    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("prose", encoding="utf-8")
    sidecar = narration.with_name(narration.stem + ".knobs.json")
    sidecar.write_text(json.dumps({
        "narrate_tokens": 16000, "prose_mode": False,
        "reflections": False, "backend": "anthropic",
    }) + "\n", encoding="utf-8")

    status = read_render_record(narration)
    assert status.status == "legacy"
    knobs = _read_knobs_sidecar(narration)
    assert knobs is not None
    assert knobs.get("gap_marking") is None      # absent, not a crash
    assert knobs["backend"] == "anthropic"


def test_failed_sidecar_write_unlinks_stale_sidecar(tmp_path, monkeypatch):
    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("new prose", encoding="utf-8")
    sidecar = narration.with_name(narration.stem + ".knobs.json")
    sidecar.write_text('{"model": "stale-old"}\n', encoding="utf-8")

    import session_doc.render_record as rr

    def _boom(*_a, **_kw):
        raise OSError("disk full")

    monkeypatch.setattr(rr, "atomic_write_text", _boom)
    write_render_record(narration, args=_args(), genre_text="Noir.", model="m", backend="x")
    assert not sidecar.exists()


def test_scene_editor_has_no_sidecar_writer():
    import server.routers.scene_editor as se

    assert not hasattr(se, "_write_knobs_sidecar")


def test_an_unwritable_location_does_not_fail_the_render(tmp_path):
    """The narration is the artifact. A render that succeeded must not be
    reported as failed because its provenance file could not be written."""
    missing = tmp_path / "no-such-dir" / "session_doc_scene_01_arrival.md"
    _write_render_record(missing, args=_args(), genre_text=None,
                         model="m", backend="x")   # must not raise


def test_claude_code_effort_and_thinking_recorded_and_edge_stale_cases(tmp_path):
    """#370 review: claude-code fields, explicit null narration_sha256 -> stale, missing .md on legacy -> stale."""
    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("prose", encoding="utf-8")
    args = _args(claude_code_effort="high", claude_code_thinking=False)
    write_render_record(narration, args=args, genre_text="Noir.", model="claude-sonnet-4-6", backend="claude-code")
    status = read_render_record(narration)
    assert status.status == "fresh" and status.record is not None
    assert status.record["claude_code_effort"] == "high"
    assert status.record["claude_code_thinking"] is False

    # Omitted effort/thinking record "not set", never guess.
    write_render_record(narration, args=_args(), genre_text=None, model="claude-sonnet-4-6", backend="claude-code")
    status2 = read_render_record(narration)
    assert status2.record is not None
    assert status2.record["claude_code_effort"] == "not set"
    assert status2.record["claude_code_thinking"] == "not set"

    # Explicit null narration_sha256 is stale (not legacy).
    sidecar = narration.with_name(narration.stem + ".knobs.json")
    sidecar.write_text(json.dumps({"narration_sha256": None, "backend": "anthropic"}) + "\n", encoding="utf-8")
    assert read_render_record(narration).status == "stale"

    # Legacy sidecar whose narration .md is missing is stale (not legacy).
    sidecar.write_text(json.dumps({"backend": "anthropic"}) + "\n", encoding="utf-8")
    narration.unlink()
    assert read_render_record(narration).status == "stale"


def test_scene_roster_reports_knobs_status_for_fresh_stale_legacy_and_absent(tmp_path, monkeypatch):
    """#370 review: api_scene_roster surfaces knobs_status and clears applied_knobs on stale sidecars."""
    from server.routers import scene_editor as se

    out_dir = tmp_path / "narrations"
    out_dir.mkdir()
    p1 = out_dir / "session_doc_scene_01_fresh.md"
    p2 = out_dir / "session_doc_scene_02_stale.md"
    p3 = out_dir / "session_doc_scene_03_legacy.md"
    p4 = out_dir / "session_doc_scene_04_absent.md"
    for p in (p1, p2, p3, p4):
        p.write_text("initial prose\n", encoding="utf-8")

    write_render_record(p1, args=_args(gap_marking=True), genre_text="Noir.", model="m", backend="anthropic")
    write_render_record(p2, args=_args(gap_marking=True), genre_text="Noir.", model="m", backend="anthropic")
    p2.write_text("edited after render\n", encoding="utf-8")
    p3.with_name(p3.stem + ".knobs.json").write_text(json.dumps({"backend": "anthropic"}) + "\n", encoding="utf-8")

    paths = {1: p1, 2: p2, 3: p3, 4: p4}
    monkeypatch.setattr(se, "_load_scenes", lambda _cfg: [
        {"index": i, "narrator": "K", "scene": f"Scene {i}", "has_output": True} for i in (1, 2, 3, 4)
    ])
    monkeypatch.setattr(se, "_narration_file_for_scene", lambda _cfg, idx: paths[idx])
    monkeypatch.setattr(se, "_scene_extraction_file_new", lambda _cfg, _idx, _name: None)

    result = se.api_scene_roster(cfg=SimpleNamespace())
    by_idx = {row["index"]: row for row in result["scenes"]}
    assert by_idx[1]["knobs_status"] == "fresh" and by_idx[1]["applied_knobs"]["gap_marking"] is True
    assert by_idx[2]["knobs_status"] == "stale" and by_idx[2]["applied_knobs"] is None
    assert by_idx[3]["knobs_status"] == "legacy" and by_idx[3]["applied_knobs"]["backend"] == "anthropic"
    assert by_idx[4]["knobs_status"] == "absent" and by_idx[4]["applied_knobs"] is None


def test_agy_effort_recorded_in_render_record(tmp_path):
    narration = tmp_path / "session_doc_scene_01_arrival.md"
    narration.write_text("prose", encoding="utf-8")
    write_render_record(
        narration,
        args=_args(agy_effort="xhigh"),
        genre_text="Noir.",
        model="gemini-4-neon-high",
        backend="agy",
    )
    status = read_render_record(narration)
    assert status.status == "fresh" and status.record is not None
    assert status.record["backend"] == "agy"
    assert status.record["agy_effort"] == "xhigh"

    write_render_record(
        narration,
        args=_args(),
        genre_text=None,
        model="gemini-4-neon-high",
        backend="agy",
    )
    status2 = read_render_record(narration)
    assert status2.record is not None
    assert status2.record["agy_effort"] == "not set"
