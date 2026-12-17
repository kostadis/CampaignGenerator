from __future__ import annotations

import hashlib
import json
import yaml
from pathlib import Path

from pipelines.summary_native import corpus, synth
from pipelines.summary_native.authority import AuthorityLedger, AudienceGrant, Classification, EffectiveInterval, NoteRecord, PlotOrder, Projection, SubjectRef, ledger_bytes, write_ledger
from pipelines.summary_native.authority_apply import write_ledger_tip
from pipelines.summary_native.cli import main
from pipelines.summary_native.freshness import check_authority_output_fresh
from tests import conftest_party as cp
from tests import conftest_state as cs
from tests.test_summary_native_planning import PlanningModels, section


def test_metadata_only_authority_change_stales_a_planning_run():
    current = {
        "ledger_revision": 2,
        "records": [{"id": "plan", "metadata_sha256": "b" * 64, "section_sha256": "a" * 64}],
        "selection": {"membership_sha256": "c" * 64},
    }
    old = {
        "ledger_revision": 1,
        "records": [{"id": "plan", "metadata_sha256": "d" * 64, "section_sha256": "a" * 64}],
        "selection": {"membership_sha256": "c" * 64},
    }
    assert "authority inputs changed" in check_authority_output_fresh({"inputs": {"authority_manifest": old}}, current)


def test_selection_membership_change_stales_a_planning_run():
    old = {"records": [], "selection": {"membership_sha256": "a" * 64}}
    current = {"records": [], "selection": {"membership_sha256": "b" * 64}}
    assert check_authority_output_fresh({"inputs": {"authority_manifest": old}}, current)


def _planning_note(identifier: str, classification: Classification, anchor: str, text: bytes, *, claim: str, value: str) -> NoteRecord:
    return NoteRecord(
        id=identifier, kind="note", revision=1, classification=classification,
        subject=SubjectRef(kind="topic", id="gate-plan"),
        claim_key=claim, normalized_value=value,
        effective=EffectiveInterval(horizon="future"), audience=AudienceGrant(grants={"gm"}),
        projections={Projection.PLANNING}, status="active", recorded_at="2026-10-09T00:00:00Z",
        recorded_by="GM", source={"path": "notes/authority-plan.md", "anchor": anchor},
        content_digest=hashlib.sha256(text).hexdigest(), planning_date="chapter-1", selection_label=identifier,
    )


