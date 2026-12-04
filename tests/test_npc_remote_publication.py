"""Spec 049 acceptance tests with a disposable campaign and two independent clones."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Barrier

import pytest

from _delta_npc_support import (
    BRANNOC_MODEL,
    TOBIN_MODEL,
    FakeModel,
    census_for,
    copy_fixture,
    git,
    git_bytes,
    handoff_and_sign,
    handoff_only,
    install_fake,
    publication_branch,
)
from _delta_us2 import M
from pipelines.summary_native import cli as sn_cli, npc_publish, npc_slug
from pipelines.summary_native.authority import AuthorityLedger
from pipelines.summary_native.authority_apply import initialize_ledger
from pipelines.summary_native.delta import npc_update, plan as dplan, transfer
from pipelines.summary_native.delta.publication_remote import (
    DESTINATION_REL,
    PublicationRemote,
    PublicationRemoteError,
    configure_destination,
)
from pipelines.summary_native.review.store import ReviewStoreError, initialize_campaign, load_campaign_identity

BRANCH = "refs/heads/published"
EXTRA_MEMBERS = ("Adele Farrow", "Borin Vale", "Calia Reed", "Doran Bell", "Elara Stone", "Faris Brook")
SELECTED = ("Brannoc Ironvein", "Tobin Fenwick", *EXTRA_MEMBERS[:-1])
UNSELECTED = EXTRA_MEMBERS[-1]
PUBLISH_LOG = "docs/npcs/summary_native/publish_log.json"


def invoke(capsys, *args: str, envelope=False) -> tuple[int, dict]:
    code = sn_cli.main(list(args))
    output = capsys.readouterr()
    assert output.out, output.err
    record = json.loads(output.out)
    return code, record["data"] if args[0] == "delta" and not envelope else record


@dataclass
class PublicationCampaign:
    original: Path
    clone: Path
    remote: Path
    baseline: str
    campaign_id: str
    plan: dplan.DeltaPlan

    def remote_head(self) -> str:
        return git(self.remote, "rev-parse", BRANCH)


@pytest.fixture
def publication_campaign(tmp_path, monkeypatch, capsys):
    original = copy_fixture(tmp_path)
    source = original / "docs/summaries/003-the-new-fire.md"
    registry = original / "docs/entity_registry.yaml"
    summary_text = source.read_text()
    registry_text = registry.read_text()
    answers = {"Brannoc Ironvein": BRANNOC_MODEL, "Tobin Fenwick": TOBIN_MODEL}
    for index, member in enumerate(EXTRA_MEMBERS, start=3):
        scene = f"003.{index:02d}"
        summary_text = summary_text.replace(
            "## Memorable Moments",
            f"### {scene} {member} brings timber\n\n{member} brings timber to the forge.\n\n"
            f"#### {member} supplies timber.\n\n- {member} brings timber to the forge.\n\n## Memorable Moments",
        ).replace("## Locations", f"### {member}\n\nA cooper who brings timber to the forge.\n\n## Locations")
        registry_text += f"  - name: {member}\n    type: npc\n"
        answers[member] = f"""## Identity

A cooper in Emberfall. [ch 003 / entry]

## Personality and Motivations

Brings timber to the forge. [ch 003 / {scene}]

## History with the Party

- Brings timber to the forge. [ch 003 / {scene}]

## Last Observed State

As of chapter 003 the cooper is at the forge. [ch 003 / {scene}]

## Relationships

- Supplies the forge with timber. [ch 003 / {scene}]

## Notable Quotes

None in the evidence.

## Arc-Score Candidates

