"""Acceptance and recovery checks for the bounded story decision workflow."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest
import yaml

from campaignlib.story.records import StoryMigrationError, digest
from pipelines.story import decision_workflow as decisions
from pipelines.story import migration

FIXTURES = Path(__file__).parent / "fixtures"
USES = [
    "heist-if-nobody-intervenes",
    "heist-deadline-beat",
    "heist-clock",
    "heist-vraxen-roster",
    "heist-sandbox-arc",
    "heist-audit-clock",
]


def write(path, data):
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


@pytest.fixture
def authority(tmp_path):
    fixtures = FIXTURES / "story_migration"
    original = fixtures / "before"
    migration.preview(
        original, fixtures / "selection-before.yaml", tmp_path / "preview"
    )
    snapshot = tmp_path / "snapshot"
    migration.prepare(original, tmp_path / "preview/preview.yaml", snapshot)
    bundle = write(
        tmp_path / "bundle.yaml",
        {
            "sources": [
                {
                    "id": "summary-62-test",
                    "campaign": "hillsfar",
                    "session": "62",
                    "kind": "reviewed_summary",
                    "review": "Synthetic reviewed summary fixture approval",
                    "body": "## Mirror Cavern\nThe party saw the signal.\n",
                }
            ]
        },
    )
    campaign = tmp_path / "disposable"
    decisions.initialize(campaign, snapshot, bundle)
    return campaign


def a7(operation="ch62-a7"):
    return {
        "campaign": "hillsfar",
        "operation_id": operation,
        "kind": "ruling_change",
        "target": "heist-window",
        "affected": ["heist-window", *USES, "heist-approved-passage"],
        "question": "When does the heist window close?",
        "change": {"value": "undying_temple"},
        "evidence": {"kind": "gm_ruling", "reference": "Ch. 62 prep A7"},
    }


def packet(root, tmp, proposal, choice="approve", suffix=""):
    source = write(tmp / f"proposal{suffix}.yaml", proposal)
    preview_file = tmp / f"preview{suffix}.yaml"
    preview = decisions.preview(root, source, preview_file)
    recorded = write(
        tmp / f"verdict{suffix}.yaml",
        {
            "preview_id": preview["preview_id"],
            "operation_id": proposal["operation_id"],
            "choice": choice,
            "reference": "Recorded fixture GM choice",
            "date": "2026-11-27",
        },
    )
    return preview_file, recorded


def test_heist_one_apply_exact_rebuild_and_retry(authority, tmp_path):
    preview, verdict = packet(authority, tmp_path, a7())
    assert decisions.verdict(authority, preview, verdict)["status"] == "approved"
    applied = decisions.apply(authority, preview, verdict)
    output = tmp_path / "views"
    result = decisions.rebuild(authority, output)
    assert result["authority_revision"] == applied["receipt"]["revision"]
    assert result["rulings"] == {"heist-window": "undying_temple"}
    assert set(result["views"]) == set(USES)
    assert all(row["value"] == "undying_temple" for row in result["views"].values())
    assert len(result["reviews"]) == 1 and result["reviews"][0]["replacement"] is None
    assert (
        FIXTURES / "hillsfar_prep_replay/heist_window/before/approved-passage.md"
    ).read_bytes() in (output / "prep.md").read_bytes()
    before = decisions.status(authority, output)
    retry = decisions.apply(authority, preview, verdict)
    assert retry["status"] == "already_applied"
    assert retry["receipt"] == applied["receipt"]
    assert decisions.status(authority, output) == before
    assert before["status"] == "current" and before["receipt_count"] == 1


@pytest.mark.parametrize(
    "choice, state",
    [(None, "open_review"), ("discuss", "open_review"), ("decline", "declined")],
)
def test_no_story_change_without_explicit_approval(authority, tmp_path, choice, state):
    preview, verdict = packet(authority, tmp_path, a7(), choice=choice)
    output = tmp_path / "views"
    before = decisions.status(authority, output)
    assert (
        decisions.verdict(authority, preview, verdict if choice else None)["status"]
        == state
    )
    if choice:
        with pytest.raises(StoryMigrationError, match="approval"):
            decisions.apply(authority, preview, verdict)
    assert decisions.status(authority, output) == before


def test_dated_move_answer_and_distinct_played_evidence(authority, tmp_path):
    target = "maerimydra.mother.1"
    proposal = {
        "campaign": "hillsfar",
        "operation_id": "ch62-a4",
        "kind": "advance_answer",
        "target": target,
        "affected": [target],
        "question": "What does Mother do?",
        "change": {
            "date": "2026-11-27",
            "consequence": "Heavy losses for Hillsfar and Lords' Alliance.",
        },
        "evidence": {"kind": "gm_ruling", "reference": "Ch. 62 prep A4"},
    }
    preview, approved = packet(authority, tmp_path, proposal)
    decisions.verdict(authority, preview, approved)
    decisions.apply(authority, preview, approved)
    first = decisions.answered(authority, target, "2026-11-27")
    assert (
        first["answered"]
        and first["state"] == "pending"
        and first["firing_evidence"] is None
    )
    assert not decisions.answered(authority, target, "2026-11-28")["answered"]
    proposal.update(
        operation_id="actual-outcome",
        kind="record_outcome",
        target="observed-signal",
        affected=["observed-signal"],
        question="What occurred in Mirror Cavern?",
        change={"claim": "The party saw the signal.", "attribution": "party"},
    )
    with pytest.raises(StoryMigrationError, match="evidence"):
        packet(authority, tmp_path, proposal, suffix="-bad")
    proposal["evidence"] = {
        "kind": "reviewed_summary",
        "id": "summary-62-test",
        "session": "62",
        "digest": digest(b"## Mirror Cavern\nThe party saw the signal.\n"),
        "locator": "## Mirror Cavern",
    }
    preview, approved = packet(authority, tmp_path, proposal, suffix="-good")
    decisions.verdict(authority, preview, approved)
    decisions.apply(authority, preview, approved)
    report = decisions.rebuild(authority, tmp_path / "views")
    assert report["outcomes"]["observed-signal"]["claim"] == "The party saw the signal."


def test_competing_writers_never_lose_approved_change(authority, tmp_path):
    left = packet(authority, tmp_path, a7("left"), suffix="-left")
    right = packet(authority, tmp_path, a7("right"), suffix="-right")
    for case in (left, right):
        decisions.verdict(authority, *case)
    with ProcessPoolExecutor(max_workers=2) as processes:
        futures = [
            processes.submit(decisions.apply, authority, *case)
            for case in (left, right)
        ]
        results = []
        for future in futures:
            try:
                results.append(future.result(timeout=10)["status"])
            except StoryMigrationError as exc:
                assert "stale" in str(exc).lower()
                results.append("refused")
    assert sorted(results) == ["applied", "refused"]
    assert decisions.status(authority, tmp_path / "views")["receipt_count"] == 1


@pytest.mark.parametrize("after_publish", [False, True])
def test_interruption_around_publication(
    authority, tmp_path, monkeypatch, after_publish
):
    preview, approved = packet(authority, tmp_path, a7())
    decisions.verdict(authority, preview, approved)
    publish = decisions.publish_authority

    def interrupted(*args):
        if after_publish:
            publish(*args)
        raise OSError("simulated interruption")

    with monkeypatch.context() as patch:
        patch.setattr(decisions, "publish_authority", interrupted)
        with pytest.raises(OSError, match="simulated"):
            decisions.apply(authority, preview, approved)
    assert decisions.status(authority, tmp_path / "views")["receipt_count"] == int(
        after_publish
    )
    result = decisions.apply(authority, preview, approved)
    assert result["status"] == ("already_applied" if after_publish else "applied")
    assert (
        decisions.rebuild(authority, tmp_path / "views")["rulings"]["heist-window"]
        == "undying_temple"
    )


def test_operation_identity_cannot_be_reused(authority, tmp_path):
    preview, approval = packet(authority, tmp_path, a7())
    decisions.verdict(authority, preview, approval)
    original = decisions.apply(authority, preview, approval)
    different = yaml.safe_load(approval.read_bytes())
    different["reference"] = "Different GM approval"
    write(approval, different)
    with pytest.raises(
        decisions.DecisionRefusal, match="Operation conflict"
    ) as refusal:
        decisions.apply(authority, preview, approval)
    assert refusal.value.code == "operation_conflict"
    current = decisions.status(authority, tmp_path / "views")
    assert current["receipt_count"] == 1
    assert current["authority_revision"] == original["receipt"]["revision"]


def test_summary_custody_refuses_unreviewed_and_later_drift(authority, tmp_path):
    proposal = {
        "campaign": "hillsfar",
        "operation_id": "played-signal",
        "kind": "record_outcome",
        "target": "signal",
        "affected": ["signal"],
        "question": "What happened in Mirror Cavern?",
        "change": {"claim": "The party saw the signal.", "attribution": "party"},
        "evidence": {
            "kind": "reviewed_summary",
            "id": "unreviewed",
            "session": "62",
            "locator": "## Mirror Cavern",
            "digest": digest(b"## Mirror Cavern\nThe party saw the signal.\n"),
        },
    }
    with pytest.raises(StoryMigrationError, match="reviewed summary"):
        packet(authority, tmp_path, proposal)
    proposal["evidence"]["id"] = "summary-62-test"
    preview, approved = packet(authority, tmp_path, proposal)
    decisions.verdict(authority, preview, approved)
    bundle = authority / "reviewed.yaml"
    bundle.write_bytes(bundle.read_bytes() + b"\n# Changed since review\n")
    with pytest.raises(decisions.DecisionRefusal, match="Stale preview"):
        decisions.apply(authority, preview, approved)
    assert decisions.status(authority, tmp_path / "views")["receipt_count"] == 0


def test_partial_render_recovers_without_a_new_verdict(
    authority, tmp_path, monkeypatch
):
    output = tmp_path / "views"
    initial = decisions.rebuild(authority, output)
    preview, approved = packet(authority, tmp_path, a7())
    decisions.verdict(authority, preview, approved)
    commit = decisions.apply(authority, preview, approved)
    assert decisions.status(authority, output)["status"] == "stale"
    replace_file = decisions._replace_file

    def interrupted(path, content):
        if path.name == "prep.md":
            raise OSError("simulated render interruption")
        replace_file(path, content)

    with monkeypatch.context() as patch:
        patch.setattr(decisions, "_replace_file", interrupted)
        with pytest.raises(decisions.DecisionRefusal) as failure:
            decisions.rebuild(authority, output)
    assert failure.value.code == "render_stale"
    assert failure.value.details == {
        "authority_revision": commit["receipt"]["revision"],
        "view_revision": initial["authority_revision"],
        "view_status": "unavailable",
    }
    recovered = decisions.rebuild(authority, output)
    assert recovered["rulings"] == {"heist-window": "undying_temple"}
    assert decisions.status(authority, output)["status"] == "current"
    assert decisions.status(authority, output)["receipt_count"] == 1


def test_existing_approval_is_required_before_apply(authority, tmp_path):
    preview, approval = packet(authority, tmp_path, a7())
    with pytest.raises(StoryMigrationError, match="recorded approval"):
        decisions.apply(authority, preview, approval)
    assert decisions.status(authority, tmp_path / "views")["receipt_count"] == 0


def test_changed_dependent_requires_new_preview(authority, tmp_path):
    from campaignlib.story.records import RecordKind, StoryRecord, mapping
    from campaignlib.story.snapshots import save_snapshot, writer_lock

    preview, approval = packet(authority, tmp_path, a7())
    decisions.verdict(authority, preview, approval)
    with writer_lock(authority):
        path, manifest, records, passages, state = decisions._load(authority)
        updated = []
        for record in records:
            if record["id"] == "heist-clock":
                record = StoryRecord(
                    manifest["campaign"],
                    record["id"],
                    RecordKind.VIEW,
                    record["source"],
                    {**record["payload"], "label": "Changed clock dependency"},
                    tuple(record["dependencies"]),
                ).encode()
            updated.append(record)
        changed = save_snapshot(
            authority / "generations",
            mapping((path / "source-inventory.yaml").read_bytes()),
            updated,
            passages,
            decision_state={**state, "revision": "changed-dependency"},
        )
        decisions.publish_authority(authority, decisions._selector(changed))
    with pytest.raises(decisions.DecisionRefusal, match="Stale preview"):
        decisions.apply(authority, preview, approval)
    current = decisions.status(authority, tmp_path / "views")
    assert current["authority_revision"] == "changed-dependency"
    assert current["receipt_count"] == 0