def test_planning_uses_reviewed_selection_and_refuses_drift_stale_and_legacy_runs(tmp_path: Path, monkeypatch):
    """The production planning path receives only selected, precedence-resolved note sections."""
    root = cp.party_campaign(tmp_path)
    thread_path = root / "docs" / "thread_registry.yaml"
    thread_registry = yaml.safe_load(thread_path.read_text())
    ring = thread_registry["threads"][1]
    ring["status"] = "open"
    ring.pop("resolved")
    ring["log"].pop()
    thread_registry["threads"].append({
        "id": "house-mizzrym", "title": "House Mizzrym", "status": "open", "opened": 3, "log": [],
    })
    thread_path.write_text(yaml.safe_dump(thread_registry))
    monkeypatch.setitem(cp.CANNED_PARTY, 4, cp.CANNED_PARTY[4].replace(
        "[RESOLVED] **The signet ring**", "[ADVANCED] **The signet ring**",
    ))
    monkeypatch.setitem(cp.CANNED_PARTY, 3, cp.CANNED_PARTY[3].replace(
        "## NPC Status", '- [OPENED] **House Mizzrym** — House Mizzrym will stand aside while the horde passes. [ch 003 / 003.02]\n'
        '  @support {"assertion":"House Mizzrym will stand aside while the horde passes.","chapter":3,"target":"003.02",'
        '"excerpt":"House Mizzrym will stand aside while the horde passes."}\n\n## NPC Status',
    ))
    base = cp.fake_party_models(monkeypatch)
    assert cs.run_cli(cp.extract_args(root))[0] == 0
    models = PlanningModels(base)
    models.override["## DM Notes"] = ""
    monkeypatch.setattr(synth, "render_part", models.render)

    notes_dir = root / "notes"; notes_dir.mkdir()
    source = notes_dir / "authority-plan.md"
    source.write_bytes(
        b"<!-- anchor: prep -->\nPREP: wait for the gate.\n### Overlay\n"
        b"<!-- anchor: overlay -->\nOVERLAY: act at the gate now.\n### Open\n"
        b"<!-- anchor: open -->\nOPEN: who carries the seal?\n"
    )
    prep = b"<!-- anchor: prep -->\nPREP: wait for the gate.\n"
    overlay = b"<!-- anchor: overlay -->\nOVERLAY: act at the gate now.\n"
    opened = b"<!-- anchor: open -->\nOPEN: who carries the seal?\n"
    records = [
        _planning_note("gate-prep", Classification.PREP, "prep", prep, claim="move", value="wait"),
        _planning_note("gate-overlay", Classification.OVERLAY, "overlay", overlay, claim="move", value="act")
        .model_copy(update={"plot_order": PlotOrder(before="signet-ring", after="carver-march"),
                            "planning_date": "2026-04-15", "planning_chapter": 4}),
        _planning_note("gate-open", Classification.OPEN, "open", opened, claim="seal", value="unknown"),
        _planning_note("unselected-note", Classification.CANON, "prep", prep, claim="other", value="unused"),
    ]
    prep_dir = notes_dir / "prep"
    prep_dir.mkdir()
    for identifier, timing in (("early-prep", "2026-04-14"), ("later-prep", "2026-04-16")):
        text = f"<!-- anchor: prep -->\n{identifier} scene.\n".encode()
        path = prep_dir / f"{identifier}.md"
        path.write_bytes(text)
        note = _planning_note(identifier, Classification.PREP, "prep", text, claim=identifier, value="scene")
        records.append(note.model_copy(update={
            "planning_date": timing, "source": note.source.model_copy(update={"path": str(path.relative_to(root))}),
        }))
    ledger = AuthorityLedger(version=2, campaign="party-fixture", revision=1, records=records)
    write_ledger(root, ledger)
    # CLI mutations refuse a ledger with no mutation-history tip, as validate does.
    write_ledger_tip(root, event_id="seed", after=ledger_bytes(ledger))
    planning = root / "config" / "planning.yaml"
    planning.write_text(planning.read_text(encoding="utf-8") + "notes:\n  - id: gate-authority\n    path: notes/authority-plan.md\n    record_ids: [gate-prep, gate-overlay, gate-open]\n  - id: prep-notes\n    path: notes/prep/*.md\n", encoding="utf-8")

    # Preview produces the opaque reviewed selection SHA consumed by synthesis.
    from io import StringIO
    import contextlib
    capture = StringIO()
    with contextlib.redirect_stdout(capture):
        assert main(["authority", "notes", "preview", "--campaign-dir", str(root), "--audience", "gm", "--json"]) == 0
    preview = json.loads(capture.getvalue())
    selection_sha = preview["data"]["selection_sha256"]
    command = ["synth", "planning", *cp.common(root), "--backend", "dgx", "--model", "fake-model", "--endpoint", "http://spark:8001/v1", "--recent-chapters", "2", "--fallback-npc-lines", "--authority-selection", selection_sha, "--force"]
    rc, stdout, err = cs.run_cli(command)
    assert rc == 0, err
    assert stdout.index("Planning warning: stale future planning authority") < stdout.index("Active Plots:")
    assert "Planning warning: future planning authority" not in stdout
    assert models.calls
    assert all("act at the gate now" not in call["user"] and "who carries the seal" not in call["user"]
               for call in models.calls)
    draft = (cp.range_dir(root) / "state" / "drafts" / "planning.draft.md").read_text()
    assert "act at the gate now" in draft and "who carries the seal" in draft
    assert "wait for the gate" not in draft
    plots = section(draft, "## Active Plots")
    assert plots.index("### The signet ring") < plots.index("### The Carver's march") < plots.index("### House Mizzrym")
    assert "Reviewed order:" in draft
    assert "early-prep scene" in draft and "later-prep scene" in draft
    preview_metadata = {record["id"]: record for member in preview["data"]["members"] for record in member["records"]}
    assert preview_metadata["gate-overlay"]["plot_order"]["before"] == "signet-ring"
    assert cs.run_cli(command)[0] == 0
    again = (cp.range_dir(root) / "state" / "drafts" / "planning.draft.md").read_text()
    assert again.index("### The signet ring") < again.index("### The Carver's march")
    run = sorted((cp.range_dir(root) / "state" / "runs").glob("*/record.json"))[-1]
    record = json.loads(run.read_text(encoding="utf-8"))
    assert record["planning"]["Active Plots"]["open"] == ["The signet ring", "The Carver's march", "House Mizzrym"]
    manifest = record["inputs"]["authority_manifest"]
    assert {entry["id"] for entry in manifest["records"]} == {"gate-prep", "gate-overlay", "gate-open", "early-prep", "later-prep"}
    assert manifest["selection"]["selection_sha256"] == selection_sha
    stale_warnings = [warning for warning in record["inputs"]["authority_warnings"]
                      if warning.startswith("stale future planning authority")]
    assert len(stale_warnings) == 2
    assert all(any(identifier in warning for warning in stale_warnings)
               for identifier in ("early-prep", "gate-overlay"))
    assert all("later-prep" not in warning for warning in stale_warnings)

    from pipelines.summary_native.authority import ledger_digest
    from pipelines.summary_native.authority_cli import _stale_projections

    original = source.read_bytes()
    source.write_bytes(original + b"Added after the reviewed run.\n")
    stale = _stale_projections(root, ledger_digest(root))
    assert stale and stale[0]["reason"] == "planning note selection changed since this output"
    rc, _, err = cs.run_cli(command[:-1])
    assert rc == 2 and "authority selection changed" in err
    source.write_bytes(original)
    assert not _stale_projections(root, ledger_digest(root))

    # Detect membership drift during a model call and keep the previous draft.
    member = prep_dir / "concurrent.md"

    def render_and_add_note(*args, **kwargs):
        member.write_text("Added while synthesis was running.\n")
        return models.render(*args, **kwargs)

    with monkeypatch.context() as scoped:
        scoped.setattr(synth, "render_part", render_and_add_note)
        rc, _, err = cs.run_cli(command)
    assert rc == 2 and "planning inputs changed during synthesis" in err
    assert (cp.range_dir(root) / "state" / "drafts" / "planning.draft.md").read_text() == again
    member.unlink()

    # A run with the old authority manifest alone cannot satisfy the outcome dependencies.
    metadata_ref = again.split("record: ", 1)[1].split(" |", 1)[0]
    metadata_path = cp.range_dir(root) / "state" / metadata_ref
    metadata = json.loads(metadata_path.read_text())
    recorded_dependencies = metadata["inputs"].pop("planning_outcomes_dependencies")
    metadata_path.write_text(json.dumps(metadata))
    rc, _, err = cs.run_cli(command[:-1])
    assert rc == 2 and "planning inputs changed since this output" in err
    metadata["inputs"]["planning_outcomes_dependencies"] = recorded_dependencies
    metadata_path.write_text(json.dumps(metadata))

    # Retiring a ledger record invalidates the draft even when the selected bytes stay put.
    assert main(["authority", "record", "retire", "unselected-note", "--reason", "obsolete", "--expected-revision", "1", "--expected-ledger-sha256", ledger_digest(root), "--campaign-dir", str(root), "--json"]) == 0
    rc, _, err = cs.run_cli(command[:-1])  # same reviewed SHA, no --force
    assert rc == 2 and "authority inputs changed since this output" in err

    # A previous-run record without the authority manifest is legacy and cannot be reused after selection is enabled.
    legacy = cp.range_dir(root) / "state" / "runs" / "legacy"; legacy.mkdir()
    (legacy / "record.json").write_text('{"inputs": {}}\n', encoding="utf-8")
    draft = cp.range_dir(root) / "state" / "drafts" / "planning.draft.md"
    draft.write_text("<!-- summary_native draft | record: runs/legacy/record.json -->\nlegacy\n", encoding="utf-8")
    rc, _, err = cs.run_cli(command[:-1])
    assert rc == 2 and "authority inputs changed since this output" in err

    # A new glob member changes materialized membership, so the old reviewed SHA refuses before a model call.
    (notes_dir / "later.md").write_text("later", encoding="utf-8")
    planning.write_text(planning.read_text(encoding="utf-8").replace("notes/authority-plan.md", "notes/*.md"), encoding="utf-8")
    rc, _, err = cs.run_cli(command)
    assert rc == 2 and "authority selection changed or was not reviewed" in err


