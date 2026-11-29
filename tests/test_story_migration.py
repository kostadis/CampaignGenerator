"""Acceptance coverage for the selected legacy story-record slice."""

import hashlib
import json
from pathlib import Path
from shutil import rmtree

import pytest
import yaml

from campaignlib.story.records import StoryMigrationError
from campaignlib.story.snapshots import load_snapshot
from pipelines.story.migration import prepare, preview, rebuild, rehearse


def write_yaml(path, data):
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


@pytest.fixture
def sample(tmp_path):
    campaign = tmp_path / "legacy"
    campaign.mkdir()
    (campaign / "ruling.md").write_text(
        "Deadline is at the retreat.\n", encoding="utf-8"
    )
    passage = b"The literal passage.  \r\n"
    (campaign / "prose.md").write_bytes(passage)
    selection = write_yaml(
        tmp_path / "selection.yaml",
        {
            "campaign": "test-campaign",
            "sources": [
                {
                    "path": "ruling.md",
                    "kind": "ruling",
                    "selector": "Deadline",
                    "id": "deadline",
                },
                {
                    "path": "prose.md",
                    "kind": "passage",
                    "selector": None,
                    "id": "scene",
                    "approval": {
                        "reference": "fixture approval",
                        "sha256": hashlib.sha256(passage).hexdigest(),
                    },
                    "dependencies": ["deadline"],
                    "approved_against": {"deadline": "retreat"},
                },
            ],
        },
    )
    return campaign, selection


def test_preview_repeatable_and_read_only(tmp_path, sample):
    campaign, selection = sample
    before = {p.name: p.read_bytes() for p in campaign.iterdir()}
    a = preview(campaign, selection, tmp_path / "first")
    b = preview(campaign, selection, tmp_path / "second")
    assert a == b
    assert len(a["observations"]) == 2
    assert {item["disposition"] for item in a["observations"]} == {"mapped"}
    assert before == {p.name: p.read_bytes() for p in campaign.iterdir()}


def test_preview_preserves_ambiguous_and_unsupported_inputs(tmp_path, sample):
    campaign, selection = sample
    ruling = campaign / "ruling.md"
    ruling.write_text(
        "Deadline at the retreat.\nDeadline at the Undying Temple.\n", encoding="utf-8"
    )
    selected = yaml.safe_load(selection.read_bytes())
    selected["sources"][1].pop("approval")
    (campaign / "unsupported.md").write_text(
        "unsupported legacy syntax", encoding="utf-8"
    )
    selected["sources"].append(
        {"path": "unsupported.md", "kind": "unknown", "selector": None}
    )
    selection = write_yaml(selection, selected)
    report = preview(campaign, selection, tmp_path / "preview")
    assert [item["disposition"] for item in report["observations"]] == [
        "unresolved",
        "unresolved",
        "unsupported",
    ]
    assert len(report["observations"][0]["matches"]) == 2
    with pytest.raises(StoryMigrationError, match="unresolved|unsupported"):
        prepare(campaign, tmp_path / "preview/preview.yaml", tmp_path / "candidate")


def test_cross_campaign_and_duplicate_selection(tmp_path, sample):
    campaign, selection = sample
    selected = yaml.safe_load(selection.read_bytes())
    selected["sources"].append({"path": "../outside.md", "kind": "clock"})
    with pytest.raises(StoryMigrationError, match="relative|outside"):
        preview(campaign, write_yaml(selection, selected), tmp_path / "escape")
    selected["sources"][-1] = selected["sources"][0]
    with pytest.raises(StoryMigrationError, match="uplicate"):
        preview(campaign, write_yaml(selection, selected), tmp_path / "duplicate")


def test_conflicting_authored_ids_appear_in_review(tmp_path, sample):
    campaign, selection = sample
    selected = yaml.safe_load(selection.read_bytes())
    selected["sources"][1]["id"] = "deadline"
    report = preview(campaign, write_yaml(selection, selected), tmp_path / "duplicate")
    assert all(item["disposition"] == "unresolved" for item in report["observations"])


def test_candidate_rebuild_and_exact_passage(tmp_path, sample):
    campaign, selection = sample
    (campaign / "ruling.md").write_text(
        "Deadline is at the Undying Temple.\n", encoding="utf-8"
    )
    preview(campaign, selection, tmp_path / "preview")
    candidate = tmp_path / "candidate"
    prepare(campaign, tmp_path / "preview/preview.yaml", candidate)
    original = (campaign / "prose.md").read_bytes()
    (campaign / "prose.md").unlink()
    a, b = tmp_path / "one", tmp_path / "two"
    first, second = rebuild(candidate, a), rebuild(candidate, b)
    assert first == second
    assert len(first["reviews"]) == 1
    assert first["reviews"][0]["passage"] == "scene"
    assert original in (a / "prep.md").read_bytes()
    assert (a / "prep.md").read_bytes() == (b / "prep.md").read_bytes()


def test_stale_source_and_tampered_generation(tmp_path, sample):
    campaign, selection = sample
    preview(campaign, selection, tmp_path / "preview")
    artifact = tmp_path / "preview/preview.yaml"
    candidate = tmp_path / "candidate"
    prepare(campaign, artifact, candidate)
    source = campaign / "ruling.md"
    source.write_text(
        "Different wording, same claim at the retreat.\n", encoding="utf-8"
    )
    with pytest.raises(StoryMigrationError, match="stale"):
        prepare(campaign, artifact, tmp_path / "stale")
    (candidate / "passages/scene.md").write_text("changed", encoding="utf-8")
    with pytest.raises(StoryMigrationError, match="digest|integrity"):
        load_snapshot(candidate)