- Brings timber to the forge. [ch 003 / {scene}]
"""
    source.write_text(summary_text)
    registry.write_text(registry_text)
    (original / f"docs/npcs/{npc_slug.slug_for(UNSELECTED)}.md").write_bytes(b"Eighth dossier stays exactly here.\n")
    remote = tmp_path / "publication.git"
    clone = tmp_path / "table"
    campaign_id, baseline = publication_branch(original, remote)
    git(original, "clone", "--quiet", "--no-local", str(remote), str(clone))
    git(clone, "config", "user.name", "NPC Publisher")
    git(clone, "config", "user.email", "npc@example.test")

    plan = dplan.create_plan(
        campaign_identity=campaign_id, products=["npc"], stopping_point="plan",
        source_paths=[source], campaign_root=original, models=M,
    )
    dplan.save_plan(plan, dplan.plans_dir(original))
    census_for(original, plan)
    fake = install_fake(monkeypatch, FakeModel(answers))
    code, draft = invoke(
        capsys, "delta", "npc", "draft", "--campaign-dir", str(original), "--plan", plan.plan_id,
        "--backend", "claude-code", "--model", "m", "--json",
    )
    assert code == 0, draft
    assert set(draft["members"]) == {*SELECTED, UNSELECTED}
    assert {record["verdict"] for record in draft["verify"].values()} == {"pass"}
    assert len(fake.prompts) == 8
    for directory in ("docs/summaries/delta", "docs/npcs/summary_native/ch001-003"):
        shutil.copytree(original / directory, clone / directory, dirs_exist_ok=True)
    return PublicationCampaign(original, clone, remote, baseline, campaign_id, plan)


def test_publication_fixture_clones_share_baseline_and_have_eight_verified_drafts(publication_campaign):
    campaign = publication_campaign
    assert campaign.remote_head() == git(campaign.original, "rev-parse", "HEAD")
    assert campaign.baseline == git(campaign.clone, "rev-parse", "HEAD")
    assert campaign.original / ".git" != campaign.clone / ".git"
    state = npc_update.load_state(campaign.clone, campaign.plan.plan_id)
    assert {member["subject"] for member in state["members"]} == {*SELECTED, UNSELECTED}


def _review(root, plan, capsys, members=SELECTED):
    stems = {npc_slug.stem_for("npc", member): member for member in members}
    assert set(handoff_and_sign(root, capsys, stems, plan)) == set(stems)


def _publish_args(root, plan, members=SELECTED):
    argv = ["delta", "npc", "publish", "--campaign-dir", str(root), "--plan", plan.plan_id, "--json"]
    for member in members:
        argv += ["--member", member]
    return argv


def _preview(root, plan, capsys, members=SELECTED):
    code, result = invoke(capsys, *_publish_args(root, plan, members))
    assert code == 0, result
    assert result["published"] is False
    assert result["destination"]["branch_ref"] == BRANCH
    assert result["baseline"]["revision"]
    return result


def _confirm(root, plan, capsys, preview, members=SELECTED, *, envelope=False):
    return invoke(capsys, *_publish_args(root, plan, members), "--preview-sha", preview["preview_sha256"],
                  envelope=envelope)


def _published_dossier(subject):
    return f"docs/npcs/{npc_slug.slug_for(subject)}.md"


def _remote_file(campaign, path, revision=None):
    return git_bytes(campaign.remote, "show", f"{revision or campaign.remote_head()}:{path}")


@pytest.mark.parametrize("previously_bound", [False, True])
def test_offline_original_all_seven_publish_in_one_commit(publication_campaign, capsys, previously_bound):
    campaign = publication_campaign
    root, plan = campaign.clone, campaign.plan
    if previously_bound:
        transfer.bind(campaign.original, root)
    campaign.original.rename(campaign.original.with_name("original-offline"))
    identity_before = (root / transfer.IDENTITY_REL).read_bytes()
    assert str(load_campaign_identity(root).campaign_id) == campaign.campaign_id
    code, review_plan = invoke(
        capsys, "delta", "plan", "--campaign-dir", str(root), "--product", "npc", "--stop", "review",
        "--source", str(root / "docs/summaries/003-the-new-fire.md"), "--backend", "claude-code", "--model", "m",
        "--json",
    )
    assert code == 0, review_plan
    assert dplan.load_plan(dplan.plans_dir(root), review_plan["plan_id"]).campaign_identity == campaign.campaign_id
    _review(root, plan, capsys)
    preview = _preview(root, plan, capsys)
    assert preview["baseline"]["revision"] == campaign.baseline
    assert {row["subject"] for row in preview["members"]} == set(SELECTED)

    # Neither a staged edit nor an unrelated dirty file belongs in a publication commit.
    (root / "irrelevant.txt").write_text("staged only\n")
    git(root, "add", "irrelevant.txt")
    before_index = git_bytes(root, "ls-files", "--stage")
    code, result = _confirm(root, plan, capsys, preview)
    assert code == 0, result
    assert result["publication_status"] == "confirmed"
    assert not result["local_reconciliation_pending"]
    head = campaign.remote_head()
    assert result["remote_revision"] == head
    assert git(campaign.remote, "rev-list", "--parents", "-n", "1", head).split() == [head, campaign.baseline]
    assert git_bytes(root, "ls-files", "--stage") == before_index
    assert (root / transfer.IDENTITY_REL).read_bytes() == identity_before
    assert not git(campaign.remote, "ls-tree", "--name-only", head, "irrelevant.txt")
    dependent = _published_dossier(UNSELECTED)
    assert _remote_file(campaign, dependent) == _remote_file(campaign, dependent, campaign.baseline)

    rows = {row["subject"]: row for row in result["members"]}
    assert set(rows) == set(SELECTED)
    assert len(result["receipt_refs"]) == 7
    log = json.loads(_remote_file(campaign, PUBLISH_LOG))
    for subject, row in rows.items():
        stem = npc_slug.stem_for("npc", subject)
        gm = (root / f"docs/npcs/summary_native/ch001-003/gm/{stem}.md").read_text()
        expected_body = npc_publish.rewrite_manual_citations(gm.partition("\n")[2]).encode()
        assert _remote_file(campaign, _published_dossier(subject)).partition(b"\n")[2] == expected_body
        assert row["outcome"] == "published" and row["receipt"]["draft_sha256"]
        assert row["receipt"]["body_sha256"] == log[row["slug"]]["published_sha256"]
    receipts = [json.loads(_remote_file(campaign, path)) for path in result["receipt_refs"].values()]
    assert {receipt["slug"] for receipt in receipts} == {npc_slug.slug_for(subject) for subject in SELECTED}


@pytest.mark.parametrize("approved", [(), SELECTED[:-1]])
def test_one_held_member_refuses_whole_selection(publication_campaign, capsys, approved):
    campaign = publication_campaign
    root, plan = campaign.original, campaign.plan
    if approved:
        _review(root, plan, capsys, approved)
    else:
        handoff_only(root, capsys, plan)
    preview = _preview(root, plan, capsys)
    output_paths = [_published_dossier(subject) for subject in (*SELECTED, UNSELECTED)] + [PUBLISH_LOG]
    before = {path: (root / path).read_bytes() if (root / path).exists() else None for path in output_paths}
    code, result = _confirm(root, plan, capsys, preview)
    assert code == 1, result
    assert not any(row["outcome"] == "published" for row in result["members"])
    assert campaign.remote_head() == campaign.baseline
    for path, contents in before.items():
        assert ((root / path).read_bytes() if (root / path).exists() else None) == contents


def _advance(campaign, paths):
    adapter = PublicationRemote.load(campaign.original)
    old = adapter.fetch_head()
    new = adapter.create_candidate(old, paths, allowed_paths=set(paths), message="Independent change")
    adapter.push_candidate(old, new)
    return new


def test_offline_review_rejects_wrong_campaign_identity(publication_campaign):
    campaign = publication_campaign
    path = campaign.clone / transfer.IDENTITY_REL
    identity = json.loads(path.read_bytes())
    identity["campaign_id"] = "76048556-2ec7-4e4d-97a6-6111ae33a929"
    path.write_text(json.dumps(identity))
    campaign.original.rename(campaign.original.with_name("original-offline"))
    with pytest.raises(ReviewStoreError, match="identity|UUID|campaign"):
        load_campaign_identity(campaign.clone)
    assert campaign.remote_head() == campaign.baseline


def test_reachable_original_with_missing_identity_has_distinct_diagnostic(publication_campaign):
    campaign = publication_campaign
    (campaign.original / transfer.IDENTITY_REL).unlink()
    with pytest.raises(ReviewStoreError, match="no campaign identity|identity file.*missing"):
        load_campaign_identity(campaign.clone)


def test_missing_destination_cannot_fall_back_to_local_publication(publication_campaign, capsys):
    campaign = publication_campaign
    root, plan = campaign.original, campaign.plan
    _review(root, plan, capsys, SELECTED[:1])
    preview = _preview(root, plan, capsys, SELECTED[:1])
    (root / DESTINATION_REL).unlink()
    code, refusal = _confirm(root, plan, capsys, preview, SELECTED[:1], envelope=True)
    assert code == 1, refusal
    assert "no NPC publication destination" in refusal["message"]
    assert campaign.remote_head() == campaign.baseline


def test_original_with_old_preview_identifies_intervening_receipt(publication_campaign, capsys):
    campaign = publication_campaign
    plan = campaign.plan
    for root in (campaign.original, campaign.clone):
        _review(root, plan, capsys)
    preview_original = _preview(campaign.original, plan, capsys)
    preview_clone = _preview(campaign.clone, plan, capsys, SELECTED[:-1])
    code, winner = _confirm(campaign.clone, plan, capsys, preview_clone, SELECTED[:-1])
    assert code == 0, winner
    head = campaign.remote_head()
    code, stale = _confirm(campaign.original, plan, capsys, preview_original)
    assert code == 3, stale
    assert stale["publication_status"] == "stale"
    assert winner["request_id"] in json.dumps(stale["intervening_receipt"])
    assert campaign.remote_head() == head


def test_two_distinct_requests_cannot_both_publish_against_one_head(publication_campaign, capsys, monkeypatch):
    campaign = publication_campaign
    plan = campaign.plan
    selections = (SELECTED[:-1], SELECTED[1:])
    roots = (campaign.original, campaign.clone)
    previews = []
    for root, selection in zip(roots, selections):
        _review(root, plan, capsys, selection)
        previews.append(_preview(root, plan, capsys, selection))
    original_push = PublicationRemote.push_candidate
    barrier = Barrier(2, timeout=45)

    def push_at_same_head(remote, expected_head, candidate):
        if expected_head == campaign.baseline:
            barrier.wait()
        return original_push(remote, expected_head, candidate)

    def confirm(root, selection, preview):
        return npc_update.confirm_publication(root, plan, selection, preview["preview_sha256"])

    monkeypatch.setattr(PublicationRemote, "push_candidate", push_at_same_head)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [pool.submit(confirm, root, selection, preview)
                    for root, selection, preview in zip(roots, selections, previews)]
        responses = sorted((future.result(timeout=55) for future in outcomes), key=lambda row: row["exit_code"])
    assert [row["exit_code"] for row in responses] == [0, 3]
    accepted, stale = responses
    assert accepted["request_id"] != stale["request_id"]
    assert accepted["request_id"] in json.dumps(stale["intervening_receipt"])
    assert git(campaign.remote, "rev-list", f"{campaign.baseline}..{BRANCH}") == accepted["remote_revision"]


def test_unrelated_remote_edit_survives_without_reapproval(publication_campaign, capsys, monkeypatch):
    campaign = publication_campaign
    root, plan = campaign.clone, campaign.plan
    _review(root, plan, capsys)
    preview = _preview(root, plan, capsys)
    original_push = PublicationRemote.push_candidate
    unrelated_head = None

    def advance_before_first_push(remote, expected_head, candidate):
        nonlocal unrelated_head
        if remote.campaign_root == root and unrelated_head is None:
            unrelated_head = _advance(campaign, {"notes.txt": b"Keep this remote edit.\n"})
        return original_push(remote, expected_head, candidate)

    monkeypatch.setattr(PublicationRemote, "push_candidate", advance_before_first_push)
    code, result = _confirm(root, plan, capsys, preview)
    assert code == 0, result
    assert unrelated_head is not None
    assert git(campaign.remote, "rev-parse", f"{result['remote_revision']}^") == unrelated_head
    assert _remote_file(campaign, "notes.txt") == b"Keep this remote edit.\n"


@pytest.mark.parametrize("change", ["draft", "selection", "baseline", "source"])
def test_changed_approved_inputs_refuse_confirmation(publication_campaign, capsys, change):
    campaign = publication_campaign
    root, plan = campaign.clone, campaign.plan
    _review(root, plan, capsys)
    preview = _preview(root, plan, capsys)
    selection = SELECTED
    if change == "draft":
        path = root / "docs/npcs/summary_native/ch001-003/draft/npc_brannoc_ironvein.md"
        path.write_bytes(path.read_bytes() + b"\nA late local draft edit.\n")
    elif change == "selection":
        selection = SELECTED[:-1]
    elif change == "baseline":
        path = _published_dossier(SELECTED[0])
        header, _, body = _remote_file(campaign, path).partition(b"\n")
        log = json.loads(_remote_file(campaign, PUBLISH_LOG))
        entry = log[npc_slug.slug_for(SELECTED[0])]
        new_body = body + b"\nA changed remote baseline.\n"
        new_digest = npc_publish.sha256_text(new_body)
        header = header.replace(entry["published_sha256"].encode(), new_digest.encode())
        entry["published_sha256"] = new_digest
        _advance(campaign, {path: header + b"\n" + new_body, PUBLISH_LOG: json.dumps(log).encode()})
    else:
        path = "docs/summaries/003-the-new-fire.md"
        _advance(campaign, {path: _remote_file(campaign, path) + b"\nA changed source.\n"})
    previous_head = campaign.remote_head()
    code, stale = _confirm(root, plan, capsys, preview, selection)
    assert code == 3, stale
    assert campaign.remote_head() == previous_head


def _request_command(root, capsys, action, request_id):
    return invoke(capsys, "delta", "npc", action, "--campaign-dir", str(root), "--request-id", request_id, "--json")


@pytest.mark.parametrize("shallow", [False, True])
def test_lost_acknowledgement_recovers_original_receipts_after_later_commit(
    publication_campaign, capsys, monkeypatch, shallow
):
    campaign = publication_campaign
    root, plan = campaign.clone, campaign.plan
    if shallow:
        shallow_clone = root.with_name("shallow-table")
        git(root.parent, "clone", "--quiet", "--depth=1", "--branch", "published", campaign.remote.as_uri(), str(shallow_clone))
        git(shallow_clone, "config", "user.name", "NPC Publisher")
        git(shallow_clone, "config", "user.email", "npc@example.test")
        for path in ("docs/summaries/delta", "docs/npcs/summary_native/ch001-003"):
            shutil.copytree(root / path, shallow_clone / path, dirs_exist_ok=True)
        # Resolve the same endpoint spelling that the shared campaign setting pins.
        git(shallow_clone, "remote", "set-url", "origin", str(campaign.remote))
        root = shallow_clone
    _review(root, plan, capsys)
    preview = _preview(root, plan, capsys)
    push, fetch = PublicationRemote.push_candidate, PublicationRemote.fetch_head
    accepted = False

    def lose_acknowledgement(remote, expected_head, candidate):
        nonlocal accepted
        push(remote, expected_head, candidate)
        accepted = True
        raise PublicationRemoteError("test transport dropped acknowledgement")

    def offline_after_push(remote, **kwargs):
        if accepted:
            raise PublicationRemoteError("test remote offline")
        return fetch(remote, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(PublicationRemote, "push_candidate", lose_acknowledgement)
        patch.setattr(PublicationRemote, "fetch_head", offline_after_push)
        code, pending = _confirm(root, plan, capsys, preview)
        assert code == 5, pending
        assert pending["publication_status"] == "unconfirmed"
        request_id = pending["request_id"]
        _, status = _request_command(root, capsys, "status", request_id)
        assert status["publication_status"] == "unconfirmed"
    published = campaign.remote_head()
    later = _advance(campaign, {"notes.txt": b"Another commit after the publish.\n"})
    if shallow:
        git(root, "fetch", "--quiet", "--depth=1", campaign.remote.as_uri(), BRANCH)
        assert git(root, "rev-parse", "--is-shallow-repository") == "true"
    restarted = subprocess.run(
        [sys.executable, "-m", "pipelines.summary_native.cli", "delta", "npc", "retry",
         "--campaign-dir", str(root), "--request-id", request_id, "--json"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert restarted.stdout, restarted.stderr
    for code, result in (
        (restarted.returncode, json.loads(restarted.stdout)["data"]),
        _request_command(root, capsys, "retry", request_id),
    ):
        assert code == 0, result
        assert result["publication_status"] == "confirmed"
        assert result["request_id"] == request_id
        assert result["remote_revision"] == published
        assert len(result["receipt_refs"]) == len(SELECTED)
        assert campaign.remote_head() == later


def test_rejected_write_does_not_publish_or_reconcile(publication_campaign, capsys):
    campaign = publication_campaign
    root, plan = campaign.clone, campaign.plan
    _review(root, plan, capsys, SELECTED[:1])
    preview = _preview(root, plan, capsys, SELECTED[:1])
    hook = campaign.remote / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o700)
    target = root / _published_dossier(SELECTED[0])
    preimage = target.read_bytes()
    code, refused = _confirm(root, plan, capsys, preview, SELECTED[:1])
    assert code == 1, refused
    assert refused["publication_status"] in {"rejected", "refused"}
    assert campaign.remote_head() == campaign.baseline
    assert target.read_bytes() == preimage


def test_disconnected_destination_cannot_confirm_a_preview(publication_campaign, capsys):
    campaign = publication_campaign
    root, plan = campaign.clone, campaign.plan
    selection = SELECTED[:1]
    _review(root, plan, capsys, selection)
    preview = _preview(root, plan, capsys, selection)
    offline = campaign.remote.rename(campaign.remote.with_name("remote-offline.git"))
    try:
        code, result = _confirm(root, plan, capsys, preview, selection)
        assert code != 0, result
        assert result.get("publication_status") != "confirmed"
        assert not result.get("receipt_refs")
    finally:
        offline.rename(campaign.remote)
    assert campaign.remote_head() == campaign.baseline


def test_dirty_local_target_is_preserved_until_reconciliation_is_retried(publication_campaign, capsys, monkeypatch):
    campaign = publication_campaign
    root, plan = campaign.clone, campaign.plan
    selection = SELECTED[:1]
    _review(root, plan, capsys, selection)
    preview = _preview(root, plan, capsys, selection)
    push = PublicationRemote.push_candidate
    path = _published_dossier(selection[0])
    target = root / path
    preimage = target.read_bytes()

    def edit_after_acceptance(remote, expected_head, candidate):
        push(remote, expected_head, candidate)
        target.write_bytes(b"Dirty local target.\n")

    with monkeypatch.context() as patch:
        patch.setattr(PublicationRemote, "push_candidate", edit_after_acceptance)
        code, result = _confirm(root, plan, capsys, preview, selection)
    assert code == 0, result
    assert result["publication_status"] == "confirmed"
    assert result["local_reconciliation_pending"]
    assert target.read_bytes() == b"Dirty local target.\n"
    published = campaign.remote_head()

    target.write_bytes(preimage)
    code, recovered = _request_command(root, capsys, "retry", result["request_id"])
    assert code == 0, recovered
    assert not recovered["local_reconciliation_pending"]
    assert campaign.remote_head() == published
    assert target.read_bytes() == _remote_file(campaign, path)


def test_http_and_cli_share_preview_confirmation_and_receipt(publication_campaign, capsys, monkeypatch):
    import httpx

    from server.main import app
    from server.platform_config_service import PlatformConfigService

    campaign = publication_campaign
    root, plan = campaign.clone, campaign.plan
    selection = SELECTED[:1]
    _review(root, plan, capsys, selection)
    code, cli_preview = invoke(capsys, *_publish_args(root, plan, selection), envelope=True)
    assert code == 0 and cli_preview["ok"], cli_preview
    preview = cli_preview["data"]
    monkeypatch.chdir(root)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1]))
    monkeypatch.setattr(app.state, "platform", PlatformConfigService(root), raising=False)
    prefix = f"/api/summary-native/delta/plans/{plan.plan_id}/npc/publish"

    async def publish_through_http():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            web_preview = await client.post(f"{prefix}/preview", json={"members": selection})
            assert web_preview.status_code == 200, web_preview.text
            assert web_preview.json() == cli_preview
            return await client.post(prefix, headers={"Accept": "application/json"}, json={
                "members": selection, "preview_sha": preview["preview_sha256"],
            })

    web_confirm = asyncio.run(publish_through_http())
    assert web_confirm.status_code == 200, web_confirm.text
    published = campaign.remote_head()
    code, cli_receipt = _confirm(root, plan, capsys, preview, selection, envelope=True)
    assert code == 0, cli_receipt
    assert web_confirm.json() == cli_receipt
    assert cli_receipt["data"]["remote_revision"] == published == campaign.remote_head()


def test_publish_and_recover_across_two_sparse_campaign_checkouts(tmp_path, capsys, monkeypatch):
    original = tmp_path / "original"
    original.mkdir()
    remote = tmp_path / "shared.git"
    campaign_paths = (Path("campaigns/ember"), Path("campaigns/forest"))
    name = "Tobin Fenwick"
    selection = (name,)
    git(original, "init", "--quiet", "-b", "published")
    git(original, "config", "user.name", "NPC Publisher")
    git(original, "config", "user.email", "npc@example.test")
    (original / "README.md").write_bytes(b"Shared repository file.\n")
    for index, relative in enumerate(campaign_paths):
        root = original / relative
        root.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(copy_fixture(tmp_path / f"seed-{index}"), root)
        initialize_ledger(root, AuthorityLedger(version=2, campaign="delta-fixture", revision=1), actor="test")
        initialize_campaign(root)
    git(original, "add", ".")
    git(original, "commit", "--quiet", "-m", "Two published campaign baselines")
    git(original, "clone", "--quiet", "--no-local", "--bare", str(original), str(remote))
    git(original, "remote", "add", "origin", str(remote))
    for relative in campaign_paths:
        configure_destination(original / relative, remote_alias="origin", branch_ref=BRANCH)
    git(original, "add", *[str(relative / DESTINATION_REL) for relative in campaign_paths])
    git(original, "commit", "--quiet", "-m", "Designate both campaign destinations")
    git(original, "push", "--quiet", "origin", f"HEAD:{BRANCH}")
    baseline = git(remote, "rev-parse", BRANCH)

    clones = []
    for index, relative in enumerate(campaign_paths):
        clone = tmp_path / f"table-{index}"
        git(tmp_path, "clone", "--quiet", "--no-checkout", "--no-local", str(remote), str(clone))
        git(clone, "sparse-checkout", "set", "--cone", "--sparse-index", relative.as_posix())
        git(clone, "checkout", "--quiet", "published")
        git(clone, "config", "user.name", "NPC Publisher")
        git(clone, "config", "user.email", "npc@example.test")
        assert not (clone / campaign_paths[1 - index]).exists()
        clones.append(clone)
    original.rename(tmp_path / "original-offline")

    install_fake(monkeypatch)
    prepared = []
    for clone, relative in zip(clones, campaign_paths):
        root = clone / relative
        source = root / "docs/summaries/003-the-new-fire.md"
        code, planned = invoke(capsys, "delta", "plan", "--campaign-dir", str(root), "--product", "npc",
                               "--source", str(source), "--backend", "claude-code", "--model", "m", "--json")
        assert code == 0, planned
        plan = dplan.load_plan(dplan.plans_dir(root), planned["plan_id"])
        census_for(root, plan)
        code, drafted = invoke(capsys, "delta", "npc", "draft", "--campaign-dir", str(root), "--plan", plan.plan_id,
                               "--backend", "claude-code", "--model", "m", "--json")
        assert code == 0, drafted
        _review(root, plan, capsys, selection)
        prepared.append((root, plan, _preview(root, plan, capsys, selection)))

    first, second = prepared
    push = PublicationRemote.push_candidate

    def lose_first_ack(adapter, parent, candidate):
        push(adapter, parent, candidate)
        raise PublicationRemoteError("test transport dropped acknowledgement")

    with monkeypatch.context() as patch:
        patch.setattr(PublicationRemote, "push_candidate", lose_first_ack)
        code, pending = _confirm(first[0], first[1], capsys, first[2], selection)
    assert code == 5, pending
    assert pending["publication_status"] == "unconfirmed"
    first_revision = git(remote, "rev-parse", BRANCH)
    assert git(remote, "rev-parse", f"{first_revision}^") == baseline

    code, confirmed = _confirm(second[0], second[1], capsys, second[2], selection)
    assert code == 0, confirmed
    second_revision = git(remote, "rev-parse", BRANCH)
    assert git(remote, "rev-parse", f"{second_revision}^") == first_revision
    assert confirmed["request_id"] != pending["request_id"]

    git(clones[0], "sparse-checkout", "add", campaign_paths[1].as_posix())
    sibling = clones[0] / campaign_paths[1]
    code, listed = invoke(capsys, "delta", "npc", "status", "--campaign-dir", str(sibling), "--json")
    assert code == 0 and listed["requests"] == []
    code, denied = _request_command(sibling, capsys, "retry", pending["request_id"])
    assert code != 0 and not denied.get("receipt_refs")

    code, recovered = _request_command(first[0], capsys, "retry", pending["request_id"])
    assert code == 0, recovered
    assert recovered["remote_revision"] == first_revision
    assert git(remote, "rev-parse", BRANCH) == second_revision
    for result, earlier, relative in zip((recovered, confirmed), (baseline, first_revision), campaign_paths):
        changes = git(
            remote, "diff-tree", "--no-commit-id", "--name-only", "-r", earlier, result["remote_revision"],
        ).splitlines()
        assert changes and all(change.startswith(f"{relative.as_posix()}/") for change in changes)
        receipt = result["receipt_refs"][name]
        assert receipt.startswith("docs/")
        expected = result["members"][0]["receipt"]
        assert json.loads(git_bytes(remote, "show", f"{result['remote_revision']}:{relative}/{receipt}")) == expected


def test_preflight_reports_missing_destination_summary_and_stale_composition(publication_campaign, capsys):
    campaign = publication_campaign
    root, plan = campaign.original, campaign.plan
    source = "docs/summaries/003-the-new-fire.md"
    _advance(campaign, {source: None})
    gm_rel = "docs/npcs/summary_native/ch001-003/gm/npc_brannoc_ironvein.md"
    gm = root / gm_rel
    gm.write_bytes(gm.read_bytes() + b"\nStale composition.\n")
    args = _publish_args(root, plan, SELECTED[:1])
    args[2] = "preflight"

    code, report = invoke(capsys, *args)

    assert code == 3, report
    assert set(report["affected_inputs"]) == {source, gm_rel}
    assert not npc_update.preview_record_path(root, plan.plan_id).exists()


def test_separate_quote_attribution_survives_assembly_and_preview(publication_campaign, capsys):
    from pipelines.summary_native import npc_check
    from pipelines.summary_native.delta.cli_review import _handoff_npc

    root, plan = publication_campaign.original, publication_campaign.plan
    approved = handoff_and_sign(root, capsys, {
        "npc_brannoc_ironvein": "Brannoc Ironvein", "npc_tobin_fenwick": "Tobin Fenwick",
    }, plan)
    draft = root / "docs/npcs/summary_native/ch001-003/draft/npc_brannoc_ironvein.md"
    text = draft.read_text()
    before, _, rest = text.partition("## Notable Quotes")
    old_section, _, after = rest.partition("## Arc-Score Candidates")
    quote = '> "Let it burn, then. Let it burn."\n\n— Brannoc Ironvein [ch 003 / moment]'
    prior = "## Notable Quotes" + old_section.replace(quote.replace("\n\n", "\n"), "")
    assembled, drops = npc_update.assemble(
        prior, f"## Notable Quotes\n\n{quote}\n", 2, ["## Notable Quotes"]
    )
    assert quote in assembled and not drops
    assert len(npc_check.quotes_in(assembled.splitlines())) == 2
    repaired = before + assembled + "\n## Arc-Score Candidates" + after
    draft.write_bytes(repaired.replace("\n", "\r\n").encode())
    assert draft.read_text() != text

    refreshed = _handoff_npc(root, plan)
    assert approved["npc_brannoc_ironvein"]["item"] in refreshed["needs_review"]
    assert approved["npc_tobin_fenwick"]["item"] in refreshed["carried"]
    preview = _preview(root, plan, capsys, SELECTED[:1])
    assert preview["members"][0]["composition_sha256"]
    gm = draft.parent.parent / "gm" / draft.name
    assert quote in gm.read_text()