def test_planning_synth_blocks_only_selected_overlapping_structured_conflicts_before_model(tmp_path: Path, monkeypatch):
    """Exercise the production synth callsite, not only conflict detection helpers."""
    root = cp.party_campaign(tmp_path)
    base = cp.fake_party_models(monkeypatch)
    assert cs.run_cli(cp.extract_args(root))[0] == 0
    models = PlanningModels(base)
    monkeypatch.setattr(synth, "render_part", models.render)
    notes_dir = root / "notes"; notes_dir.mkdir()
    source = notes_dir / "authority-plan.md"
    first = b"<!-- anchor: first -->\nGate remains closed.\n"
    second = b"<!-- anchor: second -->\nGate is open.\n"
    selected = b"<!-- anchor: selected -->\nScout the gate.\n"
    source.write_bytes(first + b"### Second\n" + second + b"### Selected\n" + selected)
    left = _planning_note("gate-closed", Classification.CANON, "first", first, claim="gate-state", value="closed")
    right = _planning_note("gate-open", Classification.CANON, "second", second, claim="gate-state", value="open")
    third = _planning_note("selected-plan", Classification.PREP, "selected", selected, claim="scout", value="yes")
    # Canonical planning notes use a bounded scope here so disjoint evolution
    # is distinct from a current overlapping contradiction.
    left = left.model_copy(update={"effective": {"from_chapter": 1, "through_chapter": 5}})
    right = right.model_copy(update={"effective": {"from_chapter": 1, "through_chapter": 5}})
    write_ledger(root, AuthorityLedger(version=2, campaign="party-fixture", revision=1, records=[left, right, third]))
    planning = root / "config" / "planning.yaml"
    planning.write_text(planning.read_text(encoding="utf-8") + "notes:\n  - id: selected\n    path: notes/authority-plan.md\n    record_ids: [gate-closed, gate-open]\n", encoding="utf-8")
    capture = __import__("io").StringIO()
    import contextlib
    with contextlib.redirect_stdout(capture):
        assert main(["authority", "notes", "preview", "--campaign-dir", str(root), "--audience", "gm", "--json"]) == 0
    selection = json.loads(capture.getvalue())["data"]["selection_sha256"]
    command = ["synth", "planning", *cp.common(root), "--backend", "dgx", "--model", "fake-model", "--endpoint", "http://spark:8001/v1", "--recent-chapters", "2", "--fallback-npc-lines", "--authority-selection", selection, "--force"]
    rc, _, err = cs.run_cli(command)
    assert rc == 5 and "AUTH_CONFLICT: unresolved structured authority conflict" in err
    assert not models.calls

    # Disjoint intervals represent evolution and do not block the same synth.
    right = right.model_copy(update={"effective": {"from_chapter": 9, "through_chapter": 10}})
    write_ledger(root, AuthorityLedger(version=2, campaign="party-fixture", revision=2, records=[left, right, third]))
    with contextlib.redirect_stdout(capture := __import__("io").StringIO()):
        assert main(["authority", "notes", "preview", "--campaign-dir", str(root), "--audience", "gm", "--json"]) == 0
    selection = json.loads(capture.getvalue())["data"]["selection_sha256"]
    rc, _, err = cs.run_cli([*command[:-2], selection, "--force"])
    assert rc == 0, err

    # A conflicting pair outside the reviewed selector never blocks its scope.
    write_ledger(root, AuthorityLedger(version=2, campaign="party-fixture", revision=3, records=[left, left.model_copy(update={"id": "gate-open", "normalized_value": "open"}), third]))
    planning.write_text(planning.read_text(encoding="utf-8").replace("[gate-closed, gate-open]", "[selected-plan]"), encoding="utf-8")
    with contextlib.redirect_stdout(capture := __import__("io").StringIO()):
        assert main(["authority", "notes", "preview", "--campaign-dir", str(root), "--audience", "gm", "--json"]) == 0
    selection = json.loads(capture.getvalue())["data"]["selection_sha256"]
    rc, _, err = cs.run_cli([*command[:-2], selection, "--force"])
    assert rc == 0, err