def test_disposable_rehearsal_retains_both_authorities(tmp_path, sample):
    campaign, selection = sample
    preview(campaign, selection, tmp_path / "preview")
    candidate = tmp_path / "candidate"
    prepare(campaign, tmp_path / "preview/preview.yaml", candidate)
    with pytest.raises(StoryMigrationError, match="new|disposable"):
        rehearse(campaign, candidate)
    root = tmp_path / "disposable"
    report = rehearse(root, candidate)
    assert report["before_publish"] == report["restored"] == report["previous"]
    assert report["after_publish"] == report["activated"] == report["candidate"]
    assert report["stale_input_refused"]
    assert report["stale_authority_refused"]
    assert report["corrupt_selector_refused"]
    assert report["retained_candidate"]


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("snapshot", "expected"),
    [
        ("before", "retreat"),
        ("accepted", "undying_temple"),
    ],
)
def test_hillsfar_rebuild_matches_independent_replay(tmp_path, snapshot, expected):
    fixtures = FIXTURES / "story_migration"
    legacy = fixtures / snapshot
    archive = FIXTURES / "hillsfar_prep_replay"
    original = {p.name: p.read_bytes() for p in legacy.iterdir()}
    report = preview(
        legacy, fixtures / f"selection-{snapshot}.yaml", tmp_path / "preview"
    )
    assert len(report["observations"]) == 15
    assert all(item["disposition"] == "mapped" for item in report["observations"]), (
        report
    )
    candidate = tmp_path / "candidate"
    prepare(legacy, tmp_path / "preview/preview.yaml", candidate)
    views = tmp_path / "views"
    rebuilt = rebuild(candidate, views)
    prep_bytes = (views / "prep.md").read_bytes()
    rmtree(views)
    assert rebuilt == rebuild(candidate, views)
    assert prep_bytes == (views / "prep.md").read_bytes()
    assert original == {p.name: p.read_bytes() for p in legacy.iterdir()}
    assert rebuilt["rulings"] == {"heist-window": expected}
    assert set(rebuilt["views"]) == {
        "heist-if-nobody-intervenes",
        "heist-deadline-beat",
        "heist-clock",
        "heist-vraxen-roster",
        "heist-sandbox-arc",
        "heist-audit-clock",
    }
    assert {view["value"] for view in rebuilt["views"].values()} == {expected}
    move = rebuilt["moves"]["maerimydra.mother.1"]
    assert move["state"] == "pending"
    assert move["commitment"] == "ask"
    assert move["firing_evidence"] is None
    text = (archive / "heist_window/before/approved-passage.md").read_bytes()
    assert text in prep_bytes
    assert (
        rebuilt["approved_passages"]["heist-approved-passage"]
        == hashlib.sha256(text).hexdigest()
    )
    _, records, _ = load_snapshot(candidate)
    by_kind = {r["kind"]: r["payload"] for r in records}
    assert by_kind["clock"]["date"] is None
    assert by_kind["knowledge"]["attribution"] is None
    assert by_kind["knowledge"]["visibility"] == "unknown"
    assert by_kind["review"]["status"] == "resolved"
    if snapshot == "accepted":
        decision = json.loads((archive / "mother/decision.json").read_bytes())
        assert move["prep_answer"]["date"] == decision["date"]
        assert decision["outcome_if_triggered"] in move["prep_answer"]["consequence"]
        assert len(rebuilt["reviews"]) == 1
        assert rebuilt["reviews"][0]["depends_on"] == ["heist-window"]
        assert rebuilt["reviews"][0]["replacement"] is None
    else:
        assert rebuilt["reviews"] == []
        assert move["prep_answer"] is None


def test_scoped_hillsfar_review(tmp_path):
    fixtures = FIXTURES / "story_migration"
    report = preview(
        fixtures / "before", fixtures / "selection-review.yaml", tmp_path / "preview"
    )
    assert len(report["observations"]) == 18
    by_status = {}
    for item in report["observations"]:
        by_status.setdefault(item["disposition"], []).append(item)
    assert {status: len(items) for status, items in by_status.items()} == {
        "mapped": 15,
        "unsupported": 1,
        "unresolved": 2,
    }


def test_durable_identity_disposition_is_bound_to_evidence(tmp_path, sample):
    campaign, selection = sample
    chosen = yaml.safe_load(selection.read_bytes())
    chosen["sources"][0].pop("id")
    report = preview(campaign, write_yaml(selection, chosen), tmp_path / "preview")
    observation = report["observations"][0]
    assert observation["disposition"] == "unresolved"
    decisions = write_yaml(
        tmp_path / "dispositions.yaml",
        {
            "preview_id": report["preview_id"],
            "decisions": [
                {
                    "observation_id": observation["observation_id"],
                    "source_sha256": observation["source_sha256"],
                    "approval": "fixture GM choice",
                    "record_id": "deadline",
                }
            ],
        },
    )
    candidate = tmp_path / "candidate"
    prepare(campaign, tmp_path / "preview/preview.yaml", candidate, decisions)
    _, records, _ = load_snapshot(candidate)
    assert records[0]["id"] == "deadline"
    assert records[0]["source"]["identity_approval"] == "fixture GM choice"