def test_prep_warnings_compare_chapter_and_calendar_dates():
    from datetime import date
    from pipelines.summary_native.planning_outcomes import prep_warnings

    def dated(identifier: str, planning_date: str) -> NoteRecord:
        return _planning_note(identifier, Classification.PREP, "plot", b"x", claim="c", value="v").model_copy(
            update={"planning_date": planning_date})

    records = [dated("by-chapter", "chapter-12"), dated("bare", "12"), dated("calendar", "2026-10-12"), dated("later", "chapter-40")]
    warnings = prep_warnings(records, latest_chapter=20, latest_date=date(2026, 10, 12))
    assert [w.split(":")[1].split()[0] for w in warnings] == ["by-chapter", "bare", "calendar"]
    assert "cannot check" in prep_warnings(records[-2:-1], latest_chapter=20)[0]
    conflicting = records[2].model_copy(update={"planning_chapter": 21})
    assert "disagree" in prep_warnings([conflicting], 20, date(2026, 10, 12))[0]



def test_latest_planning_session_uses_captured_chapter_and_header(tmp_path: Path):
    summary = tmp_path / "summary.md"
    entry = {"chapter": 4, "path": summary.name}
    deadline = "2026-04-15"
    for header, expected in [
        (f"Date: {deadline}", deadline),
        (f"```text\nDate: {deadline}\n```", None),
        (f"Date: {deadline}\nDate: {deadline}", None),
        ("Date: 2026-02-30", None),
    ]:
        summary.write_text(f"# Chapter 4\n\n{header}\n\n## Scenes\nDate: {deadline}\n")
        manifest = {"range": {"until": 5}, "files": [{**entry, "sha256": corpus.sha256_file(summary)}]}
        session = corpus.latest_planning_session(tmp_path, manifest)
        assert session["chapter"] == 4
        assert session["date"] == expected
